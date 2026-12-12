"""Display evidence from this turn only. No real microphone or desktop."""
from contextlib import nullcontext
import unittest
from unittest.mock import Mock, patch

from ix import handsfree, push_to_talk as ptt, voice
from ix.desktop import Cancelled


PCM = b"\x32\x00" * voice.RATE


class TranscriptCapture(unittest.TestCase):
    def setUp(self):
        self.overlay = Mock(next_layout=float("inf"), focus_paused=False)
        self.session = Mock(inventory_open=False, table_open=False)
        self.decoder = Mock(enhanced=False, heard="", hint="", weakest=1., veto=False)
        self.decoder.feed.return_value = False
        self.decoder.partial.return_value = ""
        self.decoder.finish.return_value = ""
        self.decoder.transcribe.return_value = ""
        self.enterContext(patch.object(handsfree, "world", return_value="frame"))

    def push(self, pcm=PCM):
        return ptt._decode(self.decoder, pcm, Mock(), self.overlay, False)[0]

    def listener(self, player=None):
        listener = handsfree.Listener(self.session, self.decoder, self.overlay)
        listener.player = player
        listener.gate = Mock(frames=2, quiet=0)
        listener._events = Mock(return_value=[("start", PCM[:16000]), ("end", PCM[16000:])])
        return listener

    def test_push_to_talk_displays_actual_words_not_the_control_alias(self):
        self.decoder.heard = "could you please move forward for three seconds"
        self.decoder.finish.return_value = "move forward for 3 seconds"
        self.assertEqual(self.push(), "move forward for 3 seconds")
        self.overlay.heard.assert_called_once_with(self.decoder.heard)
        self.decoder.transcribe.assert_not_called()

    def test_rejected_independent_dictation_stays_visible(self):
        self.decoder.enhanced = True
        self.decoder.heard = "turn left"
        self.decoder.finish.return_value = "turn left"
        with patch("ix.parakeet.recognize", return_value="turn right"):
            self.assertFalse(self.push())
        self.overlay.heard.assert_called_once_with("turn right")

    def test_cancellation_words_and_stop_do_not_require_more_decoding(self):
        self.decoder.enhanced = True
        self.decoder.heard = "do not walk there"
        self.assertFalse(self.push())
        self.overlay.heard.assert_called_once_with("do not walk there")
        self.overlay.heard.reset_mock()
        self.decoder.heard = "cancel that"
        self.decoder.finish.return_value = "stop"
        self.assertEqual(self.push(), "stop")
        self.overlay.heard.assert_called_once_with("cancel that")
        self.decoder.transcribe.assert_not_called()

    def test_silent_hold_does_not_replay_the_previous_turn(self):
        self.decoder.heard = "old request"
        self.assertFalse(self.push(bytes(len(PCM))))
        self.overlay.heard.assert_called_once_with("")
        self.decoder.start.assert_not_called()

    def test_last_partial_can_be_displayed_but_never_executed(self):
        self.decoder.heard = "[unk]"
        self.decoder.partial.return_value = "jump"
        self.assertFalse(self.push())
        self.overlay.heard.assert_called_once_with("jump")

    def test_legacy_dictation_reports_words_even_when_not_a_command(self):
        self.decoder.heard = "[unk] left"
        self.decoder.transcribe.return_value = "they left the room"
        self.assertFalse(self.push())
        self.overlay.heard.assert_called_once_with("they left the room")

    def test_hands_free_publishes_before_rejection_feedback(self):
        self.decoder.heard = "don't jump"
        self.decoder.veto = True
        self.assertEqual(self.listener().listen(), ("", None))
        self.overlay.heard.assert_called_once_with("don't jump")
        self.assertEqual(self.overlay.method_calls[-2][0], "heard")
        self.assertEqual(self.overlay.method_calls[-1].args[0], "error")

    def test_only_matched_speaker_can_publish_partial_words(self):
        self.decoder.heard = "[unk]"
        self.decoder.partial.return_value = "could you dig"
        with patch.object(voice, "matches_player", return_value=False):
            self.assertEqual(self.listener(player=Mock()).listen(), ("", None))
        self.overlay.heard.assert_not_called()
        self.assertNotIn("could you dig", str(self.overlay.show.mock_calls))
        with patch.object(voice, "matches_player", return_value=True):
            self.assertEqual(self.listener(player=Mock()).listen(), ("", None))
        self.overlay.heard.assert_called_once_with("could you dig")
        self.assertNotIn("could you dig", str(self.overlay.show.mock_calls))

    def test_ambient_conversation_and_background_polling_are_private(self):
        self.decoder.heard = "open inventory"
        self.decoder.partial.return_value = "private conversation"
        self.decoder.transcribe.return_value = "my friend called yesterday"
        listener = self.listener()
        self.assertEqual(listener.listen(), ("", None))
        self.assertFalse(listener._stop("audio", PCM))
        self.assertFalse(listener._stop("long", b""))
        self.overlay.heard.assert_not_called()
        self.assertNotIn("private conversation", str(self.overlay.show.mock_calls))

    def test_unverified_stop_stays_immediate_and_private(self):
        self.decoder.heard = "emergency stop"
        self.decoder.finish.return_value = "stop"
        with patch.object(voice, "matches_player") as verify:
            self.assertEqual(self.listener(player=Mock()).listen(), ("stop", None))
            verify.assert_not_called()
        self.overlay.heard.assert_not_called()

    def test_stop_poll_cannot_replace_original_words_during_a_second_pass(self):
        self.decoder.enhanced = True
        self.decoder.heard = "open the bag"
        def interrupted(_):
            self.decoder.heard = "another speaker"
            return ""
        self.decoder.transcribe.side_effect = interrupted
        self.assertFalse(self.push())
        self.overlay.heard.assert_called_once_with("open the bag")

    def test_cancelled_inference_never_publishes_late_words(self):
        self.decoder.enhanced = True
        self.decoder.transcribe.return_value = "jump"
        guard = Mock(side_effect=[None, Cancelled("mic off")])
        with self.assertRaises(Cancelled):
            voice.resolve_turn(self.decoder, PCM, "", guard, self.overlay, direct=True)
        self.overlay.heard.assert_not_called()

    def test_one_shot_reports_raw_words(self):
        self.decoder.heard = "please open my inventory"
        self.decoder.feed.return_value = True
        self.decoder.finish.return_value = "open inventory"
        with patch("ix.speaker.load", return_value=None), \
                patch.object(voice, "microphone", return_value=nullcontext(12)), \
                patch.object(voice.select, "select", return_value=([12], [], [])), \
                patch.object(voice.os, "read", return_value=PCM):
            self.assertEqual(voice.listen(self.session, self.decoder, self.overlay), "open inventory")
        self.overlay.heard.assert_called_once_with("please open my inventory")
