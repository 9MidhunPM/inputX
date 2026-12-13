"""Picture approvals bound to the action reviewed before the game resumed."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ix import __main__ as app, goals, home
from ix.desktop import Fault
from ix.pictures import catalog
from tests.test_goal_recovery import Drops
from tests.test_home import Walker
from tests.test_pictures import tree, view
from tests.test_starter_journey import Clearing
from tests.test_workbench import stock


def choose(board, page, label):
    pages, choices = board
    card, = [c for c in [*pages[page]["cards"], *pages[page]["more"]] if c["label"] == label]
    return choices[card["index"]]


class Review(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.m = Drops()

    def board(self):
        return catalog(self.m.read(), trees=dict(self.m.read(), trees=[tree("oak", 15)]),
                       drops=self.m.read("drops"), goals=goals)

    def test_confirmed_pickup_cannot_become_woodcutting(self):
        self.m.run("wood", "guide")
        for page, label in (("actions", "Continue task"), ("goal-wood", "Help me"),
                            ("goal-wood", "Do it")):
            with self.subTest(label=label):
                choice = choose(self.board(), page, label)
                self.assertTrue(choice.review.pickup)
                choice.bind(self.m.session)
                drop = self.m.drops.pop()
                with self.assertRaisesRegex(Fault, "task changed"), patch.object(goals, "_save") as save:
                    self.m.run(*choice.goal)
                save.assert_not_called()
                self.assertFalse(self.m.sent)
                self.m.drops.append(drop)

    def test_supplies_and_task_changes_require_another_confirmation(self):
        self.m.drops.clear()
        self.m.run("pickaxe", "guide")
        button = choose(self.board(), "actions", "Continue task")
        self.m.inventory["oak_log"] = 1  # Same step, different number to cut.
        button.bind(self.m.session)
        for count in (1, 3):
            self.m.inventory["oak_log"] = count
            with self.assertRaisesRegex(Fault, "task changed"):
                self.m.run(*button.goal)
        self.m.inventory.clear()
        self.m.session.goal_review = None
        self.m.run("survival", "guide")
        button.bind(self.m.session)
        with self.assertRaisesRegex(Fault, "task changed"):
            self.m.run(*button.goal)
        self.assertEqual(self.m.preview()["id"], "survival")
        self.assertFalse(self.m.sent)

    def test_review_stays_off_the_wire_and_rejects_stale_world_or_time(self):
        board = self.board()
        payload = json.dumps(board[0])
        self.assertNotIn(self.m.save, payload)
        self.assertNotIn("review", payload)
        self.assertNotIn("signature", payload)
        button = choose(board, "goal-pickaxe", "Help me")
        button.bind(self.m.session)
        for attr, value in (("save", "e"*64), ("world", 88), ("dimension", "end"), ("tick", -5)):
            with self.subTest(attr=attr), patch.object(self.m, attr, value):
                with self.assertRaises(Fault), patch.object(goals, "_save") as save:
                    self.m.run(*button.goal)
                save.assert_not_called()
        self.assertFalse(self.m.sent)

    def test_fresh_pickup_dispatches_one_step_and_stops(self):
        button = choose(self.board(), "goal-pickaxe", "Help me")
        button.bind(self.m.session)
        self.m.tick += 75
        self.m.run(*button.goal)
        self.assertEqual(self.m.sent, ["pick up the wood"])
        self.assertEqual(self.m.preview()["nextId"], "wood")
        with self.assertRaisesRegex(Fault, "task changed"):
            self.m.run(*button.goal)
        self.assertEqual(len(self.m.sent), 1)

    def test_changed_home_cannot_be_adopted_or_overwritten_by_an_old_choice(self):
        walker = Walker()
        walker.mark()
        walker.z = 6.5
        snapshot = dict(walker.read("terrain"), survival=True, **stock())
        board = catalog(snapshot, goals=goals)
        old_go = choose(board, "move", "Go home")
        old_save = choose(board, "move", "Save home")
        old_goal = choose(board, "goal-home", "Help me")
        walker.z = 4.5
        walker.mark()
        walker.z = 6.5
        for choice, action in ((old_go, walker.go_home), (old_save, walker.mark)):
            choice.bind(walker.session)
            with self.assertRaisesRegex(Fault, "home marker"):
                action()
        old_goal.bind(walker.session)
        walker.supports_survival = True
        walker.session.inventory_open = walker.session.table_open = False
        walker.disturb = lambda v: v.update(survival=True, **stock())
        with self.assertRaisesRegex(Fault, "home marker"):
            goals.run(walker.session, *old_goal.goal, self.fail)
        self.assertEqual(home.saved(home._identity(snapshot)), (.5, 64, 4.5))
        self.assertFalse(walker.events)

    def test_save_home_detects_player_changed_block_while_choosing(self):
        walker = Walker()
        snapshot = dict(walker.read("terrain"), survival=True, **stock())
        choice = choose(catalog(snapshot, goals=goals), "move", "Save home")
        choice.bind(walker.session)
        walker.z += 1
        with self.assertRaisesRegex(Fault, "position changed"):
            walker.mark()
        self.assertFalse(home.HOMES.exists())


class SelectTrunk(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))

    def test_same_species_tie_is_still_selectable_and_ordered_left_to_right(self):
        trunks = [dict(tree("oak", 5), x=x) for x in (-2, 2)]
        pages, choices = catalog(view(), view(trees=trunks))
        cards = pages["trees"]["cards"]
        self.assertEqual(len(cards), 2)
        for card, direction, x in zip(cards, ("Left", "Right"), (2, -2)):
            self.assertTrue(card["caption"].startswith(direction))
            for action in pages[card["page"]]["cards"]:
                self.assertEqual(choices[action["index"]].pin, ("tree", (x, 64, 5)))

    def test_browsing_is_bounded_and_wraps_around_north(self):
        trunks = [dict(tree("oak", -z), x=(-1)**z) for z in range(2, 23)]
        pages, choices = catalog(view(), view(yaw=179, trees=trunks[::-1]))
        cards = pages["positions"]["cards"]
        self.assertEqual(len(cards), 8)
        self.assertIn("Left", cards[0]["caption"])
        self.assertIn("Right", cards[-1]["caption"])
        pins = {choices[pages[c["page"]]["cards"][1]["index"]].pin for c in cards}
        self.assertEqual({-p[1][2] for p in pins}, set(range(2, 10)))

    def test_ambiguous_goal_can_be_resolved_only_by_choosing_a_trunk(self):
        game = Clearing()
        goals.run(game.session, "wood", "guide", self.fail)
        trees = game.read("trees")
        trees["trees"] = [dict(game.tree, x=x) for x in (2, -2)]
        pages, choices = catalog(game.read("tables"), trees, goals=goals)
        self.assertTrue(pages["actions"]["saved"]["blocked"])
        self.assertEqual(pages["actions"]["more"][0]["page"], "trees")
        actions = [c for c in choices if c.goal == ("", "continue")]
        self.assertEqual({c.pin for c in actions}, {("tree", (x, 64, 7)) for x in (2, -2)})
        self.assertTrue(all(c.review is not None for c in actions))
        trees["signals"]["dimension"] = "the_end"
        pages, choices = catalog(game.read("tables"), trees, goals=goals)
        self.assertFalse(pages["trees"]["cards"])
        self.assertFalse(any(c.pin or c.goal == ("", "continue") for c in choices))

    def test_goal_can_collect_one_log_from_a_deliberately_more_distant_tree(self):
        game = Clearing()
        game.give_logs = True
        goals.run(game.session, "wood", "guide", self.fail)
        game.disturb = lambda v: v.get("trees", []).append(dict(game.tree, x=2, z=3))
        board = catalog(game.read("tables"), game.read("trees"), drops=game.read("drops"), goals=goals)
        pages, choices = board
        card, = [card for card in pages["positions"]["cards"] if "Ahead" in card["caption"]]
        action, = pages[card["page"]]["more"]
        self.assertTrue(action["confirm"])
        self.assertIn("one oak log", action["detail"])
        choice = choices[action["index"]]
        choice.bind(game.session)
        self.assertEqual(choice.pin, ("tree", (0, 64, 7)))
        with patch.object(app.Profile, "read", return_value=game.session.profile):
            app.act(game.session, choice.text, None, SimpleNamespace(vision=False, debug=False, evidence=False), goal=choice.goal)
        self.assertEqual(game.broken, [("oak_log", 65)])
        self.assertTrue(goals.preview(game.read("tables"))["done"])
        self.assertFalse(game.held)

    def test_goal_rejects_replaced_trunk_even_if_the_new_one_is_nearest(self):
        game = Clearing()
        board = catalog(game.read("tables"), game.read("trees"), drops=game.read("drops"), goals=goals)
        choice = choose(board, "goal-wood", "Help me")
        choice.bind(game.session)
        game.tree["height"] -= 1
        with patch.object(app.Profile, "read", return_value=game.session.profile):
            with self.assertRaisesRegex(Fault, "tree changed"):
                app.act(game.session, choice.text, None, SimpleNamespace(vision=False, debug=False, evidence=False), goal=choice.goal)
        self.assertFalse(game.events or game.broken)
