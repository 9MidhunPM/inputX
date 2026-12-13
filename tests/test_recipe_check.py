"""Recipe questions must never select a slot, open a table or craft."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

from ix.desktop import Cancelled, Fault
from ix.recipe_check import RECIPE_ITEMS, check_recipe
from tests.test_station import station
from tests.test_workbench import stock


class RecipeCheck(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock(spec=["read", "supports_survival"], supports_survival=True)
        self.session = SimpleNamespace(bridge=self.bridge, check=Mock(), inventory_open=False,
                                       table_open=False, memory=SimpleNamespace(table=None))
        self.view = dict(grounded=True, flying=False, offhand="air", selected=0, hit=None, tables=[station()])
        self.bridge.read.return_value = self.view

    def test_all_products_use_real_planners_and_read_once(self):
        self.view.update(stock(oak_log=2, charcoal=1, cobblestone=3, iron_ingot=3))
        for item in RECIPE_ITEMS:
            with self.subTest(item=item):
                self.bridge.reset_mock()
                message = check_recipe(self.session, item)
                self.assertTrue(message.startswith("Ready to craft"), message)
                self.assertIn(item.replace("_", " "), message)
                tool = item.endswith("axe")
                self.assertEqual(self.bridge.mock_calls, [call.read("tables" if tool else "state")])
                self.assertIsNone(self.session.memory.table)

    def test_automatic_intermediates_and_missing_ingredients(self):
        for item, supplies, hint in (
            ("stick", {"oak_log": 1}, "planks"),
            ("torch", {"coal": 1, "oak_planks": 2}, "sticks"),
            ("torch", {"stick": 4}, "coal or charcoal"),
            ("crafting_table", {"oak_planks": 3}, "unstripped log"),
            ("planks", {"stripped_oak_log": 1}, "unstripped log"),
            ("wooden_pickaxe", {"birch_log": 1}, "more planks"),
            ("stone_axe", {"cobblestone": 2}, "3 cobblestone"),
            ("iron_pickaxe", {"iron_ingot": 2}, "3 iron ingots"),
        ):
            with self.subTest(item=item, supplies=supplies):
                self.view.update(stock(**supplies))
                self.assertIn(hint, check_recipe(self.session, item))

    def test_materials_alone_do_not_guarantee_a_workstation(self):
        self.view.update(stock(wooden_pickaxe=1, oak_log=2), tables=[])
        self.assertIn("within reach", check_recipe(self.session, "wooden_axe"))
        self.view.update(stock(oak_log=2, crafting_table=1))
        self.assertIn("Place your crafting table", check_recipe(self.session, "wooden_axe"))
        self.view.update(tables=[station(), station(3)])
        self.assertIn("Point at", check_recipe(self.session, "wooden_axe"))
        self.session.memory.table = (0, 64, 3)
        self.assertIn("Ready", check_recipe(self.session, "wooden_axe"))
        self.view.update(offhand="shield")
        self.assertIn("offhand", check_recipe(self.session, "wooden_axe"))

    def test_full_inventory_blocked_hotbar_and_invalid_stack(self):
        self.view.update(items=["oak_log"] * 36, counts=[1] * 36)
        self.assertIn("slot", check_recipe(self.session, "stick"))
        self.view["items"][-4:] = ["air"] * 4
        self.view["counts"][-4:] = [0] * 4
        self.assertIn("hotbar", check_recipe(self.session, "wooden_pickaxe"))
        self.view["counts"][0] = 0
        self.assertIn("couldn't check", check_recipe(self.session, "planks"))

    def test_unknown_item_closed_controls_and_interruption(self):
        with self.assertRaises(ValueError):
            check_recipe(self.session, "turn left")
        self.session.table_open = True
        self.assertIn("Close", check_recipe(self.session, "stick"))
        self.session.table_open = False
        self.bridge.supports_survival = False
        self.assertIn("InputX", check_recipe(self.session, "wooden_axe"))
        self.bridge.read.assert_not_called()
        self.bridge.read.side_effect = Fault("world changed")
        with self.assertRaisesRegex(Fault, "world changed"):
            check_recipe(self.session, "torch")
        self.bridge.read.side_effect = None
        self.session.check.side_effect = [None, Cancelled("focus lost")]
        with self.assertRaises(Cancelled):
            check_recipe(self.session, "torch")
