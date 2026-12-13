"""Completed-turn audio tests for common controls, with no real mic or game."""
from contextlib import closing, contextmanager, redirect_stdout
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from ix import parakeet, speaker, speech, voice, voice_check
from ix.commands import parse
from tests.voice_fixture import ROOT as SYNTH


def _sample(text, *, voice="en-us", speed=153):
    # Each fixture gets the same fresh synthesis context, independent of test order.
    return subprocess.check_output([
        sys.executable, "-c", "from tests.voice_fixture import synthesize; import sys; "
        "sys.stdout.buffer.write(synthesize(sys.argv[1],voice=sys.argv[2],speed=int(sys.argv[3])))",
        text, voice, str(speed)])


@unittest.skipUnless(SYNTH.exists() and speech.installed() and (speech.DATA / parakeet.NAME).is_dir(),
                     "Optional audio models unavailable")
class SpokenControls(unittest.TestCase):
    def test_original_requests_and_vetoes_through_the_local_audio_path(self):
        with closing(speech.Decoder()) as decoder, patch("ix.speaker.prepare"), \
                patch("socket.socket.connect", side_effect=AssertionError("unexpected network access")):
            decoder.prepare()
            for phrase in (*voice_check._EXAMPLES, "do not turn left", "don't mine", "never dig down",
                           "do not mine the dirt blocks", "this is mine", "mind", "mile"):
                @contextmanager
                def source():
                    with os.fdopen(os.memfd_create("InputX test speech"), "wb+") as audio:
                        audio.write(bytes(12800) + _sample(phrase) + bytes(48000))
                        audio.seek(0)
                        yield audio.fileno()
                with self.subTest(phrase=phrase), patch.object(voice, "microphone", source), \
                        redirect_stdout(io.StringIO()) as output:
                    pcm = speaker.record()
                    heard = voice_check.check(decoder, None, pcm)
                    if phrase in voice_check._EXAMPLES:
                        self.assertTrue(heard, output.getvalue())
                        self.assertEqual(parse(heard), parse(phrase))
                    else:
                        self.assertFalse(heard, output.getvalue())
