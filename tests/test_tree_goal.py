"""Offline fixtures for the local tree controller. No game, microphone or API."""
from copy import deepcopy
import math
import unittest
from unittest.mock import Mock, patch

from ix.commands import parse
from ix.desktop import Fault
from ix.tree_goal import _check_lane, _projection, _select, perform


def trunk(x=0, z=13, aim=1.5):
    return dict(x=x, y=0, z=z, height=5, aim=aim)


class Scene:
    def __init__(self, tree):
        self.view = dict(x=.5, y=0, z=.5, eye=1.62, yaw=0, pitch=0, world=2, tick=5,
                         grounded=True, flying=False, trees=[tree], hit=None)
        self.after = lambda view: None
        self.actions = []
        self.reads = 0
        self.advance = 1

    def read(self, query):
        assert query == "trees"
        self.reads += 1
        view = deepcopy(self.view)
        view.update(x0=math.floor(view["x"])-10, z0=math.floor(view["z"])-10,
                    terrain=["."*21 for _ in range(21)],
                    heights=[[0]*21 for _ in range(21)])
        if self.actions:
            self.after(view)
        return view

    def face(self, x, y, z):
        self.actions.append("face")
        v = self.view
        v["yaw"] = math.degrees(math.atan2(v["x"]-x, z-v["z"]))
        v["pitch"] = math.degrees(math.atan2(v["eye"]-y, math.hypot(v["x"]-x, z-v["z"])))
        v["tick"] += 4

    def walk_to(self, x, z):
        self.actions.append("walk")
        v = self.view
        assert math.hypot(x-v["x"], z-v["z"]) <= 1.301
        v["x"] += (x-v["x"]) * self.advance
        v["z"] += (z-v["z"]) * self.advance
        v["tick"] += 6


class TreeGoal(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.session.profile.fov = 70
        self.image = Mock(size=(1406, 843))

    def execute(self, scene, text="walk to that tree"):
        perform(self.session, scene, parse(text), self.image, False)

    def test_prefer_crosshair_over_nearer_tree_and_reject_ties(self):
        scene = Scene(trunk(0, 18))
        scene.view["trees"].append(trunk(4, 5))
        self.assertEqual(_select(scene.view)["z"], 18)
        scene.view["trees"] = [trunk(-1, 3), trunk(1, 3)]
        with self.assertRaisesRegex(Fault, "Two trees"):
            self.execute(scene)
        self.assertFalse(scene.actions)
        scene.view["hit"] = dict(x=1, y=1, z=3)
        self.assertEqual(_select(scene.view)["x"], 1)

    def test_nearest_uses_base_distance_even_when_crosshair_and_crown_suggest_otherwise(self):
        aimed = trunk(0,4)
        nearest = dict(trunk(1,3,8), crown=True, aimX=3.5, aimZ=5.5)
        uphill = dict(trunk(-1,2), y=5)
        view = Scene(aimed).view
        view.update(trees=[aimed,uphill,nearest], hit=dict(x=0,y=1,z=4,id="oak_log"))
        self.assertIs(_select(view), aimed)
        for harvesting in (True,False):
            self.assertIs(_select(view,selector="nearest",harvesting=harvesting), nearest)
        with self.assertRaisesRegex(Fault, "Unknown"):
            _select(view,selector="unknown")

    def test_nearest_requires_an_unambiguous_tie_break(self):
        left,right = trunk(-1,3),trunk(1,3)
        view = Scene(left).view
        view["trees"] = [left,right]
        for harvesting in (True,False):
            with self.assertRaisesRegex(Fault, "equally close"):
                _select(view,selector="nearest",harvesting=harvesting)
        view["hit"] = dict(x=1,y=1,z=3,id="oak_log")
        self.assertIs(_select(view,selector="nearest",harvesting=True), right)

    def test_shared_leaf_hit_does_not_choose_a_random_tree(self):
        left, right = [dict(trunk(x,3,5.5), crown=True, aimX=.5, aimZ=3.5) for x in (-1,1)]
        view = Scene(left).view
        view.update(trees=[left,right], hit=dict(x=0,y=5,z=3,id="oak_leaves"))
        for selector in ("", "nearest"):
            with self.assertRaisesRegex(Fault, "Two trees"):
                _select(view,selector=selector,harvesting=True)

    def test_find_face_and_approach_pin_first_nearest_tree_across_steps(self):
        scene = Scene(dict(trunk(2,3),id="oak_log"))
        scene.supports_routes = True
        self.session.plan_target = None
        other = dict(trunk(0,7),id="oak_log")
        scene.view["trees"].append(other)
        def execute(phrase):
            cmd = parse(phrase)
            self.assertEqual(cmd.selector,"nearest")
            perform(self.session,scene,cmd,self.image,False)
        with patch("ix.tree_goal.preview"):
            execute("find the nearest tree")
        self.assertEqual(self.session.plan_target, ("tree", (2,0,3)))
        other["z"] = 2
        execute("face the closest tree")
        self.assertAlmostEqual(scene.view["yaw"], math.degrees(math.atan2(-2,3)))
        with patch("ix.travel.approach") as route:
            route.return_value = dict(scene.view,focus=scene.view["trees"][0])
            execute("walk to the nearest tree")
            self.assertEqual(route.call_args.args[2]["x"],2)
        scene.view["trees"].pop(0)
        with self.assertRaisesRegex(Fault, "changed"):
            execute("walk to the nearest tree")

    def test_same_position_replacement_after_aim_is_rejected(self):
        scene = Scene(dict(trunk(1,5),id="oak_log"))
        scene.after = lambda v: v["trees"][0].update(id="birch_log")
        with self.assertRaisesRegex(Fault,"lost sight"):
            self.execute(scene,"look at that tree")

    def test_aim_at_far_trunk_base_overrides_tied_sample_heights(self):
        scene = Scene(trunk(0,3,69.5))
        scene.view.update(x=-5.5, z=-1.347, eye=69.62, yaw=310.27, pitch=10.52)
        scene.view["trees"] = [dict(scene.view["trees"][0],y=68),
                               dict(trunk(11,15,68.9),y=67)]
        self.assertEqual(_select(scene.view)["x"],0)

    def test_snowy_shore_prefers_foreground_spruce_and_respects_pin(self):
        fog = dict(x=296, y=64, z=389, height=7, aim=67.5)
        foreground = dict(x=347, y=68, z=357, height=5, aim=68.5)
        v = dict(x=415.399, z=289.688, eye=65.62, yaw=53.85, pitch=15.75,
                 renderDistance=160, trees=[fog,foreground])
        self.assertEqual(_select(v), foreground)
        self.assertEqual(_select(v, ("tree", (296,64,389))), fog)
        with self.assertRaisesRegex(Fault, "changed"):
            _select(v, ("tree", (296,64,390)))
        with self.assertRaisesRegex(Fault, "Two trees"):
            _select(v, harvesting=True)

    def test_crown_aim_tracks_the_visible_leaf_instead_of_the_occluded_trunk(self):
        tree = dict(trunk(1,4,5.7), crown=True, aimX=2.4, aimZ=3.6)
        scene = Scene(tree)
        scene.supports_routes = True
        self.session.plan_target = None
        scene.view["hit"] = dict(x=2, y=5, z=3, id="spruce_leaves")
        self.execute(scene, "look at that tree")
        self.assertEqual(self.session.plan_target, ("tree", (1,0,4)))
        self.assertAlmostEqual(scene.view["yaw"], math.degrees(math.atan2(-1.9,3.1)))
        scene.view["hit"]["x"] = 3
        with self.assertRaisesRegex(Fault, "crosshair"):
            self.execute(scene, "look at that tree")

    def test_projected_pixels_follow_pitch_and_yaw(self):
        t = trunk(-3, 8)
        scene = Scene(t)
        target = _projection(scene.view, t, self.image.size, 70)
        self.assertGreater(target.aim[0], self.image.size[0]/2)
        self.assertGreater(target.foot[1], target.aim[1])
        self.execute(scene, "look at that tree")
        self.assertEqual(scene.actions, ["face"])
        self.assertEqual(scene.reads, 2)
        target = _projection(scene.view, t, self.image.size, 70)
        for p, size in zip(target.aim, self.image.size):
            self.assertAlmostEqual(p, size/2)

    def test_recenter_the_same_oak_when_a_clearer_leaf_enters_the_frame(self):
        # At the edge of the view only the side of this distant crown is
        # visible. After panning, Fabric can see a higher patch of the same oak.
        oak = dict(trunk(0, -19, 9.35), y=5, height=6, id="oak_log",
                   crown=True, aimX=-1., aimZ=-17.)
        scene = Scene(oak)
        scene.supports_routes = True
        scene.view.update(yaw=-954., pitch=0.)
        self.session.plan_target = ("tree", (0, 5, -19))
        def after(view):
            view["trees"][0].update(aimX=.5, aim=10.72)
            view["trees"].insert(0, dict(oak, x=2, z=-9))
        scene.after = after
        self.execute(scene, "look at that oak tree")
        self.assertEqual(scene.actions, ["face", "face"])
        self.assertEqual(self.session.plan_target, ("tree", (0, 5, -19)))
        self.assertAlmostEqual(abs(scene.view["yaw"]), 180.)
        self.session.report.assert_called_once_with("Facing the oak tree canopy   ·   Trunk 20 blocks away")

    def test_moving_leaf_never_overrides_manual_turn_or_causes_a_loop(self):
        for manual in (True, False):
            with self.subTest(manual=manual):
                tree = dict(trunk(2, 17, 5.), crown=True, aimX=1., aimZ=16.)
                scene = Scene(tree)
                scene.supports_routes = True
                self.session.plan_target = None
                def after(view):
                    if manual:
                        view["yaw"] += 4
                    if len(scene.actions) % 2:
                        view["trees"][0]["aimX"] += 1.
                scene.after = after
                with self.assertRaisesRegex(Fault, "crosshair"):
                    self.execute(scene, "look at that tree")
                self.assertEqual(scene.actions, ["face"] * (1 if manual else 2))
                self.session.report.assert_not_called()

    def test_find_previews_without_any_input(self):
        scene = Scene(trunk())
        with patch("ix.tree_goal.preview") as preview:
            self.execute(scene, "find a tree")
        preview.assert_called_once()
        self.assertFalse(scene.actions)

    def test_leaf_grazing_the_crosshair_gets_one_lower_aim_attempt(self):
        for clear in (True, False):
            scene = Scene(trunk(z=5,aim=.45))
            scene.supports_routes = True
            self.session.plan_target = None
            def after(view):
                if clear and len(scene.actions) == 2:
                    view["hit"] = dict(x=0,y=0,z=5,id="oak_log")
                else:
                    view["hit"] = dict(x=0,y=1,z=3,id="oak_leaves")
            scene.after = after
            if clear:
                self.execute(scene, "face that tree")
            else:
                with self.assertRaisesRegex(Fault,"crosshair"):
                    self.execute(scene, "face that tree")
            self.assertEqual(scene.actions, ["face","face"])

    def test_low_canopy_stops_earlier_and_every_step_is_checked(self):
        for aim, limit in ((1.5,3.25), (.45,5.25)):
            scene = Scene(trunk(6, 27, aim))
            scene.advance = .8
            self.execute(scene)
            remaining = math.hypot(scene.view["x"]-6.5, scene.view["z"]-27.5)
            self.assertAlmostEqual(remaining, limit, delta=.16)
            self.assertEqual(len(scene.actions)+1, scene.reads)
            self.session.report.assert_called_with("Stopped near the tree")

    def test_stopped_look_up_verified(self):
        scene = Scene(trunk(0, 2))
        def look_up(session, direction):
            scene.view["pitch"] -= 15
            scene.view["tick"] += 2
        with patch("ix.tree_goal.turn", side_effect=look_up) as turn:
            self.execute(scene, "stop near that tree and look up")
        turn.assert_called_once_with(self.session, "up")
        self.assertNotIn("walk", scene.actions)
        self.session.report.assert_called_with("Stopped near the tree and looked up")

    def test_changed_world_stale_data_or_lost_identity_stops_after_turn(self):
        for change in ({"tick":5}, {"world":3}, {"trees":[trunk(x=1)]}, {"trees":[]}):
            scene = Scene(trunk(3))
            scene.after = lambda v: v.update(change)
            with self.assertRaises(Fault):
                self.execute(scene)
            self.assertEqual(scene.actions, ["face"])

    def test_stalled_walk_and_new_obstacle_stop_input(self):
        scene = Scene(trunk(aim=1.62))
        scene.advance = 0
        with self.assertRaisesRegex(Fault, "closer"):
            self.execute(scene)
        self.assertEqual(scene.actions, ["walk", "walk"])
        scene = Scene(trunk(aim=1.62))
        def obstruction(view):
            view["terrain"][11] = "."*10 + "#" + "."*10
        scene.after = obstruction
        with self.assertRaisesRegex(Fault, "blocked"):
            self.execute(scene)
        self.assertEqual(scene.actions, ["walk"])

    def test_footprint_catches_diagonal_corner_drop_and_coasting(self):
        for row, col, dx, dz in ((10,11,.8,.8), (12,10,0,1.25)):
            view = Scene(trunk()).read("trees")
            _check_lane(view, dx, dz)
            view["heights"][row][col] = -1
            with self.assertRaisesRegex(Fault, "uneven"):
                _check_lane(view, dx, dz)
            view["heights"][row][col] = -.0625
            _check_lane(view, dx, dz)
            view["flying"] = True
            with self.assertRaisesRegex(Fault, "solid ground"):
                _check_lane(view, dx, dz)
