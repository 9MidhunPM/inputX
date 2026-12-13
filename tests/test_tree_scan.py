"""Observe a limited set of headings. A scan cannot walk or mine."""
from unittest import TestCase
from unittest.mock import Mock

from ix import tree_goal
from ix.desktop import Fault, Cancelled
from ix.terrain import plan, RouteHistory
from tests.test_terrain import scene
from tests.test_tree_goal import Scene, trunk


class Sweep(Scene):
    def __init__(self):
        super().__init__(None)
        self.view.update(trees=[], yaw=175, pitch=1)

    def rotate(self, yaw, pitch):
        self.actions.append((yaw, pitch))
        self.view.update(yaw=(yaw+180)%360-180, pitch=pitch, tick=self.view["tick"]+5)


class TreeScan(TestCase):
    def setUp(self):
        self.world = Sweep()
        self.session = Mock()

    def test_empty_desert_finishes_once_and_restores_heading(self):
        tree_goal.scan(self.session, self.world)
        self.assertEqual(self.world.actions, [(175+i*60, 0) for i in range(1,6)]+[(175, 1)])
        self.assertIn("No trees", self.session.report.call_args.args[0])
        self.session.press.assert_not_called()

    def test_found_tree_stops_turning_without_selecting_or_cutting_it(self):
        self.world.after = lambda v: v.update(trees=[dict(trunk(), id="birch_log")])
        tree_goal.scan(self.session, self.world)
        self.assertEqual(len(self.world.actions), 1)
        self.assertIn("Birch tree in view", self.session.report.call_args.args[0])
        self.session.press.assert_not_called()

    def test_cancellation_does_not_issue_a_final_camera_command(self):
        self.session.check.side_effect = [None, Cancelled("stop")]
        with self.assertRaises(Cancelled):
            tree_goal.scan(self.session, self.world)
        self.assertEqual(self.world.actions, [(235, 0)])
        self.session.report.assert_not_called()

    def test_new_world_manual_motion_or_stale_sample_abort(self):
        for change in (dict(x=3), dict(yaw=70), dict(grounded=False), dict(world=5), dict(tick=5)):
            with self.subTest(change=change):
                world = Sweep()
                world.after = lambda v: v.update(change)
                with self.assertRaises(Fault):
                    tree_goal.scan(self.session, world)
                self.assertEqual(len(world.actions), 1)
        self.session.report.assert_not_called()

    def test_treetop_with_no_connected_descent_explains_why(self):
        v = scene()
        v["focus"] = dict(visible=True, crown=True, id="oak_log", x=6, y=57, z=0, aim=64.6)
        with self.assertRaisesRegex(Fault, "7 blocks below"):
            plan(v,6.5,.5,5.25,target_y=57,history=RouteHistory())
