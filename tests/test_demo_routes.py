"""Offline walk, tree and home checks against changing Fabric-style observations."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from ix import home, travel, tree_goal
from ix.commands import parse
from ix.desktop import Fault
from tests.test_home import Walker
from tests.test_terrain import cell
from tests.test_travel import Motion


def tree(z=9, **changes):
    return dict(dict(x=0, y=64, z=z, id="oak_log", height=5, aim=65.62), **changes)


class DemoTrees(unittest.TestCase):
    def test_nearest_wood_excludes_stripped_trunks_but_preserves_pins_and_aim(self):
        oak = tree()
        for material in ("stripped_oak_log", "crimson_stem", "oak_wood"):
            with self.subTest(material=material):
                closer = tree(3, id=material)
                view = dict(x=.5, y=64, z=.5, trees=[closer, oak],
                            hit=dict(x=0, y=65, z=3, id=material))
                self.assertIs(tree_goal._select(view, harvesting=True, selector="nearest"), oak)
                self.assertIs(tree_goal._select(view, selector="nearest"), closer)
                self.assertIs(tree_goal._select(view, harvesting=True), closer)
                pin = ("tree", (0, 64, 3))
                self.assertIs(tree_goal._select(view, pin, harvesting=True, selector="nearest"), closer)

    def test_recheck_tree_clearance_after_passing_a_low_canopy(self):
        # The distant scan sees a crown. Later we can see bark all the way
        # down to the trunk, with a clear floor and no intervening obstacles.
        for opens in (True, False):
            with self.subTest(opens=opens):
                m = Motion()
                original = tree(crown=True, aim=69.5)
                read = m.read
                m.read = lambda mode: dict(read(mode), trees=[original])
                def canopy(view):
                    cell(view, 0, 9, None)
                    if opens and view["z"] >= 3:
                        view["focus"].update(crown=False, aim=65.62)
                m.disturb = canopy
                def aim(x, y, z):
                    m.rotate(0, math.degrees(math.atan2(65.62-y, z-m.z)))
                m.face.side_effect = aim
                tree_goal.perform(m.session, m, parse("walk to that tree"), Mock(), False)
                self.assertEqual(m.session.plan_target, ("tree", (0, 64, 9)))
                self.assertLessEqual(9.5-m.z, 3.25 if opens else 5.25)
                if not opens:
                    self.assertGreater(9.5-m.z, 4.)
                self.assertFalse(m.held)

    def test_obstacle_replans_to_original_trunk(self):
        m = Motion()
        def obstruct(view):
            if view["tick"] >= 6:
                cell(view, 0, 4, None)
            cell(view, 0, 9, None)
        m.disturb = obstruct
        final = travel.approach(m.session, m, tree(), "tree", 3.25)
        self.assertIn(("up", 6), m.events)
        self.assertTrue(all(abs(x-.5) >= .8 or abs(z-4.5) >= .8 for x,z in m.path))
        self.assertLessEqual(math.hypot(m.x-.5, m.z-9.5), 3.25)
        self.assertEqual(final["focus"]["id"], "oak_log")
        self.assertFalse(m.held)

    def test_changed_tree_height_during_walk_releases_the_key(self):
        m = Motion()
        m.disturb = lambda v: m.held and v["focus"].update(height=2)
        with self.assertRaisesRegex(Fault, "tree"):
            travel.approach(m.session, m, tree(), "tree", 3.25)
        self.assertEqual([op for op, tick in m.events], ["hold", "up"])
        self.assertFalse(m.held)

    def test_changed_footing_during_final_turn_never_reports_arrival(self):
        for change in (lambda v: v.update(z=-1.), lambda v: v.update(grounded=False),
                       lambda v: cell(v, 0, 2, None)):
            m = Motion()
            m.disturb = lambda v: m.face.called and change(v)
            with self.assertRaises(Fault):
                travel.approach(m.session, m, tree(3), "tree", 3.25)
            self.assertFalse(m.events)


class DemoHome(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(home, "HOMES", folder))
        self.m = Walker()
        self.m.mark()

    def test_no_success_while_coasting_through_home(self):
        self.m.speed = .24
        with self.assertRaises(Fault):
            self.m.go_home()
        self.m.session.report.assert_not_called()
        self.assertFalse(self.m.events)

    def test_saved_home_must_still_be_supported_on_confirmation(self):
        first = self.m.connection.tick+1
        self.m.disturb = lambda v: v["tick"] > first and cell(v, 0, 0, None)
        with self.assertRaises(Fault):
            self.m.go_home()
        self.m.session.report.assert_not_called()
        self.assertFalse(self.m.events)
