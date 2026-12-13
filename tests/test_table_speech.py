"""Complete spoken requests to break a crafting table, with no game or microphone."""
from contextlib import closing
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock

from ix.commands import Command, parse
from ix.hearing import choose
from ix.speech import Decoder, accepted, installed
from tests.test_natural_speech import recognition
from tests.voice_fixture import ROOT as SYNTH


TABLE = "break this crafting table"


class TableSpeech(unittest.TestCase):
    def test_named_actions_need_matching_targets(self):
        for verb in ("break", "mine", "remove"):
            for article in ("this", "that", "the", "my", "a"):
                for name in ("crafting table", "workbench"):
                    text = f"{verb} {article} {name}"
                    with self.subTest(text=text):
                        local = accepted(recognition(text))
                        result = choose(text, local, TABLE, direct=True)
                        self.assertEqual(parse(result.text), Command("break", target="crafting_table"))
                        self.assertFalse(result.natural)
                        # Both full readings name the table, even if the grammar's word scores were low.
                        self.assertEqual(parse(choose(text, "", TABLE, confidence=1.).text),
                                         Command("break", target="crafting_table"))
                        self.assertFalse(choose(text, "", TABLE, confidence=.4).text)

    def test_dropped_target_or_different_action_rejects_the_whole_request(self):
        for other in ("break this", "break that block", "mine", "break this dirt",
                      "remove my dirt block", "break this crafting", "break this chest",
                      "open the crafting table", "do not " + TABLE, "break it", "[unk]"):
            for a, b in ((TABLE, other), (other, TABLE)):
                for prefix in ("", "jump then "):
                    first, second = prefix + a, prefix + b
                    with self.subTest(first=first, second=second):
                        local = accepted(recognition(first))
                        self.assertFalse(choose(first, local, second, direct=True,
                                                confidence=1., mining_match=True).text)

    def test_clear_short_requests_and_confidence(self):
        self.assertFalse(accepted(recognition("break it")))
        for text in ("break this", "break that", TABLE):
            with self.subTest(text=text):
                expected = "crafting_table" if text == TABLE else "block"
                self.assertEqual(parse(choose(text, accepted(recognition(text)), text).text),
                                 Command("break", target=expected))
                self.assertFalse(choose(text, text, "").text)
                for word in range(len(text.split())):
                    result = recognition(text)
                    result["result"][word]["conf"] = .78
                    self.assertFalse(accepted(result))

    def test_missing_independent_recognizer_cannot_authorize_new_break_requests(self):
        decoder = Decoder.__new__(Decoder)
        decoder.lib = Mock()
        decoder.enhanced = False
        for text in (TABLE, "break this", "break that", "jump then remove that workbench"):
            with self.subTest(text=text):
                decoder.rec = object()
                decoder.lib.vosk_recognizer_final_result.return_value = json.dumps(recognition(text))
                self.assertFalse(decoder.finish())
                self.assertTrue(decoder.veto)

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional voice fixtures unavailable")
    def test_synthetic_table_command(self):
        with closing(Decoder()) as decoder:
            decoder.enhanced = True
            for text in (TABLE, "don't " + TABLE):
                with self.subTest(text=text):
                    audio = subprocess.check_output([
                        sys.executable, "-B", "-c", "import sys; from tests.voice_fixture import synthesize; "
                        "sys.stdout.buffer.write(synthesize(sys.argv[1]))", text])
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        decoder.feed(audio[i:i+640])
                    self.assertEqual(decoder.finish(), TABLE if text == TABLE else "")
