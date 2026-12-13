"""Full-turn speech checks with no microphone, game or API access."""
from contextlib import closing
import subprocess
import sys
import unittest

from ix.commands import Command, parse
from ix.hearing import choose
from ix.speech import Decoder, accepted, installed
from tests.test_natural_speech import recognition
from tests.voice_fixture import ROOT as SYNTH


class SpokenIntent(unittest.TestCase):
    def test_explicit_mining_goals_need_a_clear_verb_and_target(self):
        for text, expected in (
            ("keep digging down", Command("mine", target="continue")),
            ("get diamonds", Command("diamonds", target="1")),
        ):
            with self.subTest(text=text):
                result = recognition(text)
                local = accepted(result)
                self.assertEqual(parse(local), expected)
                self.assertEqual(choose(text, local, text, direct=True).text, text)
                for word in result["result"]:
                    word["conf"] = .72
                    self.assertFalse(accepted(result))
                    self.assertEqual(choose(text, "", text, confidence=.72, direct=True).text, text)
                    self.assertFalse(choose(text, "", text, confidence=.4, direct=True).text)
                    word["conf"] = 1.
                for negative in ("do not ", "don't ", "never "):
                    self.assertFalse(accepted(recognition(negative + text)))
                    self.assertFalse(choose(text, local, negative + text, direct=True).text)
                    self.assertFalse(choose(negative + text, "", text, direct=True).text)

    def test_preserve_the_full_request_for_validation(self):
        for text in (
            "i need three diamonds",
            "find the nearest tree then point my camera at it",
            "could you bring me beside that fluffy sheep and then look up",
            "get me some timber from whichever tree is closest to me",
            "would you bust the block in front of me",
        ):
            with self.subTest(text=text):
                result = choose(text, "", text, confidence=.98, direct=True)
                self.assertTrue(result.natural)
                self.assertEqual(result.text, text)
        text = "find the closest tree then point my camera at it"
        self.assertEqual(choose("[unk]", "", text, direct=True).text, text)
        self.assertFalse(choose("[unk]", "", text).text)

    def test_quantities_and_read_only_questions_are_distinct(self):
        data = recognition("could you get me three diamonds")
        data["result"][0]["conf"] = .65
        self.assertEqual(parse(accepted(data)), Command("diamonds", target="3"))
        data["result"][-2]["conf"] = .85
        self.assertFalse(accepted(data))
        text = "where are the diamonds"
        self.assertEqual(parse(accepted(recognition(text))), Command("ore_view"))
        request = "i need three diamonds"
        self.assertFalse(choose("[unk]", "", request, direct=True, confidence=1.).text)
        self.assertFalse(choose("i need diamonds", "", request, direct=True, confidence=1.).text)
        self.assertEqual(choose(request, "", "i need 3 diamonds", direct=True,
                                confidence=.98).text, "i need 3 diamonds")

    def test_dropped_reordered_or_unsafe_clauses_are_refused(self):
        for heard, spoken in (
            ("turn right", "turn right then look up"),
            ("walk to the tree then look up", "walk to the tree"),
            ("turn left then turn right", "turn right then turn left"),
            ("find the tree then look at it", "find the tree then mine it"),
            ("look over at the tree then jump", "walk to the tree then jump"),
            ("keep looking down", "keep digging down"),
            ("get two diamonds", "get three diamonds"),
            ("get diamonds", "get cobblestone"),
            ("where are the diamonds", "get diamonds"),
            ("jump then stop", "jump then turn left"),
            ("jump and turn off voice focus", "jump and turn off voice focus"),
            ("jump and kill that animal", "jump and kill that animal"),
            ("[unk]", "bust the block in front of me"),
        ):
            with self.subTest(heard=heard, spoken=spoken):
                local = accepted(recognition(heard))
                self.assertFalse(choose(heard, local, spoken, direct=True, confidence=1.).text)

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional speech fixtures unavailable")
    def test_synthetic_complete_recordings(self):
        # Isolate synthesis from the process-global state of other voice fixtures.
        with closing(Decoder()) as decoder:
            for text in ("keep digging down", "get diamonds", "don't get diamonds",
                         "don't keep digging down", "keep looking down"):
                with self.subTest(text=text):
                    audio = subprocess.check_output([
                        sys.executable, "-B", "-c", "import sys; from tests.voice_fixture import synthesize; "
                        "sys.stdout.buffer.write(synthesize(sys.argv[1]))", text])
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        decoder.feed(audio[i:i+640])
                    result = decoder.finish()
                    if text in ("keep digging down", "get diamonds"):
                        self.assertEqual(result, text)
                    else:
                        self.assertFalse(result)
