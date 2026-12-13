"""Run the picture goal through the application with a simulated Survival world."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ix import __main__ as app, goals, home
from ix.blocks import _inventory
from ix.desktop import Cancelled
from ix.pictures import catalog
from tests.test_harvest import Grove, item
from tests.test_station import hit, station
from tests.test_workbench import made


class Clearing(Grove):
    """Keep table, drops and inventory independent of the controller's memory."""
    supports_survival = has_signals = True

    def __init__(self):
        super().__init__()
        self.session.inventory_open = self.session.table_open = False
        self.session.memory = app.Memory()
        self.session.overlay = None
        self.give_logs = self.placed = self.opened = False
        self.interrupt_placement = False

    def check(self, op="poll", key=None, ms=None):
        if op != "next":
            super().check(op, key, ms)
        return SimpleNamespace(epoch=7, key="q" if self.held else "-")

    def break_block(self, block):
        super().break_block(block)
        if len(self.broken) == 3:
            self.drops = [item(z=10, number=3)]

    def read(self, query="state"):
        view = super().read(query)
        view.update(save="f"*64, survival=True, offhand="air")
        view["signals"]["dimension"] = "overworld"
        if query == "tables":
            view["tables"] = [station(12)] if self.placed else []
        if query != "trees":
            del view["trees"]
        elif self.broken:
            view["trees"] = []
        if query not in ("drops", "terrain"):
            del view["drops"]
        if self.placed and self.last_aim == (0, 64, 12):
            view["hit"] = hit(12)
        if query == "block" and self.items[self.selected] == "crafting_table":
            view.update(safePlace=True, heldBlock="crafting_table",
                        hit=dict(x=0, y=63, z=12, id="dirt", face="up"))
        return view

    def take(self, name, count):
        slot = self.items.index(name)
        assert self.counts[slot] >= count
        self.counts[slot] -= count
        if not self.counts[slot]:
            self.items[slot] = "air"

    def craft(self, before, target):
        ingredient, cost, product, amount = {
            "planks": ("oak_log", 1, "oak_planks", 4),
            "stick": ("oak_planks", 2, "stick", 4),
            "crafting_table": ("oak_planks", 4, "crafting_table", 1),
        }[target]
        self.take(ingredient, cost)
        self.add(product, amount)
        return made(product, amount)

    def use(self):
        if self.placed:
            assert self.last_aim == (0, 64, 12)
            self.opened = True
        else:
            assert self.items[self.selected] == "crafting_table"
            self.take("crafting_table", 1)
            self.placed = True
            if self.interrupt_placement:
                raise Cancelled("Stopped after placing the table")

    def inspect(self, x, y, z):
        if self.placed and (x, y, z) == (0, 64, 12):
            return "crafting_table"
        return super().inspect(x, y, z)

    def table_open(self):
        return self.opened

    def workbench(self, product):
        assert self.opened and product == "wooden_pickaxe"
        self.take("oak_planks", 3)
        self.take("stick", 2)
        self.add(product, 1)
        return made(product)

    def close_table(self):
        assert self.opened
        self.opened = False


class StarterJourney(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.game = Clearing()
        self.enterContext(patch.object(app.Profile, "read", return_value=self.game.session.profile))

    def choose(self, page, label):
        game = self.game
        pages, choices = catalog(game.read("tables"), game.read("trees"),
                                 drops=game.read("drops"), goals=goals)
        button, = [b for b in [*pages[page]["cards"], *pages[page]["more"]] if b["label"] == label]
        self.assertTrue(button["confirm"])
        choice = choices[button["index"]]
        choice.bind(game.session)
        args = SimpleNamespace(vision=False, debug=False, evidence=False)
        app.act(game.session, choice.text, None, args, goal=choice.goal)

    def assert_finished(self):
        game = self.game
        self.assertEqual(len(game.broken), 3)
        self.assertGreater(game.drop_tick, 0)
        self.assertTrue(game.placed)
        self.assertFalse(game.held or game.opened or game.session.table_open)
        self.assertEqual(_inventory(game.read()), {"wooden_pickaxe": 1, "oak_planks": 3, "stick": 2})
        progress = goals.preview(game.read("tables"))
        self.assertTrue(progress["done"])
        self.assertEqual(progress["completedCount"], 6)

    def test_pickaxe_from_empty_inventory_in_one_picture_request(self):
        self.assertFalse(_inventory(self.game.read()))
        self.choose("goal-pickaxe", "Do it")
        self.assert_finished()

    def test_stop_after_placement_then_continue_uses_existing_table(self):
        self.game.interrupt_placement = True
        with self.assertRaises(Cancelled):
            self.choose("goal-pickaxe", "Do it")
        self.assertIsNone(self.game.session.memory.table)
        self.assertFalse(self.game.held or self.game.opened)
        self.assertEqual(goals.preview(self.game.read("tables"))["nextId"], "pick")
        self.assertNotIn("wooden_pickaxe", self.game.items)
        self.choose("actions", "Continue task")
        self.assert_finished()
