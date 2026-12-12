"""Predict intermediate crafting space without sending inventory clicks."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from ix.blocks import craft_plan, perform
from ix.commands import parse
from ix.desktop import Fault
from ix.workbench import plan_tools


def packed(free=1, *stacks):
    items = ["dirt"] * (36-free) + ["air"] * free
    counts = [64] * (36-free) + [0] * free
    for slot, item, count in stacks:
        items[slot], counts[slot] = item, count
    return dict(items=items, counts=counts)


class CraftSpace(unittest.TestCase):
    def test_missing_space_stops_before_first_click(self):
        bridge = Mock()
        bridge.read.return_value = packed(1, (0, "oak_log", 2))
        with self.assertRaisesRegex(Fault, "slot"):
            perform(Mock(), bridge, parse("craft a crafting table"))
        bridge.craft.assert_not_called()

    def test_workbench_cannot_spend_last_slot_on_intermediate_sticks(self):
        view = packed(1, (1, "oak_planks", 5))
        with self.assertRaisesRegex(Fault, "slot"):
            plan_tools(view, ["wooden_pickaxe"])
        self.assertEqual(plan_tools(packed(2, (1, "oak_planks", 5)), ["wooden_pickaxe"]),
                         ("stick", "wooden_pickaxe"))

    def test_full_inventory_refused_even_if_result_would_stack(self):
        view = packed(0, (2, "oak_planks", 5), (3, "stick", 14))
        for planner in (craft_plan, plan_tools):
            with self.subTest(planner=planner), self.assertRaisesRegex(Fault, "slot"):
                planner(view, ["stick"])

    def test_free_slot_reused_after_consuming_a_whole_stack(self):
        view = packed(1, (10, "oak_log", 1))
        before = deepcopy(view)
        self.assertEqual(craft_plan(view, ["crafting_table"]), ["planks", "crafting_table"])
        self.assertEqual(view, before)
        self.assertEqual(plan_tools(packed(1, (9, "stick", 4), (10, "cobblestone", 3),
                                           (11, "cobblestone", 3)), ["stone_axe", "stone_pickaxe"]),
                         ("stone_axe", "stone_pickaxe"))

    def test_partial_stacks_must_absorb_all_four_planks(self):
        for wood, n, fits in (("oak_planks", 60, True), ("oak_planks", 61, False),
                              ("birch_planks", 60, False)):
            with self.subTest(wood=wood, count=n):
                view = packed(1, (5, "oak_log", 2), (6, wood, n))
                if fits:
                    self.assertEqual(craft_plan(view, ["planks", "stick"]), ["planks", "stick"])
                else:
                    with self.assertRaisesRegex(Fault, "slot"):
                        craft_plan(view, ["planks", "stick"])
        view = packed(1, (0, "oak_log", 2), (1, "oak_planks", 62), (12, "oak_planks", 62))
        self.assertEqual(craft_plan(view, ["planks", "stick"]), ["planks", "stick"])

    def test_tools_cannot_merge_into_an_existing_tool(self):
        view = packed(1, (0, "stone_axe", 1), (9, "cobblestone", 12), (10, "stick", 6))
        with self.assertRaisesRegex(Fault, "slot"):
            plan_tools(view, ["stone_axe", "stone_pickaxe"])

    def test_preflight_reserves_room_across_multiple_inventory_recipes(self):
        view = packed(1, (3, "oak_planks", 10), (4, "coal", 1))
        with self.assertRaisesRegex(Fault, "slot"):
            craft_plan(view, ["crafting_table", "torch"])
        view = packed(1, (5, "oak_planks", 2), (6, "coal", 1))
        self.assertEqual(craft_plan(view, ["torch"]), ["stick", "torch"])

    def test_recipe_book_and_manual_can_consume_different_stacks(self):
        for first, second in ((1, 2), (2, 1)):
            view = packed(1, (0, "oak_log", first), (9, "oak_log", second))
            with self.subTest(hotbar=first), self.assertRaisesRegex(Fault, "slot"):
                craft_plan(view, ["planks", "crafting_table"])
        # The crafting table always uses the manual storage-first order.
        view = packed(1, (0, "oak_log", 2), (9, "oak_log", 1))
        self.assertEqual(plan_tools(view, ["planks", "stick"]), ("planks", "stick"))
