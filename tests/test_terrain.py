"""Pure geometry and stale-route regression checks for the local planner."""
from copy import deepcopy
import math
import unittest

from ix.desktop import Fault
from ix.terrain import Segment, plan, validate


def scene(open_field=True, cx=0, cz=0):
    return dict(world=4, tick=1, x=cx+.5, y=64., z=cz+.5, x0=cx-10, z0=cz-10,
                flying=False, grounded=True, steps=[],
                terrain=[("." if open_field else "#")*21 for _ in range(21)],
                heights=[[64. if open_field else None]*21 for _ in range(21)],
                ceiling=[[68. if open_field else None]*21 for _ in range(21)])


def cell(v, x, z, height=64., top=None, tile="."):
    col, row = x-v["x0"], z-v["z0"]
    line = v["terrain"][row]
    v["terrain"][row] = line[:col] + ("#" if height is None else tile) + line[col+1:]
    v["heights"][row][col] = height
    v["ceiling"][row][col] = height+4 if height is not None and top is None else top


def corridor(*heights):
    v = scene(False)
    for x, h in enumerate(heights):
        cell(v,x,0,h)
    return v


class Terrain(unittest.TestCase):
    def test_spruce_inner_skirt_does_not_require_a_path_under_the_leaves(self):
        v = scene()
        for dz in (-1,0,1):
            for dx in (-1,0,1):
                cell(v,7+dx,dz,None)
        v["focus"] = dict(visible=True, id="spruce_log", x=7,y=64,z=0,aim=68.5)
        path = plan(v,7.5,.5,3.25,target_y=64.)
        self.assertEqual(path,[Segment(4.5,.5,64.,"walk")])
        self.assert_valid_route(v,path)

    def test_dry_shore_after_ice_and_multitick_camera_turn(self):
        from ix.terrain import ice_coast
        v = scene()
        v["slippery"] = ["."*10+"i"*11]*21
        for z in range(-3,4):
            cell(v,-3,z,65)
        v.update(x=.79, tick=10)
        before = dict(v,x=.82,tick=4)
        self.assertLess(ice_coast(before,v,-1.,0.),.2)
        self.assertEqual(ice_coast(v,dict(v,x=.16),-1.,0.,.14),math.inf)
        self.assertIsNone(ice_coast(v,dict(v,x=-.2),-1.,0.,.08))

    def test_small_landing_drift_does_not_trigger_a_reverse_tap(self):
        v = corridor(64,65,65,65)
        v["z"] = .362
        path = plan(v,3.5,.5,0)
        self.assertEqual(path[0].kind, "jump")
        self.assert_valid_route(v,path)

    def assert_valid_route(self, view, path):
        """Check each generated segment at its proposed takeoff and landing."""
        live = deepcopy(view)
        for s in path:
            start = live.copy()
            self.assertTrue(validate(live,start,s), s)
            live.update(x=s.x, y=s.y, z=s.z, tick=live["tick"]+1)
            self.assertTrue(validate(live,start,s), s)

    def test_level_field_merges_steps_and_stops_on_same_floor(self):
        v = scene()
        cell(v,3,0,63.9375)
        self.assertEqual(plan(v,2.5,.5,2.7,target_y=64), [])
        with self.assertRaises(Fault):
            plan(v,2.5,.5,2.7,target_y=67)
        route = plan(v,8.5,.5,2.7,target_y=64)
        self.assertEqual(route,[Segment(6.5,.5,64.,"walk")])
        self.assert_valid_route(v,route)
        self.assertEqual(plan(v,7.5,4.5,0), [Segment(7.5,4.5,64.,"walk")])

    def test_ice_needs_width_and_disallows_vertical_transitions(self):
        v = scene()
        v["slippery"] = ["i"*21]*21
        self.assertEqual(plan(v,6.5,.5,0),[Segment(6.5,.5,64.,"walk")])
        self.assertEqual(plan(v,10.5,.5,0),[Segment(9.5,.5,64.,"walk")])
        for h in (65,63,64.5,63.5):
            with self.subTest(height=h):
                cell(v,3,0,h)
                with self.assertRaises(Fault):
                    plan(v,3.5,.5,0)
        narrow = corridor(64,64,64,64,64)
        narrow["slippery"] = ["."*21]*21
        narrow["slippery"][10] = "."*10+"i"*5+"."*6
        with self.assertRaises(Fault):
            plan(narrow,3.5,.5,0)

    def test_unsafe_ice_landing_and_malformed_friction_maps(self):
        v = corridor(64,65,65)
        v["slippery"] = ["."*21]*21
        v["slippery"][10] = "."*12+"i"+"."*8
        with self.assertRaises(Fault):
            plan(v,1.5,.5,0)
        for invalid in ([],None,["i"*20]*21,["?"*21]*21):
            with self.assertRaises(Fault):
                plan(dict(v,slippery=invalid),1.5,.5,0)

    def test_snow_collision_height_is_not_rounded_to_whole_blocks(self):
        v = corridor(64,64.125,64.25,64.625,64.875)
        path = plan(v,4.5,.5,.30,target_y=64.875)
        self.assertEqual([s.kind for s in path], ["walk","walk","step","step"])
        self.assert_valid_route(v,path)

    def test_cannot_claim_arrival_through_wall_or_cut_diagonal_corner(self):
        v = scene()
        cell(v,1,0,None)
        cells = plan(v,2.5,.5,2.7)
        self.assertTrue(cells)
        self.assertEqual(cells, plan(v,2.5,.5,2.7))
        route = plan(v,1.5,1.5,0)
        self.assertEqual(len(route),2)
        self.assert_valid_route(v,route)
        cell(v,0,1,None)
        self.assertFalse(validate(v,v,Segment(1.5,1.5,64.,"walk")))

    def test_visible_low_trunk_can_be_approached_outside_a_blocked_canopy(self):
        v = scene()
        for x in range(5,10):
            for z in range(-2,3):
                cell(v,x,z,None)
        v["focus"] = dict(visible=True, id="oak_log", x=7,y=64,z=0,aim=64.75)
        path = plan(v,7.5,.5,5.25,target_y=64.)
        self.assertEqual(path,[Segment(2.5,.5,64.,"walk")])
        self.assert_valid_route(v,path)
        for change in (dict(visible=False),dict(id="chest"),dict(x=8),dict(aim=65.5)):
            with self.subTest(change=change), self.assertRaises(Fault):
                plan(dict(v,focus={**v["focus"],**change}),7.5,.5,5.25,target_y=64.)

    def test_detour_first_moves_backwards_out_of_cul_de_sac(self):
        v = scene()
        for z in (-1,0,1):
            cell(v,1,z,None)
        for x in (0,-1):
            for z in (-1,1):
                cell(v,x,z,None)
        route = plan(v,7.5,.5,1)
        self.assertLess(route[0].x, v["x"])
        self.assert_valid_route(v,route)
        self.assertEqual(route, plan(v,7.5,.5,1))

    def test_distant_target_replans_in_moving_grid(self):
        v = scene(cx=-45,cz=-27)
        for _ in range(7):
            route = plan(v,7.5,1.5,2.7)
            if not route:
                break
            self.assert_valid_route(v,route)
            self.assertLessEqual(max(abs(route[-1].x-v["x"]),abs(route[-1].z-v["z"])),10)
            v = scene(cx=math.floor(route[-1].x),cz=math.floor(route[-1].z))
        self.assertLessEqual(math.hypot(v["x"]-7.5,v["z"]-1.5),2.7)

    def test_jump_takes_off_from_center_and_tracks_airborne_motion(self):
        v = corridor(64,65,65,65)
        v["z"] = .31
        route = plan(v,3.5,.5,0)
        self.assertEqual([s.kind for s in route],["walk","jump","walk"])
        self.assertEqual(route[0],Segment(.5,.5,64,"walk"))
        self.assert_valid_route(v,route)
        self.assertFalse(validate(v,v,route[1]))
        start = dict(v,z=.5)
        airborne = dict(start,x=1.12,y=65.25,grounded=False)
        self.assertTrue(validate(airborne,start,route[1]))
        self.assertFalse(validate(dict(airborne,y=67),start,route[1]))
        self.assertFalse(validate(dict(airborne,z=.85),start,route[1]))
        self.assertFalse(validate(dict(airborne,flying=True),start,route[1]))

    def test_jump_rejects_low_ceilings_unsupported_landings_and_cliffs(self):
        for i in (0,1,2):
            v = corridor(64,65,65)
            route = plan(v,1.5,.5,0)
            self.assertEqual(route[0].kind,"jump")
            v["ceiling"][10][10+i] = 67.
            with self.assertRaises(Fault):
                plan(v,1.5,.5,0)
            self.assertFalse(validate(v,v,route[0]))
        for values in ((64,65,None),(64,65,62),(64,66,66),(64,None,64),(64,62,62)):
            with self.subTest(values=values), self.assertRaises(Fault):
                plan(corridor(*values),1.5,.5,0)

    def test_drop_landing_can_change_in_flight(self):
        v = corridor(64,63,63)
        route = plan(v,1.5,.5,0)
        self.assertEqual(route,[Segment(1.5,.5,63,"drop")])
        after = deepcopy(v)
        after.update(x=1.32,y=63.8,grounded=False)
        self.assertTrue(validate(after,v,route[0]))
        cell(after,2,0,None)
        self.assertFalse(validate(after,v,route[0]))
        self.assertFalse(validate(dict(v,world=5),v,route[0]))
        self.assertFalse(validate(dict(v,tick=0),v,route[0]))

    def test_vertical_horizon_replans_from_the_highest_observed_stair(self):
        v = corridor(64,65,66,67,68)
        v["steps"] = [dict(x=i,y=63+i,z=0,facing="east") for i in range(1,5)]
        route = plan(v,6.5,.5,1,target_y=70)
        self.assertEqual(route[-1],Segment(4.5,.5,68,"step"))
        self.assert_valid_route(v,route)

    def test_offset_realign_before_moving_around_a_corner(self):
        v = scene()
        v.update(x=.19,z=.69)
        cell(v,0,1,None)
        route = plan(v,2.5,2.5,0)
        self.assert_valid_route(v,route)
        self.assertGreater(len(route),1)

    def test_stairs_slabs_and_path(self):
        v = corridor(64,63.9375,65,65,65.5,66)
        v["steps"] = [dict(x=2,y=64,z=0,facing="east")]
        route = plan(v,5.5,.5,0)
        self.assertEqual([s.kind for s in route],["walk","step","step","step","step"])
        self.assert_valid_route(v, route)
        v["steps"][0]["facing"] = "west"
        with self.assertRaises(Fault):
            plan(v,5.5,.5,0)

    def test_recover_from_coast_over_edge_before_descending(self):
        v = scene()
        v.update(x=.70,z=.716)
        for z in range(1, 11):
            for x in range(-10,11):
                cell(v,x,z,63)
        first = plan(v,.5,4.5,.5,target_y=63)[0]
        self.assertEqual(first, Segment(.5,.5,64,"walk"))
        self.assertTrue(validate(v,v,first))
        for bottom in [61,None]:
            cell(v,0,1,bottom)
            self.assertFalse(validate(v,v,first))

    def test_live_grid_shift_and_new_block_in_footprint(self):
        v = scene()
        walk = plan(v,8.5,3.5,0)[0]
        later = scene(cx=4,cz=1)
        later.update(x=4.5,z=2.0,tick=10)
        self.assertTrue(validate(later,v,walk))
        cell(later,5,1,None)
        self.assertFalse(validate(later,v,walk))

    def test_lost_footing_and_sealed_room_fail_closed(self):
        for v in (dict(scene(),grounded=False),dict(scene(),flying=True),corridor(64)):
            with self.assertRaises(Fault):
                plan(v,20.5,.5,2.7)
