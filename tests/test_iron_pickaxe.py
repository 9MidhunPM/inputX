"""Guard iron pickaxe recipes before opening the table and while crafting."""
import unittest
from unittest.mock import Mock, call

from ix.desktop import Fault
from ix.workbench import make_tools, plan_tools
from tests.test_craft_space import packed
from tests.test_workbench import made, stock


class IronPickaxe(unittest.TestCase):
    def test_plan_with_existing_sticks_or_planks(self):
        tool = ("iron_pickaxe",)
        self.assertEqual(plan_tools(stock(iron_ingot=3, stick=2), tool), tool)
        self.assertEqual(plan_tools(stock(iron_ingot=3, oak_planks=2), tool), ("stick", *tool))
        self.assertEqual(plan_tools(stock(iron_ingot=3, oak_log=1), tool), ("planks", "stick", *tool))
        with self.assertRaises(Fault):
            plan_tools(stock(iron_ingot=3, stick=1), tool)

    def test_raw_iron_and_other_metals_cannot_replace_ingots(self):
        state = stock(iron_ingot=2, raw_iron=8, iron_nugget=9, copper_ingot=4, stick=2)
        with self.assertRaisesRegex(Fault, "3 iron ingots"):
            plan_tools(state, ["iron_pickaxe"])
        with self.assertRaises(Fault):
            plan_tools(state, ["iron_axe"])

    def test_materials_reserved_across_batches(self):
        with self.assertRaisesRegex(Fault, "6 iron ingots"):
            plan_tools(stock(iron_ingot=5, stick=4), ["iron_pickaxe"]*2)
        mixed = ("stone_pickaxe", "iron_pickaxe")
        state = stock(iron_ingot=3, cobblestone=3, oak_planks=2)
        self.assertEqual(plan_tools(state, mixed), ("stick", *mixed))
        with self.assertRaisesRegex(Fault, "cobblestone"):
            plan_tools(stock(iron_ingot=6, stick=4), mixed)

    def test_packed_inventory_requires_a_slot_per_unstackable_pick(self):
        state = packed(1, (9, "stick", 5), (10, "iron_ingot", 7))
        with self.assertRaisesRegex(Fault, "slot"):
            plan_tools(state, ["iron_pickaxe"]*2)
        state = packed(1, (9, "oak_planks", 2), (10, "iron_ingot", 3))
        self.assertEqual(plan_tools(state, ["iron_pickaxe"]), ("stick", "iron_pickaxe"))

    def test_verify_exact_output_before_reporting_completion(self):
        session, bridge = Mock(table_open=True), Mock()
        bridge.workbench.side_effect = [made("stick",4), made("iron_pickaxe")]
        make_tools(session, bridge, ("stick","iron_pickaxe"))
        self.assertEqual(bridge.workbench.call_args_list, [call("stick"), call("iron_pickaxe")])
        session.report.assert_called_once()
        session.report.reset_mock()
        for wrong in (made("stone_pickaxe"), made("iron_pickaxe",2)):
            bridge.workbench.side_effect = [wrong]
            with self.assertRaises(Fault):
                make_tools(session, bridge, ["iron_pickaxe"])
        session.report.assert_not_called()
