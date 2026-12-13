"""Exercise corners in a voxel world, including the saved five-landing case."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import dig_route, mining
from ix.desktop import Cancelled, Fault
from ix.terrain import validate
from tests.test_terrain import scene, cell

SOUTH = (0, 1)
EAST = (1, 0)
NORTH = (0, -1)
WEST = (-1, 0)


class Rock:
    """Two-dimensional movement in a solid hill with a narrow existing staircase."""
    save = "c"*64

    def __init__(self, depth):
        self.world, self.tick = 2, 0
        self.air = set()
        self.moves, self.broken = [], []
        self.pos = (0, 64-depth, 2*depth)
        self.aim = None
        self.options = lambda: (NORTH, SOUTH, EAST, WEST)
        self.change = lambda view: None
        self.tunnels = True
        self.clear(0,64,-1)
        for z in range(2*depth+1):
            self.clear(0,64-(z+1)//2,z)

    def clear(self, x, y, z, height=4):
        self.air.update((x,y+i,z) for i in range(height))

    def inspect(self, *point):
        return "air" if point in self.air else "stone"

    def _column(self, v, a, c):
        y = self.pos[1]
        k = next((h for h in range(y,y+6) if (a,h,c) in self.air), None)
        if k is None:
            return
        while (a,k-1,c) in self.air:
            k -= 1
        top = k
        while (a,top,c) in self.air:
            top += 1
        cell(v,a,c,k,top,"i")

    def read(self, kind):
        self.tick += 1
        x,y,z = self.pos
        v = scene(False,cx=x,cz=z)
        v.update(x=x+.5,y=y,z=z+.5,eye=y+1.62,yaw=0.,world=self.world,save=self.save,tick=self.tick,
                 selected=0, signals=dict(dimension="overworld"), items=["iron_pickaxe"]+["air"]*35,
                 counts=[1]+[0]*35, remaining=[501]+[0]*35, silkTouch=[False]*36)
        if kind == "terrain":
            for a,c in {(i,k) for i,_,k in self.air if abs(i-x)<=10 and abs(k-z)<=10}:
                self._column(v,a,c)
        elif kind == "quarry":
            if not self.tunnels:
                v.pop("remaining")
                v.pop("silkTouch")
            for field, bottom in (("quarry",-1), ("tunnel",0)):
                if not self.tunnels and field == "tunnel":
                    continue
                v[field] = []
                for dx,dz in self.options():
                    if any((x+dx*i,y+bottom-1,z+dz*i) in self.air for i in (1,2)):
                        continue
                    entry = True
                    item = dict(dx=dx,dz=dz)
                    for i,key in ((1,"near"), (2,"far")):
                        item[key] = next((h for h in range(2,bottom-1,-1)
                                          if (x+dx*i,y+h,z+dz*i) not in self.air), 3)
                        entry = entry and item[key] == -1
                    if field == "quarry":
                        item["entry"] = entry
                    v[field].append(item)
        elif kind == "block":
            a,b,c = self.aim
            v.update(hit=dict(x=a,y=b,z=c,id=self.inspect(a,b,c)), safeBreak=True)
        else:
            raise AssertionError(kind)
        self.change(v)
        return v

    def face(self,*position):
        self.aim = tuple(map(math.floor, position))

    def break_block(self, hit):
        point = hit["x"],hit["y"],hit["z"]
        assert self.aim == point and self.inspect(*point) == "stone"
        assert point[::2] != self.pos[::2]
        self.air.add(point)
        self.broken.append(point)

    def move(self, session, bridge, sample, start, segment):
        assert validate(start,start,segment), segment
        self.pos = math.floor(segment.x),segment.y,math.floor(segment.z)
        self.moves.append(segment.kind)
        return sample()


class Turning(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(mining, "_MINES", directory))
        self.file = directory / (Rock.save+"-overworld.json")
        self.file.write_text("[0,64,0,0,1,5]")
        self.rock = Rock(5)
        self.session = Mock(memory=SimpleNamespace())
        self.move = self.enterContext(patch.object(mining, "_move", side_effect=self.rock.move))

    def restart(self):
        self.session.memory = SimpleNamespace()
        self.rock.world += 1

    def step(self, target=-54):
        state, = mining.travel(self.session, self.rock, target, limit=1)
        return state

    def go_back(self):
        before = self.rock.broken.copy()
        self.restart()
        mining.surface(self.session,self.rock)
        self.assertEqual(self.rock.pos,(0,64,0))
        self.assertEqual(self.rock.broken,before)
        self.assertFalse(self.file.exists())

    def test_continue_existing_straight_record_when_gravel_is_supported(self):
        self.step()
        self.assertEqual(self.rock.pos, (0,58,12))
        self.assertEqual(json.loads(self.file.read_text()),[0,64,0,0,1,6])
        self.go_back()

    def test_inside_corner_with_return_space_needs_no_level_excavation(self):
        self.rock.options = lambda: (EAST, NORTH)
        self.rock.clear(-1,59,10,height=3)
        self.step()
        self.assertEqual(self.rock.pos, (2,58,10))
        self.assertEqual(self.rock.moves, ["drop","walk"])
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSE")
        self.go_back()

    def test_tight_corner_makes_its_own_level_landing(self):
        self.rock.options = lambda: (EAST, NORTH)
        self.step()
        self.assertEqual(self.rock.pos, (4,58,10))
        self.assertEqual(self.rock.moves, ["walk","walk","drop","walk"])
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSeE")
        self.assertTrue(all(x>0 for x,_,_ in self.rock.broken))
        self.assertNotIn((1,58,10), self.rock.broken)
        self.restart()
        self.step()
        self.assertEqual(self.rock.pos, (6,57,10))
        self.go_back()

    def test_legacy_companion_can_build_a_side_landing_without_digging_its_floor(self):
        self.rock.options = lambda: (WEST,)
        self.rock.tunnels = False
        mining.mine(self.session, self.rock)
        self.assertEqual(self.rock.pos,(-4,58,10))
        self.assertNotIn((-2,58,10),self.rock.broken)
        self.go_back()

    def test_second_corner_in_a_one_block_wide_mine_then_unwind_both_turns(self):
        def directions():
            if self.rock.pos == (0,59,10):
                return WEST, NORTH
            if self.rock.pos == (-2,59,10):
                return NORTH, SOUTH, EAST
            return SOUTH, NORTH
        self.rock.options = directions
        self.step()
        self.assertEqual(self.rock.moves, ["walk"]*4+["drop", "walk"])
        self.assertEqual(self.rock.pos, (-2,58,14))
        self.assertEqual(len(self.rock.broken), 20)
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSwsS")
        self.restart()
        route = mining.current_route(self.session, self.rock.read("terrain"))
        self.assertEqual(route.detours, 2)
        self.assertEqual(dig_route.tunnels(route), 0)
        self.go_back()

    def test_restart_between_the_two_turns_remembers_the_way_out(self):
        def directions():
            return (WEST,) if self.rock.pos == (0,59,10) else (SOUTH,)
        self.rock.options = directions
        def stop_at_corner(view):
            if self.rock.pos == (-2,59,10) and "quarry" in view:
                raise Cancelled("stop")
        self.rock.change = stop_at_corner
        with self.assertRaises(Cancelled):
            self.step()
        self.assertEqual(self.rock.pos,(-2,59,10))
        self.assertEqual(json.loads(self.file.read_text())["legs"],"SSSSSw")
        self.rock.change = lambda view: None
        self.restart()
        self.step()
        self.assertEqual(self.rock.pos,(-2,58,14))
        self.go_back()

    def test_detour_around_a_two_block_obstruction_and_retrace(self):
        # Live layout: direct south blocked, then west blocked after one strip.
        self.rock.options = lambda: (WEST,) if self.rock.pos[0] == 0 else (NORTH, SOUTH)
        self.step()
        self.assertEqual(self.rock.pos, (-2,58,14))
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSwsS")
        self.go_back()

    def test_second_turn_can_be_flat_without_being_a_place_to_descend(self):
        # At the end of a side passage only the route home supports a
        # descent. The next two cells have a floor but no floor below it.
        self.rock.options = lambda: (WEST,) if self.rock.pos[0] == 0 else (EAST, SOUTH)
        for z in (11, 12):
            self.rock.air.add((-2, 57, z))
        self.step()
        self.assertEqual(self.rock.pos, (-2, 58, 14))
        self.assertEqual(self.rock.moves, ["walk"]*4 + ["drop", "walk"])
        self.assertFalse({(-2, 58, 11), (-2, 58, 12)}.intersection(self.rock.broken))
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSwsS")
        self.go_back()

    def test_detour_never_opens_a_third_strip(self):
        def options():
            x, y, z = self.rock.pos
            return (SOUTH,) if x and z == 10 else (WEST,)
        self.rock.options = options
        with self.assertRaisesRegex(Fault,"jump back"):
            self.step()
        self.assertEqual(self.rock.pos,(-2,59,12))
        self.assertEqual(len(self.rock.broken),12)
        self.go_back()

    def test_diamond_search_follows_a_level_floor_then_resumes_descent(self):
        # First turn west and back south. Keep going south past the second
        # turn until the new observation confirms a lower floor.
        self.rock.options = lambda: (WEST,) if self.rock.pos[0] == 0 else (SOUTH,)
        for z in (11, 12, 13, 14):
            self.rock.air.add((-2, 57, z))
        self.step()
        self.assertEqual(self.rock.pos, (-2,58,16))
        self.assertEqual(self.rock.moves, ["walk"] * 6 + ["drop", "walk"])
        record = json.loads(self.file.read_text())
        self.assertEqual((record["v"],record["legs"]), (3,"SSSSSwssS"))
        self.restart()
        stair = mining.current_route(self.session, self.rock.read("terrain"))
        self.assertEqual(dig_route.flat_run(stair.path), 0)
        self.assertEqual(dig_route.tunnels(stair), 0)
        self.go_back()

    def test_level_search_budget_survives_restart_and_never_undermines_floor(self):
        self.rock.options = lambda: (SOUTH,)
        self.rock.change = lambda v: v.update(quarry=[]) if "quarry" in v else None
        with self.assertRaisesRegex(Fault, "16 blocks"):
            self.step()
        self.assertEqual(self.rock.moves, ["walk"] * 16)
        self.assertTrue(all(y >= 59 for _,y,_ in self.rock.broken))
        record = json.loads(self.file.read_text())
        with self.assertRaises(ValueError):
            dig_route.decode(dict(record, legs=record["legs"]+"s"), 384, 64)
        self.restart()
        previous = self.rock.broken.copy()
        with self.assertRaisesRegex(Fault, "16 blocks"):
            self.step()
        self.assertEqual(self.rock.broken, previous)
        self.go_back()

    def test_regular_staircase_cannot_become_a_long_diamond_search(self):
        self.rock.options = lambda: (SOUTH,)
        self.rock.change = lambda v: v.update(quarry=[]) if "quarry" in v else None
        with self.assertRaisesRegex(Fault,"landing"):
            mining.mine(self.session,self.rock)
        self.assertEqual(self.rock.moves, ["walk"] * 2)
        self.go_back()

    def test_interrupted_extended_crossing_rechecks_the_floor_before_continuing(self):
        self.rock.options = lambda: (WEST,) if self.rock.pos[0] == 0 else (SOUTH,)
        for z in (11, 12, 13, 14):
            self.rock.air.add((-2, 57, z))
        def stop_on_third_pair(*args):
            if self.rock.pos == (-2,59,12):
                raise Cancelled("manual input")
            return self.rock.move(*args)
        self.move.side_effect = stop_on_third_pair
        with self.assertRaises(Cancelled):
            mining.mine(self.session, self.rock, continuous=True)
        self.assertEqual(json.loads(self.file.read_text())["v"], 3)
        self.move.side_effect = self.rock.move
        before = self.rock.broken.copy()
        self.restart()
        self.rock.air.remove((-2, 59, 13))
        with self.assertRaisesRegex(Fault, "landing"):
            self.step()
        self.assertEqual(self.rock.pos, (-2,59,12))
        self.rock.air.add((-2, 59, 13))
        self.step()
        self.assertEqual(self.rock.pos, (-2,59,14))
        self.assertEqual(self.rock.broken, before)
        self.step()
        self.assertEqual(self.rock.pos, (-2,58,16))
        self.go_back()

    def test_level_tunnel_turn_preserves_the_original_stairs(self):
        self.rock.options = lambda: (WEST, NORTH)
        self.step(59)
        self.assertEqual(self.rock.pos,(-2,59,10))
        self.restart()
        self.rock.options = lambda: (EAST, NORTH)
        self.step(59)
        self.assertEqual(self.rock.pos,(-2,59,8))
        with self.assertRaisesRegex(Fault, "level tunnel"):
            mining.mine(self.session,self.rock,continuous=True)
        self.go_back()

    def test_cancel_during_first_cut_keeps_new_heading_and_original_way_out(self):
        self.rock.options = lambda: (EAST,)
        def cancel(view):
            if self.rock.broken and "quarry" in view:
                raise Cancelled("stop")
        self.rock.change = cancel
        with self.assertRaises(Cancelled):
            self.step()
        record = json.loads(self.file.read_text())
        self.assertEqual((record["heading"],record["legs"]),([1,0],"SSSSS"))
        self.assertEqual(self.rock.moves,[])
        self.rock.change = lambda v: None
        self.rock.options = lambda: (SOUTH, EAST)
        self.go_back()

    def test_interrupted_detour_restarts_on_the_completed_landing(self):
        self.rock.options = lambda: (EAST, NORTH)
        def cancel(*args):
            if self.rock.pos == (1,59,10):
                raise Cancelled("stop")
            return self.rock.move(*args)
        self.move.side_effect = cancel
        with self.assertRaises(Cancelled):
            self.step()
        self.restart()
        before = self.rock.broken.copy()
        self.move.side_effect = self.rock.move
        self.step()
        self.assertEqual(self.rock.pos,(2,59,10))
        self.assertEqual(self.rock.broken,before)
        self.step()
        self.assertEqual(self.rock.pos,(4,58,10))
        self.go_back()

    def test_cannot_turn_back_into_the_original_path(self):
        self.rock.options = lambda: (NORTH,)
        with self.assertRaisesRegex(Fault,"landing"):
            self.step()
        self.assertEqual((self.rock.moves,self.rock.broken),([],[]))
        self.go_back()

    def test_recheck_still_rejects_a_new_obstruction_during_aim(self):
        self.rock.options = lambda: (WEST, EAST) if self.rock.aim is None else ()
        with self.assertRaisesRegex(Fault,"opening changed"):
            self.step()
        self.assertFalse(self.rock.broken)
        self.assertFalse(self.rock.moves)
        self.go_back()

    def test_no_cut_before_turn_record_is_durable(self):
        self.rock.options = lambda: (WEST,)
        old = self.file.read_bytes()
        with patch("ix.mining.os.replace", side_effect=OSError("failed write")), self.assertRaises(Fault):
            self.step()
        self.assertFalse(self.rock.broken)
        self.assertFalse(self.rock.moves)
        self.assertEqual(self.file.read_bytes(), old)
        self.assertEqual(self.session.memory.mine.direction, SOUTH)

    def test_invalid_and_looping_routes_are_never_followed(self):
        base = dict(v=2,start=[0,64,0],heading=[1,0],legs="SE",tunnel=0)
        for bad in (dict(v=True),dict(start=[True,64,0]),dict(heading=[0,0]),dict(tunnel=-1),
                    dict(legs="SWNE"),dict(legs="Sx"),dict(legs="SSSSSSS",tunnel=2),
                    dict(legs="E"*385),dict(legs="e"*65,tunnel=65),dict(legs="SssE"),dict(legs="swse"),
                    dict(start=[30_000_000,64,0],legs="E"),dict(extra="dig")):
            self.file.write_text(json.dumps(base|bad))
            with self.subTest(bad=bad),self.assertRaisesRegex(Fault,"recorded staircase"):
                mining.surface(self.session,self.rock)
        self.assertFalse(self.rock.moves)
        self.assertFalse(self.rock.broken)

    def test_maximum_length_record_roundtrips(self):
        record = dict(v=2,start=[0,319,0],heading=[1,0],legs="seE"*384+"e"*64,tunnel=64)
        route, direction, detours = dig_route.decode(record,384,64)
        encoded = json.dumps(dig_route.encode(mining.Staircase(3,route,direction,detours=detours)))
        self.assertLess(len(encoded),dig_route.MAX_BYTES)
        self.assertEqual(json.loads(encoded),record)

    def test_walk_back_to_the_face_from_an_earlier_pair_without_recutting(self):
        self.rock.pos = (0,62,4)
        self.step()
        self.assertEqual(self.rock.pos, (0,59,10))
        self.assertEqual(self.rock.moves, ["drop","walk"]*3)
        self.assertFalse(self.rock.broken)
        self.step()
        self.assertEqual(self.rock.pos,(0,58,12))
        self.go_back()

    def test_resume_from_surface_rechecks_corners_and_keeps_the_same_route(self):
        self.rock.options = lambda: (EAST, NORTH)
        self.step()
        self.restart()
        self.rock.pos = (0,64,0)
        self.rock.moves.clear()
        self.rock.broken.clear()
        self.step()
        self.assertEqual(self.rock.pos,(4,58,10))
        self.assertEqual(self.rock.moves,["drop","walk"]*5+["walk","walk","drop","walk"])
        self.assertFalse(self.rock.broken)
        self.go_back()

    def test_blocked_old_step_stops_before_recut_or_drop(self):
        self.rock.pos = (0,62,4)
        self.rock.air.remove((0,60,7))
        with self.assertRaisesRegex(Fault,"way back"):
            self.step()
        self.assertEqual(self.rock.pos, (0,61,6))
        self.assertFalse(self.rock.broken)

    def test_relocate_a_block_to_start_on_clear_ground(self):
        self.file.unlink()
        self.rock = Rock(0)
        self.move.side_effect = self.rock.move
        for x in (1,2):
            self.rock.clear(x,64,0)
        self.rock.options = lambda: () if self.rock.pos == (0,64,0) else (EAST,)
        self.step()
        self.assertEqual(self.rock.moves, ["walk","drop","walk"])
        self.assertEqual(self.rock.pos, (3,63,0))
        self.assertEqual(json.loads(self.file.read_text()),[1,64,0,1,0,1])
        self.assertTrue(all(x>=2 for x,_,_ in self.rock.broken))
        self.restart()
        mining.surface(self.session,self.rock)
        self.assertEqual(self.rock.pos,(1,64,0))

    def test_no_walk_into_an_unseen_cell_when_the_entrance_is_blocked(self):
        self.file.unlink()
        self.rock = Rock(0)
        self.move.side_effect = self.rock.move
        self.rock.air = {p for p in self.rock.air if p[2] == 0}
        self.rock.options = lambda: ()
        with self.assertRaisesRegex(Fault,"blocked"):
            self.step()
        self.assertFalse(self.rock.moves)
        self.assertFalse(self.rock.broken)
        self.assertFalse(self.file.exists())

    def test_walk_out_of_short_low_canopy_but_never_cross_an_unseen_gap(self):
        self.file.unlink()
        self.rock = Rock(0)
        self.rock.air.clear()
        self.rock.clear(0,64,0)
        self.move.side_effect = self.rock.move
        self.rock.clear(0,64,1,2)
        # A gap at 2 must rule out the otherwise usable start at 3.
        for x in (-1, 0, 1):
            self.rock.clear(x,64,3)
        self.rock.options = lambda: (EAST,) if self.rock.pos == (0,64,3) else ()
        with self.assertRaisesRegex(Fault, "blocked"):
            self.step()
        self.assertFalse(self.rock.moves or self.rock.broken)
        self.rock.clear(0,64,2,2)
        self.step()
        self.assertEqual(self.rock.moves, ["walk", "drop", "walk"])
        self.assertEqual(self.rock.pos, (2,63,3))
        self.assertTrue(all(x >= 1 for x,_,_ in self.rock.broken))
