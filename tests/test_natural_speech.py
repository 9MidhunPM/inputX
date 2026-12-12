"""Offline checks for tree and block requests with similar sounding verbs."""
from contextlib import closing
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from ix.commands import Command, parse
from ix.speech import Decoder, accepted, installed, transcript
from tests.voice_fixture import ROOT as SYNTH


TREE = Command("harvest", target="tree")
NEAREST = Command("harvest", target="tree", selector="nearest")
BLOCK = Command("break", target="block")
CASES = {
    "mine that tree": TREE, "mine the closest tree": NEAREST, "mine the nearest tree": NEAREST,
    "chop down the closest tree": NEAREST, "chop that tree down": TREE, "break that tree": TREE,
    "break the block": BLOCK, "mine that block": BLOCK, "break this block": BLOCK,
    "find that tree": Command("find", target="tree"),
    "find the closest tree": Command("find", target="tree", selector="nearest"),
    "find the nearest tree": Command("find", target="tree", selector="nearest"),
    "walk to the nearest tree": Command("approach", target="tree", selector="nearest"),
    "look at the closest tree": Command("face", target="tree", selector="nearest"),
    "walk to that block": Command("approach", target="pointed"),
    "look at that block": Command("face", target="pointed"),
}


def recognition(text):
    return {"text": text, "result": [{"word": token, "conf": 1.} for token in text.split()]}


class NaturalSpeech(unittest.TestCase):
    def test_keep_action_and_selection_independent(self):
        for text, expected in CASES.items():
            with self.subTest(text=text):
                self.assertEqual(parse(accepted(recognition(text))), expected)
                for prefix in ("do not ", "don't ", "never ", "say ", "[unk] "):
                    self.assertFalse(accepted(recognition(prefix + text)))
        for species in ("cow", "pig", "sheep", "chicken"):
            for verb, mode in (("face that", "look"), ("look at that", "look"), ("go to the", "walk"),
                               ("walk to that", "walk"), ("approach the", "walk")):
                result = accepted(recognition(f"{verb} {species}"))
                self.assertEqual(parse(result), Command("livestock", target=species, after=mode))

    def test_uncertain_destructive_action_cannot_use_navigation_retry(self):
        decoder = Decoder.__new__(Decoder)
        decoder.lib = Mock()
        for text, index in (("mine the nearest tree", 0), ("mine the closest tree", 2), ("mine that block", 2),
                            ("chop down the nearest tree", 0), ("break that tree", 0),
                            ("do not mine that tree", 0), ("mine [unk] tree", 1)):
            with self.subTest(text=text):
                result = recognition(text)
                result["result"][index]["conf"] = .78
                decoder.rec = object()
                decoder.lib.vosk_recognizer_final_result.return_value = json.dumps(result)
                self.assertFalse(decoder.finish())
                self.assertTrue(decoder.veto)
        decoder.rec = object()
        decoder.lib.vosk_recognizer_final_result.return_value = json.dumps(recognition("go closer to that tree"))
        self.assertFalse(decoder.finish())
        self.assertFalse(decoder.veto)

    def test_secondary_pass_preserves_complete_three_word_requests(self):
        self.assertEqual(transcript(recognition("locate that tree")), "locate that tree")
        for text in ("jump", "find tree", "never mine that tree", "ignore that tree",
                     "stop mining now", "go [unk] there"):
            self.assertFalse(transcript(recognition(text)))
        weak = recognition("locate that tree")
        weak["result"][0]["conf"] = .35
        self.assertFalse(transcript(weak))

    def test_dictation_must_preserve_action_target_and_vetoes(self):
        decoder = Decoder.__new__(Decoder)
        phrase = "could you get me some timber from that tree"
        with patch("ix.dictation.recognize", return_value=(phrase, .96)) as retry:
            for original in (phrase, "maybe " + phrase, "don't " + phrase,
                             phrase.replace("get", "show"), phrase.replace("tree", "house")):
                with self.subTest(original=original):
                    raw = recognition(original)
                    raw["result"][0]["conf"] = .30
                    decoder._recognize = Mock(return_value=raw)
                    self.assertEqual(decoder.transcribe(bytes(32000)), phrase if original == phrase else "")
            retry.return_value = phrase, .78
            self.assertFalse(decoder.transcribe(bytes(32000)))

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional local speech fixtures unavailable")
    def test_real_vosk_minimal_pairs(self):
        negatives = ("don't mine that tree", "do not mine the closest tree", "don't mine the nearest tree",
                     "do not chop down the closest tree", "don't break the block", "do not mine that block",
                     "never break that tree", "don't walk to the nearest tree", "don't look at the closest tree",
                     "don't chop that tree down", "mind that tree", "mind the closest tree",
                     "find that block", "mine that clock", "chop that tree no", "can you not mine that tree")
        with closing(Decoder()) as decoder:
            for text in (*CASES, *negatives):
                with self.subTest(text=text):
                    # eSpeak varies the waveform according to prior calls in
                    # this process. Isolate each minimal pair from test order.
                    audio = subprocess.check_output([
                        sys.executable, "-c", "import sys; from tests.voice_fixture import synthesize; "
                        "sys.stdout.buffer.write(synthesize(sys.argv[1]))", text])
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        if decoder.feed(audio[i:i+640]):
                            break
                    result = decoder.finish()
                    if text in CASES:
                        self.assertTrue(result)
                        self.assertEqual(parse(result), CASES[text])
                    else:
                        self.assertFalse(result)
