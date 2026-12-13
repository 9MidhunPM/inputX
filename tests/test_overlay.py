"""Exercise HUD and bar placement without starting a desktop or microphone."""
from dataclasses import replace
import json
import unittest
from unittest.mock import Mock, patch

from ix.desktop import Cancelled, Fault, Session, State, bar_placement
from ix.overlay import Overlay


class Display(unittest.TestCase):
    def setUp(self):
        self.hud = Overlay()
        self.hud.conn = Mock()
        self.standby = State.decode("IX|1|idle|-|0|ready|-|no|off|18000035")
        self.armed = State.decode("IX|2|armed|18000035|123|selected|-|yes|off|18000035")
        self.window = dict(stableId="18000035", pid=123, monitor=2, at=[-2288,54], size=[1125,1370])
        self.screens = [dict(id=0, name="eDP-1", x=0, y=0), dict(id=2, name="DP-1", x=-2304, y=0)]
        query = patch("ix.desktop.hypr_json", side_effect={"activewindow": self.window,
                                                           "monitors": self.screens}.__getitem__)
        query.start()
        self.addCleanup(query.stop)

    def event(self):
        return json.loads(self.hud.conn.sendall.call_args.args[0])

    def test_standby_and_live_do_not_arm_or_listen(self):
        self.hud.sync(self.standby, True)
        self.assertEqual(self.event()["mode"], "ready")
        self.assertFalse(self.event()["live"])
        enabled = replace(self.standby, live=True, reason="live-on", epoch=2)
        self.hud.sync(enabled, True)
        event = self.event()
        self.assertTrue(event["live"])
        self.assertFalse(event["armed"])
        self.assertEqual(event["mode"], "ready")
        self.assertIn("Mic off", event["detail"])
        self.hud.sync(enabled, False)
        self.assertEqual(self.hud.conn.sendall.call_count, 2)
        self.hud.sync(replace(enabled, foreground="-"), False)
        self.assertEqual(self.event()["mode"], "off")

    def test_offsets_use_the_game_tile_and_monitor_origin(self):
        self.hud.sync(self.standby, True)
        self.assertEqual(self.hud.placement, dict(monitor="DP-1", left=350, top=70, width=456))
        args = bar_placement(self.armed)
        self.assertEqual(args[:3], ["-monitor", "DP-1", "-theme-str"])
        self.assertIn("x-offset: 328px", args[3])
        self.assertIn("y-offset: 689px", args[3])
        self.window["size"] = [400,500]
        self.assertIn("width: 372px", bar_placement(self.armed)[3])
        self.window["pid"] += 1
        with self.assertRaises(Fault):
            bar_placement(self.armed)
        with self.assertRaises(Fault):
            self.hud.place(self.armed)

    def test_action_progress_then_emergency_stop(self):
        self.hud.sync(self.armed, True)
        session = Session(Mock(), self.armed, self.hud)
        session.progress("Turning left", "Aiming")
        event = self.event()
        self.assertTrue(event["armed"])
        self.assertEqual((event["stage"], event["title"]), ("Aiming","Turning left"))
        self.assertIn("F10", event["detail"])
        self.hud.sync(replace(self.standby, epoch=3, reason="stopped"), True)
        self.assertEqual(self.event()["mode"], "stopped")
        self.assertFalse(self.event()["armed"])
        self.hud.conn.sendall.side_effect = BrokenPipeError
        with self.assertRaisesRegex(Fault, "disconnected"):
            session.progress("Turning right", "Aiming")

    def test_guidance_is_not_reported_as_completed_play(self):
        self.hud.show("done", "Collect wood · 0/1 · Gather a log", stage="Goal")
        self.assertEqual(self.event()["verdict"], "goal")
        self.hud.show("idle")
        self.assertEqual(self.event()["verdict"], "goal")
        self.hud.show("done", "Reached the tree")
        self.assertEqual(self.event()["verdict"], "done")

    def test_picture_only_touch_feedback_and_large_game_layout(self):
        self.window["size"] = [1920, 1080]
        self.hud.voice_enabled = False
        self.hud.sync(self.standby, True)
        event = self.event()
        self.assertFalse(event["voiceEnabled"])
        self.assertIn("Tap Actions", event["title"])
        self.assertEqual(event["width"], 536)
        self.assertEqual(event["left"] + event["width"] // 2, 16 + 1920 // 2)
        self.hud.sync(self.armed, True)
        self.hud.submitted("walk to that tree", picture=True)
        Session(Mock(), self.armed, self.hud).progress("Oak tree", "Walking")
        event = self.event()
        self.assertEqual((event["transcript"], event["outcome"]), ("", "Oak tree"))
        self.assertIn("Tap Stop", event["detail"])
        self.assertIn("F10", event["detail"])
        self.hud.sync(replace(self.standby, epoch=3, reason="stopped"), True)
        self.assertIn("Tap Actions", self.event()["detail"])
        self.assertNotIn("Mic", self.event()["detail"])

    def test_hands_free_work_keeps_mic_notice_and_both_stop_methods(self):
        self.hud.sync(self.armed, True)
        self.hud.mic = True
        session = Session(Mock(), self.armed, self.hud)
        session.progress("Checking the house", "2/3 Vision")
        event = self.event()
        self.assertEqual((event["mode"], event["source"]), ("busy", "Luna"))
        self.assertTrue(event["mic"])
        self.assertEqual(event["detail"], "Say stop or press Ctrl + Shift + F10")
        self.hud.sync(replace(self.standby, reason="stopped", epoch=3), True)
        self.assertFalse(self.event()["mic"])
        self.assertEqual(self.event()["mode"], "stopped")

    def test_hud_exit_during_typed_walk_releases_before_renewal(self):
        state = replace(self.armed, phase="running")
        guard = Mock()
        guard.rpc.return_value = state
        self.hud.proc = Mock()
        self.hud.proc.poll.side_effect = [None, 1, 1]
        session = Session(guard, state, self.hud)
        with self.assertRaisesRegex(Cancelled, "overlay disconnected"):
            session.press("w", 2, travel=True)
        self.assertEqual([c.args[1] for c in guard.rpc.call_args_list], ["hold", "up"])
        with self.assertRaises(Cancelled):
            session.press("space", .1)
        self.assertEqual(guard.rpc.call_count, 2)
