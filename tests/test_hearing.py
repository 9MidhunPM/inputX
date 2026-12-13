"""The open-vocabulary decoder gets one whole turn and can never dispatch input."""
import unittest
from unittest.mock import Mock

from ix import parakeet, voice
from ix.commands import parse
from ix.hearing import choose
from ix.speech import GOAL_REQUESTS, accepted
from tests.test_natural_speech import recognition


class Understanding(unittest.TestCase):
    def test_short_detected_utterances_can_recover_local_controls(self):
        cases = (
            ("[unk]", "jump", "jump"),
            ("go mark", "go back", "move backwards"),
            ("look down", "look down", "look down"),
            ("move mark is", "move backwards", "move backwards"),
            ("[unk] inventory", "open my inventory", "open inventory"),
            ("find me [unk] chicken", "find me a chicken", "find that chicken"),
            ("how much [unk] do i have", "how much health do i have", "check my status"),
            ("switch to slot three", "switch to slot 3", "select slot three"),
            ("walk for two seconds", "walk forward for 2 seconds", "walk forward for two seconds"),
            ("my [unk]", "show details", "show details"),
        )
        for heard, spoken, expected in cases:
            with self.subTest(spoken=spoken):
                result = choose(heard, "", spoken)
                self.assertFalse(result.natural)
                self.assertEqual(parse(result.text), parse(expected))

    def test_short_directions_need_an_intentional_context(self):
        for word in ("right", "left", "up", "down", "forward", "back"):
            with self.subTest(word=word):
                self.assertFalse(choose(word, "", word).text)
                self.assertEqual(parse(choose(word, "", word, direct=True).text), parse(word))
                self.assertEqual(parse(choose("luna " + word, "", "luna " + word).text), parse(word))
                self.assertFalse(choose(word, "", "that's " + word, direct=True).text)

    def test_neither_model_can_erase_a_denial_or_add_a_target(self):
        for first, final in (
            ("jump", "don't jump"), ("do not jump", "jump"), ("never turn right", "turn right"),
            ("jump", "why did he jump"), ("turn right", "turn left"), ("back up", "walk forward"),
            ("jump", "tell them to jump"), ("do it", "don't do it"),
            ("open the door", "can you open the window"), ("open the window", "open the door"),
            ("find that sheep", "walk to that sheep"), ("walk to that sheep", "walk to that pig"),
            ("walk forward for two seconds", "walk forward for 10 seconds"),
            ("walk forward for three minutes", "walk forward for 3 seconds"),
            ("turn around", "turn around and then jump"),
            ("open my inventory then close it", "open my inventory"),
            ("look up", "let's look up a movie"), ("mine that tree", "find that tree"),
            ("mind that tree", "mine that tree"), ("kill an animal", "heal an animal"),
            ("can you kill an animal", "kill an animal"), ("[unk]", "mine the nearest tree"),
            ("walk to that cow", "do not. walk to that cow"),
        ):
            with self.subTest(first=first, final=final):
                self.assertFalse(choose(first, accepted(recognition(first)), final).text)

    def test_only_explicit_local_commands_can_change_blocks_or_attack(self):
        for text in ("mine that tree", "break that block", "kill an animal", "kill a animal", "kill that animal"):
            with self.subTest(text=text):
                self.assertEqual(choose(text, text, text).text, text)
                self.assertFalse(choose(text, "", text).text)

    def test_goal_shortcuts_are_relayed_verbatim(self):
        for text in GOAL_REQUESTS:
            self.assertEqual(accepted(recognition(text)), text)
            self.assertEqual(choose(text, text, text).text, text)
            self.assertFalse(accepted(recognition("not " + text)))
            self.assertFalse(choose(text, text, "don't " + text).text)

    def test_a_voice_cannot_disable_the_speaker_filter(self):
        for text in ("voice focus off", "standard mic", "voice focus on", "use my voice"):
            self.assertFalse(accepted(recognition(text)))
            self.assertFalse(choose(text, "", text, direct=True).text)

    def test_near_homophones_require_a_whole_local_mining_match(self):
        for text, transcript in (("mine", "mile"), ("mine that block", "mind that luck"),
                                 ("dig the dirt blocks", "big dirt blocks")):
            self.assertFalse(choose(text, "", transcript).text)
            # A whole phrase can carry a sound-alike. A single word ("mile") can't.
            self.assertEqual(choose(text, text, transcript).text, "" if text == "mine" else text)
            self.assertEqual(choose(text, text, transcript, mining_match=True).text, text)
        for unrelated in ("mind", "do not mine", "this is mine", "find", "mine the dark blocks"):
            self.assertFalse(choose("mine", "mine", unrelated, mining_match=True).text)

    def test_one_clear_dig_cannot_become_a_different_action(self):
        self.assertEqual(choose("dig down", "dig down", "big down").text, "dig down")
        for text in ("sit down", "take down", "lie down", "my down", "turn left", "down"):
            self.assertFalse(choose("dig down", "dig down", text, direct=True).text)
        for direct, match, score in ((False, True, 1.), (True, False, 1.), (True, True, .78)):
            self.assertEqual(choose("mine down", "mine down", "mine town", direct=direct,
                                    mining_match=match, confidence=score).text, "mine down")
        self.assertEqual(choose("mine down", "mine down", "mine town", direct=True,
                                mining_match=True, confidence=1.).text, "mine down")

    def test_no_unrelated_speech_or_fragment_reaches_luna(self):
        for text in ("stuff", "i want to go back to sleep", "the house next door is red",
                     "i was holding the door", "i said turn left", "he was right about it",
                     "we'll be home soon", "it was a jump scare", "look at me",
                     "how do i get to that sheep", "what is your email address"):
            with self.subTest(text=text):
                self.assertFalse(choose("[unk]", "", text).text)
        text = "bring me beside that fluffy sheep"
        self.assertTrue(choose("bring me [unk] sheep", "", text).natural)

    def test_text_normalization_preserves_complete_instructions(self):
        for raw, expected in [("Luna, turn left 30°.", "luna turn left 30 degrees"),
                              ("What’s in my hand?", "what's in my hand"),
                              ("Walk forward for 1.5 seconds.", "walk forward for 1.5 seconds"),
                              ("Don't. Jump!", ""), ("Kill. An animal.", ""), ("-4 seconds", ""),
                              ("Stop! Jump!", ""), ("\u202eopen inventory", ""), ("", "")]:
            self.assertEqual(parakeet.normalize(raw), expected)

    def test_stale_raw_result_cannot_be_overwritten_during_inference(self):
        decoder = Mock(enhanced=True, heard="turn left", hint="", veto=False)
        def other_speech(_):
            decoder.heard = "turn right"
            return "turn right"
        decoder.transcribe.side_effect = other_speech
        result = voice.resolve_turn(decoder, bytes(24000), "", Mock(), Mock())
        self.assertFalse(result.text)
        decoder.transcribe.assert_called_once()
