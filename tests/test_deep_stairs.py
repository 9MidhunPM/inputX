"""Offline staircase and tunnel tests with real route validation and mocked moves."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix.desktop import Cancelled, Fault
from ix.mining import current_route, mine, surface, travel
from tests.test_mining import Hill


class DeepStairs(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("ix.mining._MINES", self.directory))
        self.s = Mock(memory=SimpleNamespace())
        self.h = Hill()
        self.moves = self.enterContext(patch("ix.mining._move", side_effect=self.h.move))
        self.h.disturb = self.observe
        self.uses = 250
        self.silk = False

    def observe(self, query, view):
        view.update(save="a"*64)
        view["items"][0] = "iron_pickaxe"
        if query in {"quarry", "block"}:
            view.update(remaining=[self.uses]+[0]*35, silkTouch=[self.silk]+[False]*35)
        if query == "quarry":
            option = view["quarry"][0]
            # Java rejects the whole tunnel unless both floor blocks are safe.
            view["tunnel"] = [dict(dx=0, dz=1, **{
                k: 3 if option[k] == -1 else option[k] for k in ("near", "far")
            })]
        if query == "block":
            view["canHarvest"] = self.h.held == 0

    def rearm(self):
        self.s.memory = SimpleNamespace()
        self.h.world += 1

    def test_continue_in_four_landing_batches_and_restore_deeper_than_eight(self):
        for depth in (4, 8, 12):
            mine(self.s, self.h, continuous=True)
            self.assertEqual((self.h.y, self.h.z), (64-depth, 2*depth))
            self.assertIn("4/4", self.s.report.call_args.args[0])
            self.rearm()
        before = self.h.broken.copy()
        surface(self.s, self.h)
        self.assertEqual((self.h.y, self.h.z), (64, 0))
        self.assertEqual(before, self.h.broken)
        self.assertFalse(list(self.directory.iterdir()))

    def test_follow_stairs_then_tunnel_and_retrace_after_restart(self):
        states = list(travel(self.s, self.h, target_y=62))
        self.assertEqual([v["y"] for v in states], [63, 62, 62, 62])
        self.assertEqual(self.h.z, 8)
        self.assertTrue(all(y >= 62 for _,y,_ in self.h.broken))
        self.rearm()
        stair = current_route(self.s, self.h.read("terrain"))
        self.assertEqual(stair.path[-1], (0,62,8))
        self.assertEqual(len(list(travel(self.s, self.h, 62, limit=1))), 1)
        self.assertEqual(self.h.z, 10)
        with self.assertRaisesRegex(Fault, "level tunnel"):
            mine(self.s, self.h, continuous=True)
        surface(self.s, self.h)
        self.assertEqual((self.h.y, self.h.z), (64, 0))
        self.assertEqual(self.h.moves.count("jump"), 2)

    def test_descent_to_diamond_layer_stops_at_floor_and_retraces_full_route(self):
        # Large simulated pick and free inventory space isolate route geometry.
        def tools(query, view):
            self.observe(query,view)
            view["items"][0] = "diamond_pickaxe"
            if query in {"quarry", "block"}:
                view["remaining"][0] = 1561-len(self.h.broken)
        self.h.disturb = tools
        for _ in range(29):
            self.assertEqual(len(list(travel(self.s, self.h))), 4)
            self.rearm()
        self.assertEqual(self.h.y, -52)
        mine(self.s, self.h, continuous=True)
        self.assertIn("2/4", self.s.report.call_args.args[0])
        self.assertEqual((self.h.y, self.h.z), (-54,236))
        before = self.h.broken.copy()
        with self.assertRaisesRegex(Fault, "lower digging limit"):
            mine(self.s, self.h, continuous=True)
        self.assertEqual(self.h.broken, before)
        self.assertEqual([v["y"] for v in travel(self.s,self.h,limit=2)], [-54,-54])
        self.assertTrue(all(y >= -54 for _,y,_ in self.h.broken))
        self.rearm()
        surface(self.s, self.h)
        self.assertEqual((self.h.y, self.h.z), (64,0))
        self.assertEqual(self.h.moves.count("jump"), 118)

    def test_interrupt_level_crossing_rechecks_and_finishes_the_same_landing(self):
        def stop(*args):
            if self.h.z == 5:
                raise Cancelled("stop")
            return self.h.move(*args)
        self.moves.side_effect = stop
        with self.assertRaises(Cancelled):
            list(travel(self.s, self.h, 62))
        self.rearm()
        self.moves.side_effect = self.h.move
        before = self.h.broken.copy()
        state, = travel(self.s, self.h, 62, limit=1)
        self.assertEqual((state["y"], self.h.z), (62,6))
        self.assertEqual(self.h.broken, before)
        surface(self.s, self.h)
        self.assertEqual((self.h.y,self.h.z), (64,0))

    def test_exposed_diamond_handed_off_before_cut_or_step(self):
        ore = (0,63,2)
        self.h.blocks[ore] = "deepslate_diamond_ore"
        state, = travel(self.s, self.h)
        self.assertEqual(state["oreAhead"], ore)
        self.assertEqual(self.h.broken, [(0,63,1)])
        self.assertFalse(self.h.moves)
        with self.assertRaisesRegex(Fault, "Diamond ore"):
            mine(self.s, self.h, continuous=True)
        self.assertNotIn(ore, self.h.broken)

    def test_tunnel_does_not_fall_back_to_quarry_if_floor_or_hazard_changed(self):
        mine(self.s, self.h)
        before = self.h.broken.copy()
        def danger(query, view):
            self.observe(query, view)
            if query == "quarry" and self.h.target == (0,63,5):
                view["tunnel"] = []
        self.h.disturb = danger
        with self.assertRaisesRegex(Fault, "opening changed"):
            list(travel(self.s, self.h, 62))
        self.assertEqual(self.h.broken, before)
        self.assertEqual((self.h.y, self.h.z), (62,4))
        surface(self.s, self.h)

    def test_protect_ore_and_last_non_silk_pick(self):
        self.h.blocks[0,63,1] = "deepslate"
        for self.uses, self.silk in [(1, False), (2, False), (50, True)]:
            with self.assertRaisesRegex(Fault, "pickaxe"):
                list(travel(self.s, self.h, limit=1))
        self.uses, self.silk = 50, False
        self.h.blocks[0,63,1] = "deepslate_iron_ore"
        def unsuitable(query, view):
            self.observe(query,view)
            view["canHarvest"] = False
        self.h.disturb = unsuitable
        with self.assertRaisesRegex(Fault, "tool"):
            list(travel(self.s, self.h, limit=1))
        self.assertFalse(self.h.broken)
        self.assertFalse(self.h.moves)

    def test_search_bounds_reject_bad_limits_before_input(self):
        for y,limit in [(-55,1), (64.0,1), (0,True), (0,0), (0,5)]:
            with self.assertRaises(Fault):
                list(travel(self.s, self.h, y, limit=limit))
        self.assertFalse(self.h.broken)
        self.assertFalse(self.h.moves)
