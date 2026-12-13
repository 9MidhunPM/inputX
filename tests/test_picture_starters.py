"""First steps from a fresh Survival snapshot, without speaking or moving."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.pictures import catalog
from tests.test_goals import World
from tests.test_home import Walker
from tests.test_pictures import tree
from tests.test_workbench import stock


class StarterSuggestions(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.world = World()

    def board(self, **changes):
        state = dict(self.world.read(), **changes)
        return catalog(state, dict(state, trees=[dict(tree("oak", 15), y=76)]), goals=goals)

    def test_first_pickaxe_opens_a_preview_and_save_home_reuses_confirmation(self):
        pages, choices = self.board()
        actions = pages["actions"]
        self.assertEqual(actions["heading"], "Getting started")
        first, save, more = actions["more"]
        self.assertEqual(first["page"], "goal-pickaxe")
        self.assertNotIn("index", first)
        preview = pages[first["page"]]
        self.assertEqual(preview["progress"]["nextId"], "wood")
        self.assertEqual(choices[preview["cards"][0]["index"]].goal, ("pickaxe", "guide"))
        self.assertTrue(all(c["confirm"] for c in preview["cards"][1:]))
        self.assertEqual(save, pages["move"]["more"][1])
        self.assertTrue(save["confirm"])
        self.assertIsNone(choices[save["index"]].review.marker.destination)
        self.assertIn("trees", [c["page"] for c in pages[more["page"]]["cards"]])
        self.assertFalse(self.world.sent)
        self.assertFalse(goals.DIRECTORY.exists() or home.HOMES.exists())

    def test_saving_home_keeps_the_goal_shortcut_without_prompting_for_replacement(self):
        walker = Walker()

        def board():
            return catalog(dict(walker.read("terrain"), survival=True, **stock()), goals=goals)

        pages, choices = board()
        first, save, _ = pages["actions"]["more"]
        self.assertEqual(first["caption"], "Find a tree")
        self.assertTrue(pages[first["page"]]["cards"][1]["disabled"])
        choices[save["index"]].bind(walker.session)
        walker.mark()
        after, _ = board()
        self.assertEqual(after["actions"]["cards"], pages["actions"]["cards"])
        self.assertEqual(after["actions"]["more"][0], first)
        self.assertNotIn("Save home", [c["label"] for c in after["actions"]["more"]])
        self.assertFalse(walker.events)

    def test_loose_logs_are_preferred_even_without_a_visible_tree(self):
        state = self.world.read()
        drops = dict(state, drops=[dict(id="oak_log", x=.5, y=76., z=12.)])
        pages, choices = catalog(state, drops=drops, goals=goals)
        starter = pages["actions"]["more"][0]
        self.assertEqual(starter["caption"], "Pick up logs")
        help_me = pages[starter["page"]]["cards"][1]
        self.assertTrue(help_me["confirm"])
        self.assertTrue(choices[help_me["index"]].review.pickup)

    def test_saved_goal_takes_priority_even_when_inventory_is_empty(self):
        initial, _ = self.board()
        self.world.run("wood", "guide")
        pages, choices = self.board()
        actions = pages["actions"]
        self.assertEqual(actions["cards"], initial["actions"]["cards"])
        resume = actions["more"][0]
        self.assertTrue(resume["confirm"])
        self.assertEqual(choices[resume["index"]].goal, ("", "continue"))
        self.assertNotEqual(actions["heading"], "Getting started")

    def test_only_a_verified_empty_survival_inventory_on_dry_ground(self):
        for change in (stock(stick=1), dict(offhand="torch"), dict(survival=False),
                       dict(grounded=False), dict(signals=dict(dimension="overworld", inWater=True)),
                       dict(counts=[0]), dict(save="")):
            with self.subTest(change=change):
                pages, _ = self.board(**change)
                self.assertNotEqual(pages["actions"]["heading"], "Getting started")
                self.assertNotIn("First pickaxe", [c["label"] for c in pages["actions"]["more"]])
