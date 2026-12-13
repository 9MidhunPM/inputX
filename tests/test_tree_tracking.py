"""A blocked sightline may hide a pinned tree, never replace it or prove arrival."""
import unittest

from ix.desktop import Fault
from ix.travel import approach
from tests.test_demo_routes import tree
from tests.test_travel import Motion


def hide(view):
    # A hidden Fabric focus has a placeholder height, never an aim at bark.
    focus = view["focus"]
    focus.update(visible=False, tracked=True, aim=focus["y"] + .5)


class TreeTracking(unittest.TestCase):
    def test_brief_occlusion_keeps_the_same_tree_until_visible_again(self):
        for subject, radius in (("tree", 3.25), ("trunk", 1.65)):
            with self.subTest(subject=subject):
                m = Motion()
                hidden = []

                def behind_ridge(view):
                    if m.held and 2 <= view["z"] < 2.5:
                        hide(view)
                        hidden.append(view["tick"])

                m.disturb = behind_ridge
                final = approach(m.session, m, tree(), subject, radius)
                self.assertGreaterEqual(len(hidden), 2)
                self.assertTrue(all(("renew", tick) in m.events for tick in hidden))
                self.assertTrue(final["focus"]["visible"])
                self.assertNotIn("tracked", final["focus"])
                self.assertLessEqual(abs(final["z"] - 9.5), radius)
                m.face.assert_called_once_with(.5, 65.62, 9.5)
                self.assertFalse(m.held)

    def test_every_hidden_tick_requires_explicit_tracking_and_the_same_tree(self):
        for field, value in (
            ("tracked", False), ("tracked", None), ("tracked", 1), ("tracked", "true"),
            ("height", 4), ("height", None), ("id", "birch_log"),
            ("x", 1), ("y", 65), ("z", 10),
        ):
            with self.subTest(field=field, value=value):
                m = Motion()
                hidden = []

                def lose_track(view):
                    if not m.held:
                        return
                    hide(view)
                    hidden.append(view["tick"])
                    if len(hidden) == 2:
                        if value is None:
                            del view["focus"][field]
                        else:
                            view["focus"][field] = value

                m.disturb = lose_track
                with self.assertRaises(Fault):
                    approach(m.session, m, tree(), "tree", 3.25)
                self.assertEqual(len(hidden), 2)
                self.assertEqual(m.events[-2:], [("renew", hidden[0]), ("up", hidden[1])])
                self.assertFalse(m.held)
                m.face.assert_not_called()

    def test_tracking_alone_cannot_start_movement(self):
        m = Motion()
        m.disturb = hide
        with self.assertRaises(Fault):
            approach(m.session, m, tree(), "tree", 3.25)
        self.assertFalse(m.events)
        m.face.assert_not_called()

    def test_arrival_requires_sight_before_and_after_turning_to_the_tree(self):
        for after_turn in (False, True):
            with self.subTest(after_turn=after_turn):
                m = Motion()

                def hide_at_arrival(view):
                    if m.face.called or (not after_turn and view["z"] >= 6.25):
                        hide(view)

                m.disturb = hide_at_arrival
                with self.assertRaises(Fault):
                    approach(m.session, m, tree(), "tree", 3.25)
                self.assertEqual(m.face.called, after_turn)
                self.assertFalse(m.held)
                self.assertEqual(m.events[-1][0], "up")

    def test_tracking_does_not_apply_to_other_landmarks(self):
        m = Motion()
        m.target.update(height=2)
        m.disturb = lambda view: m.held and hide(view)
        with self.assertRaises(Fault):
            m.approach()
        self.assertEqual([op for op, tick in m.events], ["hold", "up"])
        self.assertFalse(m.held)
        m.face.assert_not_called()
