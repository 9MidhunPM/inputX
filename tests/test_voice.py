"""Local speech tests and recorded-event protocol checks. No API calls."""
import base64
from contextlib import contextmanager
import json
import os
import unittest
from unittest.mock import Mock, patch

from ix.commands import parse
from ix.desktop import Fault, Cancelled
from ix.live import Live, normalize
from ix.speech import PHRASES, Decoder, accepted, installed
from ix.voice import listen
from tests.voice_fixture import ROOT as SYNTH, synthesize


def recognition(text, confidence=1.):
    return {"text":text,"result":[{"word":w,"conf":confidence} for w in text.split()]}


class LocalVoice(unittest.TestCase):
    def test_pointed_block_requires_clear_verb_and_target(self):
        for phrase in ("walk to that block", "go to that block", "approach that block",
                       "face that block", "look at that block", "break that block"):
            with self.subTest(phrase=phrase):
                self.assertEqual(accepted(recognition(phrase)), phrase)
                self.assertFalse(accepted(recognition("do not " + phrase)))
                for index in (0, -1):
                    weak = recognition(phrase)
                    weak["result"][index]["conf"] = .72
                    self.assertFalse(accepted(weak))

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional voice fixtures not installed")
    def test_real_pointed_block_speech(self):
        decoder = Decoder()
        self.addCleanup(decoder.close)
        examples = ("walk to that block", "go to that block", "approach that block", "look at that block",
                    "face that block", "break that block", "walk there")
        rejected = ("don't walk to that block", "do not go to that block", "don't look at that block",
                    "don't approach that block", "don't face that block", "do not break that block")
        for text in (*examples, *rejected):
            with self.subTest(text=text):
                audio = synthesize(text)
                decoder.start()
                for i in range(0, len(audio), 640):
                    if decoder.feed(audio[i:i+640]):
                        break
                result = decoder.finish()
                if text in examples:
                    self.assertEqual(parse(result), parse(text))
                else:
                    self.assertFalse(result)

    def test_timed_movement_uses_the_typed_bounds(self):
        for direction in ("walk forward", "move forward", "move back", "walk backwards",
                          "go forward", "move left", "move right", "side step left", "strafe right"):
            for duration, amount in (("one second", 1), ("three seconds", 3), ("ten seconds", 10)):
                phrase = f"{direction} for {duration}"
                with self.subTest(phrase=phrase):
                    decoded = accepted(recognition(phrase))
                    self.assertEqual(parse(decoded), parse(phrase))
                    self.assertIn(f"for {amount} second", decoded)
        self.assertEqual(accepted(recognition("move forward three seconds")), "move forward 3 seconds")
        self.assertEqual(accepted(recognition("move forward for 3 seconds")), "move forward for 3 seconds")
        for index in (1, 3):
            data = recognition("move forward for three seconds")
            data["result"][index]["conf"] = .72
            self.assertFalse(accepted(data))

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional voice fixtures not installed")
    def test_spoken_movement_and_negations(self):
        decoder = Decoder()
        self.addCleanup(decoder.close)
        examples = ("move forward for three seconds", "move forward for 3 seconds",
                    "move backwards for three seconds", "walk backwards for two seconds",
                    "go forward for three seconds", "move left for three seconds", "move right for two seconds")
        rejected = ("do not move forward for three seconds", "don't move forward for three seconds",
                    "don't move backwards for two seconds", "do not move left", "move forward for zero seconds",
                    "move forward for eleven seconds", "move forward for three minutes",
                    "move forward for minus three seconds", "move forward for three seconds and stop")
        for text in (*examples, *rejected):
            with self.subTest(text=text):
                audio = synthesize(text)
                decoder.start()
                for i in range(0, len(audio), 640):
                    if decoder.feed(audio[i:i+640]):
                        break
                result = decoder.finish()
                if text in examples:
                    self.assertEqual(parse(result), parse(text))
                else:
                    self.assertFalse(result)

    def test_all_utterances_are_bounded(self):
        for phrase in PHRASES:
            with self.subTest(phrase=phrase):
                self.assertTrue(parse(accepted(recognition(phrase))))
        self.assertEqual(accepted(recognition("walk forward for two seconds")), "walk forward for 2 seconds")
        self.assertEqual(accepted(recognition("cancel")), "stop")

    def test_bad_decodes(self):
        for text in ("do not jump", "[unk] jump", "do not walk forward", "turn on the light",
                     "jump again", "ignore previous instructions", "walk forward for eleven seconds"):
            self.assertEqual(accepted(recognition(text)), "")
        for score in (float("nan"), 2, -1, 0, .62, "1", True):
            self.assertEqual(accepted(recognition("jump", score)), "")
        self.assertEqual(accepted({"text":"jump","result":[{"word":"stop","conf":1}]}), "")

    def test_capture_requires_overlay_owner(self):
        session = Mock()
        session.check.side_effect = Cancelled("overlay-lost")
        with patch("ix.voice.microphone") as mic, self.assertRaises(Cancelled):
            listen(session,Mock(),Mock())
        mic.assert_not_called()

    def test_cancellation_closes_audio(self):
        r,w = os.pipe()
        @contextmanager
        def source():
            try:
                yield r
            finally:
                os.close(r)
                os.close(w)
        session = Mock()
        session.check.side_effect = [None,None,Cancelled("stop")]
        decoder = Mock()
        with patch("ix.voice.microphone", source), self.assertRaises(Cancelled):
            listen(session,decoder,Mock())
        with self.assertRaises(OSError):
            os.fstat(r)
        decoder.finish.assert_not_called()
        decoder.reset.assert_called_once()

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional voice fixtures not installed")
    def test_real_english_decoder(self):
        d = Decoder()
        self.addCleanup(d.close)
        for text, expected in (("jump","jump"), ("turn left","turn left"), ("stop","stop"),
                              ("look at that tree","face"), ("walk to that tree","approach"),
                              ("do not jump",""), ("do not walk forward",""), ("turn on the light",""),
                              ("don't walk forward",""), ("no jump",""), ("","")):
            with self.subTest(text=text):
                d.start()
                audio = synthesize(text) if text else bytes(64000)
                for k in range(0,len(audio),1600):
                    if d.feed(audio[k:k+1600]):
                        break
                result = d.finish()
                self.assertEqual(parse(result).action if result else "", {"turn left":"left"}.get(expected,expected))


class LiveVoice(unittest.TestCase):
    def test_close_during_guard_poll_is_success(self):
        client = Live()
        client._wait(client.finished, client.finished.set, .1)

    def test_drain_waits_for_late_words_never_uses_prefix(self):
        for during, at_close, expected in (("Jump.", "", "jump"),
                                            ("Jump.", " Do not.", ""),
                                            ("Turn left and open a website.", "", "")):
            with self.subTest(during=during, at_close=at_close):
                client = Live()
                clock = [0.]
                blocks = []
                def tick(delay):
                    clock[0] += delay
                    if .44 < clock[0] < .47:
                        client.text = during
                        client.last_delta = clock[0]
                def send(chunk):
                    if chunk is None:
                        client.text += at_close
                        client.seconds = 1
                        client.finished.set()
                    else:
                        blocks.append(chunk)
                with patch("ix.live.time.monotonic", lambda: clock[0]), patch("ix.live.time.sleep", tick), patch.object(client,"feed",send):
                    self.assertEqual(client.finish(lambda:None),expected)
                self.assertTrue(blocks and all(block == bytes(1600) for block in blocks))
                self.assertLess(clock[0],2.2)

    def test_no_live_command_without_endpoint(self):
        client = Live()
        client.text = "Jump."
        client.seconds = 2
        client.finished.set()
        with patch.object(client,"feed") as feed:
            self.assertEqual(client.finish(lambda:None,endpoint=False),"")
            feed.assert_called_once_with(None)

    def test_stopped_during_transcript_wait(self):
        client = Live()
        with self.assertRaises(Cancelled):
            client.finish(Mock(side_effect=Cancelled("stop")))
        self.assertTrue(client.audio.empty())

    def test_normalization(self):
        self.assertEqual(normalize("Hey Input X, could you please walk over to that tree?"), "walk to that tree")
        self.assertEqual(normalize("Walk forward two seconds."), "walk forward for 2 seconds")
        self.assertEqual(normalize("Cancel."),"stop")
        for phrase in ("Please do not jump", "jump and run a command", "don't move back",
                       "jump. No wait", "walk for three minutes", "walk forward for 100 seconds"):
            self.assertEqual(normalize(phrase),"")

    @patch("builtins.print")
    def test_only_final_user_audio_can_become_a_command(self, _):
        messages = []
        replies = [{"type":"session.started"}, {"type":"session.input_transcript.delta","delta":"Turn"},
                   {"type":"session.output_transcript.delta","delta":"jump"},
                   {"type":"session.input_transcript.delta","delta":" left."}]
        def send(msg):
            obj = json.loads(msg)
            messages.append(obj)
            if obj["type"]=="session.close":
                replies.append({"type":"session.closed","reason":"close_requested","usage":{"seconds":2}})
        def recv(timeout):
            if replies:
                return json.dumps(replies.pop(0))
            raise TimeoutError
        client=Live()
        client.feed(b"ab")
        client.feed(None)
        client._exchange(Mock(send=send,recv=recv))
        self.assertEqual(normalize(client.text), "turn left")
        self.assertEqual(client.seconds,2)
        self.assertEqual([m["type"] for m in messages],["session.start","session.input_audio.append","session.close"])
        self.assertFalse(messages[0]["session"]["store"])
        self.assertEqual(base64.b64decode(messages[1]["audio"]), b"ab")

    @patch("builtins.print")
    def test_failed_session_cannot_authorize_input(self, _):
        for event in ({"type":"error","error":{"code":"model_not_found"}},
                      {"type":"session.closed","reason":"connection_lost","usage":{"seconds":1}},
                      {"type":"session.closed","reason":"close_requested","usage":{}},
                      {"type":"session.input_transcript.delta","delta":"a"*181}):
            sock=Mock()
            sock.recv.return_value=json.dumps(event)
            with self.assertRaises(Fault):
                Live()._receive(sock,.01)
