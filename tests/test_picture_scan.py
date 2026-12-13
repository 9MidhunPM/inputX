"""An empty view offers a deliberate turn in place and never starts a harvest."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.commands import parse
from ix.pictures import catalog
from tests.test_goals import World
from tests.test_pictures import tree


class PictureScan(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.world = World()

    def test_desert_offers_one_confirmed_scan_and_keeps_manual_turns(self):
        state = self.world.read()
        pages, choices = catalog(state, dict(state, trees=[]), goals=goals)
        scan, = pages["trees"]["cards"]
        self.assertEqual((scan["label"], scan["icon"]), ("Look around", "around"))
        self.assertTrue(scan["confirm"])
        self.assertEqual(scan["detail"], "Turn in place to find a tree")
        choice = choices[scan["index"]]
        self.assertEqual(parse(choice.text).action, "scan_trees")
        self.assertIsNone(choice.goal)
        self.assertIsNone(choice.pin)
        self.assertEqual([choices[c["index"]].text for c in pages["trees"]["more"]], ["turn left", "turn right"])
        for goal in ("pickaxe", "wood", "survival"):
            page = pages["goal-" + goal]
            self.assertIn(scan, page["more"])
            self.assertTrue(all(c["disabled"] and "index" not in c for c in page["cards"][1:]))
        self.assertFalse(goals.DIRECTORY.exists())
        self.assertFalse(self.world.sent)

    def test_scan_is_absent_for_visible_unknown_or_unrelated_tree_data(self):
        state = self.world.read()
        empty = dict(state, trees=[])
        for snapshot in (None, state, dict(state, trees=[dict(tree("oak", 15), y=76)]),
                         dict(empty, save="b"*64), dict(empty, world=8),
                         dict(empty, signals={"dimension":"the_nether"})):
            with self.subTest(snapshot=snapshot):
                _, choices = catalog(state, snapshot, goals=goals)
                self.assertFalse(any(c.text == "look around for a tree" for c in choices))

    def test_goal_with_enough_material_or_loose_logs_never_suggests_a_scan(self):
        state = self.world.read()
        drops = dict(state, drops=[dict(id="oak_log", x=.5, y=76., z=11.)])
        pages, _ = catalog(state, dict(state, trees=[]), drops=drops, goals=goals)
        self.assertNotIn("Look around", [c["label"] for c in pages["goal-pickaxe"]["more"]])
        self.world.inventory["oak_log"] = 3
        state = self.world.read()
        pages, _ = catalog(state, dict(state, trees=[]), goals=goals)
        self.assertNotIn("Look around", [c["label"] for c in pages["goal-pickaxe"]["more"]])
