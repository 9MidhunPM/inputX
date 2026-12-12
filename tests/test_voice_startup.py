"""The first voice request must not have to load models under the watchdog."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix.__main__ import run
from ix.desktop import Fault


class VoiceStartup(unittest.TestCase):
    def test_warm_up_before_creating_guard_without_opening_the_mic(self):
        for speech in (True, False):
            with self.subTest(speech=speech):
                events = []
                args = SimpleNamespace(voice=speech, single=False, pictures=not speech)
                engine = Mock()
                engine.prepare.side_effect = lambda: events.append("warm")

                def stop_at_guard(**kwargs):
                    events.append("guard")
                    raise Fault("test boundary")

                with (patch("ix.speech.Decoder", return_value=engine) as factory,
                      patch("ix.overlay.Overlay"), patch("ix.voice.microphone") as mic,
                      patch("ix.__main__.Guard", side_effect=stop_at_guard)):
                    with self.assertRaisesRegex(Fault, "test boundary"):
                        run(args)
                    self.assertEqual(events, ["warm", "guard"] if speech else ["guard"])
                    self.assertEqual(factory.call_count, int(speech))
                    self.assertEqual(engine.close.call_count, int(speech))
                    mic.assert_not_called()
