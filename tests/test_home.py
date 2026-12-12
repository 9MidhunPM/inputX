"""Exercise home memory through the same terrain and movement checks used in play."""
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import home
from ix.desktop import Cancelled, Fault
from ix.routes import Memory
from tests.test_terrain import cell
from tests.test_travel import Motion


class Walker(Motion):
    def __init__(self):
        super().__init__()
        self.session.memory = Memory()
        self.save = "a"*64
        self.dimension = "overworld"

    def read(self, query):
        v = super().read(query)
        v["save"] = self.save
        v["signals"]["dimension"] = self.dimension
        self.disturb(v)
        home.observe(self.session.memory, v)
        return v

    def mark(self):
        home.mark(self.session, self)
        self.session.report.reset_mock()

    def go_home(self):
        home.go_home(self.session, self)


class Home(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())) / "homes"
        self.enterContext(patch.object(home, "HOMES", self.directory))
        self.m = Walker()

    def test_private_home_reloads_after_game_restart_in_same_world(self):
        self.m.x, self.m.z = -4.9, -1.95
        self.m.mark()
        path, = self.directory.iterdir()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(json.loads(path.read_text())), {"save","dimension","home"})
        m = Walker()
        m.z = 62.5
        m.x = -4.5
        m.disturb = lambda v: v.update(world=7)
        m.go_home()
        self.assertLess(math.dist((m.x,m.z),(-4.5,-1.5)), .35)
        self.assertFalse(m.held)
        self.assertLessEqual(sum(op == "hold" for op,_ in m.events), 3)
        m.session.report.assert_called_once_with("You're home")
        m.session.waypoint.assert_called()

    def test_home_overwrite_does_not_leak_to_other_saves_or_dimensions(self):
        self.m.mark()
        self.m.z = 3.5
        self.m.mark()
        self.assertEqual(len(list(self.directory.iterdir())), 1)
        self.m.go_home()
        self.assertFalse(self.m.events)
        for save, dimension in (("b"*64,"overworld"), ("a"*64,"the_nether"),
                                ("../other","overworld"), ("a"*64,"../overworld")):
            self.m.save, self.m.dimension = save, dimension
            with self.assertRaises(Fault):
                self.m.go_home()
        self.assertFalse(self.m.events)

    def test_invalid_marker_never_drives_input(self):
        self.m.mark()
        path, = self.directory.iterdir()
        data = json.loads(path.read_text())
        for bad in ({"home":[True,64,.5]}, {"home":[float("nan"),64,.5]}, {"home":[0,64]},
                    {"save":"b"*64}, {"dimension":"the_end"}, {"home":[40_000_000,64,.5]}):
            path.write_text(json.dumps({**data, **bad}))
            with self.assertRaises(Fault):
                self.m.go_home()
        self.assertFalse(self.m.events)

    def test_no_save_while_ungrounded_moving_or_unsafe(self):
        for change in (lambda v: v.update(grounded=False), lambda v: v.update(flying=True),
                       lambda v: v["signals"].update(inWater=True),
                       lambda v: v.update(x=.2*v["tick"]), lambda v: cell(v,0,0,None)):
            self.m.disturb = change
            with self.assertRaises(Fault):
                self.m.mark()
        self.assertFalse(self.directory.exists())

    def test_interruptions_release_on_first_bad_observation(self):
        def stop(view):
            raise Cancelled("stop")
        for change in (lambda v: v.update(save="b"*64), lambda v: v.update(world=7),
                       lambda v: v["signals"].update(dimension="the_nether"),
                       lambda v: v.update(tick=1), lambda v: v["signals"].update(onFire=True), stop):
            m = Walker()
            m.mark()
            m.z = -7.5
            m.disturb = lambda v: m.held and change(v)
            with self.assertRaises(Cancelled if change == stop else Fault):
                m.go_home()
            self.assertEqual([op for op,_ in m.events], ["hold", "up"])
            self.assertFalse(m.held)
            m.session.report.assert_not_called()

    def test_impassable_or_changed_marker_never_claims_arrival(self):
        self.m.mark()
        for height in (None, 65):
            self.m.disturb = lambda v: cell(v,0,0,height)
            self.m.z = 6.5
            with self.assertRaises(Fault):
                self.m.go_home()
        self.assertFalse(self.m.events)
        self.m.session.report.assert_not_called()

    def test_no_retry_while_stuck(self):
        self.m.mark()
        self.m.z = 6.5
        self.m.stuck = True
        with self.assertRaisesRegex(Fault, "couldn't move"):
            self.m.go_home()
        self.assertFalse(self.m.held)
        self.assertEqual(sum(op == "hold" for op,_ in self.m.events), 1)

    def test_long_detour_using_grounded_history_revalidated_around_wall(self):
        for depth in (7,14):
            with self.subTest(depth=depth):
                self._detour(depth)

    def _detour(self, depth):
        m = Walker()
        m.mark()
        # The barrier spans more than the local view. Walked out round
        # its east end, so a return must initially move away from home.
        for x,z in [(n,0) for n in range(1,15)] + [(14,n) for n in range(1,depth+1)] + [
                (n,depth) for n in range(13,-1,-1)]:
            m.x, m.z = x+.5, z+.5
            m.read("near")
        def wall(view):
            if view["z0"] <= 4 <= view["z0"]+20:
                for x in range(view["x0"], min(view["x0"]+21, 13)):
                    cell(view, x, 4, None)
        m.disturb = wall
        m.path.clear()
        m.go_home()
        self.assertLess(math.dist((m.x,m.z),(.5,.5)), .35)
        self.assertTrue(all(x >= 13.3 or abs(z-4.5) >= .8 for x,z in m.path))
        self.assertEqual(m.session.memory.trail, [(.5,64.,.5)])
        self.assertFalse(m.held)

    def test_trail_is_bounded_and_resets_on_world_change_or_discontinuity(self):
        for x in range(800):
            self.m.x = x+.5
            self.m.read("state")
        trail = self.m.session.memory.trail
        self.assertEqual(len(trail),256)
        self.m.x = 1.5
        self.m.read("state")
        self.assertEqual(len(trail),1)
        self.m.dimension = "the_nether"
        self.m.x = 4.5
        self.m.read("state")
        self.assertEqual(self.m.session.memory.trail, [(4.5,64.,.5)])
