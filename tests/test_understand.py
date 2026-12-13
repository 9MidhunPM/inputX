"""Typos and sound-alike words map to the request that was meant, never to a different one."""
import unittest
from unittest.mock import Mock, patch

from ix import voice
from ix.commands import parse
from ix.hearing import choose
from ix.understand import closest, correct, meaning, suggest


class Typed(unittest.TestCase):
    def test_typos_become_the_intended_request(self):
        for typed, meant in (("wlak to the tree", "walk to the tree"), ("trun left", "turn left"),
                             ("lok up", "look up"), ("opne inventory", "open inventory"),
                             ("craft a pikaxe", "craft a pickaxe"), ("mien that blok", "mine that block"),
                             ("go hoem", "go home"), ("walk forwrd for 3 seconds", "walk forward for three seconds"),
                             ("turn rigth 45 degrees", "turn right forty five degrees"),
                             ("craft planks then make a crafting tabel", "craft planks then make a crafting table"),
                             ("kill that sheeep", "kill that sheep"), ("run forward", "walk forward")):
            with self.subTest(typed=typed):
                self.assertEqual(meaning(correct(typed)), meaning(meant))

    def test_working_or_unrelated_requests_are_left_alone(self):
        for text in ("walk to that tree", "rotate left", "heal that animal", "keep that sheep", "craft a stone sword",
                     "can we make a stone pickaxe yet", "i need something to mine stone with", "go closer to that tree",
                     "walk to that horse", "open the windows", "turn on the light", "hello how are you"):
            with self.subTest(text=text):
                self.assertEqual(correct(text), "")

    def test_negations_numbers_and_directions_are_never_changed(self):
        for text in ("dont mine that blok", "never dig dwon", "do not trun left", "wait jmup"):
            self.assertIsNone(closest(text))
            self.assertEqual(correct(text), "")
        self.assertEqual(parse(correct("turn rigth 45 degrees")).degrees, 45)
        self.assertEqual(parse(correct("trun left")).action, "left")
        self.assertEqual(correct("collect zero cobblestone"), "")

    def test_suggestion_for_a_weak_match(self):
        self.assertEqual(suggest("walk to that tree"), "")
        self.assertTrue(suggest("go too that tre over their"))


class Spoken(unittest.TestCase):
    def test_parakeet_sound_alikes_agree_with_the_grammar(self):
        for heard, transcript in (("walk to that tree", "walk to net tree"), ("mine that block", "mind that lock"),
                                  ("collect wood", "collect word"), ("save home", "safe home"),
                                  ("mark home", "markham"), ("dig down", "big town"), ("mine down", "mine town"),
                                  ("pick up the wood", "pick up that word"), ("switch to slot three", "switch to soc 3"),
                                  ("craft planks", "craft clanks"), ("get diamonds", "get diabetes"),
                                  ("kill that sheep", "kill that ship"), ("show details", "so detailed")):
            with self.subTest(transcript=transcript):
                self.assertEqual(choose(heard, heard, transcript, direct=True, confidence=1.).text, heard)

    def test_different_actions_targets_and_vetoes_are_refused(self):
        for heard, transcript in (("kill that animal", "heal that animal"), ("kill that sheep", "shear that sheep"),
                                  ("kill it", "keep it"), ("turn left", "turn right"), ("mine", "mind"),
                                  ("mine that block", "don't mine that block"), ("collect wood", "collect wool"),
                                  ("break this crafting table", "break this crafting"),
                                  ("dig down two blocks", "big down two blocks then jump"),
                                  ("look around for a tree", "look around for a sheep")):
            with self.subTest(transcript=transcript):
                self.assertFalse(choose(heard, heard, transcript, direct=True, confidence=1., mining_match=True).text)

    def test_one_recognizer_never_changes_the_world(self):
        # Parakeet alone may fix a camera or status request, never mining.
        self.assertEqual(choose("", "", "what am i folding", direct=True).text, "what am i holding")
        self.assertFalse(choose("", "", "what am i folding", direct=False).text)
        self.assertFalse(choose("", "", "mind that lock", direct=True, confidence=1.).text)
        self.assertFalse(choose("mine that block", "", "mind that lock", direct=True, confidence=.3).text)
        # A grammar reading of a known non-command is not agreement.
        for text in ("watch that tree", "this is mine", "heal that animal", "keep looking down"):
            self.assertFalse(choose(text, "", text, direct=True, confidence=1.).text)


class BiasedReading(unittest.TestCase):
    """A second Parakeet reading that favors game words, used only as a fallback."""
    def turn(self, plain, biased, heard="look up", local="look up"):
        decoder = Mock(enhanced=True, heard=heard, weakest=1., hint="", mining_match=False)
        with patch("ix.parakeet.recognize", return_value=plain), patch("ix.parakeet.biased", return_value=biased):
            return voice.resolve_turn(decoder, bytes(24000), local, Mock(), None, direct=True).text

    def test_fallback_recovers_a_reading_that_sounds_the_same(self):
        self.assertEqual(self.turn("look up hill", "look up"), "look up")

    def test_fallback_never_adds_a_veto_change_or_drops_a_named_thing(self):
        for biased in ("don't look up", "look down", "mine that block"):
            self.assertFalse(self.turn("look up hill", biased))
        self.assertFalse(self.turn("collect wool", "collect wood", heard="collect wood", local="collect wood"))


if __name__ == "__main__":
    unittest.main()
