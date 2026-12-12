"""Offline 3×3 furnace recipe, reservation, and result checks."""
import unittest
from unittest.mock import Mock

from ix.companion import Bridge
from ix.desktop import Fault
from ix.workbench import TOOLS, make_tools, plan_tools
from tests.test_craft_space import packed
from tests.test_workbench import made, stock


class FurnaceRecipe(unittest.TestCase):
    def test_only_cobblestone_needed(self):
        self.assertNotIn("furnace", TOOLS)
        self.assertEqual(plan_tools(stock(cobblestone=8), ("furnace",)), ("furnace",))
        for state in (stock(cobblestone=7, stick=2), stock(stone=8), stock(cobbled_deepslate=8)):
            with self.assertRaisesRegex(Fault, "8 cobblestone"):
                plan_tools(state, ("furnace",))

    def test_reserve_for_tools_and_furnaces_together(self):
        for request, needed in ((("furnace", "stone_pickaxe"), 11),
                                (("stone_axe", "furnace"), 11),
                                (("furnace", "furnace"), 16)):
            with self.subTest(request=request):
                with self.assertRaisesRegex(Fault, f"{needed} cobblestone"):
                    plan_tools(stock(cobblestone=needed-1, stick=2), request)
                self.assertEqual(plan_tools(stock(cobblestone=needed, stick=2), request), request)
        self.assertEqual(plan_tools(stock(cobblestone=11, oak_planks=2), ("furnace", "stone_pickaxe")),
                         ("furnace", "stick", "stone_pickaxe"))

    def test_furnaces_stack_and_use_the_same_checked_crafting_space(self):
        request = ("furnace", "stone_pickaxe")
        state = packed(1, (2, "stick", 4), (9, "cobblestone", 11), (20, "furnace", 63))
        self.assertEqual(plan_tools(state, request), request)
        state["counts"][20] = 64
        with self.assertRaisesRegex(Fault, "slot"):
            plan_tools(state, request)
        split = packed(1, (0, "cobblestone", 3), (9, "cobblestone", 8), (10, "stick", 2))
        self.assertEqual(plan_tools(split, request), request)

    def test_verify_exactly_one_furnace_at_an_open_table(self):
        session = Mock(table_open=True)
        bridge = Mock(session=session)
        bridge.workbench.side_effect = lambda target: Bridge.workbench(bridge, target)
        bridge._action.side_effect = [dict(craft="waiting"), made("furnace")]
        self.assertEqual(make_tools(session, bridge, ["furnace"]), "furnace")
        bridge.read.assert_called_once_with("table")
        bridge._action.assert_called_with("benchcheck", "furnace")
        session.report.assert_called_once_with("Made furnace")
        session.report.reset_mock()
        for wrong in (made("furnace", 4), made("furnace", True), made("blast_furnace")):
            bridge._action.side_effect = [wrong]
            with self.assertRaisesRegex(Fault, "confirm"):
                make_tools(session, bridge, ["furnace"])
        session.report.assert_not_called()
