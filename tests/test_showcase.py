"""A simulated five-minute run through the real offline controllers."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import __main__ as app, goals, home, mining, showcase
from ix.blocks import _inventory
from ix.desktop import Cancelled, Fault, Session
from ix.overlay import Overlay
from tests.test_animal import mob
from tests.test_mining import Hill
from tests.test_starter_journey import Clearing
from tests.test_terrain import scene
from tests.test_workbench import made


class Landscape(Clearing):
    """Continuous world clock and inventory across the grove, staircase and pasture."""
    supports_mining = supports_livestock = supports_animal_tracking = True
    monitor = None

    def __init__(self):
        super().__init__()
        self.hill = Hill()
        self.underground = False
        self.elapsed = 0.
        self.actions, self.chapters, self.hits = [], [], []
        self.animals = 4
        self.lock = None
        self.animal_health = 4
        self.health = 20
        self.save = "f"*64
        self.session.state = SimpleNamespace(epoch=7)
        self.session.deadline = 90.
        self.session.step_label = ""
        self.session.wait.side_effect = self.wait
        self.session.progress.side_effect = self.progress
        self.session.overlay = SimpleNamespace(mic=False, chapter=None, show=Mock())
        self.session.goal_review = None
        self.session.tree_signature = None
        self.last_aim = (0, 63, 12)
        self.face = self.facing

    def wait(self, seconds):
        self.elapsed += seconds
        self.session.check()

    def progress(self, title, stage):
        chapter = self.session.overlay.chapter
        if chapter and (not self.chapters or self.chapters[-1] != chapter[0]):
            self.chapters.append(chapter[0])

    def facing(self, *point):
        if self.underground:
            self.hill.face(*point)
        else:
            self.aim(*point)
            x, y, z = point
            self.pitch = math.degrees(math.atan2(65.62-y, math.hypot(x-self.x, z-self.z)))

    def select(self, index):
        self.selected = index
        if self.underground:
            self.hill.held = int(self.items[index] != "wooden_pickaxe")

    def inspect(self, *pos):
        if self.underground:
            return self.hill.inspect(*pos)
        return super().inspect(*pos)

    def break_block(self, hit):
        if self.underground:
            self.hill.break_block(hit)
        else:
            super().break_block(hit)

    def workbench(self, product):
        if product != "stone_pickaxe":
            return super().workbench(product)
        assert self.opened
        self.take("cobblestone", 3)
        self.take("stick", 2)
        self.add(product, 1)
        return made(product)

    def track_animal(self, entity, stamp):
        assert (entity, stamp) == (42+len(self.hits)//2, 94)
        self.lock = entity
        return {"locked": True}

    def interact_animal(self, entity):
        assert self.lock == entity
        self.hits.append(entity)
        self.animal_health -= 2
        return {"sent": True}

    def read(self, query="state"):
        self.elapsed += .05
        if self.underground:
            view = self.hill.read(query)
            self.connection.tick += 1
            if self.hill.cobble:
                self.add("cobblestone", self.hill.cobble)
                self.hill.cobble = 0
            view.update(world=4, tick=self.connection.tick, survival=True,
                        selected=self.selected, items=self.items.copy(), counts=self.counts.copy())
        else:
            view = super().read(query)
        view.update(save=self.save, animalTrackingVersion=1)
        view["signals"]["health"] = self.health
        if query in {"livestock", "animal"}:
            number = len(self.hits)//2
            if query == "livestock" and not self.animal_health:
                self.lock = None
                self.animal_health = 4
            subject = mob(x=self.x, z=self.z+2, entity=self.lock or 42+number, eligible=True,
                          health=self.animal_health, dead=self.animal_health == 0)
            view.update(visibleLivestock=[subject] if number < self.animals else [], livestock=[],
                        animalMode=True, entityHit=True, animal=subject, ready=True)
            if self.lock:
                view["pinnedAnimal"] = subject
        if self.monitor:
            self.monitor(view)
        return view

    def dispatch(self, command):
        self.actions.append(command.action)
        if command.action == "quarry":
            self.underground = True
        args = SimpleNamespace(vision=False, debug=False, evidence=False)
        app.execute(self.session, command, None, args)
        if command.action == "surface":
            assert self.hill.y == 64 and self.hill.z == 0
            self.underground = False


class Presentation(TestCase):
    def setUp(self):
        self.game = game = Landscape()
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        self.enterContext(patch.object(goals, "DIRECTORY", folder / "goals"))
        self.enterContext(patch.object(mining, "_MINES", folder / "mines"))
        self.enterContext(patch.object(app.Profile, "read", return_value=game.session.profile))
        self.enterContext(patch.object(mining, "_move", game.hill.move))
        self.enterContext(patch.object(showcase, "time", SimpleNamespace(monotonic=lambda: game.elapsed)))
        self.enterContext(patch("ix.luna.Perception.ask", side_effect=AssertionError("online request")))
        self.enterContext(patch("ix.voice.microphone", side_effect=AssertionError("live microphone")))
        self.key = home._identity(game.read())

    def play(self, mode="survival"):
        game = self.game
        showcase.play(game.session, (mode, self.key), game.dispatch)
        self.assertIsNone(game.monitor)
        self.assertIsNone(game.session.overlay.chapter)
        self.assertFalse(game.held or game.opened or game.session.table_open or game.underground)
        self.assertFalse(home.HOMES.exists() or goals.DIRECTORY.exists())
        self.assertFalse(list(mining._MINES.glob("*.json")))
        self.assertEqual(game.session.overlay.show.call_args.args[0], "done")

    def test_empty_hands_to_stone_then_explore_and_hunt(self):
        self.play()
        g = self.game
        self.assertLessEqual(285, g.elapsed)
        self.assertLess(g.elapsed, showcase.DURATION)
        self.assertEqual(g.hits, [42, 42, 43, 43, 44, 44])
        self.assertEqual(len(g.broken), 3)
        inventory = _inventory(g.read())
        self.assertEqual((inventory["wooden_pickaxe"], inventory["stone_pickaxe"]), (1, 1))
        self.assertIn("jump", g.hill.moves)
        self.assertLess(g.actions.index("surface"), g.actions.index("animal"))
        self.assertLess(g.actions.index("quarry"), g.actions.index("surface"))
        self.assertIn("Stone pickaxe", g.chapters)
        self.assertTrue(any(math.hypot(x-.5, z-.5) > 10 for x, z in g.path))

    def test_existing_tool_no_animals_still_explores(self):
        self.game.add("stone_pickaxe", 1)
        self.game.animals = 0
        self.play()
        self.assertFalse(self.game.actions or self.game.broken or self.game.hits)
        self.assertIn("Animals hunted 0", self.game.session.overlay.show.call_args.args[1])
        self.assertGreater(self.game.elapsed, 280)

    def test_no_duplicate_tools_or_digging_when_materials_are_ready(self):
        g = self.game
        g.z = 9.5
        for item, amount in (("wooden_pickaxe", 1), ("cobblestone", 3), ("stick", 2), ("crafting_table", 1)):
            g.add(item, amount)
        g.animals = 0
        self.play()
        self.assertEqual(g.actions, ["place_table", "tools"])
        self.assertIn("stone_pickaxe", g.items)

    def test_tour_returns_without_changing_blocks_animals_or_home(self):
        self.play("tour")
        g = self.game
        self.assertFalse(g.broken or g.hits or g.placed)
        self.assertLess(math.hypot(g.x-.5, g.z-.5), .56)
        self.assertIn("approach", g.actions)

    def test_stop_during_walk_interrupts_every_later_step(self):
        game = self.game
        old = game.check
        def stop(*args, **kwargs):
            if game.held:
                raise Cancelled("stopped")
            return old(*args, **kwargs)
        game.session.check.side_effect = stop
        with self.assertRaises(Cancelled):
            self.play()
        self.assertFalse(game.held or game.broken or game.hits or game.hill.moves)
        self.assertIsNone(game.monitor)
        self.assertIsNone(game.session.overlay.chapter)
        game.session.overlay.show.assert_not_called()

    def test_world_change_and_low_health_prevent_game_input(self):
        for save, health in (("b"*64, 20), (self.key[0], 6)):
            with self.subTest(save=save[:1]), self.assertRaises(Fault):
                self.game.save, self.game.health = save, health
                self.play()
            self.assertFalse(self.game.actions or self.game.held)

    def test_no_fallback_to_another_animal(self):
        bad = mob(eligible=False)
        dead = mob(eligible=True, entity=91, dead=True, health=0)
        selected = mob(id="cow", entity=34, stamp=12, eligible=True)
        far = mob(eligible=True, entity=3, z=31.)
        view = dict(scene(), eye=65.62, animalTrackingVersion=1, visibleLivestock=[bad, dead, far, selected])
        candidate = showcase._candidate(view, set())
        self.assertEqual(candidate[1], (34, 12, "cow"))
        self.assertIsNone(showcase._candidate(view, {candidate[1]}))
        view["animalTrackingVersion"] = 0
        self.assertIsNone(showcase._candidate(view, set()))

    def test_deadline_stays_fixed_when_a_controller_requests_more_time(self):
        s = Session(Mock(), SimpleNamespace(epoch=3))
        s.hard_deadline = 300
        s.deadline = 500
        with patch("ix.desktop.time.monotonic", return_value=300), self.assertRaisesRegex(Fault, "time limit"):
            s.check("hold", "q", 120)
        s.guard.rpc.assert_not_called()

    def test_cards_bind_a_confirmed_run_to_one_world(self):
        pages, choices = {"actions": {"title": "Old"}}, []
        showcase.add_cards(pages, choices, self.game.read())
        self.assertEqual(pages["controls"]["title"], "Old")
        first, second, other = pages["actions"]["cards"]
        for c, mode in ((first, "survival"), (second, "tour")):
            self.assertTrue(c["confirm"])
            self.assertEqual(choices[c["index"]].showcase, (mode, self.key))
        self.assertEqual(other["page"], "controls")
        disabled = []
        showcase.add_cards(pages, disabled, dict(self.game.read(), survival=False))
        self.assertFalse(disabled)
        self.assertTrue(pages["actions"]["cards"][0]["disabled"])

    def test_launcher_is_local_and_opt_in(self):
        with patch.object(app, "run") as run, patch.object(app.signal, "signal"):
            with patch("sys.argv", ["inputx", "--showcase"]):
                app.main()
                options = run.call_args.args[0]
                self.assertTrue(options.pictures and options.showcase)
                self.assertFalse(options.luna or options.voice or options.vision or options.companion)
            with patch("sys.argv", ["inputx", "--pictures"]):
                app.main()
                self.assertFalse(run.call_args.args[0].showcase)
            with patch("sys.argv", ["inputx", "--showcase", "--luna"]), self.assertRaises(SystemExit):
                app.main()
        self.assertEqual(run.call_count, 2)

    def test_chapter_clears_on_stop(self):
        panel = Overlay()
        panel._send = Mock()
        panel.chapter = "Exploring", 4, 4, 125
        with patch("ix.overlay.time.monotonic", return_value=60):
            panel.show("busy", "Looking for a route")
        self.assertEqual(panel._send.call_args.args[0]["chapter"]["seconds"], 65)
        panel.show("stopped")
        self.assertNotIn("chapter", panel._send.call_args.args[0])
