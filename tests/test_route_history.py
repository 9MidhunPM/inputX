"""Tree approaches across moving horizontal and vertical observation limits."""
import math
import unittest
from unittest.mock import patch

from ix.desktop import Cancelled, Fault
from ix.terrain import RouteHistory, Segment, plan, validate
from ix.travel import approach
from tests.test_demo_routes import tree
from tests.test_terrain import cell, corridor, scene
from tests.test_travel import Motion


def valley(z):
    # A ridge to the north, a short dead-end staircase to the south. The
    # bottom of the stairs becomes a vertical scan boundary after jumping.
    def floor(row):
        return 65 if row < 0 else 64 - row // 2

    view = scene(False, cz=z)
    view["y"] = floor(z)
    for row in range(view["z0"], 8):
        if abs(floor(row) - view["y"]) <= 4:
            cell(view, 0, row, floor(row))
    return view


def hillside(view, history):
    return plan(view, -15.5, 30.5, 3.25, target_y=50, history=history)


def long_wall(view):
    # Neither end of the wall is visible in the first 21-column window.
    if view["z0"] <= 4 <= view["z0"] + 20:
        for x in range(view["x0"], view["x0"] + 21):
            if -22 <= x <= 22:
                cell(view, x, 4, None)


class TreeRoutes(unittest.TestCase):
    def test_thirty_block_descent_has_time_to_check_every_landing(self):
        motion = Motion()
        motion.session.deadline = 90

        def stairs(view):
            # One-block drops separated by flat steps. A toe stays on the
            # higher step until the player's whole footprint has cleared.
            def height(z):
                return max(34, 64 - z // 2)
            view["y"] = height(math.floor(view["z"] - .3))
            for z in range(view["z0"], view["z0"] + 21):
                for x in range(-10, 11):
                    visible = x == 0 and abs(height(z) - view["y"]) <= 4
                    cell(view, x, z, height(z) if visible else None)
        motion.disturb = stairs
        final = approach(motion.session, motion, tree(63, y=34, aim=35.5), "tree", 3.25)
        self.assertEqual(final["y"], 34)
        self.assertGreaterEqual(final["z"], 60.25)
        self.assertGreater([op for op, _ in motion.events].count("up"), 48)
        self.assertLessEqual(motion.session.deadline, 240)
        self.assertFalse(motion.held)

    def test_stop_before_retrying_a_completed_edge_even_with_landing_drift(self):
        motion = Motion()
        def back_and_forth(view, *args, **kwargs):
            z = 1.5 if view["z"] < 1 else .5
            return [Segment(.5, z, 64, "walk")]
        with patch("ix.travel.plan", side_effect=back_and_forth):
            with self.assertRaisesRegex(Fault, "repeating"):
                approach(motion.session, motion, tree(25), "tree", 3.25)
        self.assertEqual([op for op, _ in motion.events].count("hold"), 2)
        self.assertFalse(motion.held)
        motion.face.assert_not_called()

    def test_descend_one_block_at_a_time_keeping_a_verified_landing_in_reserve(self):
        v = corridor(64, 63, 62, 61, 60)
        path = plan(v, 25.5, .5, 3.25, target_y=45, history=RouteHistory())
        self.assertEqual([s.y for s in path], [63, 62, 61])
        self.assertEqual([s.kind for s in path], ["terrace"] * 3)
        for s in path:
            self.assertTrue(validate(v, v, s))
            landing = dict(v, x=s.x, y=s.y, tick=v["tick"] + 1)
            self.assertTrue(validate(landing, v, s))
            v = landing

    def test_descent_loses_its_reserve_if_terrain_changes(self):
        v = corridor(64, 63, 62)
        first = plan(v, 1.5, .5, 0, target_y=63, history=RouteHistory())[0]
        for height, top in ((None, None), (61, None), (62, 65), (63, None)):
            with self.subTest(height=height, top=top):
                after = corridor(64, 63, 62)
                cell(after, 2, 0, height, top)
                self.assertFalse(validate(after, v, first))
        ice = dict(v, slippery=["."*21]*21)
        ice["slippery"][10] = "."*12 + "i" + "."*8
        self.assertFalse(validate(ice, v, first))
        with self.assertRaises(Fault):
            plan(ice, 1.5, .5, 0, target_y=63, history=RouteHistory())
        with self.assertRaises(Fault):
            plan(v, 1.5, .5, 0, target_y=63)

    def test_jump_does_not_make_the_previous_descent_new_again(self):
        history = RouteHistory()
        original = hillside(valley(0), history)
        self.assertEqual(original[0].kind, "jump")
        top = valley(-1)
        onward = hillside(top, history)
        self.assertEqual(onward[0].kind, "walk")
        self.assertLess(onward[0].z, top["z"])
        self.assertTrue(validate(top, top, onward[0]))

    def test_obstruction_discards_the_previous_route_even_when_its_endpoint_is_clear(self):
        for trapped in (False, True):
            with self.subTest(trapped=trapped):
                history = RouteHistory()
                original = hillside(valley(0), history)
                top = valley(-1)
                cell(top, 0, -5, None)
                self.assertFalse(validate(top, top, original[1]))
                if trapped:
                    cell(top, 0, 0, None)
                    with self.assertRaises(Fault):
                        hillside(top, history)
                else:
                    alternate = hillside(top, history)
                    self.assertEqual(alternate[0].kind, "drop")
                    self.assertTrue(validate(top, top, alternate[0]))

    def test_newly_visible_route_to_destination_wins_over_reachable_old_waypoint(self):
        history = RouteHistory()
        first = scene()
        long_wall(first)
        old = plan(first, .5, 13.5, 3.25, target_y=64, history=history)
        # Partway along the wall we see an opening and the actual tree.
        next_view = scene(cx=math.floor(old[-1].x / 2), cz=3)
        long_wall(next_view)
        cell(next_view, 0, 4, 64)
        cell(next_view, 0, 13, None)
        self.assertTrue(validate(next_view, next_view, old[-1]))
        route = plan(next_view, .5, 13.5, 3.25, target_y=64, history=history)
        self.assertNotIn(old[-1], route)
        self.assertLessEqual(math.hypot(route[-1].x - .5, route[-1].z - 13.5), 3.25)

    def test_follow_the_wall_until_the_end_instead_of_reversing_every_window(self):
        for subject, radius in (("tree", 3.25), ("trunk", 1.65)):
            with self.subTest(subject=subject):
                motion = Motion()
                motion.disturb = long_wall
                result = approach(motion.session, motion, tree(24), subject, radius)
                self.assertLessEqual(math.hypot(result["x"] - .5, result["z"] - 24.5), radius)
                self.assertTrue(all(abs(x - .5) >= 22.8 for x, z in motion.path if abs(z - 4.5) < .8))
                self.assertFalse(motion.held)

    def test_stop_during_detour_releases_forward_without_starting_another_leg(self):
        motion = Motion()
        def stop(view):
            long_wall(view)
            if motion.held and abs(view["x"] - .5) > 13:
                raise Cancelled("stop")
        motion.disturb = stop
        with self.assertRaises(Cancelled):
            approach(motion.session, motion, tree(24), "tree", 3.25)
        self.assertFalse(motion.held)
        self.assertEqual(motion.events[-1], ("up", motion.connection.tick))
        motion.face.assert_not_called()
