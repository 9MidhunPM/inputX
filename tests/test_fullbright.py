"""Local private-world lighting preferences, without rendering or live input."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ix import __main__ as app
from ix.commands import Command, parse
from ix.companion import Bridge
from ix.desktop import Fault
from ix.hearing import choose
from ix.speech import accepted
from tests.test_natural_speech import recognition


class Lighting(unittest.TestCase):
    def test_local_display_commands(self):
        for on, text in ((True, "full bright on"), (False, "full bright off"),
                         (True, "turn on full brightness"), (False, "normal brightness")):
            with self.subTest(text=text):
                self.assertEqual(accepted(recognition(text)), text)
                transcript = choose(text, text, text.replace("full bright ", "fullbright "), direct=True)
                session = Mock(inventory_open=False, table_open=False, overlay=None)
                app.execute(session, parse(transcript.text), None, SimpleNamespace())
                session.bridge.fullbright.assert_called_once_with(on)
                session.report.assert_called_once()
                session.press.assert_not_called()
        self.assertEqual(parse("fullbright"), Command("display", target="bright_on"))
        self.assertEqual(parse("turn fullbright off"), Command("display", target="bright_off"))
        for text in ("don't turn on full brightness", "full bright on then dig", "full bright off on"):
            with self.assertRaises(ValueError):
                parse(text)

    def test_fresh_request_and_confirmation(self):
        bridge = Bridge(Mock(state=SimpleNamespace(pid=12)))
        bridge.connection = Mock(world=2, tick=4)
        bridge.read = Mock(return_value={"fullbrightVersion": 1})
        for enabled, word in ((True, "on"), (False, "off")):
            bridge.connection.request.return_value = {"fullbright": enabled}
            bridge.fullbright(enabled)
            bridge.connection.request.assert_called_with("fullbright 2 4 " + word)
        with self.assertRaises(Fault):
            bridge.fullbright(True)
        bridge.read.return_value = {}
        bridge.connection.request.reset_mock()
        with self.assertRaisesRegex(Fault, "1.8.2"):
            bridge.fullbright(True)
        bridge.connection.request.assert_not_called()
