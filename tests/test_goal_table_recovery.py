"""A workbench can move from the world to the bag during a starter goal."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.desktop import Fault
from ix.pictures import catalog
from tests.test_goals import World
from tests.test_picture_review import choose


class TableRecovery(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.game = World()
        self.table = dict(x=0, y=76, z=11)
        self.game.tables.append(self.table)

    def pack_table(self):
        game = self.game
        game.inventory.update(oak_planks=3, stick=2)
        game.run("pickaxe", "guide")
        game.tables.clear()
        game.inventory["crafting_table"] = 1
        game.world += 1  # Same save, fresh client.

    def test_carried_table_can_be_placed_after_restart_without_recrafting(self):
        self.pack_table()
        game = self.game
        board = catalog(game.read(), goals=goals)
        active = board[0]["actions"]["saved"]
        self.assertEqual(active["nextId"], "placed")
        self.assertFalse(active["blocked"])
        self.assertFalse(game.sent)
        button = choose(board, "actions", "Continue task")
        button.bind(game.session)
        game.run(*button.goal)
        self.assertEqual(game.sent, ["place the crafting table"])
        self.assertEqual(game.preview()["nextId"], "pick")
        game.session.goal_review = None
        game.run(mode="continue")
        self.assertTrue(game.preview()["done"])
        self.assertEqual(game.inventory["wooden_pickaxe"], 1)

    def test_table_returns_while_confirmation_is_open(self):
        self.pack_table()
        game = self.game
        button = choose(catalog(game.read(), goals=goals), "actions", "Continue task")
        button.bind(game.session)
        game.tables.append(self.table)
        with self.assertRaisesRegex(Fault, "task changed"):
            game.run(*button.goal)
        self.assertFalse(game.sent)

    def test_packing_the_table_does_not_hide_other_missing_supplies(self):
        self.pack_table()
        game = self.game
        game.inventory["stick"] = 0
        self.assertIn("supplies changed", game.run(mode="do"))
        self.assertTrue(game.preview()["blocked"])
        self.assertFalse(game.sent)

    def test_harvest_out_of_table_range_does_not_start_another_tree(self):
        game = self.game
        game.gain = 2

        def gather(text):
            self.assertEqual(game.session.harvest_limit, 2)
            game.perform(text)
            game.tables.clear()

        with self.assertRaisesRegex(Fault, "closer to your table"):
            game.run("pickaxe", "do", gather)
        self.assertEqual(game.inventory["oak_log"], 2)
        self.assertIn("closer to your table", game.run(mode="continue"))
        self.assertEqual(game.sent, ["mine the nearest tree"])
        game.tables.append(self.table)
        game.run(mode="do")
        self.assertEqual(game.sent.count("mine the nearest tree"), 1)
        self.assertNotIn("craft a crafting table", game.sent)
        self.assertTrue(game.preview()["done"])

    def test_do_it_can_use_a_carried_table_after_leaving_the_first_one(self):
        game = self.game
        game.inventory["crafting_table"] = 1
        game.gain = 2

        def perform(text):
            game.perform(text)
            if text == "mine the nearest tree":
                game.tables.clear()

        game.run("pickaxe", "do", perform)
        self.assertEqual(game.sent, ["mine the nearest tree", "craft planks", "craft planks",
                                     "craft sticks", "place the crafting table", "make a wooden pickaxe"])
        self.assertTrue(game.preview()["done"])
        self.assertEqual(game.inventory["wooden_pickaxe"], 1)
