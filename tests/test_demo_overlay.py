"""Rehearse Companion with the real overlay protocol and simulated game and phone."""
import socket
from unittest import TestCase
from unittest.mock import Mock, patch

from ix.desktop import Fault, State
from ix.overlay import Overlay
from ix.pictures import Pictures
from tests.phone_world import Simulation


class CompanionDisplay(TestCase):
    def setUp(self):
        self.events = []
        self.hud = Overlay()
        self.hud._send = self.events.append
        self.hud.proc = Mock()
        self.hud.proc.poll.return_value = None
        conn, peer = socket.socketpair()
        self.addCleanup(conn.close)
        self.addCleanup(peer.close)
        conn.settimeout(.02)
        self.hud.conn = conn
        self.guard = Mock(voice=True)
        self.menu = self.hud.pictures = Pictures(self.hud, self.guard)
        self.addCleanup(self.menu.close)
        for module in ("ix.overlay", "ix.pictures"):
            self.enterContext(patch(module + ".game_geometry", return_value=("test", 0, 0, 1125, 674)))

    def test_phone_stop_only_after_local_arm(self):
        state = State.decode("IX|7|armed|abc|42|phone|-|yes|off|abc")
        self.hud.phone_mode(True, state)
        dock = next(e for e in self.events if e["mode"] == "dock")
        self.assertTrue(dock["phone"])
        self.assertFalse(dock["voice"])
        self.assertTrue(self.events[-1]["available"])
        for event in ("open", "voice-on"):
            self.menu._receive(dict(event=event, token=dock["token"]))
        self.guard.rpc.assert_not_called()
        self.menu._receive(dict(event="stop"))
        self.guard.rpc.assert_called_once_with(op="stop")
        self.hud.phone_mode(False)
        self.assertEqual(self.events[-1]["mode"], "off")
        with self.assertRaises(Fault):
            self.hud.phone_mode(True, State.decode("IX|8|idle|-|0|stopped|-|no|off|abc"))

    def test_phone_shows_local_progress_and_clears_on_disconnect(self):
        sim = Simulation()
        sim.ctrl.overlay = self.hud
        with sim:
            sim.arm()
            self.assertTrue(self.hud.phone)
            self.assertTrue(self.events[-1]["available"])
            self.assertEqual(sim.result("AHEAD")["state"], "done")
            self.assertEqual(sim.result("TREE")["state"], "done")
            self.assertTrue(any(e["mode"] == "busy" and e["verdict"] == "working"
                                and "Stop" in e["detail"] for e in self.events))
            self.assertFalse(any(e.get("mic") for e in self.events))
            self.assertEqual(self.events[-1]["source"], "Phone")
            self.assertIn("phone", self.events[-1]["detail"])
        self.assertEqual(self.events[-1]["mode"], "off")
        self.assertFalse(self.hud.phone or self.hud.armed or self.hud.outcome)
