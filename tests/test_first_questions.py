"""A starter hint must not authorize gathering or replace an existing objective."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.commands import parse
from ix.desktop import Fault
from tests.test_goals import World


class FirstQuestions(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.world = World()

    def test_empty_hands_get_a_hint_but_no_active_task(self):
        for text in ("Get started", "What should I do first?", "help me get started",
                     "How do I get started?", "What do I need for a pickaxe?"):
            with self.subTest(text=text):
                self.assertIn("3 more logs", self.world.run(*goals.match(text)))
                self.assertEqual(self.world.preview(), {})
        self.assertIn("Choose a goal", self.world.run("", "do"))
        self.assertFalse(self.world.sent)

    def test_pickaxe_questions_use_current_supplies_and_preserve_another_task(self):
        self.world.run("wood", "guide")
        self.world.inventory.update(oak_planks=7, stick=2)
        for text in ("what do I need to make my first pickaxe", "How do I craft a wooden pick axe?"):
            self.assertIn("Make a crafting table", self.world.run(*goals.match(text)))
            self.assertEqual(self.world.preview()["id"], "wood")
        self.assertIn("Collect wood", self.world.run(*goals.match("What should I do next?")))
        self.assertFalse(self.world.sent)

    def test_existing_pick_does_not_require_gathering(self):
        self.world.inventory.update(stone_pickaxe=1)
        self.assertIn("already have a pickaxe", self.world.run(*goals.match("what do i need for a pickaxe")))
        self.assertFalse(self.world.sent)

    def test_desert_hint_is_specific_and_discarded_after_moving(self):
        self.world.has_signals = True
        for x in (.5, 1.5):
            frames = [self.world.read(), dict(self.world.read(), drops=[]),
                      dict(self.world.read(), x=x, trees=[])]
            with patch.object(self.world, "read", side_effect=frames):
                if x == .5:
                    hint = self.world.run(*goals.match("get started"))
                    self.assertIn("Look around", hint)
                    self.assertIn("3 more logs", hint)
                else:
                    with self.assertRaises(Fault):
                        self.world.run(*goals.match("get started"))
        self.assertFalse(self.world.sent)
        self.assertFalse(goals.DIRECTORY.exists())

    def test_home_aliases_require_a_complete_positive_command(self):
        for text in ("save home", "set home", "save this spot as home", "set my home here"):
            self.assertEqual(parse(text).action, "mark_home")
        for text in ("don't save home", "do not set home", "save home then jump", "set homework"):
            with self.assertRaises(ValueError):
                parse(text)
