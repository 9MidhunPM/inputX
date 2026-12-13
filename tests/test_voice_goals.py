"""Complete offline speech turns for a fresh single-player session."""
from contextlib import closing
import unittest
from unittest.mock import Mock

from ix import goals, parakeet, push_to_talk, speech
from ix.commands import parse
from ix.hearing import choose
from tests.test_natural_speech import recognition
from tests.test_spoken_controls import _sample
from tests.voice_fixture import ROOT as SYNTH


class SpokenGoals(unittest.TestCase):
    def test_assistance_level_survives_before_prefix_stripping(self):
        for phrase, goal in (
            ("help me collect wood", ("wood", "help")),
            ("guide me to collect wood", ("wood", "guide")),
            ("help me make my first pickaxe", ("pickaxe", "help")),
            ("do it prepare basic survival resources", ("survival", "do")),
            ("make my first pickaxe", ("pickaxe", "guide")),
        ):
            with self.subTest(phrase=phrase):
                local = speech.accepted(recognition(phrase))
                self.assertEqual(local, phrase)
                self.assertEqual(goals.match(local), goal)
                self.assertEqual(choose(phrase, local, phrase).text, phrase)
                self.assertFalse(choose(phrase, local, "collect wood").text)
                self.assertFalse(speech.accepted(recognition("don't " + phrase)))

    def test_no_guessing_when_the_level_or_target_changes(self):
        for phrase in ("continue my task", "do it", "help me", "help me collect wood"):
            weak = recognition(phrase)
            weak["result"][0]["conf"] = .74 if phrase == "help me" else .89
            self.assertFalse(speech.accepted(weak))
            self.assertEqual(choose(phrase, "", phrase, confidence=.89).text, phrase)
            self.assertFalse(choose(phrase, "", phrase, confidence=.4).text)
        for conflict in ("do it", "guide me", "help me go home", "don't help me"):
            self.assertFalse(choose("help me", "help me", conflict, confidence=1.).text)
        for sound_alike in ("collect word", "collect world"):
            self.assertEqual(choose("collect wood", "collect wood", sound_alike, direct=True, confidence=1.).text,
                             "collect wood")
        # Wool is a different item in the game, not a mishearing of wood.
        result = choose("collect wood", "collect wood", "collect wool", direct=True, confidence=1.)
        self.assertFalse(result.text)
        self.assertIn("collect some wood", result.reason)

    def test_guide_recovery_is_read_only_and_requires_deliberate_speech(self):
        for other in ("guy is me", "guy it's me"):
            result = choose("guide me", "guide me", other, direct=True, confidence=.98)
            self.assertEqual(goals.match(result.text), ("", "guide"))
            self.assertFalse(choose("guide me", "guide me", other, confidence=1.).text)
            self.assertFalse(choose("guide me", "guide me", other, direct=True, confidence=.94).text)
            self.assertFalse(choose("help me", "help me", other, direct=True, confidence=1.).text)

    def test_home_sounds_must_not_overwrite_a_saved_home(self):
        for spoken in ("safe home", "markham", "set foam"):
            self.assertEqual(parse(choose("save home", "save home", spoken, direct=True, confidence=1.).text).action,
                             "mark_home")
        for spoken in ("go home", "don't save home"):
            self.assertFalse(choose("save home", "save home", spoken, direct=True, confidence=1.).text)
        for phrase in ("save home", "set home", "save this spot as home"):
            local = speech.accepted(recognition(phrase))
            self.assertEqual(parse(choose(phrase, local, phrase).text).action, "mark_home")

    def test_camera_scan_is_distinct_from_find_face_and_walk(self):
        turn = "look around for a tree"
        for phrase in (turn, "look around for trees", "scan for trees", "scan for a tree"):
            local = speech.accepted(recognition(phrase))
            result = choose(phrase, local, turn)
            self.assertFalse(result.natural)
            self.assertEqual(parse(result.text).action, "scan_trees")
        for other in ("find a tree", "walk to that tree", "look at that tree", "look around",
                      "look around for a sheep", "don't " + turn, turn + " then jump"):
            self.assertFalse(choose(turn, turn, other, direct=True, confidence=1.).text)
            self.assertFalse(choose(other, speech.accepted(recognition(other)), turn).text)
        for index in (0, 1, 4):
            weak = recognition(turn)
            weak["result"][index]["conf"] = .89
            local = speech.accepted(weak)
            self.assertFalse(local)
            # Two identical complete readings agree even with a weaker grammar score.
            self.assertEqual(choose(turn, local, turn, direct=True, confidence=.89).text, turn)

    @unittest.skipUnless(SYNTH.exists() and speech.installed() and (speech.DATA / parakeet.NAME).is_dir(),
                         "Optional local speech models unavailable")
    def test_real_local_turns_for_the_first_goal_without_the_microphone(self):
        prompts = ("get started", "what should i do first", "what do i need for a pickaxe",
                   "make my first pickaxe", "help me make my first pickaxe", "what was i doing",
                   "continue my task", "what should i do next", "set home", "collect wood",
                   "look around for a tree", "don't look around for a tree",
                   "don't help me", "don't continue my task", "don't save home")
        with closing(speech.Decoder()) as decoder:
            decoder.enhanced = parakeet.prepare() is not None
            for phrase in prompts:
                with self.subTest(phrase=phrase):
                    text, natural, _, reason = push_to_talk._decode(decoder, _sample(phrase), Mock(), Mock(), False)
                    self.assertFalse(natural)
                    self.assertEqual(text, "" if phrase.startswith("don't") else phrase, reason)
