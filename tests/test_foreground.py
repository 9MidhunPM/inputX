"""Regression checks for speech surrounded by loud room sound."""
import unittest
from unittest.mock import Mock, patch
from ix import push_to_talk as ptt


class Foreground(unittest.TestCase):
    def test_loud_room_does_not_force_dictation_to_hear_extra_words(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Requires the optional local speech engine")
        rng = np.random.default_rng(40)
        rate = ptt.RATE
        room = rng.normal(0, 1200, 4*rate)
        start = 2*rate
        room[start:start+rate//3] += rng.normal(0, 5200, rate//3)
        pcm = room.astype("<i2").tobytes()
        foreground = ptt._foreground(pcm)
        self.assertLess(len(foreground), rate*3)
        self.assertIn(pcm[2*start:2*(start+rate//3)], foreground)

    def test_conflicting_dictation_explains_which_words_disagreed(self):
        decoder = Mock(heard="turn left", enhanced=True)
        self.assertIn("turn left", ptt._feedback(decoder, "I heard two different commands"))

    def vote(self, passes, dictated, *, menu=False):
        """Drive the actual command selection flow with deterministic transcripts."""
        from types import SimpleNamespace
        pcm = b"\x90\x01" * (4 * ptt.RATE)
        decoder = Mock(enhanced=True)
        iterator = iter(passes)

        def finish():
            raw, approved, confidence = next(iterator)
            decoder.heard = raw
            decoder.weakest = confidence
            decoder.veto = any(word in raw.split() for word in ("not", "no", "stop", "mine"))
            decoder.compound = "then" in raw
            return approved

        def prepare(samples, guard, audio):
            audio.extend(samples)
            return True

        decoder.finish.side_effect = finish
        vote = SimpleNamespace(text=dictated, natural=False, verify=False, reason="")
        with patch.object(ptt, "_prepare", side_effect=prepare), \
                patch.object(ptt, "_foreground", return_value=pcm[16000:64000]), \
                patch.object(ptt.voice, "resolve_turn", create=True, return_value=vote) as resolver:
            text, _, _, _ = ptt._decode(decoder, pcm, Mock(), Mock(), menu)
        self.assertEqual(decoder.finish.call_count, len(passes))
        size = len(resolver.call_args.args[1]) if resolver.called else 0
        return text, size

    def test_short_request_surrounded_by_background_speech(self):
        for request in ("jump", "turn left"):
            match = (request, request, 1.)
            self.assertEqual(self.vote([match]*3, request), (request, 48000))

    def test_raw_and_foreground_both_confirm_a_tree(self):
        tree = "walk to that tree"
        whole = ("walk to that block", "walk to that block", .92)
        passes = [whole, (tree, "", .39), (tree, tree, .91)]
        self.assertEqual(self.vote(passes, tree), (tree, 48000))
        self.assertFalse(self.vote(passes, "walk to that house")[0])

    def test_a_disagreement_about_direction_never_changes_the_command(self):
        left = ("turn left", "turn left", 1.)
        right = ("turn right", "turn right", 1.)
        self.assertEqual(self.vote([left, right], "turn right"), ("", 0))
        self.assertFalse(self.vote([left, left, right], "turn right")[0])

    def test_cancel_from_either_full_pass_stops_before_foreground(self):
        jump = ("jump", "jump", 1.)
        for phrase in ("jump no", "do not jump", "jump then stop"):
            cancelled = (phrase, "", .99)
            self.assertEqual(self.vote([cancelled], "jump"), ("", 0))
            self.assertEqual(self.vote([jump, cancelled], "jump"), ("", 0))

    def test_weak_noun_rechecks_unfiltered_full_hold_without_changing_action(self):
        tree = "walk to that tree"
        passes = [("walk to that animal", "", .45), (tree, "", .65)]
        self.assertEqual(self.vote(passes, tree), (tree, 8*ptt.RATE))
        for unrelated in ("jump", "turn left", "mine that block"):
            self.assertFalse(self.vote(passes, unrelated)[0])

    def test_never_trim_a_timed_walk_or_complex_request(self):
        for request in ("move forward for three seconds", "jump then turn right", "mine that block"):
            self.assertEqual(self.vote([(request, request, .99)], request), (request, 8*ptt.RATE))
        self.assertEqual(self.vote([("jump", "jump", 1.)], "jump", menu=True), ("jump", 8*ptt.RATE))
