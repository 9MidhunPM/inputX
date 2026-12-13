"""Manual voice turns with in-memory PCM, no live mic or game input."""
from contextlib import contextmanager, nullcontext
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import push_to_talk as ptt
from ix.desktop import Cancelled
from ix.overlay import Overlay


HELD = SimpleNamespace(reason=ptt.HELD)
UP = SimpleNamespace(reason=ptt.RELEASED)
WORD = b"\x80\x05\x80\xfa" * 2400
CLIP = bytes(6400) + WORD + bytes(32000) + WORD


class Record(unittest.TestCase):
    def setUp(self):
        self.reader, self.writer = socket.socketpair()
        self.addCleanup(self.reader.close)
        self.addCleanup(self.writer.close)
        self.overlay = Mock()
        self.pcm = bytearray()

    def record(self, guard):
        return ptt._record(self.reader.fileno(), guard, self.overlay, self.pcm)

    def test_read_all_waiting_audio_on_release_even_after_a_pause(self):
        samples = iter((WORD, bytes(32000) + WORD))

        def key():
            self.writer.sendall(next(samples))
            return HELD if not self.pcm else UP

        self.assertEqual(self.record(key), "")
        self.assertEqual(self.pcm, WORD + bytes(32000) + WORD)
        self.assertEqual(self.overlay.show.call_args.args[:2], ("listen", "Push to talk"))

    def test_taps_partial_samples_and_timeout_send_nothing(self):
        for data in (b"", WORD[:64], WORD + b"a"):
            self.pcm.clear()
            self.writer.sendall(data)
            self.assertEqual(self.record(lambda: UP), ptt._SHORT)
        self.pcm[:] = WORD
        with patch.object(ptt.time, "monotonic", side_effect=[10, 10 + ptt.voice.MAX_SECONDS]):
            self.assertEqual(self.record(lambda: UP), ptt._LONG)
        self.pcm[:] = bytes(ptt._LIMIT - 8)
        self.writer.sendall(WORD)
        self.assertEqual(self.record(lambda: UP), ptt._LONG)

    def test_disconnect_or_stall_rejects_a_recognizable_prefix(self):
        self.pcm.extend(WORD)
        with patch.object(ptt.time, "monotonic", side_effect=[10, 11]):
            self.assertIn("No microphone", self.record(lambda: UP))
        self.writer.close()
        self.assertIn("stopped", self.record(lambda: UP))


class Decode(unittest.TestCase):
    def setUp(self):
        self.decoder = Mock()
        self.decoder.feed.return_value = True  # Early endpoint on every frame.
        self.decoder.finish.return_value = "jump"

    def decode(self, pcm, menu=False):
        return ptt._decode(self.decoder, pcm, Mock(), Mock(), menu)

    def test_first_endpoint_cannot_hide_a_later_cancellation(self):
        refusal = SimpleNamespace(text="", natural=False, verify=False, reason="cancelled")
        with patch.object(ptt.voice, "Denoiser") as denoiser, \
                patch.object(ptt.voice, "resolve_turn", create=True, return_value=refusal) as resolve:
            self.assertEqual(self.decode(CLIP), ("", False, False, "cancelled"))
        denoiser.assert_not_called()
        decoded = b"".join(c.args[0] for c in self.decoder.feed.call_args_list)
        self.assertEqual(decoded, bytes(6400) + CLIP + bytes(9600))
        self.decoder.finish.assert_called_once()
        self.decoder.reset.assert_called_once()
        self.assertEqual(resolve.call_args.kwargs, dict(direct=True, menu=False))
        self.assertEqual(resolve.call_args.args[1], bytearray())  # Cleared on return.

    def test_noisy_clip_uses_noise_filter_and_stop_stays_local(self):
        self.decoder.finish.return_value = "stop"
        with patch.object(ptt.voice, "Denoiser") as noise, \
                patch.object(ptt.voice, "resolve_turn", create=True) as resolve:
            noise.return_value.feed.side_effect = lambda frame: frame
            self.assertEqual(self.decode(WORD)[0], "stop")
        noise.return_value.close.assert_called_once()
        resolve.assert_not_called()

    def test_existing_quiet_margins_are_used_once_without_trimming_internal_pauses(self):
        pcm = CLIP + bytes(9600)
        audio = bytearray()
        self.assertFalse(ptt._prepare(pcm, Mock(), audio))
        self.assertEqual(audio, pcm)
        # A quiet first word is still part of the input even when above
        # the silence threshold by only a few samples.
        audio.clear()
        quiet = b"\x0c\x00" * 320 + pcm
        self.assertFalse(ptt._prepare(quiet, Mock(), audio))
        self.assertEqual(audio, bytes(6400) + quiet + bytes(9600))

    def test_single_word_margins_keep_every_nonzero_sample_and_every_pause(self):
        parts = b"\0\x01" + bytes(32000) + WORD + b"\x01\0"
        padded = bytearray(bytes(16000) + parts + bytes(32000))
        ptt._word_context(padded)
        self.assertEqual(padded, bytes(6400) + parts + bytes(9600))
        unpadded = bytearray(WORD)
        ptt._word_context(unpadded)
        self.assertEqual(unpadded, WORD)

    def test_silence_cannot_trigger_an_action(self):
        self.assertFalse(self.decode(bytes(32000))[0])
        self.decoder.start.assert_not_called()

    def test_cancelled_decoder_resets(self):
        self.decoder.feed.side_effect = Cancelled("focus lost")
        with self.assertRaises(Cancelled):
            self.decode(CLIP)
        self.decoder.reset.assert_called_once()

    def test_local_decoder_without_enhanced_speech(self):
        enhanced = hasattr(ptt.voice, "resolve_turn")
        resolver = patch.object(ptt.voice, "resolve_turn") if enhanced else nullcontext()
        with resolver, patch.object(ptt.voice, "navigation_request", return_value="walk to the house") as recover:
            if enhanced:
                del ptt.voice.resolve_turn
            self.assertEqual(self.decode(CLIP), ("jump", False, False, ""))
            self.decoder.finish.return_value = ""
            self.assertFalse(self.decode(CLIP, menu=True)[0])
            recover.assert_not_called()
            self.assertEqual(self.decode(CLIP), ("walk to the house", True, False, ""))


class Listen(unittest.TestCase):
    def setUp(self):
        self.session = Mock(inventory_open=False, table_open=False)
        self.overlay = Overlay()
        self.overlay.proc = Mock(pid=17)
        self.overlay.show = Mock()
        self.closed = False

    @contextmanager
    def source(self):
        self.assertTrue(self.overlay.mic)
        self.assertNotIn("listen", [c.args[0] for c in self.overlay.show.call_args_list])
        read, write = socket.socketpair()
        try:
            write.sendall(WORD)
            yield read.fileno()
        finally:
            write.close()
            read.close()
            self.closed = True

    def test_release_closes_mic_before_observation_and_decoding(self):
        self.session.check.side_effect = [HELD, HELD, HELD, UP, UP, UP]

        def frame(*args):
            self.assertTrue(self.closed)
            self.assertFalse(self.overlay.mic)
            return "release frame"

        outcome = ("walk over to that house", True, True, "")
        with patch.object(ptt.voice, "microphone", self.source), patch.object(ptt, "world", frame), \
                patch.object(ptt, "_decode", return_value=outcome) as decode:
            result = ptt.listen(self.session, Mock(), self.overlay)
        self.assertEqual(result, (outcome[0], "release frame", ""))
        self.assertTrue(self.session.natural_request and self.session.verify_destination)
        self.assertFalse(self.overlay.focus_voice)
        self.assertEqual(decode.call_args.args[1], bytearray())
        checks = self.session.check.call_args_list
        self.assertEqual(checks[0].args, ("listen",))
        self.assertEqual(checks[0].kwargs, dict(ms=17, phase="voice"))
        self.assertFalse(checks[3].kwargs["observe"])
        self.assertTrue(checks[4].kwargs["observe"])

    def test_already_released_never_opens_mic(self):
        self.session.check.return_value = UP
        with patch.object(ptt.voice, "microphone") as source:
            self.assertEqual(ptt.listen(self.session, Mock(), self.overlay), ("", None, ptt._SHORT))
        source.assert_not_called()

    def test_disarm_during_capture_closes_stream_and_discards_request(self):
        self.session.check.side_effect = [HELD, HELD, HELD, Cancelled("stopped")]
        with patch.object(ptt.voice, "microphone", self.source), patch.object(ptt, "_decode") as decode:
            with self.assertRaises(Cancelled):
                ptt.listen(self.session, Mock(), self.overlay)
        decode.assert_not_called()
        self.assertTrue(self.closed)
        self.assertFalse(self.overlay.mic)

    def test_superseded_inference_cannot_submit(self):
        self.session.check.side_effect = [HELD, HELD, HELD, UP, UP, Cancelled("stopped")]
        with patch.object(ptt.voice, "microphone", self.source), patch.object(ptt, "world"), \
                patch.object(ptt, "_decode", return_value=("jump", True, False, "")):
            with self.assertRaises(Cancelled):
                ptt.listen(self.session, Mock(), self.overlay)
        self.assertFalse(self.session.natural_request)
