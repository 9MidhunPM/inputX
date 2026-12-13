"""Check camera-facing travel using observed motion and real terrain validation."""
import math
import unittest

from ix.desktop import Cancelled
from ix.terrain import Segment
from ix.travel import _move
from ix.tree_goal import _camera
from tests.test_terrain import cell, scene
from tests.test_travel import Motion


class Keyboard(Motion):
    def __init__(self):
        super().__init__()
        self.session.profile.strafe = ("j", "l")
        self.session.profile.keys["back"] = "k"
        self.key = None
        self.vx = self.vz = 0.
        self.frames = []

    def check(self, op="poll", key=None, ms=None):
        assert op in {"hold", "renew"} and 20 <= ms <= 175
        assert key in {"q", "j", "k", "l"}
        if op == "hold":
            assert not self.held
            self.held = True
            self.key = key
        else:
            assert self.held and key == self.key

    def sample(self):
        self.connection.tick += 1
        self.vx *= .546
        self.vz *= .546
        if self.held:
            # Minecraft's left axis points toward positive X at zero yaw.
            forward = (self.key == "q") - (self.key == "k")
            left = (self.key == "j") - (self.key == "l")
            r = math.radians(self.yaw)
            self.vx += .098 * (left * math.cos(r) - forward * math.sin(r))
            self.vz += .098 * (left * math.sin(r) + forward * math.cos(r))
        self.x += self.vx
        self.z += self.vz
        view = scene(cx=math.floor(self.x), cz=math.floor(self.z))
        view.update(x=self.x, z=self.z, tick=self.connection.tick, yaw=self.yaw,
                    pitch=self.pitch, eye=65.62)
        self.frames.append(view)
        self.disturb(view)
        return view

    def walk(self, dx, dz, watch=(.5, 64.8, 6.5)):
        seg = Segment(self.x+dx, self.z+dz, 64, "walk")
        return _move(self.session, self, self.sample, self.sample(), seg, watch=watch)


class WatchMotion(unittest.TestCase):
    def test_90_degree_detours_keep_subject_in_view(self):
        sheep = (.5, 64.8, 6.5)
        for dx, dz, key in [(3, 0, "j"), (-3, 0, "l"), (0, -3, "k"), (0, 3, "q")]:
            with self.subTest(key=key):
                m = Keyboard()
                end = m.walk(dx, dz, sheep)
                self.assertEqual(m.key, key)
                self.assertFalse(m.held)
                self.assertAlmostEqual(end["x"], .5+dx, delta=.16)
                self.assertAlmostEqual(end["z"], .5+dz, delta=.16)
                for frame in m.frames:
                    side, up, depth = _camera(frame, sheep)
                    angle = math.degrees(math.atan2(math.hypot(side, up), depth))
                    self.assertLess(angle, m.session.profile.fov/2)

    def test_oblique_strafe_preserves_world_heading(self):
        m = Keyboard()
        m.walk(2, -2, (6.5, 64.8, 6.5))
        self.assertEqual(m.key, "j")
        for frame in m.frames:
            self.assertAlmostEqual(frame["x"] + frame["z"], 1)
        self.assertAlmostEqual(m.x, 2.5, delta=.16)

    def test_bearing_crossing_180_does_not_flip_camera(self):
        m = Keyboard()
        m.yaw = 180
        m.walk(3, 0, (2., 64.8, -5.5))
        self.assertEqual(m.key, "l")
        self.assertAlmostEqual(abs(m.yaw), 180)
        self.assertAlmostEqual(m.x, 3.5, delta=.16)

    def test_cancellation_releases_strafe(self):
        m = Keyboard()
        def cancel(view):
            if m.x > .7:
                raise Cancelled("Stop")
        m.disturb = cancel
        with self.assertRaises(Cancelled):
            m.walk(3, 0)
        self.assertEqual(m.key, "j")
        self.assertFalse(m.held)
        m.session.guard.rpc.assert_called_once_with(7, "up")

    def test_changed_ground_releases_strafe_before_obstacle(self):
        m = Keyboard()
        def obstruct(view):
            if m.held:
                cell(view, 2, 0, height=None)
        m.disturb = obstruct
        m.walk(3, 0)
        self.assertEqual(m.key, "j")
        self.assertFalse(m.held)
        self.assertLess(m.x, 1)

    def test_no_watch_or_missing_strafe_uses_forward(self):
        for watch in (None, (.5, 64.8, 6.5)):
            m = Keyboard()
            if watch:
                del m.session.profile.strafe
            m.walk(3, 0, watch)
            self.assertEqual(m.key, "q")
            self.assertAlmostEqual(m.x, 3.5, delta=.16)
