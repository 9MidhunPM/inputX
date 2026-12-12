"""Check hotbar decisions against local inventory snapshots without a desktop."""
import unittest
from unittest.mock import Mock

from ix.companion import Bridge
from ix.desktop import Cancelled, Fault


class Equipment(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.session.state.pid = 123
        self.bridge = Bridge(self.session)
        self.items = ["oak_log", "stick", "oak_planks", "stone_pickaxe", "coal",
                      "apple", "bread", "oak_sapling", "wooden_axe"] + ["air"]*27
        self.selected = 2
        self.items[22] = "stone_axe"
        self.bridge.read = Mock(side_effect=self.read)
        self.bridge._action = Mock(side_effect=self.swap)
        self.bridge.select = Mock(side_effect=self.select)

    def read(self):
        return dict(items=self.items.copy(), selected=self.selected,
                    counts=[int(item != "air") for item in self.items])

    def swap(self, operation, args):
        self.assertEqual(operation, "equip")
        src, slot, requested, *prior = args.split()
        old = prior[0] if prior else "air"
        src, slot = int(src), int(slot)
        self.assertEqual(self.items[src], requested)
        self.assertEqual(self.items[slot], old)
        self.items[src], self.items[slot] = self.items[slot], self.items[src]

    def select(self, slot):
        self.selected = slot

    def test_hotbar_copy_wins_over_storage(self):
        self.items[8] = "stone_axe"
        self.bridge.equip("stone_axe")
        self.bridge._action.assert_not_called()
        self.bridge.select.assert_called_once_with(8)
        self.assertEqual(self.items[22], "stone_axe")

    def test_empty_slot_wins_over_exchange(self):
        self.items[1], self.items[7], self.items[35] = "dirt", "air", "crafting_table"
        self.bridge.equip("crafting_table")
        self.bridge._action.assert_called_once_with("equip", "35 7 crafting_table")
        self.bridge.select.assert_called_once_with(7)
        self.assertEqual(self.items[1], "dirt")
        self.assertEqual(self.items[35], "air")

    def test_full_hotbar_swaps_only_the_eligible_stack(self):
        initial = self.items.copy()
        for slot, item in ((8, "leaf_litter"), (0, "dirt"), (3, "cobblestone")):
            with self.subTest(slot=slot, item=item):
                self.items[:] = initial
                self.bridge._action.reset_mock()
                self.bridge.select.reset_mock()
                self.items[slot] = item
                before = self.items.copy()
                self.bridge.equip("stone_axe")
                self.bridge._action.assert_called_once_with("equip", f"22 {slot} stone_axe {item}")
                self.bridge.select.assert_called_once_with(slot)
                before[22], before[slot] = before[slot], before[22]
                self.assertEqual(self.items, before)

    def test_no_eligible_slot_or_missing_equipment_sends_nothing(self):
        for item in ("stone_axe", "wooden_pickaxe", "crafting_table", "apple"):
            with self.subTest(item=item), self.assertRaises(Fault):
                self.bridge.equip(item)
        self.bridge._action.assert_not_called()
        self.bridge.select.assert_not_called()

    def test_mismatched_swap_result_aborts_before_selecting(self):
        self.items[4] = "cobblestone"
        before = self.items.copy()
        for slot in (4, 22):
            with self.subTest(slot=slot):
                self.items[:] = before
                def changed(operation, args):
                    self.swap(operation, args)
                    self.items[slot] = "air"
                self.bridge._action.side_effect = changed
                with self.assertRaises(Fault):
                    self.bridge.equip("stone_axe")
                self.bridge._action.assert_called_once()
                self.bridge._action.reset_mock()
                self.bridge.select.assert_not_called()

    def test_selection_changed_or_slot_replaced(self):
        for change in ("slot", "selected"):
            with self.subTest(change=change):
                def changed(slot):
                    if change == "slot":
                        self.select(slot)
                        self.items[slot] = "air"
                self.items[3], self.selected = "stone_pickaxe", 2
                self.bridge.select.side_effect = changed
                with self.assertRaises(Fault):
                    self.bridge.equip("stone_pickaxe")
        self.bridge._action.assert_not_called()

    def test_cancelled_exchange_never_retries(self):
        self.items[2] = "dirt"
        self.bridge._action.side_effect = Cancelled("stop")
        with self.assertRaises(Cancelled):
            self.bridge.equip("stone_axe")
        self.bridge._action.assert_called_once()
        self.bridge.select.assert_not_called()
