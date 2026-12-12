"""Local-only language and PCM checks. No game or network connection."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import unittest

from ix.commands import Command, parse
from ix.desktop import Fault
from ix.handsfree import FRAME, SpeechGate
from ix.speech import Decoder, RATE, installed, transcript
from tests.voice_fixture import ROOT as SYNTH, synthesize


def words(text, confidence=1.):
    return dict(text=text, result=[dict(word=w, conf=confidence) for w in text.split()])


class Language(unittest.TestCase):
    def test_navigation_aliases_and_quantities(self):
        for phrase, expected in (
            ("Walk until u reach that house", Command("approach", target="house")),
            ("walk until you reach that house", Command("approach", target="house")),
            ("walk forward until you reach the tree", Command("approach", target="tree")),
            ("go till you get to this chest", Command("approach", target="chest")),
            ("walk until you reach that door and open it", Command("approach", target="door", after="open")),
            ("turn left by forty-five degrees", Command("left", degrees=45)),
            ("turn ninety degrees to the right", Command("right", degrees=90)),
            ("turn thirty two degrees left", Command("left", degrees=32)),
            ("look up one degree", Command("up", degrees=1)),
            ("look down sixty degrees", Command("down", degrees=60)),
            ("walk forward two seconds", Command("forward", seconds=2)),
            ("move backwards for three seconds", Command("back", seconds=3)),
            ("sidestep right for one second", Command("strafe_right", seconds=1)),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase), expected)

    def test_keep_bounds_and_require_full_phrase(self):
        for phrase in ("turn around ninety degrees", "look down sixty one degrees",
                       "turn left ninety-five degrees", "turn left three hundred and sixty degrees",
                       "turn left minus two degrees", "turn left thirty two degrees and jump",
                       "walk forward zero seconds", "walk forward for eleven seconds",
                       "walk until you reach that house then plant a tree", "walk until you reach water",
                       "do not walk until you reach the house", "wait until you reach the house"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)

    def test_reject_uncertain_negated_or_malformed_text(self):
        phrase = "walk to the nearest tree"
        self.assertEqual(transcript(words(phrase)), phrase)
        uncertain = words(phrase)
        uncertain["result"][0]["conf"] = .48
        for data in (
            words("walk to the nearest tree don't"), words("go to the nearest tree instead"),
            words("never walk to that tree"), words("walk to the nearest tree [unk]"),
            words("do not walk until you reach that house"), words("walk to the house stop"),
            words(phrase,.78), words(phrase,float("nan")), words(phrase,True), uncertain,
            dict(words(phrase),text="walk to the nearest house"), words("jump"), {}, None,
        ):
            with self.subTest(data=data):
                self.assertEqual(transcript(data), "")


@unittest.skipUnless(installed() and SYNTH.exists(), "Optional speech fixtures unavailable")
class LocalSpeech(unittest.TestCase):
    def test_tree_request_survives_the_speech_gate(self):
        try:
            gate = SpeechGate()
        except Fault as exc:
            self.skipTest(str(exc))
        with closing(gate), closing(Decoder()) as decoder:
            results = []
            for phrase in ("walk until you reach that house", "look at that tree"):
                audio = synthesize(phrase)
                for i in range(0, len(audio)-FRAME+1, FRAME):
                    event = gate.feed(audio[i:i+FRAME])
                    if event:
                        kind, pcm = event
                        if kind == "start":
                            decoder.start()
                        decoder.feed(pcm)
                        if kind == "end":
                            results.append(decoder.finish())
            self.assertEqual([parse(r) for r in results], [parse("walk to the house"), parse("face that tree")])

    def test_offline_grammar_veto_and_number_words(self):
        with closing(Decoder()) as decoder:
            for phrase in ("walk until you reach that house", "walk until you get to the door",
                           "walk until you reach that tree", "turn left ninety degrees",
                           "turn right forty five degrees", "look down fifteen degrees",
                           "turn left by thirty five degrees", "turn ninety degrees to the left",
                           "don't walk until you reach that house", "do not turn right"):
                with self.subTest(phrase=phrase):
                    audio = synthesize(phrase)
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        if decoder.feed(audio[i:i+640]):
                            break
                    text = decoder.finish()
                    if phrase.startswith(("don't", "do not")):
                        self.assertFalse(text)
                        self.assertTrue(decoder.veto)
                    else:
                        self.assertFalse(decoder.veto)
                        self.assertEqual(parse(text), parse(phrase))

    def test_long_request_does_not_replace_active_stop_decoder(self):
        request = "walk to the nearest tree"
        audio = synthesize(request)
        stop = synthesize("stop")
        with closing(Decoder()) as decoder, ThreadPoolExecutor(max_workers=1) as pool:
            decoder.start()
            job = pool.submit(decoder.transcribe, audio)
            decoder.feed(stop)
            self.assertEqual(decoder.finish(), "stop")
            self.assertEqual(job.result(), request)
            self.assertEqual(decoder.transcribe(synthesize("do not walk to the nearest tree")), "")
            for invalid in (None, b"", bytes(RATE+1), bytes(RATE*16)):
                self.assertEqual(decoder.transcribe(invalid), "")
        self.assertEqual(decoder.transcribe(audio), "")
