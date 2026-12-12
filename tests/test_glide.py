"""Offline key ownership and feedback tests. No desktop or game access."""
from math import cos, radians, sin
from unittest import TestCase
from unittest.mock import Mock

from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.glide import glide
from ix.routes import Memory, traverse
from ix.tree_goal import perform
from tests.test_routes import Room
from tests.test_tree_goal import Scene, trunk


class Walker:
    """A test double with acceleration and residual motion after release."""
    def __init__(self, scene):
        self.scene = scene
        self.view = scene.view
        self.view.update(grounded=True, flying=False, pitch=0, tick=1)
        self.session = Mock(memory=Memory())
        self.session.profile.keys = {"forward":"q"}
        self.session.profile.fov = 70
        self.session.state.epoch = 7
        self.session.check.side_effect = self.key
        self.session.guard.rpc.side_effect = self.up
        self.held = False
        self.speed = 0
        self.events = []
        self.jammed = False
        self.use_door = getattr(scene, "use_door", None)
        self.walk_to = scene.walk_to
        self.face = getattr(scene, "face", None)

    def key(self, op="poll", key=None, ms=None):
        if op != "poll":
            assert op in ("hold","renew") and self.held == (op=="renew")
            assert key == "q" and 20 <= ms <= 175
            self.held = True
            self.events.append((op, self.view["tick"]))

    def up(self, epoch, op):
        assert epoch == 7 and op == "up" and self.held
        self.events.append((op, self.view["tick"]))
        self.held = False

    def rotate(self, yaw, pitch):
        assert not self.held
        self.view.update(yaw=yaw, pitch=pitch)

    def read(self, query="state"):
        self.view["tick"] += 1
        self.speed = .546*self.speed + (.098 if self.held and not self.jammed else 0)
        self.view["x"] -= sin(radians(self.view["yaw"]))*self.speed
        self.view["z"] += cos(radians(self.view["yaw"]))*self.speed
        return self.scene.read(query) if query != "state" else self.view.copy()


class ContinuousMovement(TestCase):
    def setUp(self):
        self.walk = Walker(Scene(trunk(0,24)))
        self.frame = Mock(size=(1406,843))

    def test_one_hold_to_a_distant_tree_and_renew_only_after_observation(self):
        perform(self.walk.session, self.walk, parse("walk to the tree"), self.frame, False)
        events = self.walk.events
        self.assertEqual(events[0][0], "hold")
        self.assertEqual(events[-1][0], "up")
        self.assertGreater(len(events), 65)
        self.assertTrue(all(e[0]=="renew" for e in events[1:-1]))
        self.assertTrue(all(b[1] > a[1] for a,b in zip(events, events[1:])))
        self.assertAlmostEqual(self.walk.view["z"], 24.5-3.25, delta=.28)
        self.assertFalse(self.walk.held)

    def test_stale_lost_target_or_cancel_releases_before_any_renewal(self):
        for case in ("stale","lost","cancel","world","reversed","flying","lag","drift"):
            walker = Walker(Scene(trunk()))
            def check():
                v = walker.read()
                if walker.held:
                    if case=="cancel":
                        raise Cancelled("stop")
                    if case=="lost":
                        raise Fault("target disappeared")
                    if case=="stale":
                        v["tick"] -= 1
                    if case=="world":
                        v["world"] += 1
                    if case=="reversed":
                        v["z"] -= 1
                    if case=="flying":
                        v["flying"] = True
                    if case=="lag":
                        v["tick"] += 5
                    if case=="drift":
                        v["yaw"] += 30
                return v, True
            with self.subTest(case=case), self.assertRaises(Fault):
                glide(walker, .5, 8.5, check)
            self.assertEqual([op for op,_ in walker.events], ["hold","up"])
            self.assertFalse(walker.held)

    def test_replan_releases_and_no_motion_without_verified_path(self):
        for stop in (.4,2.5):
            walker = Walker(Scene(trunk()))
            def check():
                v = walker.read()
                return v, v["z"] < stop
            glide(walker, .5, 9.5, check)
            self.assertFalse(walker.held)
            self.assertLess(walker.view["z"],stop+.55)
            if stop < .5:
                self.assertFalse(walker.events)

    def test_stalled_motion_has_bounded_hold(self):
        self.walk.jammed = True
        with self.assertRaisesRegex(Fault,"move closer"):
            glide(self.walk, .5, 8.5, lambda: (self.walk.read(),True))
        self.assertFalse(self.walk.held)
        self.assertLessEqual(len(self.walk.events), 6)

    def test_detour_around_an_obstacle_and_reacquire_the_original_lane(self):
        read = self.walk.read
        def obstruction(query="state"):
            v = read(query)
            if query == "trees":
                # One blocked cell at (0,10), introduced as it enters range.
                row, col = 10-v["z0"], -v["x0"]
                if 0 <= row < 21 and 0 <= col < 21:
                    v["terrain"][row] = "."*col + "#" + "."*(20-col)
                if 9.7 < v["z"] < 11.3:
                    self.assertGreaterEqual(abs(v["x"]-.5), .8)
            return v
        self.walk.read = obstruction
        perform(self.walk.session, self.walk, parse("walk to that tree"), self.frame, False)
        self.assertGreater(sum(op=="hold" for op,_ in self.walk.events), 1)
        self.assertGreater(self.walk.view["z"], 21)
        self.assertFalse(self.walk.held)

    def test_open_threshold_only_after_releasing_approach(self):
        room = Walker(Room())
        def opening(door):
            self.assertFalse(room.held)
            self.assertAlmostEqual(room.view["z"],-.5,delta=.25)
            room.scene.open(door)
        room.use_door.side_effect = opening
        traverse(room.session, room, True)
        self.assertEqual(sum(e[0]=="hold" for e in room.events), 2)
        self.assertGreater(room.view["z"],1)
        self.assertFalse(room.held)
        self.assertIsNotNone(room.session.memory.entry)
        traverse(room.session, room, False)
        self.assertFalse(room.held)
        self.assertIsNone(room.session.memory.entry)
        self.assertLess(room.view["z"],0)
