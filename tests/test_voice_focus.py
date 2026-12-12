"""Local voice focus, enrollment and microphone privacy. Never open a real device."""
from contextlib import contextmanager, redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from ix import __main__ as app, speaker, voice, voice_check
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.handsfree import Listener
from ix.overlay import Overlay
from tests.voice_fixture import ROOT as SYNTH, synthesize

try:
    import numpy as np
except ImportError:
    np = None


@skipUnless(np is not None, "Optional voice dependencies unavailable")
class ProfileFiles(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "player.json"
        self.enterContext(patch.object(speaker, "DATA", self.folder))
        self.enterContext(patch.object(speaker, "PROFILE", self.path))
        self.model = self.enterContext(patch.object(speaker, "_model", return_value=object()))
        self.v = np.eye(1, speaker._DIM, dtype=np.float32).ravel()

    def test_private_profile_has_no_recordings_or_words(self):
        self.assertIsNone(speaker.load())
        self.model.assert_not_called()
        speaker._save(self.v, .05, self.v)
        data = json.loads(self.path.read_text())
        self.assertEqual(set(data), {"center", "short", "level", "model"})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertTrue(np.allclose(speaker.load().short, self.v))
        self.path.chmod(0o644)
        with self.assertRaises(Fault):
            speaker.load()

    def test_damaged_or_linked_profile_cannot_disable_the_filter(self):
        speaker._save(self.v, .04, self.v)
        valid = json.loads(self.path.read_text())
        for bad in (dict(model="unknown"), dict(center=[]), dict(short=[float("nan")]*speaker._DIM),
                    dict(level=-1), dict(center=[0]*speaker._DIM), dict(level=True)):
            with self.subTest(field=list(bad)), self.assertRaises(Fault):
                self.path.write_text(json.dumps(valid | bad))
                speaker.load()
        self.path.write_bytes(b"{"*16385)
        with self.assertRaises(Fault):
            speaker.load()
        self.path.unlink()
        self.path.symlink_to(self.folder/"nothing")
        with self.assertRaises(Fault):
            speaker.load()

    def test_aborted_enrollment_never_replaces_profile_or_starts_the_mic(self):
        speaker._save(self.v, .05, self.v)
        previous = self.path.read_bytes()
        with patch.object(speaker, "install"), patch("builtins.input", side_effect=EOFError), \
                patch.object(voice, "microphone") as mic, redirect_stdout(io.StringIO()), self.assertRaises(EOFError):
            speaker.enroll()
        mic.assert_not_called()
        self.assertEqual(self.path.read_bytes(), previous)

    def test_mixed_speakers_and_distant_audio_are_rejected(self):
        p = speaker.VoiceProfile(object(), self.v, .05)
        audio = np.full(6*16000, .03, dtype=np.float32)
        with patch.object(speaker, "_speech", return_value=(audio, .04)), \
                patch.object(speaker, "_embed", side_effect=[self.v, self.v, -self.v, self.v]):
            self.assertFalse(p.matches(b""))
        with patch.object(speaker, "_speech", return_value=(audio, .002)), patch.object(speaker, "_embed") as fn:
            self.assertFalse(p.matches(b""))
            fn.assert_not_called()
        for invalid in (b"", b"123", bytes(32000), bytes(32000*9)):
            self.assertFalse(p.matches(invalid))

    def test_short_normal_distance_word_gets_more_room_than_a_distant_one(self):
        profile = speaker.VoiceProfile(object(), self.v, .04)
        sample = np.full(12000, .02, dtype=np.float32)
        vector = .39*self.v + (1-.39**2)**.5*np.roll(self.v, 1)
        with patch.object(speaker, "_speech", side_effect=[(sample, .03), (sample, .004)]), \
                patch.object(speaker, "_embed", return_value=vector):
            self.assertTrue(voice.matches_player(profile, b"word", Mock()))
            self.assertFalse(voice.matches_player(profile, b"word", Mock()))

    @skipUnless(SYNTH.exists() and (speaker.DATA / speaker._MODEL).is_file(), "Voice model or fixture missing")
    def test_four_phrases_and_new_short_commands_with_the_real_model(self):
        # A private temporary profile only. No changes to an enrolled player's own file.
        with patch.object(speaker, "DATA", SYNTH.parent/"speech"):
            self.model.return_value = _real_model()
        clips = [synthesize(line) for line in speaker._PROMPTS]
        with patch.object(speaker, "install"), patch("builtins.input", return_value=""), \
                patch.object(speaker, "record", side_effect=clips) as capture, redirect_stdout(io.StringIO()):
            speaker.enroll()
        self.assertEqual(capture.call_count, 4)
        profile = speaker.load()
        for text in ("turn left", "turn right", "look down", "dig down", "mine", "mine the dirt blocks"):
            with self.subTest(text=text):
                self.assertTrue(profile.matches(synthesize(text)))
                self.assertFalse(profile.matches(synthesize(text, voice="en-us+f3")))


_real_model = speaker._model


class MicTests(TestCase):
    def setUp(self):
        self.session = Mock(inventory_open=False, table_open=False, poll_stop=None)
        self.overlay = Mock(next_layout=float("inf"), mic=False)
        self.decoder = Mock(enhanced=True, hint="walk until you reach that house", heard="jump", veto=False)
        self.player = Mock()
        self.player.matches.return_value = False
        self.enterContext(patch("ix.speaker.load", return_value=self.player))
        self.resolve = self.enterContext(patch("ix.voice.resolve_turn", side_effect=AssertionError("unverified turn")))
        self.world = self.enterContext(patch("ix.handsfree.world"))
        self.enterContext(patch("ix.handsfree.Listener._events",
                                 return_value=[("start",bytes(12000)), ("end",bytes(12000))]))
        self.enterContext(patch("ix.endpoint.detector", return_value=Mock(frames=3, quiet=0)))
        self.enterContext(patch("ix.voice.microphone", self.source))
        self.decoder.partial.return_value = "private background speech"

    @contextmanager
    def source(self, **_):
        with os.fdopen(os.memfd_create("voice-focus-test"), "wb+") as f:
            f.write(bytes(48000))
            f.seek(0)
            yield f.fileno()

    def test_handsfree_filters_before_hints_and_hides_partial_words(self):
        self.decoder.finish.return_value = ""
        with Listener(self.session, self.decoder, self.overlay) as listener:
            self.assertEqual(listener.listen(), ("", None))
            self.assertTrue(self.overlay.focus_voice)
        self.assertNotIn("private background", str(self.overlay.show.mock_calls))
        self.assertFalse(self.session.natural_request)
        self.player.matches.assert_called_once()
        self.resolve.assert_not_called()

    def test_standard_mic_is_reversible_without_deleting_the_profile(self):
        overlay = self.session.overlay = Overlay()
        app.execute(self.session, parse("standard mic"), None, Mock())
        self.assertTrue(overlay.focus_paused)
        self.overlay.focus_paused = overlay.focus_paused
        with Listener(self.session, self.decoder, self.overlay) as listener:
            self.assertIsNone(listener.player)
        self.assertFalse(self.overlay.focus_voice)
        app.execute(self.session, parse("voice focus on"), None, Mock())
        self.assertFalse(overlay.focus_paused)
        self.overlay.focus_paused = overlay.focus_paused
        with Listener(self.session, self.decoder, self.overlay) as listener:
            self.assertIs(listener.player, self.player)
        self.assertTrue(self.overlay.focus_voice)
        overlay.mic = True
        with self.assertRaises(ValueError):
            app.execute(self.session, parse("voice focus off"), None, Mock())
        self.assertFalse(overlay.focus_paused)

    def test_both_modes_reject_an_unmatched_player_and_anyone_can_stop(self):
        self.decoder.feed.return_value = True
        for answer in ("jump", "stop"):
            self.decoder.finish.return_value = answer
            with Listener(self.session, self.decoder, self.overlay) as listener:
                self.assertEqual(listener.listen(), ("stop" if answer == "stop" else "", None))
            self.assertEqual(voice.listen(self.session, self.decoder, self.overlay),
                             "stop" if answer == "stop" else "")
        self.resolve.assert_not_called()
        self.assertEqual(self.player.matches.call_count, 2)

    def test_cancel_during_inference_has_no_delayed_result(self):
        finish = Event()
        self.player.matches.side_effect = lambda _: finish.wait(timeout=2)
        guard = Mock(side_effect=[None, Cancelled("muted")])
        try:
            with self.assertRaises(Cancelled):
                voice.matches_player(self.player, bytes(32000), guard)
            self.assertFalse(finish.is_set())
        finally:
            finish.set()

    def test_microphone_test_exits_without_capturing_and_hides_unmatched_words(self):
        with patch("builtins.input", return_value="q"), patch("ix.voice_check.Decoder"), \
                patch("ix.speaker.record") as record, redirect_stdout(io.StringIO()) as text:
            voice_check.run()
            voice_check.check(self.decoder, self.player, bytes(32000))
        self.assertNotIn("jump", text.getvalue())
        self.assertIn("skipped this speaker", text.getvalue())
        self.decoder.start.assert_not_called()
        record.assert_not_called()
