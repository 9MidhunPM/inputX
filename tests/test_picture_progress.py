"""Exercise touch choices through the local planner with simulated Fabric observations."""
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from ix import goals, home
from ix.commands import parse
from ix.pictures import catalog
from tests.test_goals import World
from tests.test_pictures import tree, view


class PictureProgress(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", directory / "goals"))
        self.enterContext(patch.object(home, "HOMES", directory / "homes"))
        self.world = World()
        self.oak = dict(tree("oak", 15), y=76, aim=77.5)

    def board(self, trees=None, drops=None):
        state = self.world.read()
        if trees is None:
            trees = dict(state, trees=[self.oak])
        return catalog(state, trees, goals=goals, drops=drops)

    def test_each_picture_continue_checks_one_step_and_refreshes_the_goal(self):
        pages, choices = self.board()
        primary = pages["actions"]["cards"]
        self.assertNotIn("saved", pages["actions"])
        self.assertFalse(goals.DIRECTORY.exists())
        guide = pages["goal-pickaxe"]["cards"][0]
        self.world.run(*choices[guide["index"]].goal)
        self.assertEqual(self.world.sent, [])
        for i, expected in enumerate(("wood", "boards", "boards", "boards", "sticks", "table", "placed", "pick")):
            pages, choices = self.board()
            actions = pages["actions"]
            self.assertEqual(primary, actions["cards"])
            current = actions["saved"]
            self.assertEqual(current, pages["goals"]["saved"])
            self.assertEqual(current["nextId"], expected)
            self.assertEqual([s["id"] for s in current["steps"] if s["state"] == "next"], [expected])
            button = actions["more"][0]
            self.assertTrue(button["goalAction"])
            self.assertTrue(button["confirm"])
            self.assertEqual(button["caption"], current["nextLabel"])
            self.assertEqual(button["icon"], current["nextIcon"])
            if expected == "boards":
                self.assertNotIn("Make planks", [card["label"] for card in actions["more"]])
                self.assertIn("Make planks", [card["label"] for card in pages["bag"]["more"]])
            request = choices[button["index"]].goal
            self.assertEqual(request, ("", "continue"))
            self.assertEqual(len(self.world.sent), i)
            self.world.run(*request)
            self.assertEqual(len(self.world.sent), i + 1)
        pages, choices = self.board()
        current = pages["actions"]["saved"]
        self.assertTrue(current["done"])
        self.assertEqual(current["completedCount"], current["totalCount"])
        self.assertEqual(self.world.inventory["wooden_pickaxe"], 1)
        self.assertFalse(any(c.goal == ("", "continue") for c in choices))

    def test_no_tree_offers_turn_controls_and_no_harvest_until_recovery(self):
        self.world.run("wood", "guide")
        pages, choices = self.board(view(trees=[]))
        actions = pages["actions"]
        self.assertTrue(actions["saved"]["blocked"])
        self.assertEqual(actions["more"][0]["page"], "trees")
        self.assertEqual([choices[t["index"]].text for t in pages["trees"]["more"]],
                         ["turn left", "turn right"])
        for button in pages["goal-wood"]["cards"][1:]:
            self.assertTrue(button["disabled"])
            self.assertNotIn("index", button)
        for goal in (("", "continue"), ("wood", "help"), ("wood", "do")):
            self.assertFalse(any(c.goal == goal for c in choices))
        pages, choices = self.board()
        self.assertFalse(pages["actions"]["saved"]["blocked"])
        self.assertTrue(any(c.goal == ("", "continue") for c in choices))
        self.assertFalse(self.world.sent)

    def test_loose_logs_change_the_recommendation_only_in_this_world(self):
        self.world.run("wood", "guide")
        drop = dict(id="oak_log", x=1., y=76., z=11.)
        for world, expected in ((7, True), (8, False), (7.0, False)):
            pages, _ = self.board(view(trees=[]), view(world=world, drops=[drop]))
            current = pages["actions"]["saved"]
            self.assertEqual(current["looseLogs"], expected)
            self.assertEqual(current["blocked"], not expected)
            self.assertFalse(current["done"])
        self.assertFalse(self.world.sent)

    def test_another_save_cannot_supply_a_tree_or_a_pickup(self):
        self.world.run("wood", "guide")
        other = dict(self.world.read(), save="b"*64, trees=[self.oak],
                     drops=[dict(id="oak_log", x=1., y=76., z=11.)])
        pages, choices = self.board(other, other)
        self.assertFalse(pages["actions"]["saved"]["looseLogs"])
        self.assertFalse(pages["trees"]["cards"])
        self.assertFalse(any(c.pin for c in choices))

    def test_lost_supplies_offer_a_review_instead_of_continuing(self):
        self.world.inventory["oak_log"] = 3
        self.world.run("pickaxe", "guide")
        self.world.inventory.clear()
        pages, choices = self.board()
        actions = pages["actions"]
        self.assertTrue(actions["saved"]["blocked"])
        self.assertEqual(actions["more"][0]["page"], "goal-pickaxe")
        self.assertFalse(any(c.goal == ("", "continue") for c in choices))
        self.assertFalse(self.world.sent)

    def test_home_requires_consent_before_saving_replacing_or_walking(self):
        self.world.run("home", "guide")
        pages, choices = self.board()
        save = pages["actions"]["more"][0]
        self.assertTrue(save["confirm"])
        self.assertEqual(choices[save["index"]].text, "mark home")
        self.assertEqual(pages["move"]["cards"][3]["page"], "goal-home")
        self.assertFalse(home.HOMES.exists())
        home.HOMES.mkdir()
        path = home._file(home._identity(self.world.read()))
        path.write_text(json.dumps(dict(save=self.world.save, dimension=self.world.dimension, home=[.5, 76., .5])))
        pages, choices = self.board()
        go, replace = pages["goal-home"]["more"]
        self.assertTrue(go["confirm"] and replace["confirm"])
        self.assertEqual(choices[go["index"]].text, "go home")
        self.assertIn("Replace", replace["caption"])
        self.assertFalse(self.world.sent)
        button = pages["actions"]["more"][0]
        self.assertTrue(button["confirm"])
        self.world.run(*choices[button["index"]].goal)
        pages, _ = self.board()
        self.assertTrue(pages["actions"]["saved"]["atHome"])
        self.assertTrue(pages["actions"]["saved"]["done"])

    def test_pointed_tree_and_nearest_tree_are_independently_pinned(self):
        near, far = tree("birch", 2), tree("birch", 4)
        hit = dict(id="birch_log", x=0, y=65, z=4)
        pages, choices = catalog(view(), view(trees=[near, far], hit=hit))
        first, second = pages["trees"]["cards"][:2]
        self.assertEqual([first["label"], second["label"]], ["This tree", "Closest tree"])
        for card, z in ((first, 4), (second, 2)):
            self.assertIn("Birch", card["caption"])
            self.assertIn(str(z), card["caption"])
            for button in pages[card["page"]]["cards"]:
                choice = choices[button["index"]]
                self.assertEqual(choice.pin, ("tree", (0, 64, z)))
                self.assertEqual(choice.signature, (7, (0, 64, z, 5, "birch_log")))
                self.assertNotIn("pin", button)
                if parse(choice.text).action == "harvest":
                    self.assertTrue(button["confirm"])

    def test_aim_beyond_reach_uses_the_same_tree_for_look_walk_and_harvest(self):
        near = dict(tree("oak", 5), x=3)
        far = tree("spruce", 28)
        pages, choices = catalog(view(), view(trees=[near, far]))
        aimed = pages["trees"]["cards"][0]
        self.assertEqual(aimed["label"], "Near my aim")
        self.assertIn("Spruce", aimed["caption"])
        for button in pages[aimed["page"]]["cards"]:
            self.assertEqual(choices[button["index"]].pin, ("tree", (0, 64, 28)))

