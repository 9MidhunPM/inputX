"""Offline excavation, landing and cancellation tests. No live game or inventory."""
import math
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from ix.desktop import Cancelled, Fault
from ix.mining import Staircase, _choose, _cut, mine, surface
from ix.terrain import validate
from tests.test_terrain import cell, scene


class Hill:
    """Two levels of soil above stone. Movement still uses real route geometry."""

    def __init__(self):
        self.tick = 1
        self.world = 3
        self.y, self.z = 64,0
        self.air = set()
        self.blocks = {}
        self.aims = []
        self.target = None
        self.pickup = self.pick = True
        self.held = 0
        self.cobble = 0
        self.drops = []
        self.broken = []
        self.moves = []
        self.disturb = lambda query, view: None

    def inspect(self,x,y,z):
        if (x,y,z) in self.air:
            return "air"
        if (x,y,z) in self.blocks:
            return self.blocks[x,y,z]
        if y >= 64:
            return "air"
        return "dirt" if y > 61 else "stone"

    def read(self, query):
        self.tick += 1
        v = scene(False,cz=self.z)
        v.update(world=self.world,tick=self.tick,y=self.y,yaw=0.,signals=dict(dimension="overworld"),
                 items=["wooden_pickaxe" if self.pick else "air","cobblestone" if self.cobble else "air"]+
                 ["air"]*34, counts=[int(self.pick),self.cobble]+[0]*34,selected=self.held)
        if query == "terrain":
            for z in range(self.z-10,self.z+11):
                y = self.y
                while self.inspect(0,y,z) != "air":
                    y += 1
                while self.inspect(0,y-1,z) == "air":
                    y -= 1
                cell(v,0,z,y)
        if query == "quarry":
            option = dict(dx=0,dz=1,entry=True)
            for i, name in enumerate(("near","far"),1):
                option[name] = next((dy for dy in range(2,-2,-1)
                                     if self.inspect(0,self.y+dy,self.z+i) != "air"),3)
            v["quarry"] = [option]
        if query == "block":
            x,y,z = self.target
            v.update(hit=dict(x=x,y=y,z=z,id=self.inspect(x,y,z)),safeBreak=True)
        self.disturb(query,v)
        return v

    def face(self,*p):
        self.aims.append(p)
        self.target = tuple(map(math.floor,p))

    def equip(self,item):
        assert item == "wooden_pickaxe" and self.pick
        self.held = 0

    def select(self,index):
        self.held = index

    def break_block(self,hit):
        x,y,z = self.target
        assert hit["id"] == self.inspect(x,y,z)
        assert z in (self.z+1,self.z+2) and y >= self.y-1 and x == 0
        if hit["id"] == "stone":
            assert self.held == 0
            self.drops.append(z)
        self.air.add(self.target)
        self.broken.append(self.target)

    def move(self,session,bridge,sample,start,segment):
        assert validate(start,start,segment)
        self.y,self.z = segment.y,int(segment.z-.5)
        self.moves.append(segment.kind)
        if self.pickup:
            self.cobble += self.drops.count(self.z)
            self.drops = [z for z in self.drops if z != self.z]
        end = sample()
        assert validate(end,start,segment)
        return end


class Mining(TestCase):
    def setUp(self):
        self.s = Mock(memory=SimpleNamespace())
        self.h = Hill()
        self.move = self.enterContext(patch("ix.mining._move",side_effect=self.h.move))

    def test_dig_collect_and_retrace_only_the_recorded_landings(self):
        mine(self.s,self.h)
        self.assertEqual((self.h.y,self.h.z,self.h.cobble),(62,4,0))
        mine(self.s,self.h,12)
        self.assertGreaterEqual(self.h.cobble,12)
        self.assertEqual(self.h.cobble,len(self.h.broken)-sum(y>=62 for _,y,_ in self.h.broken))
        before = self.h.broken.copy()
        surface(self.s,self.h)
        self.assertEqual((self.h.y,self.h.z),(64,0))
        self.assertEqual(self.h.broken,before)
        self.assertEqual(self.h.moves.count("jump"),self.h.moves.count("drop"))
        self.assertIsNone(self.s.memory.mine)

    def test_no_work_if_already_satisfied_and_no_underfoot_digging(self):
        self.h.cobble = 12
        mine(self.s,self.h,12)
        self.assertFalse(self.h.broken)
        self.assertFalse(self.h.moves)
        self.h.pick = False
        with self.assertRaisesRegex(Fault,"pickaxe"):
            mine(self.s,self.h,13)
        for value in (0,-1,17,True,3.5,"12"):
            with self.assertRaises(Fault):
                mine(self.s,self.h,value)
        self.assertFalse(self.h.broken)

    def test_hand_digging_stops_at_rock_and_preserves_the_way_back(self):
        self.h.pick = False
        mine(self.s, self.h)
        self.assertEqual((self.h.y, self.h.z), (62, 4))
        self.assertTrue(self.h.broken)
        with self.assertRaisesRegex(Fault, "pickaxe"):
            mine(self.s, self.h)
        self.assertTrue(all(y >= 62 for x,y,z in self.h.broken))
        surface(self.s, self.h)
        self.assertEqual((self.h.y, self.h.z), (64, 0))

    def test_rock_at_the_start_is_left_alone_without_a_pickaxe(self):
        self.h.pick = False
        self.h.blocks[0,63,1] = "stone"
        with self.assertRaisesRegex(Fault, "pickaxe"):
            mine(self.s, self.h)
        self.assertFalse(self.h.broken)
        self.assertFalse(self.h.moves)

    def test_pickup_must_be_observed_not_inferred_from_blocks(self):
        self.h.pickup = False
        with self.assertRaisesRegex(Fault,"drops"):
            mine(self.s,self.h,12)
        self.assertTrue(self.h.drops)
        self.s.report.assert_not_called()

    def test_you_can_recover_after_cancellation_between_the_two_cells(self):
        def interrupt(*args):
            if self.h.z == 1:
                raise Cancelled("Stopped")
            return self.h.move(*args)
        self.move.side_effect = interrupt
        with self.assertRaises(Cancelled):
            mine(self.s,self.h)
        self.assertEqual(self.h.z,1)
        self.move.side_effect = self.h.move
        surface(self.s,self.h)
        self.assertEqual((self.h.y,self.h.z),(64,0))

    def test_no_entry_if_return_jump_would_be_unsafe(self):
        state = self.h.read("terrain")
        cell(state,0,-1,None)
        with self.assertRaisesRegex(Fault,"clear blocks"):
            _choose(self.h.read("quarry"),state)

    def test_far_leaf_litter_needs_a_ray_inside_its_thin_footprint(self):
        stair = Staircase(self.h.world,[(0,64,0)],(0,1))
        self.h.air.add((0,63,1))  # The first landing cell is already clear.
        target = (0,64,2)
        self.h.blocks[target] = "leaf_litter"
        def ray(query,view):
            if query != "block":
                return
            x,y,z = self.h.aims[-1]
            if y > 64.0625:
                view.update(hit=None,safeBreak=False)
            elif x <= .5 or z >= 2.5:
                # The ray hits the soil below an uncovered part of the tile.
                view["hit"] = dict(x=0,y=63,z=2,id="dirt")
        self.h.disturb = ray
        self.assertFalse(_cut(self.s,self.h,stair,target))
        self.assertEqual(self.h.aims[0],(.5,64.5,2.5))
        self.assertEqual(self.h.broken,[target])
        self.assertEqual(self.h.inspect(0,63,2),"dirt")
        self.assertFalse(self.h.moves)

    def test_missed_solid_block_never_breaks_a_matching_neighbor(self):
        stair = Staircase(self.h.world,[(0,64,0)],(0,1))
        self.h.air.add((0,63,1))
        for y in (63,64):
            with self.subTest(y=y):
                target = (0,y,2)
                self.h.blocks[target] = "dirt"
                self.h.aims.clear()
                def miss(query,view):
                    if query == "block":
                        view["hit"] = dict(x=0,y=y,z=3,id="dirt")
                self.h.disturb = miss
                with self.assertRaisesRegex(Fault,"safely remove"):
                    _cut(self.s,self.h,stair,target)
                self.assertLessEqual(len(self.h.aims), 1 if y == 63 else 6)
                self.assertFalse(self.h.broken)
                self.assertFalse(self.h.moves)

    def test_quarry_must_still_be_clear_after_the_low_aim_correction(self):
        stair = Staircase(self.h.world,[(0,64,0)],(0,1))
        self.h.air.add((0,63,1))
        target = (0,64,2)
        self.h.blocks[target] = "leaf_litter"
        def obstruct(query,view):
            if query == "block" and len(self.h.aims) == 1:
                view["hit"] = None
            if query == "quarry":
                view["quarry"] = []
        self.h.disturb = obstruct
        with self.assertRaisesRegex(Fault,"opening changed"):
            _cut(self.s,self.h,stair,target)
        self.assertEqual(len(self.h.aims),2)
        self.assertFalse(self.h.broken)

    def test_revalidate_block_and_terrain_after_aiming(self):
        for reason in ("target","hazard","quarry","world","stale"):
            self.s.memory = SimpleNamespace()
            samples = []
            def disturb(query,v):
                if query == "quarry" and reason == "quarry" and samples:
                    v["quarry"] = []
                if query == "block":
                    samples.append(v["tick"])
                    if len(samples) == 2:
                        if reason == "target":
                            v["hit"]["x"] += 1
                        if reason == "hazard":
                            v["safeBreak"] = False
                        if reason == "world":
                            v["world"] += 1
                        if reason == "stale":
                            v["tick"] = samples[0]
            self.h.disturb = disturb
            with self.subTest(reason=reason),self.assertRaises(Fault):
                mine(self.s,self.h)
            self.assertFalse(self.h.broken)
            self.assertFalse(self.h.moves)

    def test_changed_return_route_aborts_without_mining(self):
        mine(self.s,self.h)
        before = self.h.broken.copy()
        self.h.disturb = lambda query,v: cell(v,0,3,None) if query == "terrain" else None
        with self.assertRaisesRegex(Fault,"blocked"):
            surface(self.s,self.h)
        self.assertEqual(self.h.broken,before)
        self.assertIsNotNone(self.s.memory.mine)

    def test_world_change_or_missing_record_never_guesses_a_surface(self):
        with self.assertRaises(Fault):
            surface(self.s,self.h)
        mine(self.s,self.h)
        self.h.world += 1
        with self.assertRaisesRegex(Fault,"same Overworld"):
            surface(self.s,self.h)
        self.assertEqual(self.h.moves.count("jump"),0)

    def test_rearm_restores_geometry_only_for_the_same_private_save(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("ix.mining._MINES", directory))
        self.h.disturb = lambda query,v: v.update(save="1"*64)
        mine(self.s,self.h)
        record, = directory.iterdir()
        self.assertEqual(record.stat().st_mode & 0o777,0o600)
        self.s.memory = SimpleNamespace()
        self.h.world += 1
        self.h.disturb = lambda query,v: v.update(save="2"*64)
        with self.assertRaises(Fault):
            surface(self.s,self.h)
        self.h.disturb = lambda query,v: v.update(save="1"*64)
        surface(self.s,self.h)
        self.assertFalse(record.exists())
        self.assertEqual(self.h.z,0)

    def test_first_cut_interruption_keeps_the_original_heading_on_rearm(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("ix.mining._MINES", directory))
        def interrupt(query, view):
            view["save"] = "1"*64
            if self.h.broken and query == "quarry":
                raise Cancelled("Stop")
        self.h.disturb = interrupt
        with self.assertRaises(Cancelled):
            mine(self.s,self.h)
        self.assertEqual(self.h.broken,[(0,63,1)])
        self.s.memory = SimpleNamespace()
        self.h.world += 1
        self.h.disturb = lambda query,v: v.update(save="1"*64)
        with patch("ix.mining._choose",side_effect=AssertionError("changed heading")):
            mine(self.s,self.h)
        self.assertEqual((self.h.y,self.h.z),(62,4))
        surface(self.s,self.h)
        self.assertFalse(list(directory.iterdir()))

    def test_corrupt_geometry_stops_before_input(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("ix.mining._MINES", directory))
        self.h.disturb = lambda query,v: v.update(save="1"*64)
        record = directory / ("1"*64 + "-overworld.json")
        for data in ("{}", "[0,64,0,1,1,3]", "[0,64,0,1,0,900]", "[0,64,0,1,0,true]"):
            record.write_text(data)
            with self.assertRaises(Fault):
                surface(self.s,self.h)
        self.assertFalse(self.h.moves)
