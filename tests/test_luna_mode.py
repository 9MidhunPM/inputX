"""The temporary route requires a real decision even on familiar requests."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import time

from ix import __main__ as app, goals, home, luna, parakeet, plans, speech, voice
from ix.blocks import _inventory
from ix.commands import parse
from ix.desktop import Cancelled, Fault, State
from tests.phone_world import Game, hud
from tests.test_harvest import item
from tests.test_language import response, tool_call
from tests.test_natural_speech import recognition
from tests.test_starter_journey import Clearing


def game_profile():
    return app.Profile({"forward": "q", "jump": "space"}, .5, (1, 1), True, "wayland", 28., 15., 70.)


class EveryRequest(TestCase):
    def setUp(self):
        self.frame = object()
        self.args = SimpleNamespace(luna=True, vision=True, debug=False, evidence=False)
        self.session = Mock(inventory_open=False, table_open=False, natural_request=False,
                            verify_destination=False, deadline=90., result="", profile=game_profile(),
                            plan_target=None, memory=SimpleNamespace(last_target=None))
        self.enterContext(patch.object(app.Profile, "read", return_value=self.session.profile))
        self.session.bridge.supports_routes = self.session.bridge.supports_survival = True
        self.session.bridge.supports_livestock = True
        self.session.bridge.connection.world = 45
        self.ask = self.enterContext(patch("ix.luna.Perception.ask"))
        self.execute = self.enterContext(patch.object(app, "execute"))
        self.goal = self.enterContext(patch.object(app, "_goal"))
        self.enterContext(patch.object(app, "world", return_value=self.frame))
        self.enterContext(patch.object(app, "_settle"))

    def decide(self, text, answer):
        self.execute.reset_mock()
        self.goal.reset_mock()
        self.ask.reset_mock()
        self.ask.return_value = answer, self.frame
        app.act(self.session, text, self.frame, self.args)
        self.ask.assert_called_once()
        endpoint, request, _ = self.ask.call_args.args
        self.assertEqual(endpoint, "responses")
        self.assertEqual(request["input"], text)
        self.assertFalse(request["store"])
        self.assertTrue(all(t["strict"] for t in request["tools"]))
        return [call.args[1] for call in self.execute.call_args_list]

    def test_known_controls_cannot_take_the_offline_shortcut(self):
        for text, command in (
                ("jump", "jump"), ("turn left", "turn left"), ("right", "turn right"),
                ("hey Luna, look down", "look down"), ("mine", "break that block"),
                ("mine the dirt blocks", "mine the dirt blocks"), ("dig down", "mine a staircase down"),
                ("mine down", "mine a staircase down"), ("go home", "go home"),
                ("walk to the nearest birch tree", "walk to the nearest tree"),
                ("what's ahead?", "what is ahead"), ("mark home", "mark home"),
                ("open inventory", "open inventory"), ("how many logs do I have?", "how many logs do i have")):
            with self.subTest(text=text):
                self.assertEqual(self.decide(text, response(command)), [parse(text)])
        self.assertEqual(self.decide("get some cobblestone", tool_call(
            "collect_resource", resource="cobblestone", count=6, scope="additional")),
            [parse("get some cobblestone")])

    def test_order_and_all_arguments_are_protected(self):
        for text, reply in (("turn left", response("turn right")),
                            ("jump", response("jump", score=.6)),
                            ("look down", response("mine a staircase down")),
                            ("jump then turn left", response("jump")),
                            ("turn left then jump", response("jump", "turn left")),
                            ("mine down two steps", response("mine a staircase down")),
                            ("get some cobblestone", tool_call("collect_resource", resource="cobblestone",
                                                               count=9, scope="additional")),
                            ("what is ahead", response("jump")),
                            ("jump", tool_call("start_goal", objective="wood", mode="do")),
                            ("jump", tool_call("clarify", reason="clarify", message="Jump once?")),
                            ("turn right", {"status": "incomplete"})):
            with self.subTest(text=text):
                self.assertEqual(self.decide(text, reply), [])
                self.goal.assert_not_called()
        self.assertEqual(self.decide("turn left then jump", response("turn left", "jump")),
                         [parse("turn left"), parse("jump")])

    def test_goals_and_spoken_natural_requests(self):
        self.decide("get ready to mine", tool_call("start_goal", objective="pickaxe", mode="do"))
        self.assertEqual(self.goal.call_args.args[1], ("pickaxe", "do"))
        self.decide("guide me to collect wood", tool_call("start_goal", objective="wood", mode="do"))
        self.goal.assert_not_called()
        self.session.natural_request = True
        self.assertEqual(self.decide("bring me right up beside that fluffy sheep", response("walk to that sheep")),
                         [parse("walk to that sheep")])

    def test_unspecified_wood_allows_luna_to_ask_for_a_goal_or_gathering(self):
        for phrase in ("collect wood", "please gather some wood", "get logs", "go get me some wood",
                       "Hey Luna, could you collect wood please?"):
            for choice in (tool_call("start_goal", objective="wood", mode="do"),
                           response("mine that tree"), response("mine the nearest tree"), response("pick up the wood")):
                with self.subTest(phrase=phrase, reply=choice):
                    self.assertEqual(self.decide(phrase, choice), [])
                    self.assertEqual(self.goal.call_args.args[1], ("wood", "do"))
        self.assertEqual(self.decide("go home", tool_call("start_goal", objective="home", mode="do")),
                         [parse("go home")])

    def test_wood_does_not_override_source_species_assistance_or_tool(self):
        for phrase in ("pick up the wood", "chop that tree", "mine the nearest tree", "collect birch logs",
                       "collect wood with my axe", "guide me to collect wood", "help me collect wood",
                       "get wood from my chest", "collect wool", "collect word", "collect wood then jump"):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.decide(phrase, tool_call("start_goal", objective="wood", mode="do")), [])
                self.goal.assert_not_called()
        for choice in (response("mine that tree with my axe"), response("walk to that tree"),
                       tool_call("start_goal", objective="pickaxe", mode="do")):
            self.assertFalse(self.decide("collect wood", choice))
            self.goal.assert_not_called()
        self.assertEqual(self.decide("collect birch logs", response("mine that tree")), [parse("collect birch logs")])

    def test_grouped_controls_match_the_same_ordered_actions(self):
        for phrase, first, second in (
                ("walk to that tree and look up", "walk to that tree", "look up"),
                ("walk to the door and open it", "walk to that door", "open the door"),
                ("make sticks and a pickaxe", "craft sticks", "craft a wooden pickaxe"),
                ("make a stone pickaxe and axe", "craft a stone pickaxe", "craft a stone axe")):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.decide(phrase, response(first, second)), [parse(phrase)])
                self.assertFalse(self.decide(phrase, response(second, first)))
                self.assertFalse(self.decide(phrase, response(first)))

    def test_rejected_choice_shows_both_sides_locally(self):
        self.assertFalse(self.decide("turn right", response("turn left")))
        error = self.session.overlay.show.call_args.args
        self.assertEqual(error[0], "error")
        self.assertIn("turn right", error[1])
        self.assertIn("turn left", error[1])

    def test_normal_play_keeps_familiar_controls_available_during_a_timeout(self):
        # Plain ./play enables vision, but only --luna asks about every command.
        self.args.luna = False
        self.ask.side_effect = Fault("Vision request expired")
        for text in ("collect wood", "turn left", "turn right", "look down", "mine",
                     "mine down", "dig down", "mine the dirt blocks", "get some cobblestone",
                     "walk to that tree", "take me back home"):
            with self.subTest(text=text):
                self.execute.reset_mock()
                app.act(self.session, text, self.frame, self.args)
                self.ask.assert_not_called()
                self.execute.assert_called_once()
                self.assertEqual(self.execute.call_args.args[1], parse(text))

    def test_local_stop_and_non_language_controls_never_use_the_model(self):
        for text in ("stop", "cancel that", "Luna, stop walking", "emergency stop"):
            with self.subTest(text=text), self.assertRaises(Cancelled):
                app.act(self.session, text, self.frame, self.args)
        app.act(self.session, "jump", self.frame, self.args, picture=True)
        self.execute.assert_called_once()
        self.args.luna = False
        app.act(self.session, "turn left", self.frame, self.args)
        self.assertEqual(self.execute.call_count, 2)
        self.args.luna = True
        self.session.state.reason = "phone"
        app.act(self.session, "what is ahead", self.frame, self.args)
        self.assertEqual(self.execute.call_count, 3)
        self.ask.assert_not_called()

    def test_no_fallback_after_errors_cancellation_or_denial(self):
        for exc in (Cancelled("focus lost"), Fault("service unavailable")):
            self.ask.side_effect = exc
            with self.assertRaises(type(exc)):
                app.act(self.session, "jump", self.frame, self.args)
        self.assertEqual(self.ask.call_count, 2)
        self.execute.assert_not_called()
        self.goal.assert_not_called()

    def test_follow_up_keeps_the_raw_request_and_checks_expiry_after_network(self):
        reply = tool_call("collect_resource", resource="cobblestone", count=2, scope="additional")
        self.session.memory.last_target = plans.LastCobble(time.monotonic() + 12, 45)
        self.assertEqual(self.decide("get two more", reply), [parse("collect 2 more cobblestone")])
        self.session.memory.last_target = plans.LastCobble(104., 45)
        with patch("ix.plans.time.monotonic", return_value=105.):
            self.assertFalse(self.decide("get two more", reply))
        self.assertIsNone(self.session.memory.last_target)

    def test_precise_steps_settings_and_saved_goals(self):
        for text, response_data in (
            ("turn 37 degrees left", response("turn left")),
            ("take a step back", tool_call("move", direction="back", seconds=0)),
            ("show details", tool_call("explicit_control", choice="show details")),
            ("look straight down", tool_call("explicit_control", choice="look straight down")),
            ("what can I say?", tool_call("explicit_control", choice="show commands")),
            ("make sticks and a pickaxe", tool_call("explicit_control", choice="make sticks and a pickaxe")),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.decide(text, response_data), [parse(text)])
        self.decide("guide me", tool_call("current_goal", mode="guide"))
        self.assertEqual(self.goal.call_args.args[1], ("", "guide"))
        self.decide("make a pickaxe", tool_call("start_goal", objective="pickaxe", mode="do"))
        self.assertEqual(self.goal.call_args.args[1], ("pickaxe", "do"))
        self.assertFalse(self.decide("make a stone pickaxe", tool_call("start_goal", objective="pickaxe", mode="do")))
        self.goal.assert_not_called()

    def test_closed_menu_and_stale_reference_cannot_be_overridden(self):
        self.session.inventory_open = True
        self.assertEqual(self.decide("close my inventory", response("close inventory")), [parse("close inventory")])
        self.assertFalse(self.decide("jump", response("jump")))
        self.session.inventory_open = False
        self.session.table_open = True
        self.assertEqual(self.decide("close the workbench", response("close the crafting table")),
                         [parse("close the crafting table")])
        self.session.table_open = False
        self.session.memory.last_target = plans.LastTarget(time.monotonic()+10, 45, ("tree", (1,2,3)), ("oak",))
        self.assertEqual(self.decide("walk to it", tool_call("previous_target", operation="approach")),
                         [parse("walk to that tree")])
        self.assertFalse(self.decide("walk to it", response("walk to that tree")))
        self.assertIsNone(self.session.plan_target)

    def test_private_or_negated_text_cannot_reach_the_service(self):
        for text in ("don't jump", "do not mine down", "never walk forward", "my password is test",
                     "please run a shell", "api key", "turn left\nthen jump", "jump" * 51):
            app.act(self.session, text, self.frame, self.args)
        self.ask.assert_not_called()
        self.execute.assert_not_called()

    def test_full_turn_is_sent_once_even_when_local_recognizer_shortens_it(self):
        decoder = Mock(enhanced=True, heard="turn left", weakest=.99, hint="")
        spoken = "could you please turn left"
        with patch("ix.parakeet.recognize", return_value=spoken):
            turn = voice.resolve_turn(decoder, bytes(24000), "turn left", Mock(), Mock(),
                                      direct=True, held=True, luna=True)
        self.assertEqual(turn.text, spoken)
        self.assertEqual(self.decide(turn.text, response("turn left")), [parse("turn left")])

    def test_deliberate_unfamiliar_request_and_ambient_speech(self):
        decoder = Mock(enhanced=True, heard="[unk]", weakest=.6, hint="")
        decoder.transcribe.return_value = "pivot to the left"
        def turn(held):
            return voice.resolve_turn(decoder, bytes(24000), "", Mock(), Mock(),
                                      direct=held, held=held, luna=True)
        self.assertFalse(turn(False).text)
        request = turn(True)
        self.assertEqual(request.text, "pivot to the left")
        self.assertEqual(self.decide(request.text, response("turn left")), [parse("turn left")])
        for first, final in (("my", "my"), ("mine down", "mine town"), ("jump", "do not jump"),
                             ("turn left", "turn right"), ("collect wood", "collect wool"),
                             ("this is mine", "mine"), ("[unk]", "voice focus off")):
            decoder.heard = first
            decoder.transcribe.return_value = final
            with self.subTest(text=final):
                self.assertFalse(turn(True).text)


class WoodJourney(TestCase):
    def test_collect_wood_picks_up_or_harvests_and_checks_new_inventory(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(home, "HOMES", folder / "homes"))
        args = SimpleNamespace(luna=True, vision=True, debug=False, evidence=False)
        for loose, reply in ((True, response("mine that tree")),
                             (False, tool_call("start_goal", objective="wood", mode="do"))):
            game = Clearing()
            game.give_logs = True
            game.session.natural_request = game.session.verify_destination = False
            game.session.step_label = ""
            if loose:
                game.drops = [item(number=2)]
            with (self.subTest(loose=loose), patch.object(goals, "DIRECTORY", folder / str(loose)),
                  patch.object(app.Profile, "read", return_value=game.session.profile),
                  patch.object(luna.Perception, "ask", return_value=(reply, None)) as ask):
                app.act(game.session, "collect wood", None, args)
                ask.assert_called_once()
                self.assertEqual(_inventory(game.read()).get("oak_log"), 2 if loose else 1)
                self.assertEqual(len(game.broken), 0 if loose else 1)
                self.assertFalse(game.held)
                self.assertTrue(goals.preview(game.read("tables"))["done"])


class SpokenWood(TestCase):
    def setUp(self):
        self.decoder = Mock(enhanced=True, heard="collect wood", weakest=1., hint="", mining_match=False)
        self.overlay = Mock()
        self.primary = self.enterContext(patch.object(parakeet, "recognize", return_value="collect word"))
        self.repeat = self.enterContext(patch.object(parakeet, "recheck", return_value="collect word"))
        self.enterContext(patch.object(parakeet, "retime", return_value=b"whole turn"))

    def hear(self, *, local="collect wood", menu=False, direct=True):
        return voice.resolve_turn(self.decoder, bytes(24000), local, Mock(), self.overlay, direct=direct,
                                  held=direct, luna=True, menu=menu)

    def test_sound_alike_needs_an_acoustic_match(self):
        self.decoder._recognize.return_value = recognition("collect wood")
        self.assertEqual(self.hear().text, "collect wood")
        self.decoder._recognize.assert_called_once_with(b"whole turn", speech._WOOD_GRAMMAR)
        self.overlay.heard.assert_called_once_with("collect wood")
        for answer in ("collect wool", "collect world", "collect word", "get wood",
                       "collect wood then jump", "don't collect wood", ""):
            self.decoder._recognize.return_value = recognition(answer)
            self.assertFalse(self.hear().text)
        unclear = recognition("collect wood")
        unclear["result"][1]["conf"] = .38
        self.decoder._recognize.return_value = unclear
        self.assertFalse(self.hear().text)

    def test_two_agreeing_readings_can_recheck_a_weak_verb(self):
        self.decoder.weakest = .78
        self.decoder.transcribe.return_value = "collect wood"
        self.decoder._recognize.return_value = recognition("collect wood")
        self.assertEqual(self.hear(local="", direct=False).text, "collect wood")
        self.decoder._recognize.return_value = recognition("connect logs")
        self.assertFalse(self.hear(local="").text)

    def test_select_wood_is_never_itself_an_order_to_harvest(self):
        self.primary.return_value = "select wood"
        self.decoder._recognize.return_value = recognition("collect wood")
        self.assertEqual(self.hear().text, "collect wood")
        self.decoder._recognize.return_value = recognition("select wood")
        denied = self.hear()
        self.assertFalse(denied.text)
        self.assertIn("get some wood", denied.reason)
        self.decoder._recognize.reset_mock()
        self.decoder.heard = "select wood"
        self.decoder.transcribe.return_value = "select wood"
        self.assertFalse(self.hear(local="").text)
        self.decoder._recognize.assert_not_called()
        self.decoder.transcribe.return_value = "collect wood"
        self.decoder._recognize.return_value = recognition("collect wood")
        self.assertFalse(self.hear(local="", direct=False).text)
        self.assertEqual(self.hear(local="").text, "collect wood")

    def test_other_words_and_cancellations_cannot_trigger_collection(self):
        self.decoder._recognize.return_value = recognition("collect wood")
        for word in ("wool", "world", "dirt", "wood then jump", "two more logs"):
            self.primary.return_value = "collect " + word
            self.assertFalse(self.hear().text)
        self.primary.return_value = "collect word"
        for other in ("collect wool", "collect world", "don't collect wood", ""):
            self.repeat.return_value = other
            self.assertFalse(self.hear().text)
        self.repeat.return_value = "stop"
        self.assertEqual(self.hear().text, "stop")
        self.assertFalse(self.hear(menu=True).text)
        self.decoder._recognize.assert_not_called()


class MenuCheck(TestCase):
    def test_text_only_wait_compares_the_open_menu_without_uploading_an_image(self):
        from PIL import Image
        image = Image.new("RGB", (320, 240))
        s = Mock(inventory_open=True, table_open=False, bridge=None)
        with (patch.object(luna, "world", side_effect=AssertionError("not in gameplay")),
              patch.object(luna, "_post", return_value={}) as post,
              patch.object(luna, "capture", return_value=image) as capture):
            request = {"input": "close inventory"}
            luna.Perception(s).ask("responses", request, image)
            post.assert_called_once_with("responses", request)
            capture.assert_called_once_with(s)
            capture.return_value = Image.new("RGB", (320, 240), "white")
            with self.assertRaises(Fault):
                luna.Perception(s).ask("responses", request, image)


class SimulatedGame(TestCase):
    """Use the real guard checks, tool parsing and Fabric execution with fake I/O."""
    def setUp(self):
        self.game = Game()
        self.game.owner = get_ident()
        self.game.state = State(7, "running", "abc", 42, "typed", "-", True, False, "abc")
        self.args = SimpleNamespace(luna=True, vision=True, debug=False, evidence=False)
        self.enterContext(patch.object(home, "HOMES", Path(self.enterContext(TemporaryDirectory())) / "homes"))
        self.enterContext(patch("ix.companion.Connection", self.game.connect))
        self.enterContext(patch("ix.screen.read_window", self.game.window))
        self.enterContext(patch("ix.desktop.notify"))
        self.enterContext(patch.object(app, "notify"))
        self.post = self.enterContext(patch.object(luna, "_post"))
        self.session = app.Session(self.game, self.game.state)
        self.session.memory = app.Memory()
        self.session.profile = game_profile()
        self.enterContext(patch.object(app.Profile, "read", return_value=self.session.profile))
        self.session.bridge = app.Bridge(self.session)
        self.session.bridge.observe()

    def test_return_trip_uses_one_decision_per_request_and_none_for_path_steps(self):
        for phrase, choice in (("mark home", "mark home"), ("turn left", "turn left"),
                               ("turn right", "turn right"), ("walk to that tree", "walk to that tree"),
                               ("take me back home", "go home")):
            self.post.reset_mock()
            self.post.return_value = response(choice)
            self.assertTrue(app.act(self.session, phrase, hud(), self.args))
            self.post.assert_called_once()
            self.assertEqual(self.post.call_args.args[1]["input"], phrase)
            self.assertFalse(self.game.motion.held)
            if phrase == "turn left":
                self.assertAlmostEqual(self.game.motion.yaw, -28.)
            if phrase == "walk to that tree":
                self.assertGreater(self.game.motion.z, 7.)
        self.assertAlmostEqual(self.game.motion.z, .5, delta=.55)

    def test_spoken_stop_during_request_rejects_even_a_late_valid_decision(self):
        sent, release, finished = Event(), Event(), Event()
        def waiting(*_):
            sent.set()
            release.wait(3)
            finished.set()
            return response("turn left")
        self.post.side_effect = waiting
        self.session.poll_stop = sent.is_set
        try:
            with self.assertRaisesRegex(Cancelled, "Spoken stop"):
                app.act(self.session, "turn left", hud(), self.args)
        finally:
            release.set()
        self.assertTrue(finished.wait(1))
        self.assertEqual(self.game.state.phase, "idle")
        self.assertNotIn("aim", self.game.calls)
        self.assertFalse(self.game.motion.held)


class Launcher(TestCase):
    def test_luna_is_one_launch_only(self):
        with patch.object(app, "run") as run, patch.object(app.signal, "signal"):
            with patch("sys.argv", ["inputx", "--luna", "--voice"]):
                app.main()
            self.assertTrue(run.call_args.args[0].luna)
            self.assertTrue(run.call_args.args[0].vision)
            with patch("sys.argv", ["inputx", "--voice", "--vision", "--debug"]):
                app.main()
            self.assertFalse(run.call_args.args[0].luna)
            self.assertTrue(run.call_args.args[0].vision)
            with patch("sys.argv", ["inputx"]):
                app.main()
            self.assertFalse(run.call_args.args[0].luna)
            self.assertFalse(run.call_args.args[0].vision)
