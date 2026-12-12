"""Only complete locally validated command sequences can be dispatched."""
import unittest

from ix.commands import parse
from ix.plans import accepted_sequence, split_plan


def speech(text, score=1.0):
    return {"text": text, "result": [{"word": w, "conf": score} for w in text.split()]}


class Plans(unittest.TestCase):
    def test_unchained_requests_still_use_the_original_interpreter(self):
        for text in ("Jump!", "Please walk to that tree", "give me a weather report",
                     "turn and face the nearest wooden house", "walk to the door and open it",
                     "stop near that tree and look up", "walk to that tree and look up", "stop"):
            with self.subTest(text=text):
                self.assertEqual(split_plan(text), [text])
                self.assertFalse(accepted_sequence(speech(text)))

    def test_sequences_and_references(self):
        cases = {
            "look at that tree then walk to it": ["look at that tree", "walk to that tree"],
            "walk to that house and then go inside": ["walk to that house", "go inside"],
            "craft planks then make a crafting table": ["craft planks", "make a crafting table"],
            "walk to that tree then look up": ["walk to that tree", "look up"],
            "select slot nine then place a block": ["select slot 9", "place a block"],
            "open inventory then close it": ["open inventory", "close inventory"],
            "find a tree and look at it then walk to it": [
                "find a tree", "look at that tree", "walk to that tree"],
            "walk to the door then open it": ["walk to the door", "open that door"],
            "jump then walk to the door and open it": ["jump", "walk to the door and open it"],
            "turn forty five degrees to the left then walk forward for two seconds": [
                "turn left 45 degrees", "walk forward for 2 seconds"],
            "jump and jump and jump then jump and then jump": ["jump"] * 5,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                steps = split_plan(text)
                self.assertEqual(steps, expected)
                self.assertTrue(all(parse(step) for step in steps))
                heard = accepted_sequence(speech(text))
                self.assertEqual(heard, " then ".join(expected))
                self.assertEqual(split_plan(heard), expected)

    def test_typed_punctuation_and_numbers(self):
        self.assertEqual(split_plan("Can you please look at that tree, and then walk to it, please?"),
                         ["look at that tree", "walk to that tree"])
        self.assertEqual(split_plan("Turn Around, then walk forward 0.5 seconds."),
                         ["turn around", "walk forward 0.5 seconds"])

    def test_reject_the_whole_sequence(self):
        for text in (
            "jump then stop", "stop and jump", "jump then never mind and jump",
            "jump then cancel that", "jump and stop walking", "jump then halt",
            "jump and don't turn right", "do not jump then turn left", "jump then don't turn right",
            "jump then do not break that block", "jump then turn left instead",
            "jump then", "and jump", "jump and and jump", "jump then then jump",
            "look at a tree and then maybe jump", "say jump then turn left", "jump and run",
            "i think you should jump and then turn left", "jump and turn left or turn right",
            "jump and [unk] look up", "jump then walk forward for eleven seconds",
            "jump then select slot ten", "turn three hundred and sixty degrees then jump",
            "jump then jump then jump then jump then jump then jump",
            "walk to it then jump", "find the tree then turn left then walk to it",
            "look at that tree then open it", "look towards water then walk to it",
            "open inventory then jump", "jump then close it", "jump then close inventory",
            "open inventory then open inventory", "craft sticks then place it",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    split_plan(text)
                self.assertFalse(accepted_sequence(speech(text)))

    def test_only_complete_trustworthy_utterances(self):
        text = "look at that tree then walk to it"
        for value in (None, {}, [], speech(text, True), speech(text, 1.1),
                      speech(text, float("nan")), speech(text, .87),
                      dict(speech(text), text="look at that house then walk to it")):
            with self.subTest(value=value):
                self.assertFalse(accepted_sequence(value))
        for index in range(len(text.split())):
            value = speech(text)
            value["result"][index]["conf"] = .20
            self.assertFalse(accepted_sequence(value))
        for weak in ("place", "block"):
            value = speech("select slot one then place a block")
            next(w for w in value["result"] if w["word"] == weak)["conf"] = .89
            self.assertFalse(accepted_sequence(value))

    def test_speech_preserves_single_action_thresholds_inside_a_plan(self):
        from ix.speech import accepted
        for phrase, weak in (
            ("collect twelve cobblestone", "twelve"),
            ("mine at least six cobble stone", "stone"),
            ("mine down", "down"),
            ("dig down", "down"),
            ("collect more wood with that axe", "axe"),
            ("chop down that tree", "tree"),
            ("place the crafting table", "table"),
            ("walk to that cow", "walk"),
            ("look at that pig", "pig"),
        ):
            for text in (phrase, f"turn left then {phrase} and then turn right"):
                with self.subTest(text=text, weak=weak):
                    sample = speech(text)
                    word = next(w for w in sample["result"] if w["word"] == weak)
                    word["conf"] = .89
                    self.assertEqual(accepted(sample), "")
                    word["conf"] = .90
                    self.assertTrue(accepted(sample))

    def test_strict_confidence_ends_at_the_next_step(self):
        sample = speech("mine down then turn left")
        sample["result"][-1]["conf"] = .87
        self.assertEqual(accepted_sequence(sample), sample["text"])

    def test_repeated_connector_correction_is_limited_to_the_spoken_recipe(self):
        for table in ("open it", "open the crafting table"):
            text = f"place a crafting table and {table} and make some sticks and and a pickaxe"
            with self.subTest(table=table):
                with self.assertRaises(ValueError):
                    split_plan(text)
                expected = split_plan(text.replace("and and", "and then"))
                self.assertEqual(split_plan(accepted_sequence(speech(text))), expected)
        for text in ("jump and and place a crafting table", "craft sticks and and mine down",
                     "place the crafting table then do not make some sticks and and a pickaxe"):
            self.assertEqual(accepted_sequence(speech(text)), "")

    def test_spoken_house_and_horse_are_distinct(self):
        from ix.speech import Decoder, installed
        from tests.voice_fixture import ROOT, synthesize
        if not installed() or not ROOT.exists():
            self.skipTest("Optional local speech fixtures unavailable")
        decoder = Decoder()
        self.addCleanup(decoder.close)
        for text in ("walk to that house", "walk to that horse", "walk until you reach that horse"):
            with self.subTest(text=text):
                audio = synthesize(text, speed=145)
                decoder.start()
                for i in range(0, len(audio), 640):
                    if decoder.feed(audio[i:i+640]):
                        break
                result = decoder.finish()
                if text.endswith("horse"):
                    self.assertFalse(result)
                    self.assertFalse(decoder.hint)
                    self.assertTrue(decoder.veto)
                else:
                    self.assertEqual(parse(result), parse(text))
