"""Test cue serialization without a live Minecraft client."""
import base64
import struct
from types import SimpleNamespace
import unittest

from ix.hud import preview, publish
from ix.terrain import Segment


class Hud(unittest.TestCase):
    def setUp(self):
        self.bridge = SimpleNamespace(connection=SimpleNamespace(tick=5))

    def test_queue_does_not_consume_observation_or_append_actions(self):
        publish(self.bridge, "First step", "Preparing")
        publish(self.bridge, "Tree   ·   22.4 blocks away", "2/3 Jumping up", (-26, 65.5, 32.125))
        self.assertEqual(self.bridge.connection.hud, "2/3_Jumping_up Tree -26.000 65.500 32.125")
        self.assertEqual(self.bridge.connection.tick, 5)
        publish(self.bridge, "", "")
        self.assertEqual(self.bridge.connection.hud, "-")

    def test_invalid_destination_is_omitted(self):
        for point in ((1, 2), [1, 2, float("nan")], [1, -30_000_001, 2], [0, True, 1], "xyz", None):
            publish(self.bridge, "Making sticks   ·   1/2", "Crafting", point)
            self.assertEqual(self.bridge.connection.hud, "Crafting Making_sticks_-_1/2")

    def test_long_directions_keep_whole_words_when_trail_needs_space(self):
        title = "Walk to the nearest spruce tree and collect enough logs for your crafting table"
        publish(self.bridge, title, "2/3 Walking", (1234567, 65, -1000000))
        cue = self.bridge.connection.hud
        view = dict(hudRouteVersion=1, x=1234567, y=64, z=-1000000)
        path = [Segment(view["x"]+i,view["z"],64,"walk") for i in range(1,9)]
        preview(self.bridge, view, path)
        trail = self.bridge.connection.hud
        self.assertLess(len(trail.split()[1]), len(cue.split()[1]))
        for payload in (cue, trail):
            caption = payload.split()[1].replace("_", " ")
            self.assertTrue(caption.endswith("..."))
            self.assertTrue(title.startswith(caption[:-3] + " "))
            self.assertLessEqual(len(payload), 150)

    def test_route_matches_game_fixture_without_changing_goal(self):
        view = dict(hudRouteVersion=1, x=-1.5, y=64, z=.5)
        path = [Segment(.5,.5,64,"walk"), Segment(.5,1.5,65,"jump")]
        publish(self.bridge, "Tree", "Walking", (.5,65.5,22.5))
        prefix = self.bridge.connection.hud
        self.assertEqual(preview(self.bridge,view,path), prefix)
        self.assertEqual(self.bridge.connection.hud, prefix+" ____6AAABAAAAAAIEAAAEBAI")
        self.assertEqual(self.bridge.connection.tick, 5)
        preview(self.bridge,view,[Segment(-1.5,5.5,64,"walk")], prefix)
        self.assertEqual(self.bridge.connection.hud, prefix+" ____6AAABAAAAAAIAAAo")

    def test_no_route_for_legacy_clients_cleared_cues_or_unmapped_terrain(self):
        view = dict(x=-1.5, y=64, z=.5)
        path = [Segment(.5,.5,64,"walk")]
        publish(self.bridge, "Tree", "Walking", (.5,65.5,22.5))
        prefix = self.bridge.connection.hud
        self.assertIsNone(preview(self.bridge,view,path))
        self.assertEqual(self.bridge.connection.hud, prefix)
        view["hudRouteVersion"] = 1
        self.assertIsNone(preview(self.bridge,view,[Segment(.5,42.5,64,"walk")]))
        self.assertEqual(self.bridge.connection.hud, prefix)
        publish(self.bridge, "", "")
        self.assertIsNone(preview(self.bridge,view,path))
        self.assertEqual(self.bridge.connection.hud, "-")

    def test_path_uses_local_window_and_stays_within_existing_payload_limit(self):
        view = dict(hudRouteVersion=1, x=-29_999_990.5, y=64, z=-29_999_999.5)
        path = [Segment(view["x"]+i,view["z"],64.0625,"walk") for i in range(1,11)]
        publish(self.bridge, "Tree"*16, "Stage"*8, (-30_000_000,)*3)
        preview(self.bridge,view,path)
        payload = self.bridge.connection.hud
        self.assertLessEqual(len(payload), 150)
        fields = payload.split()
        self.assertEqual(fields[2:5], ["-30000000.000"]*3)
        data = base64.urlsafe_b64decode(fields[5])
        self.assertEqual(len(data), 12+3*8)
        self.assertEqual(struct.unpack(">iii",data[:12]),tuple(view[k]*16 for k in "xyz"))
        self.assertEqual(data[-3:], bytes((64,1,0)))

    def test_payload_is_bounded_and_stays_one_plain_line(self):
        point = (-30_000_000,)*3
        publish(self.bridge, "A\n|B §à_😃"*50, "b"*30, point)
        cue = self.bridge.connection.hud
        self.assertLessEqual(len(cue.encode("ascii")), 150)
        self.assertNotIn("|", cue)
        self.assertNotIn("\n", cue)
        self.assertEqual(len(cue.split()), 5)


class PlannedRoute(unittest.TestCase):
    """Capture the actual controller's pending cues as the terrain changes."""

    def walker(self):
        from tests.test_travel import Motion

        class Display(Motion):
            def __init__(self):
                super().__init__()
                self.cues = []
                self.connection.hud = None
                self.session.waypoint.side_effect = self.mark
                self.session.progress.side_effect = self.progress

            def mark(self, *point):
                self.goal = point

            def progress(self, title, stage):
                publish(self, title, stage, self.goal)

            def read(self, query):
                if self.connection.hud:
                    self.cues.append(self.connection.hud)
                    self.connection.hud = None
                new = super().read(query)
                new["hudRouteVersion"] = 1
                return new

        return Display()

    def test_fresh_map_extends_trail_without_interrupting_forward(self):
        from tests.test_landmarks import door
        m = self.walker()
        m.target = door(z=21)
        m.approach()
        self.assertGreater(len(set(m.cues)), 1)
        self.assertTrue(all(cue.startswith("Walking Door 0.500 65.350 21.500 ") for cue in m.cues))
        self.assertEqual(sum(op == "hold" for op, tick in m.events), 1)
        self.assertFalse(m.held)

    def test_detour_changes_path_but_not_target(self):
        from tests.test_terrain import cell
        m = self.walker()
        def obstacle(view):
            if view["tick"] >= 6:
                cell(view, 0, 4, None)
        m.disturb = obstacle
        m.approach()
        self.assertIn(("up", 6), m.events)
        self.assertFalse(m.held)
        self.assertTrue(all(cue.startswith("Walking Door 0.500 65.350 8.500 ") for cue in m.cues))
        # The same payloads are decoded by the Java HUD test.
        self.assertEqual([cue.split()[-1] for cue in m.cues[:3]], [
            "AAAACAAABAAAAAAIAAAw", "AAAACAAABAAAAAAS-AAT-AAr", "____-AAABAAAAAA4AAAY"])
