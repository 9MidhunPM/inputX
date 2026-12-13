"""Animal voice commands through local decoders only, with no game or mic."""
from contextlib import closing
import subprocess
import sys
import unittest
from unittest.mock import Mock

from ix import parakeet, push_to_talk, voice
from ix.commands import parse
from ix.hearing import choose
from ix.speech import Decoder, accepted, installed
from tests.test_natural_speech import recognition
from tests.voice_fixture import ROOT as SYNTH


class AnimalSpeech(unittest.TestCase):
    def test_whole_requests_agree_on_species_selector_and_interaction(self):
        for phrase, transcript in (
            ("kill that sheep", "kill the sheep"),
            ("take down that sheep", "could you kill that sheep"),
            ("attack the nearest pig", "hit the closest pig once"),
            ("walk to the nearest sheep and kill it", "kill the closest sheep"),
            ("attack it", "hit it"), ("kill it", "kill it"),
        ):
            for direct in (False, True):
                with self.subTest(phrase=phrase, direct=direct):
                    local = accepted(recognition(phrase))
                    self.assertEqual(local, phrase)
                    result = choose(phrase, local, transcript, direct=direct)
                    self.assertEqual(result.text, phrase)
                    self.assertFalse(result.natural)
                    self.assertFalse(choose(phrase, "", transcript, direct=direct).text)

    def test_cannot_recover_negations_different_targets_or_different_actions(self):
        for phrase, conflict in (
            ("kill that sheep", "shear that sheep"), ("kill that sheep", "kill that cow"),
            ("kill that sheep", "kill the nearest sheep"), ("hit that sheep", "kill that sheep"),
            ("attack that pig", "find that pig"), ("kill it", "get it"), ("kill it", "keep it"),
            ("kill it", "hit it"), ("attack it", "attack that sheep"),
            ("kill that sheep", "say kill that sheep"), ("kill it", "don't kill it"),
            ("walk to the nearest sheep and kill it", "walk to the nearest sheep"),
            ("kill that sheep", "kill that sheep and jump"),
        ):
            with self.subTest(phrase=phrase, conflict=conflict):
                for one, two in ((phrase, conflict), (conflict, phrase)):
                    self.assertFalse(choose(one, accepted(recognition(one)), two,
                                            confidence=1., direct=True).text)

    def test_sound_alike_species_with_the_same_action_is_understood(self):
        for transcript in ("kill that ship", "kill those sheep"):
            self.assertEqual(choose("kill that sheep", "kill that sheep", transcript, direct=True).text,
                             "kill that sheep")
        # A grammar reading of a known non-command never counts as agreement.
        self.assertFalse(choose("kill that ship", "", "kill that sheep", direct=True, confidence=1.).text)

    def test_low_confidence_does_not_authorize_a_pursuit(self):
        phrase = "kill the nearest sheep"
        for i in (0, 2, 3):
            data = recognition(phrase)
            data["result"][i]["conf"] = .949
            self.assertFalse(accepted(data))
            # Two identical complete readings agree. A very weak grammar reading never does.
            self.assertEqual(choose(phrase, "", phrase, confidence=.949).text, phrase)
            self.assertFalse(choose(phrase, "", phrase, confidence=.4).text)

    def test_unfamiliar_request_needs_independent_evidence(self):
        text = "could you quickly kill the sheep that's closest to me"
        self.assertTrue(choose(text, "", text, confidence=.98).natural)
        self.assertFalse(choose(text, "", text, confidence=.89).text)
        for conflict in ("[unk]", "do not " + text, text.replace("sheep", "pig"),
                         text.replace("kill", "hit"), text.replace("closest", "here")):
            self.assertFalse(choose(conflict, "", text, direct=True, confidence=1.).text)

    def test_old_install_cannot_force_a_soundalike_through_the_grammar(self):
        decoder = Mock(enhanced=False, heard="kill that sheep", hint="")
        for transcript, expected in (("kill the sheep", "kill that sheep"), ("shear that sheep", "")):
            decoder._recognize.return_value = recognition(transcript)
            result = voice.resolve_turn(decoder, bytes(32000), "kill that sheep", Mock(), Mock())
            self.assertEqual(result.text, expected)

    @unittest.skipUnless(installed() and SYNTH.exists() and (parakeet.DATA / parakeet.NAME).exists(),
                         "Optional local speech fixtures unavailable")
    def test_real_push_to_talk_decoders_on_synthetic_speech(self):
        with closing(Decoder()) as decoder:
            decoder.enhanced = parakeet.prepare() is not None
            for phrase in ("kill that sheep", "kill the sheep", "attack the nearest sheep",
                           "walk to the nearest sheep and kill it", "shear that sheep", "don't kill that sheep"):
                with self.subTest(phrase=phrase):
                    pcm = subprocess.check_output([
                        sys.executable, "-B", "-c", "import sys; from tests.voice_fixture import synthesize; "
                        "sys.stdout.buffer.write(synthesize(sys.argv[1], speed=145))", phrase])
                    text, natural, _, _ = push_to_talk._decode(decoder, pcm, Mock(), Mock(), False)
                    self.assertFalse(natural)
                    if phrase.startswith(("shear", "don't")):
                        self.assertFalse(text)
                    else:
                        self.assertEqual(parse(text), parse(phrase))
