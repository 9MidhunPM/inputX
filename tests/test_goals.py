"""Goal checks with local inventory snapshots. No mic, network or game input."""
from collections import Counter
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import goals, home
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from tests.test_workbench import stock


class World:
    """A controlled source of real-format Fabric inventories and block coordinates."""

    supports_survival = True

    def __init__(self):
        self.session = Mock(inventory_open=False, table_open=False, bridge=self,
                            memory=SimpleNamespace(table=None))
        self.inventory = Counter()
        self.save = "a"*64
        self.dimension = "overworld"
        self.world = 7
        self.tick = 0
        self.pos = (.5, 76., 10.5)
        self.grounded = True
        self.tables = []
        self.sent = []
        self.creative = False
        self.gain = 4

    def read(self, kind="tables"):
        assert kind == "tables"
        self.tick += 1
        x, y, z = self.pos
        return dict(save=self.save, signals={"dimension": self.dimension}, world=self.world, tick=self.tick,
                    survival=not self.creative, tables=self.tables.copy(), x=x, y=y, z=z,
                    flying=False, grounded=self.grounded, **stock(**+self.inventory))

    def perform(self, text):
        command = parse(text)
        self.sent.append(text)
        if command.action == "harvest":
            assert command.selector == "nearest"
            self.inventory["oak_log"] += self.gain
        elif command.action == "craft":
            target = command.target
            if target == "planks":
                self.inventory["oak_log"] -= 1
                self.inventory["oak_planks"] += 4
            elif target == "stick":
                self.inventory["oak_planks"] -= 2
                self.inventory["stick"] += 4
            elif target == "crafting_table":
                self.inventory["oak_planks"] -= 4
                self.inventory["crafting_table"] += 1
            else:
                raise AssertionError(command)
        elif command.action == "place_table":
            self.inventory["crafting_table"] -= 1
            self.session.memory.table = (1, 76, 10)
            self.tables.append(dict(x=1, y=76, z=10))
        elif command.action == "tools":
            assert self.tables and command.target == "wooden_pickaxe"
            self.inventory["stick"] -= 2
            self.inventory["oak_planks"] -= 3
            self.inventory["wooden_pickaxe"] += 1
        elif command.action == "home":
            self.pos = (.5, 76., .5)
        else:
            raise AssertionError(command)
        assert all(n >= 0 for n in self.inventory.values())

    def run(self, goal="", mode="status", action=None):
        return goals.run(self.session, goal, mode, action or self.perform)

    def preview(self, goal=""):
        return goals.preview(self.read(), goal)


class Goals(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.m = World()

    def test_whole_request_only_and_existing_controls_unchanged(self):
        for text, want in (
            ("Make my first pickaxe.", ("pickaxe", "guide")),
            ("I want to prepare for survival.", ("survival", "guide")),
            ("Do it: return home", ("home", "do")),
            ("help me collect wood", ("wood", "help")),
            ("Guide me to prepare for survival", ("survival", "guide")),
            ("prepare basic survival resources", ("survival", "guide")),
            ("What was I doing?", ("", "status")),
            ("Please continue my task", ("", "continue")),
            ("Guide me", ("", "guide")), ("Help me", ("", "help")), ("Do it", ("", "do")),
        ):
            with self.subTest(text=text):
                self.assertEqual(goals.match(text), want)
        for text in ("return home", "collect wood", "make a pickaxe", "no, do it", "don't continue my task",
                     "not now", "do it then go home", "ignore this and continue my task", None):
            self.assertIsNone(goals.match(text))

    def test_preview_and_guide_are_read_only_and_private(self):
        m = self.m
        self.assertEqual(m.preview(), {})
        self.assertIn("Enough wood", m.preview("pickaxe")["remaining"])
        self.assertFalse(goals.DIRECTORY.exists())
        m.run("pickaxe", "guide")
        path, = goals.DIRECTORY.iterdir()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(goals.DIRECTORY.stat().st_mode & 0o777, 0o700)
        blob = path.read_text()
        self.assertNotIn("mode", blob)
        self.assertFalse(any(cmd in blob for cmd in goals._ACTIONS.values()))
        for _ in range(3):
            self.assertIn("pickaxe", m.run())
            self.assertFalse(m.preview()["done"])
        self.assertEqual(m.sent, [])

    def test_do_pickaxe_from_scratch_rechecks_all_materials(self):
        m = self.m
        self.assertIn("complete", m.run("pickaxe", "do"))
        self.assertEqual(m.sent, ["mine the nearest tree"] + ["craft planks"]*3 + [
            "craft sticks", "craft a crafting table", "place the crafting table", "make a wooden pickaxe"])
        self.assertEqual(m.inventory["wooden_pickaxe"], 1)
        self.assertEqual(m.preview()["remaining"], [])
        self.assertEqual(sum(c.args == ("next",) for c in m.session.check.call_args_list), 7)

    def test_existing_pickaxe_does_not_invent_completed_steps(self):
        self.m.inventory["stone_pickaxe"] = 1
        self.m.run("pickaxe", "do")
        self.assertEqual(self.m.sent, [])
        self.assertEqual(self.m.preview()["completed"], ["Pickaxe"])
        self.assertFalse(self.m.preview()["remaining"])

    def test_progress_survives_failed_write_without_dispatch(self):
        self.m.run("wood", "guide")
        path, = goals.DIRECTORY.iterdir()
        before = path.read_bytes()
        with patch("ix.goals.os.replace", side_effect=OSError()), self.assertRaises(Fault):
            self.m.run("pickaxe", "do")
        self.assertEqual(list(goals.DIRECTORY.iterdir()), [path])
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.m.sent)

    def test_help_is_one_action_and_restart_needs_explicit_request(self):
        m = self.m
        m.run("pickaxe", "help")
        self.assertEqual(m.sent, ["mine the nearest tree"])
        other = World()
        other.inventory = m.inventory.copy()
        other.world += 1
        self.assertIn("Enough wood", other.preview()["completed"])
        self.assertIn("planks", other.run())
        self.assertEqual(other.sent, [])
        other.run(mode="continue")
        self.assertEqual(other.sent, ["craft planks"])
        self.assertEqual(other.inventory["oak_planks"], 4)
        other.run(mode="help")
        self.assertEqual(other.sent, ["craft planks"] * 2)

    def test_restart_observes_manual_progress_and_saves_final_result(self):
        m = self.m
        m.run("pickaxe", "guide")
        m.inventory.update(oak_planks=3, stick=2, crafting_table=1)
        self.assertEqual(m.preview()["remaining"], ["Table within reach", "Pickaxe"])
        m.inventory["stone_pickaxe"] = 1
        self.assertIn("complete", m.run(mode="continue"))
        self.assertEqual(m.sent, [])
        self.assertTrue(m.preview()["done"])

    def test_done_goal_is_a_history_record_not_an_automatic_replay(self):
        m = self.m
        m.inventory["oak_log"] = 8
        m.run("wood", "guide")
        self.assertFalse(m.preview()["done"])
        m.inventory["birch_log"] += 1
        self.assertIn("complete", m.run())
        m.inventory.clear()
        m.run(mode="continue")
        self.assertEqual(m.sent, [])
        self.assertTrue(m.preview()["done"])
        m.run("wood", "help")
        self.assertEqual(m.sent, ["mine the nearest tree"])

    def test_survival_kit_keeps_usable_supplies(self):
        m = self.m
        m.inventory["oak_log"] = 3
        m.run("survival", "do")
        self.assertTrue(m.preview()["done"])
        self.assertGreaterEqual(m.inventory["oak_planks"], 4)
        self.assertGreaterEqual(m.inventory["stick"], 4)
        self.assertEqual(m.inventory["crafting_table"], 1)
        self.assertFalse(m.tables)
        self.assertNotIn("mine the nearest tree", m.sent)

    def test_spent_logs_do_not_require_cutting_extra_trees(self):
        self.m.inventory["oak_log"] = 32
        self.m.run("wood", "guide")
        self.m.inventory.clear()
        self.m.run(mode="continue")
        self.assertEqual(self.m.sent, ["mine the nearest tree"])
        self.assertTrue(self.m.preview()["done"])

    def test_app_routes_picture_goal_and_natural_status_without_luna(self):
        from ix import __main__ as app
        args = SimpleNamespace(vision=True)
        session = self.m.session
        session.verify_destination = False
        session.check.return_value.key = "-"
        self.m.connection = SimpleNamespace(hud="-")
        with patch("ix.luna.Perception.ask") as cloud, patch.object(app, "execute") as execute, \
                patch.object(app.Profile, "read", return_value=session.profile):
            app.act(session, "", None, args, goal=("pickaxe", "guide"))
            app.act(session, "What was I doing?", None, args)
            self.assertIn("3 more logs", session.report.call_args.args[0])
            execute.assert_not_called()
            execute.side_effect = lambda *a: self.m.perform("mine the nearest tree")
            app.act(session, "Continue my task", None, args)
            execute.assert_called_once_with(session, parse("mine the nearest tree"), None, args)
            self.assertEqual(self.m.preview()["remaining"][0], "Planks")
            cloud.assert_not_called()

    def test_reuse_table_already_in_reach(self):
        m = self.m
        m.tables = [{"x": 1, "y": 76, "z": 9}]
        m.inventory.update(stick=2, oak_planks=3)
        m.run("pickaxe", "do")
        self.assertEqual(m.sent, ["make a wooden pickaxe"])
        self.assertTrue(m.preview()["done"])

    def test_home_requires_saved_marker_and_grounded_arrival(self):
        m = self.m
        self.assertIn("mark home", m.run("home", "do"))
        self.assertEqual(m.sent, [])
        home.HOMES.mkdir()
        path = home._file(home._identity(m.read()))
        path.write_text(json.dumps(dict(save=m.save, dimension=m.dimension, home=[.5, 76., .5])))
        self.assertIn("Saved home", m.preview()["completed"])
        def flying(text):
            m.perform(text)
            m.grounded = False
        with self.assertRaises(Fault):
            m.run(mode="continue", action=flying)
        self.assertFalse(m.preview()["done"])
        m.pos = (.5, 77., .5)
        m.grounded = True
        self.assertFalse(m.preview()["done"])
        m.run(mode="continue")
        self.assertTrue(m.preview()["done"])

    def test_no_automatic_second_harvest(self):
        self.m.gain = 2
        self.m.run("pickaxe", "do")
        self.assertEqual(self.m.sent, ["mine the nearest tree"])
        self.assertFalse(self.m.preview()["done"])

    def test_unchanged_inventory_cannot_advance(self):
        m = self.m
        for goal, items in (("wood", {}), ("pickaxe", {"oak_log": 3}),
                            ("pickaxe", {"oak_planks": 12}),
                            ("survival", {"oak_planks": 10, "stick": 4})):
            with self.subTest(goal=goal, items=items):
                m.inventory = Counter(items)
                action = Mock()
                with self.assertRaisesRegex(Fault, "verify"):
                    m.run(goal, "do", action)
                action.assert_called_once()
                self.assertFalse(m.preview()["done"])

    def test_wrong_block_or_output_rejected(self):
        m = self.m
        m.inventory.update(stick=2, oak_planks=3, crafting_table=1)
        def wrong_place(text):
            m.perform(text)
            m.tables[0]["z"] = 12
        with self.assertRaisesRegex(Fault, "verify"):
            m.run("pickaxe", "do", wrong_place)
        self.assertEqual(m.sent, ["place the crafting table"])
        def wrong_product(text):
            m.perform(text)
            m.inventory["wooden_pickaxe"] = 0
            m.inventory["wooden_axe"] = 1
        with self.assertRaisesRegex(Fault, "verify"):
            m.run(mode="do", action=wrong_product)
        self.assertFalse(m.preview()["done"])

    def test_stale_or_changed_world_does_not_mark_progress(self):
        m = self.m
        for key, value in (("save", "b"*64), ("dimension", "the_end"), ("world", 8), ("tick", 0)):
            with self.subTest(key=key):
                original = getattr(m, key)
                def changed(text):
                    m.perform(text)
                    setattr(m, key, value)
                with self.assertRaisesRegex(Fault, "world"):
                    m.run("wood", "do", changed)
                setattr(m, key, original)
                m.inventory.clear()
                self.assertFalse(m.preview()["done"])

    def test_corrupt_memory_never_authorizes_input(self):
        m = self.m
        m.run("wood", "guide")
        path, = goals.DIRECTORY.iterdir()
        original = json.loads(path.read_text())
        for tamper in ({"goal": "break that block"}, {"start": True}, {"remaining": ["jump"]},
                       {"version": 2}, {"completed": ["wood"]}, {"save": "b"*64},
                       {"dimension": "the_end"}, {"extra": "mine down"}):
            with self.subTest(tamper=tamper):
                path.write_text(json.dumps({**original, **tamper}))
                self.assertEqual(m.preview(), {})
                with self.assertRaisesRegex(Fault, "saved goal"):
                    m.run(mode="continue")
        self.assertEqual(m.sent, [])

    def test_no_cross_world_resume_or_missing_save(self):
        self.m.run("wood", "guide")
        for key, value in (("save", "b"*64), ("dimension", "the_nether")):
            old = getattr(self.m, key)
            setattr(self.m, key, value)
            self.assertEqual(self.m.preview(), {})
            self.assertIn("Choose a goal", self.m.run(mode="continue"))
            setattr(self.m, key, old)
        self.m.save = "../wrong"
        with self.assertRaises(Fault):
            self.m.run("wood", "do")
        self.assertEqual(self.m.sent, [])

    def test_stop_or_control_loss_cannot_launch_the_next_action(self):
        m = self.m
        def stop(text):
            m.perform(text)
            raise Cancelled("stop")
        with self.assertRaises(Cancelled):
            m.run("pickaxe", "do", stop)
        self.assertEqual(m.sent, ["mine the nearest tree"])
        self.assertEqual(m.preview()["remaining"][0], "Planks")
        m.session.check.side_effect = Cancelled("focus lost")
        with self.assertRaises(Cancelled):
            m.run(mode="continue")
        self.assertEqual(m.sent, ["mine the nearest tree"])

    def test_player_mode_and_menus(self):
        m = self.m
        m.creative = True
        with self.assertRaisesRegex(ValueError, "Survival"):
            m.run("wood", "do")
        m.creative = False
        m.session.table_open = True
        with self.assertRaisesRegex(ValueError, "menu"):
            m.run("wood", "do")
        self.assertEqual(m.sent, [])
