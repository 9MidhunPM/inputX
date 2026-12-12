"""Exercise real site selection and mining with an observed, stationary landing."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import mining, mining_tools
from ix.alcove import prepare
from ix.desktop import Cancelled, Fault
from tests.test_mining import Hill
from tests.test_terrain import cell, scene


class Alcove(TestCase):
    def setUp(self):
        self.h = Hill()
        self.h.y = 64
        self.stair = mining.Staircase(self.h.world,[(-2,64,0),(-1,64,0),(0,64,0)],(1,0),"a"*64)
        self.s = Mock(memory=SimpleNamespace(mine=self.stair))
        self.original = deepcopy(self.stair)
        self.h.blocks = {(0,y,z): "stone" for y in range(64,67) for z in (1,2)}
        self.h.disturb = self.observe
        self.uses = 8
        self.update = lambda kind,v: None

    def observe(self, kind, v):
        v.update(save=self.stair.save, signals=dict(dimension="overworld", health=20),
                 survival=True, offhand="air", eye=65.62, reach=4.5, remaining=[self.uses]+[0]*35)
        if kind == "terrain":
            blank = scene(False)
            v.update({k:blank[k] for k in ("terrain","ceiling","heights")})
            for x in (-2,-1,0,1,2):
                cell(v,x,0)
            for z in (1,2):
                if all(self.h.inspect(0,y,z) == "air" for y in range(64,67)):
                    cell(v,0,z)
        if kind == "quarry":
            v["tunnel"] = [dict(dx=0,dz=1, **{
                key: 3 if value == -1 else value for key,value in v["quarry"][0].items()
                if key in {"near","far"}
            })]
        self.update(kind,v)

    def tearDown(self):
        self.assertFalse(self.h.moves)
        self.assertIs(self.s.memory.mine, self.stair)
        self.assertEqual(self.stair, self.original)

    def test_uses_only_side_cells_and_preserves_floor_route_and_heading(self):
        self.assertEqual(prepare(self.s,self.h), (0,64,2))
        self.assertEqual(self.h.broken, [(0,y,z) for z in (1,2) for y in (66,65,64)])
        self.assertEqual(self.h.inspect(0,63,1), "dirt")
        before = self.h.aims.copy()
        self.assertEqual(prepare(self.s,self.h), (0,64,2))
        self.assertEqual(self.h.aims, before)

    def test_existing_site_never_opens_a_second_cell(self):
        self.h.air.update((0,y,1) for y in range(64,67))
        self.assertEqual(prepare(self.s,self.h), (0,64,1))
        self.assertFalse(self.h.aims)
        self.assertFalse(self.h.broken)

    def test_faults_and_cancellation_never_authorize_an_excavation(self):
        for error in (Fault("unknown floor"), Cancelled("stop")):
            with patch.object(mining_tools,"_site",side_effect=error):
                with self.assertRaises(type(error)):
                    prepare(self.s,self.h)
        self.assertFalse(self.h.aims)
        self.assertFalse(self.h.broken)

    def test_rejects_forward_backward_missing_floor_and_invalid_level(self):
        for dx,dz,dy in ((1,0,2),(-1,0,2),(0,1,-1)):
            def change(kind,v):
                if kind == "quarry":
                    v["tunnel"] = [dict(dx=dx,dz=dz,near=dy,far=dy)]
            self.update = change
            with self.assertRaises(Fault):
                prepare(self.s,self.h)
        self.assertFalse(self.h.aims)
        self.assertFalse(self.h.broken)

    def test_follows_protected_columns_around_a_bend(self):
        # The first leg passes through the second proposed workstation cell.
        path = [(0,64,2),(-1,64,2),(-2,64,2),(-2,64,1),*self.stair.path]
        self.original.path = self.stair.path = path
        with self.assertRaisesRegex(Fault, "No safe spot"):
            prepare(self.s,self.h)
        self.assertFalse(self.h.aims)
        self.assertFalse(self.h.broken)

    def test_damage_or_missing_support_while_aiming_stops_before_cut(self):
        for condition in ("damage","support"):
            def change(kind,v):
                if kind == "quarry" and self.h.aims:
                    if condition == "damage":
                        v["signals"]["health"] = 15
                    else:
                        v["tunnel"] = []
            self.h.aims.clear()
            self.update = change
            with self.assertRaises(Fault):
                prepare(self.s,self.h)
            self.assertTrue(self.h.aims)
            self.assertFalse(self.h.broken)

    def test_stops_on_ore_tool_change_or_low_durability_before_cut(self):
        for name in ("iron_ore", "diamond_ore", "oak_log", "crafting_table", "stone"):
            self.h.blocks[0,66,1] = name
            self.uses = 7 if name=="stone" else 50
            with self.assertRaises(Fault):
                prepare(self.s,self.h)
        self.uses = 50
        observed = []
        def stale(kind,v):
            if kind == "block":
                observed.append(v["tick"])
                if len(observed) == 2:
                    v["remaining"][0] = 1
        with patch.object(self.h, "break_block", side_effect=AssertionError("wrong tool")):
            self.update = stale
            with self.assertRaises(Fault):
                prepare(self.s,self.h)
        self.assertEqual(len(observed), 2)
        self.assertFalse(self.h.broken)

    def test_interruption_after_first_cut_does_not_advance_or_place(self):
        def stop(kind,v):
            if self.h.broken:
                raise Cancelled("stop")
        self.update = stop
        with self.assertRaises(Cancelled):
            prepare(self.s,self.h)
        self.assertEqual(self.h.broken, [(0,66,1)])

    def test_fresh_site_required_after_clearing(self):
        def blocked(kind,v):
            if kind == "terrain" and self.h.broken:
                cell(v,0,2,None)
        self.update = blocked
        with self.assertRaises(Fault):
            prepare(self.s,self.h)
        self.assertEqual(len(self.h.broken),6)
