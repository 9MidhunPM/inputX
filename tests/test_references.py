"""Consecutive local requests retain only a recent, revalidated target."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import __main__ as app
from ix.animal import _choose
from ix.commands import FOLLOW_UPS, parse
from ix.desktop import Fault
from ix.hearing import choose
from ix.plans import remember_target, resolve_follow_up
from ix.routes import Memory
from ix.tree_goal import _plan_tree


class FollowUp(TestCase):
    def setUp(self):
        self.s = Mock(natural_request=False, verify_destination=False, memory=Memory(),
                      inventory_open=False, table_open=False, plan_target=None, tree_signature=None)
        self.s.bridge.connection.world = 2
        self.s.bridge.supports_survival = self.s.bridge.supports_livestock = True
        self.s.profile = app.Profile.read()
        self.scene = dict(world=2, x=.5, y=64., z=.5, eye=65.62, yaw=0., pitch=0.,
                          trees=[dict(x=0, y=64, z=7, id="birch_log", height=5, aim=65.4)],
                          visibleLivestock=[dict(x=.5, y=64., z=5., stamp=82, id="sheep",
                                                entity=19, health=8, dead=False)])
        self.vision = self.enterContext(patch("ix.luna.Perception.ask", side_effect=AssertionError("online")))

    def _find_sheep(self):
        _choose(self.s, self.scene, "sheep", "nearest")
        remember_target(self.s, parse("find the nearest sheep"))
        self.s.plan_target = None

    def test_new_request_keeps_the_same_sheep_when_another_is_closer(self):
        seen = []
        def execute(session, command, image, args):
            seen.append(_choose(session, self.scene, command.target, command.selector)["entity"])
        with patch.object(app, "execute", side_effect=execute):
            app.act(self.s, "find the nearest sheep", None, SimpleNamespace(vision=True))
            self.scene["visibleLivestock"].insert(0, dict(self.scene["visibleLivestock"][0], entity=3, z=2.))
            app.act(self.s, "Luna, walk to it", None, SimpleNamespace(vision=True))
            self.assertEqual(seen, [19, 19])
            self.scene["visibleLivestock"][1]["stamp"] += 1
            with self.assertRaisesRegex(Fault, "lost sight"):
                app.act(self.s, "look at it", None, SimpleNamespace(vision=True))
        self.vision.assert_not_called()

    def test_different_trunk_at_the_same_coordinates_is_refused(self):
        _plan_tree(self.s, self.scene, selector="nearest")
        remember_target(self.s, parse("find a birch"))
        self.s.plan_target = self.s.tree_signature = None
        self.assertEqual(resolve_follow_up(self.s, "please face it"), "look at that tree")
        self.scene["trees"][0]["id"] = "oak_log"
        with self.assertRaisesRegex(Fault, "tree changed"):
            _plan_tree(self.s, self.scene)

    def test_new_world_expiry_and_intervening_requests_forget_the_reference(self):
        self._find_sheep()
        self.s.bridge.connection.world = 4
        with self.assertRaises(ValueError):
            resolve_follow_up(self.s, "walk to it")
        self.s.bridge.connection.world = 2
        self._find_sheep()
        with patch("ix.plans.time.monotonic", return_value=self.s.memory.last_target.expires):
            with self.assertRaises(ValueError):
                resolve_follow_up(self.s, "where is it")
        self._find_sheep()
        self.assertEqual(resolve_follow_up(self.s, "turn left"), "turn left")
        with self.assertRaises(ValueError):
            resolve_follow_up(self.s, "face it")
        self._find_sheep()
        self.s.memory = Memory()
        with self.assertRaises(ValueError):
            resolve_follow_up(self.s, "take me to it")

    def test_speech_never_turns_a_reference_into_an_unrequested_action(self):
        self.assertEqual(FOLLOW_UPS[choose("walk to it", "walk to it", "go to it").text], "walk to")
        self.assertFalse(choose("look at it", "look at it", "walk to it").text)
        self.assertFalse(choose("don't walk to it", "", "walk to it").text)
        for text in ("break it", "mine it", "dig it"):
            self._find_sheep()
            self.assertEqual(resolve_follow_up(self.s, text), text)
            self.assertIsNone(self.s.plan_target)

    def test_interaction_reference_consumes_only_a_recent_animal_selection(self):
        for text, verb in (("kill it", "kill"), ("hit it", "hit"), ("attack it", "hit")):
            self._find_sheep()
            self.assertEqual(resolve_follow_up(self.s, text), f"{verb} that sheep")
            self.assertEqual(self.s.plan_target, ("sheep", (19, 82, "sheep")))
            with self.assertRaises(ValueError):
                resolve_follow_up(self.s, text)
        self.s.plan_target = None
        _plan_tree(self.s, self.scene, selector="nearest")
        remember_target(self.s, parse("find a birch"))
        with self.assertRaises(ValueError):
            resolve_follow_up(self.s, "kill it")
