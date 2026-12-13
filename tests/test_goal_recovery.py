"""Offline goal recovery with changing Fabric observations and no input."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from tests.test_goals import World


class Drops(World):
    has_signals = True

    def __init__(self):
        super().__init__()
        self.drops = [dict(id="oak_log", entity=18, count=1, x=.5, y=76, z=12)]
        self.limits = []

    def read(self, kind="tables"):
        view = super().read()
        if kind == "drops":
            return dict(view, drops=self.drops.copy())
        return view

    def perform(self, text):
        if parse(text).action in {"harvest", "pickup"}:
            self.limits.append(self.session.harvest_limit)
        if parse(text).action == "pickup":
            self.sent.append(text)
            self.inventory["oak_log"] += self.drops.pop()["count"]
        else:
            super().perform(text)


class GoalRecovery(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.m = World()

    def mark(self, point):
        home.HOMES.mkdir(exist_ok=True)
        view = self.m.read()
        home._file(home._identity(view)).write_text(json.dumps(
            dict(save=self.m.save, dimension=self.m.dimension, home=point)))

    def test_card_progress_reflects_each_verified_step(self):
        m = self.m
        m.run("pickaxe", "guide")
        m.inventory.update(oak_log=1, oak_planks=3, stick=2)
        for step in ("boards", "table", "placed", "pick", ""):
            info = m.preview()
            self.assertEqual(info["nextId"], step)
            self.assertLessEqual(len(info["nextLabel"]), 20)
            self.assertLessEqual(len(info["hint"]), 66)
            self.assertFalse(info["blocked"])
            self.assertEqual(info["totalCount"], len(info["steps"]))
            self.assertEqual(info["completedCount"], len(info["completed"]))
            self.assertEqual([s["id"] for s in info["steps"] if s["state"] == "next"],
                             [step] if step else [])
            for card in info["steps"]:
                self.assertTrue((goals.ROOT / "ix/art" / (card["icon"] + ".svg")).is_file())
            m.run(mode="continue")
        self.assertEqual(len(m.sent), 4)

    def test_interrupted_placement_does_not_craft_or_place_a_duplicate(self):
        m = self.m
        m.inventory.update(oak_planks=3, stick=2, crafting_table=1)

        def interrupt(text):
            m.perform(text)
            raise Cancelled("focus")

        with self.assertRaises(Cancelled):
            m.run("pickaxe", "do", interrupt)
        m.world += 1
        self.assertEqual(m.preview()["nextId"], "pick")
        self.assertEqual(m.sent, ["place the crafting table"])
        m.run(mode="continue")
        self.assertEqual(m.sent[-1], "make a wooden pickaxe")
        self.assertTrue(m.preview()["done"])

    def test_old_table_out_of_reach_wont_silently_restart_woodcutting(self):
        m = self.m
        m.inventory.update(oak_planks=3, stick=2)
        table = dict(x=0, y=76, z=11)
        m.tables.append(table)
        m.run("pickaxe", "guide")
        m.tables.clear()
        for mode in ("status", "guide", "continue", "help", "do"):
            self.assertIn("closer", m.run(mode=mode))
            self.assertTrue(m.preview()["blocked"])
        self.assertFalse(m.sent)
        m.tables.append(table)
        m.run(mode="do")
        self.assertEqual(m.sent, ["make a wooden pickaxe"])

    def test_lost_supplies_require_review_but_manual_recovery_is_recognized(self):
        m = self.m
        m.inventory["oak_log"] = 3
        m.run("pickaxe", "guide")
        m.inventory.clear()
        self.assertIn("supplies changed", m.run(mode="continue"))
        self.assertTrue(m.preview()["blocked"])
        m.inventory.update(oak_planks=9)
        self.assertFalse(m.preview()["blocked"])
        m.run(mode="help")
        self.assertEqual(m.sent, ["craft sticks"])

    def test_changed_home_is_neither_reached_nor_followed_on_restart(self):
        m = self.m
        self.assertFalse(m.preview("home")["homeSaved"])
        self.assertEqual(m.preview("home")["nextId"], "marker")
        self.mark([.5, 76., .5])
        m.run("home", "guide")
        self.assertTrue(m.preview()["homeSaved"])
        self.assertFalse(m.preview()["atHome"])
        m.world += 1
        self.mark(m.pos)
        self.assertTrue(m.preview()["blocked"])
        self.assertFalse(m.preview()["done"])
        self.assertTrue(m.preview("home")["atHome"])
        self.assertIn("home changed", m.run())
        m.pos = (.5, 76., 5.5)
        self.assertIn("home changed", m.run(mode="continue"))
        self.assertFalse(m.sent)
        m.run("home", "guide")
        self.assertFalse(m.preview()["blocked"])
        self.assertIn("5.0 blocks", m.preview()["hint"])

    def test_help_uses_visible_logs_even_with_no_tree(self):
        m = Drops()
        info = goals.preview(dict(m.read("drops"), trees=[]), "wood")
        self.assertFalse(info["blocked"])
        self.assertTrue(info["looseLogs"])
        self.assertEqual(info["nextLabel"], "Pick up logs")
        m.run("wood", "guide")
        self.assertFalse(m.sent)
        m.run(mode="continue")
        self.assertEqual(m.sent, ["pick up the wood"])
        self.assertEqual(m.limits, [1])
        self.assertNotIn("harvest_limit", vars(m.session))
        self.assertTrue(m.preview()["done"])

    def test_partial_pickup_reduces_first_pickaxe_harvest(self):
        m = Drops()
        m.gain = 2
        m.run("pickaxe", "do")
        self.assertEqual(m.sent[:2], ["pick up the wood", "mine the nearest tree"])
        self.assertEqual(m.limits, [3, 2])
        self.assertTrue(m.preview()["done"])

    def test_distant_inaccessible_or_stripped_logs_do_not_trigger_pickup(self):
        m = Drops()
        m.drops = [dict(m.drops[0], **change) for change in (
            dict(x=14), dict(y=78), dict(id="stripped_oak_log"), dict(id="cobblestone"))]
        info = goals.preview(dict(m.read("drops"), trees=[]), "pickaxe")
        self.assertTrue(info["blocked"])
        self.assertFalse(info["looseLogs"])
        self.assertIn("tree", info["hint"])
        m.run("pickaxe", "help")
        self.assertEqual(m.sent, ["mine the nearest tree"])
        self.assertEqual(m.limits, [3])

    def test_cancelled_harvest_clears_limit_and_never_auto_retries(self):
        m = self.m
        m.inventory["oak_log"] = 2

        def interrupt(text):
            self.assertEqual(m.session.harvest_limit, 1)
            raise Cancelled("focus")

        with self.assertRaises(Cancelled):
            m.run("pickaxe", "do", interrupt)
        self.assertNotIn("harvest_limit", vars(m.session))
        self.assertFalse(m.preview()["done"])
        m.run()
        self.assertFalse(m.sent)

    def test_world_change_between_table_and_drop_checks_cannot_trigger_input(self):
        m = Drops()
        stale = dict(m.read("drops"), world=9)
        with patch.object(m, "read", side_effect=[m.read(), stale]), self.assertRaises(Fault):
            m.run("pickaxe", "do")
        self.assertFalse(m.sent)
        self.assertEqual(m.preview(), {})

    def test_ground_and_inventory_blockers_clear_on_next_observation(self):
        m = self.m
        m.inventory.update(oak_planks=3, stick=2, crafting_table=1)
        self.assertIn("other hand", goals.preview(dict(m.read(), offhand="stick"), "pickaxe")["hint"])
        m.grounded = False
        self.assertIn("ground", m.run("pickaxe", "do"))
        self.assertFalse(m.sent)
        m.grounded = True
        m.run(mode="help")
        self.assertEqual(m.sent, ["place the crafting table"])
