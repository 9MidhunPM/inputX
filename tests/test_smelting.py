"""Exercise real bridge commands against an offline furnace transaction."""
from copy import deepcopy
from functools import partial
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from ix.blocks import _inventory
from ix.companion import Bridge
from ix.desktop import Cancelled, Fault
from ix.smelting import smelt
from tests.test_station import station
from tests.test_workbench import made, stock


class Smelting(unittest.TestCase):
    def setUp(self):
        self.session = Mock(table_open=False, memory=SimpleNamespace())
        self.bridge = Mock(session=self.session)
        self.bridge.connection.world = 7
        self.bridge.connection.tick = 0
        self.bridge.connection.request.side_effect = self.request
        self.bridge._action = partial(Bridge._action, self.bridge)
        self.bridge.read.side_effect = self.read
        self.bridge.face.side_effect = self.face
        self.bridge.select.side_effect = lambda index: self.view.update(selected=index)
        self.view = dict(world=7, save="b"*64, signals=dict(dimension="overworld", health=20),
                         grounded=True, flying=False, survival=True, offhand="air", selected=0,
                         x=.5, y=64, z=.5, yaw=30., pitch=0., hit=None, furnaceVersion=1,
                         furnaces=[station()], tables=[], furnace=True, empty=True,
                         **stock(raw_iron=3, coal=1, iron_ingot=2))
        self.commands = []
        self.output = stock(iron_ingot=5)
        self.failure = None

    def read(self, kind="state"):
        self.bridge.connection.tick += 1
        return dict(deepcopy(self.view), tick=self.bridge.connection.tick)

    def face(self, x, y, z):
        name = "crafting_table" if z == 1.5 else "furnace"
        self.view["hit"] = dict(id=name, x=0, y=64, z=int(z))

    def request(self, query):
        command, *args = query.split()
        self.commands.append(command)
        if command == "furnace":
            return self.read()
        self.assertEqual(args[:2], ["7", str(self.bridge.connection.tick)])
        self.bridge.connection.tick += 1
        if command == "closefurnace":
            return {}
        count = int(args[2])
        done = self.commands.count("smeltcheck") == 2
        if command == "smeltcheck" and self.failure:
            if isinstance(self.failure, Exception):
                raise self.failure
            return self.failure
        if done:
            self.view.update(self.output)
        return dict(smelt="done" if done else "waiting", completed=count if done else 0,
                    count=count, product="iron_ingot", progress=1 if done else .1)

    def test_collects_once_after_stable_menu_and_checks_exact_inventory(self):
        after = smelt(self.session, self.bridge, 3)
        self.assertEqual(_inventory(after), {"iron_ingot": 5})
        self.assertEqual(self.commands, ["furnace"]*3 +
                         ["smelt", "smeltcheck", "smeltcheck", "closefurnace"])
        self.assertEqual(self.session.check.call_args_list.count(call("next")), 1)
        self.bridge.use.assert_called_once()
        self.bridge.rotate.assert_called_once_with(30., 0.)
        self.session.report.assert_called_once_with("Smelted 3 iron ingots")

    def test_matching_planks_and_raw_iron_across_stacks(self):
        self.view.update(stock(raw_iron=1, oak_planks=1))
        self.view["items"][10:12] = ["raw_iron", "oak_planks"]
        self.view["counts"][10:12] = [2, 1]
        self.output = stock(iron_ingot=3)
        smelt(self.session, self.bridge, 3)
        self.assertEqual(self.commands.count("smelt"), 1)

    def test_supplied_furnace_does_not_require_a_table(self):
        self.view.update(stock(raw_iron=2, oak_planks=2, furnace=1), furnaces=[])
        self.output = stock(iron_ingot=2)

        def place(session, bridge, view, *, item, mining):
            self.assertEqual(item, "furnace")
            self.assertTrue(mining)
            self.view.update(stock(raw_iron=2, oak_planks=2), furnaces=[station()])
            return 0, 64, 2

        with patch("ix.smelting.place_station", side_effect=place):
            smelt(self.session, self.bridge, 2)
        self.bridge.workbench.assert_not_called()
        self.assertEqual(self.commands.count("smelt"), 1)

    def test_no_existing_furnace_and_too_little_cobblestone(self):
        self.view.update(stock(raw_iron=3, charcoal=1, cobblestone=7), furnaces=[])
        with self.assertRaisesRegex(Fault, "8 cobblestone"):
            smelt(self.session, self.bridge, 3)
        self.bridge.use.assert_not_called()
        self.bridge.workbench.assert_not_called()
        self.assertFalse(self.commands)

    def test_crafts_and_places_new_furnace_before_one_ingot(self):
        self.view.update(stock(raw_iron=1, charcoal=1, cobblestone=8, crafting_table=1),
                         furnaces=[])
        self.output = stock(iron_ingot=1)
        self.bridge.table_open.return_value = True

        def place(session, bridge, view, item="crafting_table", *, mining):
            self.assertTrue(mining)
            slot = self.view["items"].index(item)
            self.view["items"][slot], self.view["counts"][slot] = "air", 0
            if item == "crafting_table":
                self.view["tables"] = [station(1)]
                return 0, 64, 1
            self.view["furnaces"] = [station(3), station(2)]
            return 0, 64, 2

        def make(product):
            self.assertTrue(self.session.table_open)
            self.view.update(stock(raw_iron=1, charcoal=1, furnace=1))
            return made(product)

        self.bridge.workbench.side_effect = make
        with patch("ix.mining_tools.place_station", side_effect=place), \
             patch("ix.smelting.place_station", side_effect=place):
            smelt(self.session, self.bridge, 1)
        self.bridge.workbench.assert_called_once_with("furnace")
        self.bridge.close_table.assert_called_once()
        self.assertEqual(self.bridge.face.call_args, call(.5, 64.5, 2.5))
        self.assertEqual(self.bridge.use.call_count, 2)

    def test_rejects_missing_fuel_and_untrusted_state_before_input(self):
        for changes in (dict(furnaceVersion=True), dict(furnaceVersion=2),
                        dict(survival=False), dict(offhand="shield"),
                        stock(raw_iron=2, coal=1), stock(raw_iron=3, warped_planks=9),
                        stock(raw_iron=3, oak_planks=1, birch_planks=1)):
            with self.subTest(changes=changes):
                with patch.dict(self.view, changes), self.assertRaises(Fault):
                    smelt(self.session, self.bridge, 3)
        self.bridge.use.assert_not_called()
        self.bridge.select.assert_not_called()
        self.assertFalse(self.commands)

    def test_changed_target_prevents_use(self):
        self.bridge.face.side_effect = lambda *args: self.face(.5,64.5,3.5)
        with self.assertRaises(Fault):
            smelt(self.session, self.bridge, 3)
        self.bridge.use.assert_not_called()

    def test_occupied_furnace_gets_no_ingredients(self):
        self.view["empty"] = False
        with self.assertRaisesRegex(Fault, "empty furnace"):
            smelt(self.session, self.bridge, 3)
        self.assertEqual(self.commands, ["furnace"]*3 + ["closefurnace"])

    def test_cancellation_has_no_followup_actions(self):
        self.failure = Cancelled("Lost focus")
        with self.assertRaises(Cancelled):
            smelt(self.session, self.bridge, 3)
        self.assertEqual(self.commands, ["furnace"]*3 + ["smelt", "smeltcheck"])
        self.bridge.rotate.assert_not_called()

    def test_expired_batch_does_not_issue_more_actions(self):
        with patch("ix.smelting.time.monotonic", side_effect=[0, 1, 51]):
            with self.assertRaisesRegex(Fault, "too long"):
                smelt(self.session, self.bridge, 3)
        self.assertEqual(self.commands, ["furnace"]*3 + ["smelt"])
        self.bridge.rotate.assert_not_called()

    def test_failed_or_incomplete_batch_never_retried(self):
        for reply in (dict(smelt="failed", reason="Interrupted"),
                      dict(smelt="done", completed=1, count=3, product="iron_ingot", progress=1)):
            self.commands.clear()
            self.failure = reply
            with self.assertRaises(Fault):
                smelt(self.session, self.bridge, 3)
            self.assertEqual(self.commands.count("smelt"), 1)
            self.session.report.assert_not_called()

    def test_false_inventory_success_stops_without_further_input(self):
        self.output = stock(iron_ingot=4)
        with self.assertRaisesRegex(Fault, "inventory"):
            smelt(self.session, self.bridge, 3)
        self.bridge.rotate.assert_not_called()
        self.session.report.assert_not_called()
