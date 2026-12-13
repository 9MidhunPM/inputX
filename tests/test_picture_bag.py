"""Picture recipes use actual inventory counts and the existing offline crafting planner."""
import unittest

from ix.blocks import craft_plan
from ix.commands import parse
from ix.pictures import catalog
from tests.test_craft_space import packed
from tests.test_workbench import stock


def bag(inventory, **changes):
    return catalog(dict(dict(world=7, tick=30, grounded=True, flying=False, selected=0,
                             survival=True, offhand="air", **inventory), **changes))


class PictureBag(unittest.TestCase):
    def test_empty_bag_offers_tree_search_and_explains_missing_materials(self):
        pages, choices = bag(stock())
        self.assertEqual([c["page"] for c in pages["bag"]["more"]], ["trees", "recipes"])
        self.assertEqual(pages["bag"]["heading"], "Find materials")
        self.assertEqual([c["icon"] for c in pages["bag"]["cards"]], ["bag", "supplies", "status", "block"])
        for card in pages["recipes"]["cards"]:
            self.assertTrue(card["disabled"])
            self.assertNotIn("index", card)
            self.assertIn("Need", card["caption"])
        self.assertFalse(any(c.text and parse(c.text).action in {"craft", "plant"} for c in choices))

    def test_after_first_pickaxe_only_sticks_are_ready(self):
        pages, choices = bag(stock(oak_planks=3, stick=2, wooden_pickaxe=1))
        self.assertEqual(pages["bag"]["cards"], bag(stock())[0]["bag"]["cards"])
        sticks, more = pages["bag"]["more"]
        self.assertEqual(sticks["label"], "Make sticks")
        self.assertTrue(sticks["confirm"])
        self.assertEqual(choices[sticks["index"]].text, "craft sticks")
        self.assertIn("2 planks", sticks["detail"])
        self.assertEqual(more["page"], "recipes")
        self.assertNotIn("index", more)
        self.assertEqual([c for c in pages["recipes"]["cards"] if "index" in c], [sticks])

    def test_available_recipes_share_confirmations_with_the_shortcuts(self):
        inventory = stock(birch_log=1, birch_sapling=1)
        pages, choices = bag(inventory)
        recipes = pages["recipes"]["cards"]
        self.assertEqual({c["label"] for c in recipes},
                         {"Make table", "Make planks", "Make sticks", "Plant a tree"})
        for tile in recipes:
            self.assertTrue(tile["confirm"])
            command = parse(choices[tile["index"]].text)
            if command.action == "craft":
                self.assertEqual(craft_plan(inventory, [command.target])[0], "planks")
                self.assertIn("1 log", tile["detail"])
            else:
                self.assertEqual(command.action, "plant")
        for card in pages["bag"]["more"] + pages["actions"]["more"]:
            if "index" in card:
                self.assertIn(card, recipes)

    def test_space_and_hotbar_constraints_apply_before_offering_an_action(self):
        pages, _ = bag(packed(1, (0, "oak_log", 2), (10, "birch_sapling", 1)))
        planks, table, sticks, plant = pages["recipes"]["cards"]
        self.assertTrue(planks["confirm"])
        for tile in (table, sticks, plant):
            self.assertIn("slot", tile["caption"])
            self.assertNotIn("index", tile)
        self.assertNotIn(plant, pages["actions"]["more"])
        self.assertNotIn(plant, pages["bag"]["more"])

    def test_unusable_sapling_or_malformed_counts_never_offer_the_action(self):
        for change in (dict(offhand="shield"), dict(grounded=False), dict(counts=[1])):
            with self.subTest(change=change):
                pages, choices = bag(stock(oak_sapling=1), **change)
                self.assertFalse(any(c.text == "plant a tree" for c in choices))
                self.assertEqual(pages["bag"]["more"][0]["page"], "trees")
