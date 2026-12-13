"""Expose the last utterance and the actual block safety refusal to the player."""
import json
import unittest
from unittest.mock import Mock

from ix.blocks import perform
from ix.commands import parse
from ix.desktop import Fault
from ix.overlay import Overlay
from tests.test_blocks import view


class ActionFeedback(unittest.TestCase):
    def test_highlight_actual_refusal_even_far_from_feet(self):
        bridge = Mock()
        bridge.read.return_value = dict(view(), safeBreak=False, breakReason="fluid")
        with self.assertRaisesRegex(Fault, "water|liquid|lava"):
            perform(Mock(), bridge, parse("break that block"))
        bridge.break_block.assert_not_called()

    def test_transcript_survives_ready_after_failure(self):
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.heard("break this stone please")
        overlay.show("busy", "Checking the block")
        overlay.show("error", "Liquid beside the stone. Choose a dry block.")
        overlay.show("ready", "Hold both brackets to talk")
        event = json.loads(overlay.conn.sendall.call_args.args[0])
        self.assertEqual(event["transcript"], "break this stone please")
        self.assertIn("Liquid", event["outcome"])
        self.assertEqual(event["verdict"], "error")

    def test_recognition_and_result_survive_idle_until_focus_leaves(self):
        from dataclasses import replace
        from ix.desktop import State
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.foreground = "aaa"
        overlay.heard("  Can you   jump? ")
        overlay.show("done", "Jump")
        overlay.show("idle")
        event = json.loads(overlay.conn.sendall.call_args.args[0])
        self.assertEqual((event["transcriptLabel"], event["transcript"], event["outcome"], event["verdict"]),
                         ("Heard", "Can you jump?", "Jump", "done"))
        state = State.decode("IX|2|idle|-|0|focus-lost|-|no|off|-")
        overlay.sync(state, True)
        self.assertFalse(overlay.transcript or overlay.outcome or overlay.verdict)
        overlay.place = Mock()
        overlay.sync(replace(state, foreground="bbb"), False)
        event = json.loads(overlay.conn.sendall.call_args.args[0])
        self.assertTrue(event["available"])
        self.assertFalse(event["transcript"] or event["outcome"] or event["mic"])

    def test_stop_then_new_request_cannot_mix_feedback(self):
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.heard("walk to the tree")
        overlay.show("stopped", "Controls released")
        self.assertEqual(overlay.verdict, "stopped")
        self.assertEqual(overlay.transcript, "walk to the tree")
        overlay.heard("")
        self.assertEqual(overlay.transcript, "No words recognized")
        self.assertFalse(overlay.outcome)
        overlay.submitted("jump")
        self.assertEqual((overlay.transcript_label, overlay.transcript), ("Typed", "jump"))
        overlay.submitted("jump", picture=True)
        self.assertFalse(overlay.transcript)

    def test_later_focus_change_does_not_relabel_a_finished_request(self):
        from ix.desktop import State
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.place = Mock()
        overlay.foreground = "aaa"
        state = State.decode("IX|3|idle|-|0|focus-lost|-|no|off|aaa")
        for mode, outcome in (("done", "Collected a log"), ("error", "No trees in sight")):
            overlay.heard("collect wood")
            overlay.show(mode, outcome)
            overlay.sync(state, True)
            self.assertEqual((overlay.outcome, overlay.verdict), (outcome, mode))
            self.assertFalse(overlay.armed or overlay.mic)
        overlay.heard("collect wood")
        overlay.show("busy", "Looking for wood")
        overlay.sync(state, True)
        self.assertEqual(overlay.verdict, "error")
        self.assertIn("focus", overlay.outcome)

    def test_guard_interruption_explains_why_and_leaves_a_fresh_request_available(self):
        from ix.desktop import State
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.place = Mock()
        overlay.foreground = "aaa"
        overlay.submitted("jump")
        state = State.decode("IX|3|idle|-|0|resume-blocked|-|no|off|aaa")
        overlay.sync(state, True)
        event = json.loads(overlay.conn.sendall.call_args.args[0])
        self.assertTrue(event["available"])
        self.assertFalse(event["mic"])
        self.assertEqual((event["transcript"], event["verdict"]), ("jump", "error"))
        self.assertIn("pause menu", event["outcome"])
