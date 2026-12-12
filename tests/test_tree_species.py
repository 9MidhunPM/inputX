"""Tree selection and retention with mixed species, no game or network."""
import unittest
from unittest.mock import Mock, patch

from ix.commands import TREE_SPECIES, parse, tree_species
from ix.desktop import Fault
from ix.harvest import collect
from ix.intents import resolve
from ix.language import _validate, eligible
from ix.plans import split_plan
from ix.tree_goal import _plan_tree, _select, perform
from tests.test_harvest import Grove
from tests.test_luna_intent import answer
from tests.test_tree_goal import Scene, trunk


class Species(unittest.TestCase):
    def test_local_species_commands(self):
        for name in TREE_SPECIES:
            words = name.replace("_", " ")
            with self.subTest(name=name):
                self.assertEqual(tree_species(name + "_log"), name)
                self.assertEqual(tree_species("minecraft:" + name + "_log"), name)
                self.assertEqual(parse("find " + words).species, name)
                self.assertEqual(parse(f"walk to nearest {words} tree").selector, "nearest")
                self.assertEqual(parse(f"walk to nearest {words} tree").species, name)
                self.assertEqual(parse(f"stop near that {words} and look up").after, "up")
                self.assertEqual(parse(f"bring me to the closest {words}").species, name)
                self.assertEqual(parse(f"collect some {words} logs").species, name)
                cmd = parse(f"mine that {words} tree with my axe")
                self.assertEqual((cmd.action, cmd.species, cmd.after), ("harvest", name, "axe"))
        for invalid in ("pine_log", "stripped_oak_log", "oak_leaves", "oak", None):
            self.assertEqual(tree_species(invalid), "")
        for invalid in ("mine all oaks", "mine that oak or birch tree", "do not mine the birch"):
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_pronouns_keep_the_kind_of_tree_and_tool(self):
        text = "find the nearest dark oak then walk to it and chop it down with my axe"
        commands = list(map(parse, split_plan(text)))
        self.assertEqual([c.species for c in commands], ["dark_oak"] * 3)
        self.assertEqual([c.action for c in commands], ["find", "approach", "harvest"])
        self.assertEqual(commands[-1].after, "axe")
        with self.assertRaises(ValueError):
            split_plan("find a birch then mine an oak")

    def test_filter_before_distance_and_aim(self):
        oak = dict(trunk(3, 7), id="oak_log")
        dark = dict(trunk(0, 3), id="dark_oak_log")
        pale = dict(trunk(0, 5), id="pale_oak_log")
        view = Scene(oak).view
        view.update(trees=[dark, pale, oak], hit=dict(x=0, y=1, z=3, id="dark_oak_log"))
        for selector in ("", "nearest"):
            for tree in view["trees"]:
                name = tree_species(tree["id"])
                self.assertIs(_select(view, selector=selector, species=name), tree)
        with self.assertRaisesRegex(Fault, "birch"):
            _select(view, species="birch")
        with self.assertRaises(Fault):
            _select(view, species="other")

    def test_report_species_and_keep_tree_when_another_comes_closer(self):
        oak = dict(trunk(0, 3), id="oak_log")
        birch = dict(trunk(2, 4), id="birch_log")
        scene = Scene(oak)
        scene.supports_routes = True
        scene.view["trees"].append(birch)
        session = Mock(plan_target=None)
        session.profile.fov = 70
        with patch("ix.tree_goal.preview"):
            perform(session, scene, parse("find the nearest birch"), Mock(size=(800, 600)), False)
        self.assertIn("Birch", session.report.call_args.args[0])
        scene.view["trees"].insert(0, dict(birch, z=2))
        self.assertIs(_plan_tree(session, scene.view, species="birch", selector="nearest"), birch)
        with self.assertRaises(Fault):
            _plan_tree(session, scene.view, species="oak")
        scene.view["trees"].remove(birch)
        with self.assertRaises(Fault):
            _plan_tree(session, scene.view, species="birch")
        self.assertFalse(scene.actions)

    def test_harvest_never_redirects_to_a_different_species(self):
        grove = Grove()
        with self.assertRaisesRegex(Fault, "spruce"):
            collect(grove.session, grove, species="spruce")
        self.assertFalse(grove.events)
        self.assertFalse(grove.broken)
        grove.disturb = lambda v: v["trees"].insert(0, dict(grove.tree, z=2, id="dark_oak_log"))
        collect(grove.session, grove, selector="nearest", species="oak")
        self.assertEqual(grove.session.plan_target, ("tree", (0, 64, 7)))
        self.assertEqual(grove.counts[0], 5)

    def test_interpretation_never_drops_a_requested_species(self):
        phrase = "walk until you reach the nearest pale oak tree"
        with patch("ix.intents.Perception.ask", side_effect=lambda e,p,i: (answer(p,"approach_tree"), i)):
            self.assertEqual(resolve(Mock(), Mock(), phrase), parse(phrase))
        self.assertTrue(eligible("find me a birch tree", speech=True))
        self.assertFalse(eligible("i ate a cherry pie", speech=True))
        self.assertEqual(_validate("get me some timber from that spruce", ["mine that tree"]),
                         ["mine that spruce tree"])
        self.assertEqual(_validate("take me closer to that dark oak", ["walk to that tree"]),
                         ["walk to that dark oak tree"])
        with self.assertRaises(ValueError):
            _validate("mine a birch or an oak", ["mine that tree"])
        with self.assertRaises(ValueError):
            _validate("plant a cherry tree", ["plant a tree"])
