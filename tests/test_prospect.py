"""Survival gear progression driven by inventory, with no live input or API."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock, patch

from ix import diamonds, mining, prospect
from ix.desktop import Fault
from tests.test_diamonds import Game, ore


class Prospecting(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(diamonds, "DIRECTORY", tmp / "diamonds"))
        self.enterContext(patch.object(mining, "_MINES", tmp / "mines"))
        self.session = Mock(memory=SimpleNamespace(mine=None), deadline=time.monotonic()+1200)
        self.game = Game()
        self.data = self.game.data
        self.data.update(furnaceVersion=1, tables=[{"x":1,"y":64,"z":0}])
        self.data["items"][0] = "wooden_pickaxe"
        self.data["items"][3], self.data["counts"][3] = "cobblestone", 12
        self.data["items"][4], self.data["counts"][4] = "raw_iron", 2
        self.data["items"][5], self.data["counts"][5] = "coal", 1
        self.data["ores"].insert(0, ore(item="iron_ore"))
        self.actions = []

    def craft(self, session, bridge, product):
        self.actions.append(product)
        self.data["items"][0] = product
        self.data["remaining"][0] = 120

    def smelt(self, session, bridge, count):
        self.assertEqual(self.data["counts"][4], count)
        self.data["items"][4] = "iron_ingot"
        self.actions.append("smelt")

    def test_wood_to_stone_to_iron_to_verified_diamond(self):
        original = self.game.break_block

        def take(hit):
            self.actions.append(hit["id"])
            if hit["id"] == "iron_ore":
                self.assertEqual(self.data["items"][0], "stone_pickaxe")
                self.data["counts"][4] += 1
                self.game.log.append("break")
                self.data["ores"].pop(0)
            else:
                self.assertEqual(self.data["items"][0], "iron_pickaxe")
                original(hit)

        self.game.break_block = take
        with (patch.object(prospect, "craft_pick", self.craft),
              patch("ix.mining_tools.craft_pick", self.craft),
              patch("ix.smelting.smelt", self.smelt)):
            diamonds.run(self.session, self.game)
        self.assertEqual(self.actions, ["stone_pickaxe","iron_ore","smelt","iron_pickaxe","diamond_ore"])
        self.assertEqual(self.data["counts"][1], 1)
        self.assertIsNone(diamonds.status(self.session, self.game))

    def test_unconfirmed_iron_or_crafting_never_grants_a_diamond_dig(self):
        with patch.object(prospect, "craft_pick"), self.assertRaisesRegex(Fault, "stone pickaxe"):
            diamonds.run(self.session, self.game)
        self.data["counts"][4] = 3
        with patch("ix.smelting.smelt"), self.assertRaisesRegex(Fault, "iron ingots"):
            diamonds.run(self.session, self.game)
        self.assertNotIn("break",self.game.log)
        self.assertEqual(diamonds.status(self.session,self.game)["phase"], "smelt")

    def test_changed_crosshair_or_damage_stops_before_iron_cut(self):
        self.data["items"][0] = "stone_pickaxe"
        for reason in ("changed","damage"):
            def update(kind, view):
                if kind == "block":
                    if reason == "changed":
                        view["hit"]["y"] += 1
                    else:
                        view["signals"]["health"] -= 1
            self.game.update = update
            with self.subTest(reason=reason), self.assertRaises(Fault):
                diamonds.run(self.session,self.game)
        self.assertNotIn("break", self.game.log)

    def test_unsupported_gear_does_not_trigger_blind_digging(self):
        self.data["items"][0] = "air"
        self.data["counts"][3] = 0
        with self.assertRaisesRegex(Fault,"wooden pickaxe"):
            diamonds.run(self.session,self.game)
        self.assertFalse(set(self.game.log) - {"state","ores"})

    def test_read_only_query_never_reports_iron_as_a_diamond(self):
        from ix.resource_goals import run
        from ix.commands import Command
        self.session.bridge = self.game
        self.data["ores"] = [ore(item="iron_ore")]
        run(self.session,Command("ore_view"))
        self.assertIn("No exposed diamonds",self.session.report.call_args.args[0])
        self.assertEqual(self.game.log, ["ores"])
