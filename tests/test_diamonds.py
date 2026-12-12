"""Diamond search uses only observable faces, survival actions and inventory."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import diamonds, mining
from ix.desktop import Fault, Cancelled
from ix.terrain import validate
from tests.test_mining import Hill
from tests.test_terrain import scene, cell


def ore(x=0, y=64, z=2, item="diamond_ore"):
    return dict(x=x, y=y, z=z, aimX=x+.5, aim=y+.5, aimZ=z+.0001, id=item)


class Game:
    supports_mining = True

    def __init__(self):
        self.data = scene()
        self.data.update(save="a"*64, survival=True, creative=False, selected=0,
                         signals={"dimension":"overworld", "health":20}, pitch=10., yaw=0.,
                         items=["iron_pickaxe"]+["air"]*35, counts=[1]+[0]*35,
                         remaining=[120]+[0]*35, silkTouch=[False]*36,
                         ores=[ore()], drops=[], safeBreak=True, canHarvest=True)
        self.log = []
        self.yield_count = 1
        self.inspect_result = "air"
        self.update = lambda kind, view: None

    def inventory(self, count):
        self.data["items"][1], self.data["counts"][1] = ("diamond", count) if count else ("air", 0)

    def read(self, kind):
        self.log.append(kind)
        self.data["tick"] += 1
        snapshot = deepcopy(self.data)
        if kind == "block":
            snapshot["hit"] = {k:snapshot["ores"][0][k] for k in ("x","y","z","id")}
            snapshot["hit"]["face"] = "north"
        self.update(kind, snapshot)
        return snapshot

    def equip(self, item, *, src):
        self.log.append(("equip", item, src))
        for key in ("items","counts","remaining","silkTouch"):
            seq = self.data[key]
            seq[0], seq[src] = seq[src], seq[0]

    def rotate(self, yaw, pitch):
        self.data.update(yaw=yaw, pitch=pitch)
        self.log.append(("rotate", yaw, pitch))

    def face(self, *point):
        self.log.append(("face", point))

    def break_block(self, hit):
        assert self.log[-2:] == ["block", "block"]
        assert all(hit[k] == self.data["ores"][0][k] for k in ("x","y","z","id"))
        self.log.append("break")
        self.data["ores"].pop(0)
        self.inventory(self.data["counts"][1] + self.yield_count)

    def inspect(self, *point):
        assert self.log[-1] == "break"
        self.log.append(("inspect", point))
        return self.inspect_result

    def move(self, session, bridge, sample, start, seg):
        assert validate(start, start, seg)
        self.log.append(("walk", seg.x, seg.z))
        self.data.update(x=seg.x, z=seg.z)
        return sample()


class DiamondTests(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(diamonds, "DIRECTORY", tmp / "diamonds"))
        self.enterContext(patch.object(mining, "_MINES", tmp / "mines"))
        self.real_travel = mining.travel
        self.travel = self.enterContext(patch.object(mining, "travel", side_effect=AssertionError("unexpected dig")))
        self.game = Game()
        self.data = self.game.data
        self.session = Mock(memory=SimpleNamespace(mine=None), deadline=time.monotonic()+1200)
        self.enterContext(patch.object(diamonds, "_move", self.game.move))

    def run_goal(self, count=1):
        diamonds.run(self.session, self.game, count)

    def test_visible_ore_requires_new_inventory_and_exact_duplicate_pick_selection(self):
        self.game.inventory(3)
        self.data["silkTouch"][0] = True
        self.data["items"][11], self.data["remaining"][11], self.data["counts"][11] = "iron_pickaxe", 9, 1
        self.data["ores"].append(ore(1,64,3,"deepslate_diamond_ore"))
        self.run_goal(2)
        self.assertIn(("equip", "iron_pickaxe", 11), self.game.log)
        self.assertIn(("inspect", (0,64,2)), self.game.log)
        self.assertIn(("inspect", (1,64,3)), self.game.log)
        self.assertEqual(self.data["counts"][1], 5)
        self.assertIsNone(diamonds.status(self.session,self.game))
        self.session.report.assert_called_once()
        self.assertIn("2 new", self.session.report.call_args.args[0])

    def test_no_equipment_or_movement_if_tool_is_unsuitable(self):
        for pick, remaining, silk in [("iron_pickaxe",1,False), ("stone_pickaxe",20,False),
                                      ("diamond_pickaxe",24,True), ("netherite_pickaxe",0,False)]:
            with self.subTest(pick=pick), self.assertRaisesRegex(Fault, "pickaxe"):
                self.data["items"][0], self.data["remaining"][0], self.data["silkTouch"][0] = pick, remaining, silk
                self.run_goal()
        self.assertTrue(set(self.game.log) <= {"ores","state"})

    @patch("ix.resource_goals.prepare_pick", create=True)
    def test_prepare_pick_only_when_needed_and_verify_result(self, prepare):
        self.data["items"][0] = "stone_pickaxe"
        self.data["items"][8] = "iron_ingot"
        self.data["counts"][8] = 2
        with self.assertRaisesRegex(Fault, "pickaxe"):
            self.run_goal()
        prepare.assert_not_called()
        self.data["counts"][8] = 3
        with self.assertRaisesRegex(Fault, "pickaxe"):
            self.run_goal()
        prepare.assert_called_once_with(self.session, self.game)
        self.assertNotIn("break", self.game.log)

        def craft(session, bridge):
            self.data["items"][0] = "iron_pickaxe"
            self.data["counts"][8], self.data["items"][8] = 0, "air"
        prepare.reset_mock()
        prepare.side_effect = craft
        self.run_goal()
        prepare.assert_called_once_with(self.session, self.game)
        self.assertIn("break", self.game.log)

    @patch("ix.resource_goals.prepare_pick", create=True)
    def test_existing_pick_prevents_unnecessary_crafting(self, prepare):
        self.data["items"][8], self.data["counts"][8] = "iron_ingot", 12
        self.run_goal()
        prepare.assert_not_called()

    def test_disappearing_or_changed_ore_and_new_hazards_stop_before_break(self):
        for problem in ("hidden","different","safeBreak","canHarvest","silk","lava","health","world","tick"):
            self.game.log.clear()
            def update(kind, view):
                if kind == "ores" and self.game.log.count("ores") == 2 and problem == "hidden":
                    view["ores"] = []
                if kind != "block" or self.game.log.count("block") != 2:
                    return
                if problem == "different":
                    view["hit"]["z"] += 1
                elif problem in ("canHarvest","safeBreak"):
                    view[problem] = False
                elif problem == "silk":
                    view["silkTouch"][0] = True
                elif problem == "lava":
                    view["signals"]["inLava"] = True
                elif problem == "health":
                    view["signals"]["health"] -= 1
                elif problem == "world":
                    view["world"] += 1
                elif problem == "tick":
                    view["tick"] -= 1
            self.game.update = update
            with self.subTest(problem=problem), self.assertRaises(Fault):
                self.run_goal()
            self.assertNotIn("break", self.game.log)
        self.session.report.assert_not_called()

    def test_ore_under_return_path_is_never_removed(self):
        self.session.memory.mine = mining.Staircase(4, [(0,64,2),(0,64,1),(0,64,0)], (0,-1), self.data["save"])
        self.data["ores"] = [ore(0,63,2)]
        with self.assertRaisesRegex(Fault,"return route"):
            self.run_goal()
        self.assertNotIn("break", self.game.log)

    def test_lateral_detour_protects_early_landings_and_jump_runout(self):
        stair = mining.Staircase(4, [(0,64,0),(1,64,0),(2,64,0),(2,63,1),(2,63,2)],
                                 (0,1), self.data["save"], detours=1)
        self.data["ores"] = []
        def travel(session, bridge, target, *, limit):
            session.memory.mine = stair
            self.data.update(x=2.5, y=63., z=2.5, ores=[ore(1,63,0),ore(2,63,-1)])
            yield self.game.read("terrain")
        self.travel.side_effect = travel
        with self.assertRaisesRegex(Fault, "return route"):
            self.run_goal()
        self.assertNotIn("break", self.game.log)

    def test_unverified_removal_never_reports_success(self):
        self.game.inspect_result = "diamond_ore"
        with self.assertRaisesRegex(Fault,"removal"):
            self.run_goal()
        self.session.report.assert_not_called()

    def test_missing_pickup_pauses_and_restarts_only_by_request(self):
        self.game.inventory(3)
        self.game.yield_count = 0
        with self.assertRaisesRegex(Fault, "pickup"):
            self.run_goal()
        self.session.report.assert_not_called()
        self.data["world"] += 10
        self.game.log.clear()
        self.data["save"] = "b"*64
        self.assertIsNone(diamonds.status(self.session, self.game))
        self.data["save"] = "a"*64
        info = diamonds.status(self.session, self.game)
        self.assertEqual((info["phase"], info["gained"], info["count"]), ("pickup", 0, 1))
        self.assertEqual(self.game.log, ["state", "state"])
        self.assertEqual(next(diamonds.DIRECTORY.iterdir()).stat().st_mode & 0o777, 0o600)
        self.data["ores"] = [ore()]
        self.game.yield_count = 1
        self.run_goal(info["count"])
        self.assertIsNone(diamonds.status(self.session, self.game))

    def test_confirmed_partial_progress_is_retained_across_restart(self):
        self.game.inventory(7)
        self.travel.side_effect = Fault("No safe tunnel")
        with self.assertRaisesRegex(Fault, "No safe tunnel"):
            self.run_goal(2)
        self.session.report.assert_not_called()
        self.data["world"] += 1
        info = diamonds.status(self.session, self.game)
        self.assertEqual((info["count"], info["gained"]), (2, 1))
        self.data["ores"] = [ore(1)]
        self.run_goal(info["count"])
        self.assertEqual(self.game.log.count("break"), 2)
        self.assertEqual(self.data["counts"][1], 9)

    def test_unsafe_or_disappeared_drop_stops_without_success(self):
        self.data["drops"] = [dict(entity=5, id="diamond", x=3.5, y=64, z=.5)]
        cell(self.data,1,0,None)
        with self.assertRaisesRegex(Fault, "clear, level"):
            self.run_goal()
        cell(self.data,1,0)
        def lose(kind,view):
            if view["x"] > 1:
                view["drops"][0]["entity"] = 8
        self.game.update = lose
        with self.assertRaisesRegex(Fault,"lost sight"):
            self.run_goal()
        self.assertNotIn("break", self.game.log)
        self.session.report.assert_not_called()

    def test_drop_pickup_is_observed_then_returns_to_route(self):
        self.data["drops"] = [dict(entity=5, id="diamond", x=3.5, y=64, z=.5)]
        def pickup(kind,view):
            if view["x"] > 1 or not self.data["drops"]:
                self.data["drops"] = view["drops"] = []
                self.game.inventory(1)
                view.update(items=self.data["items"], counts=self.data["counts"])
        self.game.update = pickup
        self.run_goal()
        self.assertEqual(self.data["x"], .5)
        self.assertEqual(self.data["counts"][1], 1)
        self.assertNotIn("break", self.game.log)

    def test_connected_passage_explored_before_digging(self):
        self.data.update(y=-45., ores=[ore(3, -45, 2)])
        for x in range(4):
            cell(self.data, x, 0, -45., tile="i")
        def visible(kind,view):
            if view["x"] < 3 or view["pitch"] != -17.:
                view["ores"] = []
        self.game.update = visible
        self.run_goal()
        self.assertIn(("walk",3.5,.5), self.game.log)
        self.assertEqual(self.data["x"], .5)
        self.assertIn(("inspect",(3,-45,2)), self.game.log)

    def test_step_down_then_explore_level_then_face_exposed_ore(self):
        self.data.update(y=-53., ores=[])
        def travel(session, bridge, target, *, limit):
            self.assertEqual((target,limit), (-54,1))
            self.data.update(y=-54., z=self.data["z"]+2)
            if self.data["z"] > 4:
                self.data["ores"] = [ore(0,-54,6,"deepslate_diamond_ore")]
            yield self.game.read("terrain")
        self.travel.side_effect = travel
        self.run_goal()
        self.assertEqual(self.travel.call_count, 2)
        self.assertIn(("inspect",(0,-54,6)), self.game.log)

    def test_ore_exposed_mid_cut_is_matched_exactly(self):
        self.data["ores"] = []
        def exposed(*args, **kwargs):
            self.data["ores"] = [ore(0,64,2)]
            yield dict(self.game.read("terrain"), oreAhead=(0,64,3))
        self.travel.side_effect = exposed
        with self.assertRaisesRegex(Fault,"ore ahead"):
            self.run_goal()
        self.assertNotIn("break", self.game.log)

    def stair_drop(self, *, immediate):
        """Exercise the real stair cutter, ore handoff and route record."""
        hill = Hill()
        hill.rotate = Mock()
        hill.equip = lambda item, src: hill.select(src)
        hill.supports_mining = True
        target = (0,63,2)
        hill.blocks[target] = "deepslate_diamond_ore"
        self.travel.side_effect = self.real_travel
        self.enterContext(patch.object(mining, "_move", side_effect=hill.move))

        def observe(kind, view):
            view.update(save="a"*64, survival=True, pitch=0., drops=[], ores=[],
                        remaining=[60]+[0]*35, silkTouch=[False]*36, canHarvest=hill.held == 0)
            view["signals"]["health"] = 20
            view["items"][0] = "iron_pickaxe"
            if target in hill.broken:
                if immediate or hill.z == 2:
                    view["items"][2], view["counts"][2] = "diamond", 1
                else:
                    view["drops"] = [dict(entity=9, id="diamond", x=.5, y=63., z=2.5)]
            elif hill.target == target:
                view["ores"] = [ore(*target, hill.blocks[target])]
        hill.disturb = observe
        return hill

    def test_stair_handoff_checks_exposed_face_and_inventory(self):
        hill = self.stair_drop(immediate=True)
        diamonds.run(self.session,hill)
        self.assertEqual(hill.broken, [(0,63,1),(0,63,2)])
        self.assertFalse(hill.moves)
        self.assertIsNone(diamonds.status(self.session,hill))

    def test_stair_drop_crosses_an_open_landing_and_preserves_return_route(self):
        hill = self.stair_drop(immediate=False)
        diamonds.run(self.session,hill)
        self.assertEqual(hill.broken, [(0,63,1),(0,63,2)])
        self.assertEqual(hill.moves, ["drop", "walk"])
        self.assertEqual(self.session.memory.mine.path[-1], (0,63,2))
        self.assertIsNone(diamonds.status(self.session,hill))

    def test_lower_drop_never_opens_another_block(self):
        hill = self.stair_drop(immediate=False)
        observe = hill.disturb
        def obstruct(kind, view):
            observe(kind, view)
            if kind == "quarry" and len(hill.broken) == 2:
                view["quarry"][0]["near"] = 1
        hill.disturb = obstruct
        with self.assertRaisesRegex(Fault, "reach the diamond"):
            diamonds.run(self.session, hill)
        self.assertEqual(hill.broken, [(0,63,1),(0,63,2)])
        self.assertFalse(hill.moves)
        self.session.report.assert_not_called()

    def test_stationary_stale_or_timed_out_search_stops(self):
        self.data["ores"] = []
        self.travel.side_effect = lambda *a, **kw: iter([self.game.read("terrain")])
        with self.assertRaisesRegex(Fault,"advancing"):
            self.run_goal()
        self.session.deadline = time.monotonic()+5
        with self.assertRaisesRegex(Fault, "continue"):
            self.run_goal()
        self.travel.assert_called_once()

    def test_cancellation_during_verification_never_breaks(self):
        def check():
            if self.game.log.count("block") == 2:
                raise Cancelled("stop")
        self.session.check.side_effect = check
        with self.assertRaises(Cancelled):
            self.run_goal()
        self.assertNotIn("break",self.game.log)

    def test_invalid_counts_old_companion_creative_and_full_inventory(self):
        for n in (True,0,9,"1"):
            with self.assertRaises(Fault):
                self.run_goal(n)
        self.game.supports_mining = False
        with self.assertRaisesRegex(Fault, "Update"):
            self.run_goal()
        self.game.supports_mining = True
        self.data["creative"] = True
        with self.assertRaisesRegex(Fault, "Survival"):
            self.run_goal()
        self.data["creative"] = False
        self.data["items"][1:] = ["stone"]*35
        with self.assertRaisesRegex(Fault, "Free inventory"):
            self.run_goal()
        self.assertNotIn("break", self.game.log)

    def test_malformed_task_never_controls_movement(self):
        diamonds.DIRECTORY.mkdir()
        record = diamonds.DIRECTORY / f"{self.data['save']}-overworld.json"
        record.write_text('{"phase":"descend","count":1,"action":"move"}')
        with self.assertRaisesRegex(Fault, "saved diamond"):
            self.run_goal()
        self.assertEqual(self.game.log, ["state"])
