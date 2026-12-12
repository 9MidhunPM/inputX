"""Offline controller tests with changing observations and the real terrain planner."""
import math
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ix import travel
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.terrain import Segment
from tests.test_landmarks import door
from tests.test_terrain import cell, corridor, scene


class Motion:
    """Flat-ground walking with acceleration, inertia, and a sliding terrain window."""
    supports_routes = True

    def __init__(self):
        self.connection = SimpleNamespace(tick=1, world=4)
        self.session = Mock(bridge=self, plan_target=None)
        self.session.state.epoch = 7
        self.session.profile.keys = {"forward": "q", "jump": "space"}
        self.session.profile.fov = 70
        self.session.check.side_effect = self.check
        self.session.guard.rpc.side_effect = self.release
        self.x, self.z = .5, .5
        self.speed = self.yaw = self.pitch = 0.
        self.held = self.stuck = False
        self.events = []
        self.path = []
        self.face = Mock()
        self.target = door(z=8)
        self.openings = []
        self.ground = dict(x=0, y=63, z=6, id="grass_block")
        self.disturb = lambda v: None

    def check(self, op="poll", key=None, ms=None):
        if op == "poll":
            return
        if op == "leap":
            assert self.held and key == "space"
        else:
            assert op in ("hold", "renew") and self.held == (op == "renew")
            assert key == "q" and 20 <= ms <= 175
            self.held = True
        self.events.append((op, self.connection.tick))

    def release(self, epoch, op):
        assert epoch == 7 and op == "up" and self.held
        self.held = False
        self.events.append((op, self.connection.tick))

    def rotate(self, yaw, pitch):
        assert not self.held
        self.yaw, self.pitch = yaw, pitch

    def read(self, query):
        self.connection.tick += 1
        self.speed = .546*self.speed + (.098 if self.held and not self.stuck else 0)
        self.x -= math.sin(math.radians(self.yaw))*self.speed
        self.z += math.cos(math.radians(self.yaw))*self.speed
        self.path.append((self.x, self.z))
        v = scene(cx=math.floor(self.x), cz=math.floor(self.z))
        v.update(x=self.x, z=self.z, tick=self.connection.tick, yaw=self.yaw,
                 pitch=self.pitch, eye=65.62, signals={}, hit=None)
        if query == "ground":
            v["ground"] = self.ground
        if query == "pointed":
            v["pointed"] = self.target
        if query in ("landmarks", "near"):
            d = self.target
            v["landmarks"] = [d.copy()]
            v["doors"] = [dict(d, visible=True, wood=True)]
            if math.hypot(self.x-d["x"]-.5, self.z-d["z"]-.5) < 4:
                v["hit"] = dict(x=d["x"], y=d["y"]+1, z=d["z"], id=d["id"])
        return v

    def terrain(self, target):
        v = self.read("terrain")
        v["focus"] = dict(target, visible=True, aim=target.get("aim", 64.))
        self.disturb(v)
        return v

    def use_door(self, obj):
        assert not self.held
        self.openings.append((obj["x"], obj["y"], obj["z"]))
        self.target["open"] = True

    def approach(self):
        return travel.approach(self.session, self, self.target, "door", 2.65)


class Travel(unittest.TestCase):
    def test_pointed_face_and_approach_keep_the_same_block(self):
        from ix.plans import split_plan
        m = Motion()
        m.target = dict(kind="pointed", id="stone", x=0, y=65, z=38,
                        aimX=.5, aim=65.5, aimZ=38.)
        for text in split_plan("look at that block then walk to it"):
            travel.pointed(m.session, m, parse(text))
        self.assertGreater(m.z, 35)
        self.assertLess(m.z, 38)
        self.assertFalse(m.held)
        m.target = dict(m.target, id="dirt")
        with self.assertRaisesRegex(Fault, "changed"):
            travel.pointed(m.session, m, parse("approach that block"))

    def test_pointed_block_lost_during_travel_releases_forward(self):
        m = Motion()
        m.target = dict(kind="pointed", id="stone", x=0, y=65, z=8, aim=65.5)
        m.disturb = lambda v: m.held and v["focus"].update(visible=False)
        with self.assertRaisesRegex(Fault, "lost sight"):
            travel.pointed(m.session, m, parse("walk to that block"))
        self.assertFalse(m.held)
        self.assertEqual([op for op,_ in m.events], ["hold", "up"])

    def test_distant_target_reobserved_before_renewing_each_hold(self):
        m = Motion()
        m.target = door(z=21)
        v = m.approach()
        self.assertLessEqual(abs(v["z"]-21.5), 2.65)
        self.assertGreaterEqual(v["z0"], 8)
        m.face.assert_called_once_with(.5, 65.35, 21.5)
        ops, ticks = zip(*m.events)
        # Sliding the local map along a clear route must not interrupt W.
        self.assertEqual(ops.count("hold"), 1)
        self.assertEqual(ops.count("hold"), ops.count("up"))
        self.assertTrue(all(a < b for a,b in zip(ticks, ticks[1:])))
        self.assertFalse(m.held)

    def test_stop_before_renewing_on_interruption(self):
        def cancel(v):
            raise Cancelled("stop")
        for reason, change in [
            ("cancel", cancel),
            ("lost sight", lambda v: v["focus"].update(visible=False)),
            ("different door", lambda v: v["focus"].update(x=1)),
            ("different block", lambda v: v["focus"].update(id="air")),
            ("stale", lambda v: v.update(tick=v["tick"]-1)),
            ("lag", lambda v: v.update(tick=v["tick"]+5)),
            ("world", lambda v: v.update(world=9)),
            ("manual turn", lambda v: v.update(yaw=10)),
            ("position jump", lambda v: v.update(z=v["z"]+2)),
            ("water", lambda v: v["signals"].update(inWater=True)),
        ]:
            with self.subTest(reason=reason):
                m = Motion()
                m.disturb = lambda v: m.held and change(v)
                with self.assertRaises(Cancelled if reason == "cancel" else Fault):
                    m.approach()
                self.assertEqual([op for op,_ in m.events], ["hold", "up"])
                self.assertFalse(m.held)
                m.face.assert_not_called()

    def test_stall_releases_without_repeatedly_retrying(self):
        m = Motion()
        m.stuck = True
        with self.assertRaisesRegex(Fault, "couldn't move"):
            m.approach()
        self.assertFalse(m.held)
        self.assertEqual(sum(op == "hold" for op,_ in m.events), 1)
        self.assertLessEqual(m.events[-1][1]-m.events[0][1], 8)

    def test_invalidated_route_after_aim_never_presses_forward(self):
        m = Motion()
        def wall(v):
            if v["tick"] >= 3:
                for x in range(-10,11):
                    cell(v, x, 3, None)
        m.disturb = wall
        with self.assertRaises(Fault):
            m.approach()
        self.assertFalse(m.events)
        m.face.assert_not_called()

    def test_new_obstacle_releases_then_detours_to_original_goal(self):
        m = Motion()
        def obstacle(v):
            if v["tick"] >= 6:
                cell(v, 0, 4, None)
        m.disturb = obstacle
        m.approach()
        self.assertIn(("up", 6), m.events)
        self.assertTrue(all(abs(x-.5) >= .8 or abs(z-4.5) >= .8 for x,z in m.path))
        self.assertLessEqual(math.hypot(m.x-.5, m.z-8.5), 2.65)
        self.assertFalse(m.held)

    def test_repeated_ground_command_checks_new_aim_without_extra_motion(self):
        m = Motion()
        travel.walk_there(m.session, m)
        self.assertLessEqual(abs(m.z-6.5), .62)
        events = m.events.copy()
        travel.walk_there(m.session, m)
        self.assertEqual(m.events, events)
        m.ground = None
        with self.assertRaises(Fault):
            travel.walk_there(m.session, m)
        self.assertEqual(m.events, events)
        m.ground = dict(x=4, y=63, z=6, id="stone")
        travel.walk_there(m.session, m)
        self.assertLessEqual(math.hypot(m.x-4.5, m.z-6.5), .62)
        self.assertFalse(m.held)

    def test_arrive_before_opening_door_and_never_toggle_it_closed(self):
        m = Motion()
        cmd = parse("walk to the door and open it")
        image = Mock(size=(1406,843))
        self.assertTrue(travel.landmark(m.session, cmd, image))
        self.assertLessEqual(abs(m.z-8.5), 2.65)
        self.assertEqual(m.openings, [(0, 64, 8)])
        events = m.events.copy()
        self.assertTrue(travel.landmark(m.session, cmd, image))
        self.assertEqual(m.events, events)
        self.assertEqual(len(m.openings), 1)
        m.target = door(z=9)
        with self.assertRaisesRegex(Fault, "changed between steps"):
            travel.landmark(m.session, cmd, image)
        self.assertEqual(len(m.openings), 1)

    def test_face_panel_then_approach_same_door_after_visibility_check(self):
        m = Motion()
        m.target.update(aimZ=8.09375)
        image = Mock(size=(1406,843))
        self.assertTrue(travel.landmark(m.session, parse("face the door"), image))
        m.face.assert_called_once_with(.5, 65.35, 8.09375)
        self.assertFalse(m.events)
        self.assertTrue(travel.landmark(m.session, parse("approach the door"), image))
        self.assertEqual(m.face.call_count, 2)
        self.assertLessEqual(abs(m.z-8.5), 2.65)
        self.assertFalse(m.openings)

    def test_failed_final_visibility_check_cannot_use_door(self):
        m = Motion()
        def lose_sight(v):
            if m.face.called:
                v["focus"]["visible"] = False
        m.disturb = lose_sight
        with self.assertRaisesRegex(Fault, "lost sight"):
            travel.landmark(m.session, parse("walk to the door and open it"), Mock(size=(1406,843)))
        m.face.assert_called_once()
        self.assertFalse(m.held)
        self.assertFalse(m.openings)

    def test_crosshair_shift_after_arrival_cannot_open_neighboring_door(self):
        m = Motion()
        read = m.read
        def shifted(query):
            if query == "near" and not m.openings:
                m.target = door(x=1, z=8)
            return read(query)
        m.read = shifted
        with self.assertRaises(Fault):
            travel.landmark(m.session, parse("walk to the door and open it"), Mock(size=(1406,843)))
        self.assertFalse(m.held)
        self.assertFalse(m.openings)

    def test_facing_requires_the_original_door_coordinates(self):
        m = Motion()
        m.disturb = lambda v: v["focus"].update(x=1)
        with self.assertRaises(Fault):
            travel.landmark(m.session, parse("face the door"), Mock(size=(1406,843)))
        m.session.report.assert_not_called()

    def test_house_reference_cannot_be_replaced_by_a_different_door(self):
        m = Motion()
        m.session.plan_target = ("house", (1,64,8))
        with self.assertRaises(Fault):
            travel.landmark(m.session, parse("walk to the door and open it"), Mock(size=(1406,843)))
        self.assertFalse(m.events)
        self.assertFalse(m.openings)


class IceMotion(Motion):
    """An observed walk over a dry approach, a frozen lake and a dry shore."""
    def __init__(self, low=-80, high=80):
        super().__init__()
        self.low, self.high = low, high
        self.decay = .9
        self.leases = []

    def check(self, op="poll", key=None, ms=None):
        super().check(op, key, ms)
        if op in ("hold", "renew"):
            self.leases.append(ms)

    def read(self, query):
        self.connection.tick += 1
        slippery = self.low <= self.z < self.high
        self.speed *= self.decay
        self.decay = .9 if slippery else .546
        if self.held:
            self.speed += .022 if slippery else .098
        self.x -= math.sin(math.radians(self.yaw))*self.speed
        self.z += math.cos(math.radians(self.yaw))*self.speed
        self.path.append((self.x, self.z))
        v = scene(cx=math.floor(self.x), cz=math.floor(self.z))
        v.update(x=self.x,z=self.z,tick=self.connection.tick,yaw=self.yaw,pitch=self.pitch,
                 eye=65.62, signals=dict(speed=20*self.speed), hit=None, ground=self.ground)
        v["slippery"] = [("i" if self.low <= z < self.high else ".")*21
                         for z in range(v["z0"],v["z0"]+21)]
        return v


class IceTravel(unittest.TestCase):
    def test_visible_target_across_a_frozen_lake_gets_fresh_movement_intervals(self):
        m = IceMotion(4, 86)
        m.target = door(z=96)
        m.approach()
        self.assertLess(abs(m.z-96.5), 2.65)
        self.assertGreater([op for op,_ in m.events].count("hold"), 1)
        self.assertFalse(m.held)

    def test_long_glide_uses_one_hold_and_releases_before_the_target(self):
        m = IceMotion()
        m.ground["z"] = 19
        travel.walk_there(m.session, m)
        self.assertEqual([op for op,_ in m.events].count("hold"), 1)
        self.assertLessEqual(max(m.leases),125)
        released = m.events[-1][1]
        self.assertLess(m.path[released-2][1], 18.5)
        self.assertLess(abs(m.z-19.5),.28)
        self.assertLess(m.speed,.006)
        self.assertFalse(m.held)

    def test_estimate_changes_on_the_dry_shore(self):
        for low,high,end in ((-40,5,6),(3,9,6),(4,6,6),(2,20,6),(0,8,19)):
            with self.subTest(low=low, high=high):
                m = IceMotion(low,high)
                m.ground["z"] = end
                travel.walk_there(m.session,m)
                self.assertLess(abs(m.z-end-.5),.62)
                self.assertIn(115,m.leases)
                self.assertFalse(m.held)

    def test_no_input_without_room_to_stop_or_while_sliding(self):
        for modify in (lambda v: cell(v,0,3,None), lambda v: cell(v,1,3,63.),
                       lambda v: v["signals"].update(speed=1.)):
            m = IceMotion()
            m.disturb = modify
            with self.assertRaises(Fault):
                travel._move(m.session,m,lambda: m.terrain(m.ground),
                             m.terrain(m.ground),Segment(.5,1.5,64.,"walk"))
            self.assertFalse(m.events)

    def test_loss_of_ice_map_or_runway_releases_before_renewal(self):
        for modify in (lambda v: v.pop("slippery"), lambda v: v.update(slippery=["."*21]*21),
                       lambda v: cell(v,0,4,None), lambda v: v["signals"].update(speed=10.)):
            m = IceMotion()
            m.disturb = lambda v: m.held and modify(v)
            with self.assertRaises(Fault):
                travel.walk_there(m.session,m)
            self.assertEqual([op for op,_ in m.events],["hold","up"])
            self.assertFalse(m.held)


class Jump(unittest.TestCase):
    def setUp(self):
        self.m = Motion()
        self.start = dict(corridor(64,65,65), pitch=0., yaw=-90.)
        self.seg = Segment(1.5, .5, 65., "jump")

    def move(self, frames):
        seq = iter(frames)
        def sample():
            self.m.connection.tick += 1
            obs = next(seq)
            if isinstance(obs, Exception):
                raise obs
            x,y,grounded = obs
            return dict(self.start, tick=self.m.connection.tick, x=x, y=y, grounded=grounded)
        return travel._move(self.m.session, self.m, sample, self.start, self.seg)

    def test_short_correction_brakes_after_motion_is_observed(self):
        cell(self.start,-1,0,64)
        self.start.update(x=.2)
        self.seg = Segment(.5,.5,64., "walk")
        end = self.move([(x,64.,True) for x in (.2,.2,.298,.352,.381,.397,.406,.41)])
        self.assertEqual([op for op,_ in self.m.events], ["hold","renew","up"])
        self.assertLess(abs(end["x"]-.5), .12)

    def test_release_before_landing_and_wait_for_momentum_to_settle(self):
        frames = [(.5,64.,True), (.598,64.42,False), (.671,64.753,False),
                  (.757,65.001,False), (.855,65.166,False), (.964,65.249,False),
                  (1.083,65.252,False), (1.21,65.177,False), (1.326,65.024,False),
                  (1.432,65.,True), (1.528,65.,True), (1.58,65.,True),
                  (1.609,65.,True), (1.624,65.,True)]
        final = self.move(frames)
        ops, ticks = zip(*self.m.events)
        self.assertEqual(ops[:2], ("hold","leap"))
        self.assertEqual(ops.count("leap"), 1)
        self.assertEqual(ops[-1], "up")
        self.assertLess(ticks[-1], 11)
        self.assertTrue(final["grounded"])
        self.assertEqual(final["x"], frames[-1][0])
        self.assertFalse(self.m.held)

    def test_cancel_mid_jump_releases_owned_keys(self):
        with self.assertRaises(Cancelled):
            self.move([(.5,64.,True), (.60,64.42,False), Cancelled("stop")])
        self.assertEqual([op for op,_ in self.m.events], ["hold","leap","renew","up"])
        self.assertFalse(self.m.held)

    def test_drop_waits_out_late_grounded_tick_on_lip(self):
        self.start = dict(corridor(64,63,63), pitch=0., yaw=-90.)
        self.seg = Segment(1.5, .5, 63., "drop")
        frames = [(.5,64.,True),(.6,64.,True),(.8,64.,True),(.99,64.,True),
                  (1.18,64.,True),(1.28,64.,True),(1.297,64.,True),
                  (1.302,64.,True),(1.31,63.92,False),(1.32,63.59,False),
                  (1.33,63.1,False),(1.34,63.,True),(1.35,63.,True)]
        final = self.move(frames)
        self.assertEqual(final["y"],63.)
        self.assertFalse(self.m.held)

    def test_refused_jump_also_releases_forward(self):
        def refused(op, *args):
            if op == "leap":
                raise Cancelled("jump-blocked")
            self.m.check(op, *args)
        self.m.session.check.side_effect = refused
        with self.assertRaises(Cancelled):
            self.move([(.5,64.,True)])
        self.assertEqual([op for op,_ in self.m.events], ["hold","up"])
        self.assertFalse(self.m.held)

    def test_failed_landing_is_not_reported_as_arrival(self):
        with self.assertRaisesRegex(Fault, "landing"):
            self.move([(.5,64.,True), (.62,64.42,False), (.8,64.75,False),
                       (1.05,65.,False), (1.2,64.8,False), (1.3,64.5,False),
                       (1.37,64.1,False), (1.42,64.,True), (1.44,64.,True)])
        self.assertFalse(self.m.held)
