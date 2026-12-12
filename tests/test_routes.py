"""Offline door geometry, memory and abort checks. No game or API access."""
import math
import unittest
from unittest.mock import Mock

from ix.desktop import Cancelled, Fault
from ix.routes import Memory, traverse


class Room:
    def __init__(self, axis="z", open_door=False):
        self.door = dict(x=0, y=64, z=0, axis=axis, open=open_door, wood=True, visible=True,
                         panelOffset=.09375)
        self.view = dict(x=.5, y=64, z=-2.5, yaw=0, world=4, doors=[self.door],
                         x0=-5, z0=-5, heights=[[64]*11 for _ in range(11)], steps=[])
        self.tiles = [list("."*11) for _ in range(5)] + [list("#"*11)]
        self.tiles.extend([list("i"*11) for _ in range(5)])
        if axis == "x":
            self.view.update(x=-2.5, z=.5, yaw=-90)
            self.tiles = [list(col) for col in zip(*self.tiles)]
        self.walks = []
        self.use_door = Mock(side_effect=self.open)

    def read(self, query):
        assert query == "near"
        self.tiles[5][5] = "d" if self.door["open"] else "D"
        self.view["terrain"] = ["".join(row) for row in self.tiles]
        return self.view.copy()

    def open(self, door):
        assert door is self.door
        self.door["open"] = True

    def walk_to(self, x, z):
        self.walks.append((x,z))
        dx, dz = x-self.view["x"], z-self.view["z"]
        scale = min(1, .65/math.hypot(dx,dz))
        self.view["x"] += dx*scale
        self.view["z"] += dz*scale


class Traversal(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        self.session = Mock(memory=self.memory)

    def test_two_axes_and_hinges_return_through_same_door_once(self):
        for axis in ("x","z"):
            for offset in (-.09375,.09375):
                room = Room(axis)
                room.door["panelOffset"] = offset
                traverse(self.session, room, True)
                self.assertEqual(self.memory.entry, (0,64,0,axis))
                self.assertGreater(room.view[axis],1)
                self.assertAlmostEqual(room.view["x" if axis=="z" else "z"], .5+offset, delta=.01)
                self.assertIn("inside", self.session.report.call_args.args[0])
                traverse(self.session, room, False)
                self.assertIsNone(self.memory.entry)
                self.assertLess(room.view[axis],0)
                self.assertIn("outside", self.session.report.call_args.args[0])
                room.use_door.assert_called_once()

    def test_manual_entry_then_exit_chooses_earlier_door_over_other_facing_player(self):
        room = Room(open_door=True)
        room.view["z"] = -.5
        self.memory.observe(room.read("near"))
        room.view.update(z=1.5, yaw=180)
        self.memory.observe(room.read("near"))
        self.assertEqual(self.memory.entry, (0,64,0,"z"))
        room.view.update(x=2.5, z=2.5)
        room.view["doors"].append(dict(room.door, x=2))
        room.tiles[5][7] = "d"
        traverse(self.session,room,False)
        self.assertLess(room.view["x"],1)
        self.assertLess(room.view["z"],0)
        room.use_door.assert_not_called()

    def test_no_invented_memory_and_world_change_resets_it(self):
        room = Room(open_door=True)
        room.view.update(x=2.5, z=-.5)
        self.memory.observe(room.read("near"))
        room.view.update(z=1.5)
        self.memory.observe(room.read("near"))
        self.assertIsNone(self.memory.entry)
        room.view.update(x=.5, z=-.8)
        self.memory.observe(room.read("near"))
        room.view.update(z=1.5)
        self.memory.observe(room.read("near"))
        self.assertIsNotNone(self.memory.entry)
        room.view["world"] += 1
        self.memory.observe(room.read("near"))
        self.assertIsNone(self.memory.entry)

    def test_lost_entry_never_switches_to_an_unrelated_door(self):
        room = Room(open_door=True)
        self.memory.observe(room.read("near"))
        room.view["z"] = 1.4
        self.memory.observe(room.read("near"))
        room.door["visible"] = False
        room.view["doors"].append(dict(room.door, x=2, visible=True))
        room.tiles[5][7] = "d"
        with self.assertRaisesRegex(Fault, "last door"):
            traverse(self.session,room,False)
        self.assertEqual(room.walks, [])

    def test_enter_uses_selected_door_even_when_another_is_straight_ahead(self):
        room = Room()
        room.view["doors"].append(dict(room.door, x=1))
        room.tiles[5][6] = "D"
        room.view["x"] = 1.5
        self.session.plan_target = ("house", (0,64,0))
        traverse(self.session, room, True)
        self.assertEqual(self.memory.entry, (0,64,0,"z"))
        room.use_door.assert_called_once_with(room.door)

    def test_enter_never_substitutes_a_different_door(self):
        for kind in ("house", "door"):
            for coords in ((1,64,0), (0,65,0), (0,64,1)):
                with self.subTest(kind=kind, coords=coords):
                    self.session.plan_target = (kind, coords)
                    room = Room()
                    with self.assertRaises(Fault):
                        traverse(self.session, room, True)
                    self.assertFalse(room.walks)
                    room.use_door.assert_not_called()

    def test_unsafe_or_invisible_entry_never_starts(self):
        for change in ("invisible","iron","obstacle","height","no roof","behind","ambiguous"):
            with self.subTest(change=change):
                room = Room()
                if change=="invisible":
                    room.door["visible"] = False
                if change=="iron":
                    room.door["wood"] = False
                if change=="obstacle":
                    room.tiles[6][5] = "#"
                if change=="height":
                    room.view["heights"][6][5] = 61
                if change=="no roof":
                    room.tiles[6][5] = "."
                if change=="behind":
                    room.view["yaw"] = 180
                if change=="ambiguous":
                    room.view["x"] = 1.5
                    room.tiles[5][7] = "D"
                    room.view["doors"].append(dict(room.door,x=2))
                with self.assertRaises(Fault):
                    traverse(self.session,room,True)
                room.use_door.assert_not_called()
                self.assertEqual(room.walks, [])

    def test_stair_from_path_under_eaves_and_exit_to_open_sky(self):
        room = Room()
        room.tiles[4][5] = "i"
        for row in range(4):
            room.view["heights"][row] = [62.9375]*11
        with self.assertRaises(Fault):
            traverse(self.session,room,True)
        room.view["steps"] = [dict(x=0,y=63,z=-1,facing="south")]
        traverse(self.session,room,True)
        traverse(self.session,room,False)
        self.assertLess(room.view["z"],-1)

    def test_door_does_not_open_or_disappears(self):
        for effect in (None, lambda _: room.view["doors"].clear()):
            room = Room()
            room.use_door.side_effect = effect
            with self.assertRaises(Fault):
                traverse(self.session,room,True)
            room.use_door.assert_called_once()
            self.assertLess(room.view["z"],0)
            self.session.report.assert_not_called()

    def test_already_in_open_doorway(self):
        room = Room(open_door=True)
        room.view.update(x=.57, z=.78)
        traverse(self.session,room,False)
        self.assertLess(room.view["z"],0)
        self.assertTrue(all(z < 0 for _,z in room.walks))
        room.use_door.assert_not_called()

    def test_obstruction_during_approach_prevents_opening(self):
        room = Room()
        walk = room.walk_to
        def blocked(x,z):
            walk(x,z)
            room.tiles[6][5] = "#"
            room.view["heights"][6][5] = None
        room.walk_to = blocked
        with self.assertRaises(Fault):
            traverse(self.session,room,True)
        room.use_door.assert_not_called()
        self.assertLess(room.view["z"],0)

    def test_stall_and_cancellation(self):
        room = Room()
        room.walk_to = Mock()
        with self.assertRaisesRegex(Fault,"move closer"):
            traverse(self.session, room, True)
        self.assertEqual(room.walk_to.call_count, 2)
        room.walk_to.reset_mock()
        self.session.check.side_effect = Cancelled("stop")
        with self.assertRaises(Cancelled):
            traverse(self.session, room, True)
        room.walk_to.assert_not_called()
        room.use_door.assert_not_called()
