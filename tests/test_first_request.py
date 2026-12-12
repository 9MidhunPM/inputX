"""The first shortcut should start its request after the game check, in the same epoch."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import __main__ as app
from ix.desktop import State
from ix.pictures import Choice


class EndLoop(Exception):
    pass


class FirstRequest(unittest.TestCase):
    def setUp(self):
        self.guard = self.enterContext(patch("ix.__main__.Guard")).return_value.__enter__.return_value
        self.overlay = self.enterContext(patch("ix.overlay.Overlay")).return_value.__enter__.return_value
        self.overlay.proc.poll.return_value = None
        self.board = self.enterContext(patch("ix.pictures.Pictures")).return_value
        self.board.choose.return_value = Choice("jump")
        self.enterContext(patch("ix.__main__.Feed"))
        self.enterContext(patch("ix.__main__.notify"))
        self.enterContext(patch("ix.__main__.location")).return_value.is_socket.return_value = False
        self.enterContext(patch("ix.speech.Decoder"))
        self.enterContext(patch("ix.__main__.Profile.read"))
        self.enterContext(patch("ix.__main__.capture"))
        self.enterContext(patch("ix.__main__.world"))
        self.enterContext(patch("ix.luna.unchanged", return_value=True))
        self.resume = self.enterContext(patch("ix.__main__.resume"))
        self.bar = self.enterContext(patch("ix.__main__.command_bar", return_value="jump"))
        self.act = self.enterContext(patch("ix.__main__.act"))
        self.ptt = self.enterContext(patch("ix.push_to_talk.listen", return_value=("jump", object(), "")))
        self.listener = self.enterContext(patch("ix.__main__.hands_free"))

    def first(self, reason, phase, selected="selected"):
        start = State.decode(f"IX|3|arming|a1|111|{reason}|-|yes|off|a1")
        self.ops = []
        def rpc(epoch=-1, op="poll", key="", ms=0):
            if epoch == -1:
                if self.ops:
                    raise EndLoop
                self.ops.append("first")
                return start
            self.assertEqual(epoch, 3)
            self.ops.append(op)
            if op == "arm":
                return replace(start, phase=phase, reason=selected)
            if op == "heard":
                return replace(start, phase="running")
            if op == "finish":
                return replace(start, phase="armed")
            if op == "cancel":
                return replace(start, phase="idle", reason="cancelled")
            self.fail(op)
        self.guard.rpc.side_effect = rpc
        args = SimpleNamespace(voice=True, pictures=False, single=False, arm=None, evidence=False)
        with self.assertRaises(EndLoop):
            app.run(args)
        self.guard.select.assert_not_called()

    def test_typed_first(self):
        self.first("typed", "requested")
        self.bar.assert_called_once()
        self.overlay.submitted.assert_called_once_with("jump", picture=False)
        self.act.assert_called_once()
        self.assertEqual(self.ops, ["first", "arm", "finish"])

    def test_pictures_first(self):
        self.first("pictures", "requested", "pictures")
        self.board.choose.assert_called_once()
        self.bar.assert_not_called()
        self.act.assert_called_once()
        self.assertEqual(self.ops, ["first", "arm", "finish"])

    def test_ptt_first(self):
        self.first("ptt-held", "voice", "ptt-held")
        self.ptt.assert_called_once()
        self.act.assert_called_once()
        self.assertEqual(self.ops, ["first", "arm", "heard", "finish"])

    def test_tap_before_ready_never_opens_mic_or_unpauses(self):
        self.first("ptt-released", "voice")
        self.ptt.assert_not_called()
        self.resume.assert_not_called()
        self.act.assert_not_called()
        self.assertEqual(self.ops, ["first", "cancel"])

    def test_hands_free_first(self):
        self.first("voice-start", "voice")
        self.listener.assert_called_once()
        self.ptt.assert_not_called()
        self.assertEqual(self.ops, ["first", "arm"])
