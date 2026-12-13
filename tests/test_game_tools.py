"""Exercise the Responses tool contract without network, microphone or game input."""
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import __main__ as app, game_tools as tools, goals, home, language, plans, voice
from ix.blocks import _inventory
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.hearing import choose, resource_recheck, retry_natural
from ix.recipe_check import RECIPE_ITEMS
from tests.test_language import tool_call
from tests.test_natural_speech import recognition
from tests.test_starter_journey import Clearing


class Contract(TestCase):
    def test_wood_requires_independent_confirmation(self):
        local = "collect wood"
        decoder = Mock(enhanced=True, heard=local, weakest=1., hint="")
        for spoken in ("collect wool", "collect world", "don't collect wood"):
            self.assertIsNone(resource_recheck(local, local, spoken, 1., False))
        with patch("ix.parakeet.recognize", return_value="collect word"):
            for confirmed in (local, "collect word", "collect wool", "stop", "don't collect wood"):
                with self.subTest(confirmed=confirmed), patch("ix.parakeet.recheck", return_value=confirmed):
                    result = voice.resolve_turn(decoder, bytes(24000), local, Mock(), Mock(), direct=True)
                    # "collect word" agrees with the grammar's "collect wood". A veto still wins.
                    expected = {"stop": "stop", "don't collect wood": ""}.get(confirmed, local)
                    self.assertEqual(result.text, expected)

    def test_partial_agreement_only_for_questions_with_no_action_tools(self):
        for first, final in (("can me make a stone pick up here", "can we make a stone pickaxe yet"),
                             ("how many logs me carrying", "how many logs are we carrying")):
            heard = choose(first, "", final, direct=True, confidence=.40)
            self.assertTrue(heard.natural)
            names = {t["name"] for t in language.payload(heard.text)["tools"]}
            self.assertTrue({"craft", "start_goal", "move", "dig", "collect_resource"}.isdisjoint(names))
        self.assertFalse(choose("how many logs", "", "gather some logs", confidence=.40).text)

    def test_natural_retry_needs_full_high_confidence_agreement_and_respects_vetoes(self):
        for heard, spoken in (("get me closer to that say one", "get me closer to that same one"),
                              ("i need some into mine stone with", "i need something to mine stone with"),
                              ("help me get ready for my first i it", "help me get ready for my first night")):
            decoder = Mock(enhanced=True, heard=heard, weakest=.4, hint="")
            decoder.transcribe.return_value = spoken
            decoder._recognize.return_value = recognition(spoken)
            def turn():
                return voice.resolve_turn(decoder, bytes(24000), "", Mock(), Mock(), direct=True)
            with self.subTest(spoken=spoken):
                self.assertEqual(turn().text, spoken)
                decoder._recognize.return_value["result"][1]["conf"] = .89
                self.assertFalse(turn().text)
                decoder._recognize.return_value = recognition("stop")
                self.assertFalse(turn().text)
                for unsafe in ("no ", "do not ", "say ", "stop ", "ignore ", "turn left then "):
                    self.assertFalse(retry_natural(unsafe + heard, spoken))

    def test_schema_is_closed_and_only_sends_player_text(self):
        text = "i need a tool to mine stone with"
        request = language.payload(text)
        self.assertEqual(request["input"], text)
        self.assertFalse(request["parallel_tool_calls"])
        self.assertEqual(request["tool_choice"], "required")
        self.assertFalse(request["store"])
        names = [t["name"] for t in tools.TOOLS]
        self.assertEqual(len(set(names)), len(names))
        self.assertNotIn("previous_target", [t["name"] for t in request["tools"]])
        self.assertEqual(set(RECIPE_ITEMS), set(tools._RECIPES))
        for tool in tools.TOOLS:
            with self.subTest(name=tool["name"]):
                self.assertEqual(tool["type"], "function")
                self.assertIs(tool["strict"], True)
                args = tool["parameters"]
                self.assertIs(args["additionalProperties"], False)
                self.assertEqual(set(args["required"]), args["properties"].keys())
        for name, (_, choices) in tools._CHOICES.items():
            for key, phrase in choices.items():
                self.assertEqual(tools.decode(tool_call(name, choice=key)), [phrase])
                self.assertEqual(tools.COMMANDS[phrase], parse(phrase))

    def test_read_only_menu_and_guide_cannot_escalate_or_leak_state(self):
        for text in ("can we make a pickaxe yet", "what are we doing next", "show me how to craft planks",
                     "guide me back to my base", "give me advice on how to get wood"):
            menu = language.payload(text, previous=True)["tools"]
            for reply in (tool_call("start_goal", objective="pickaxe", mode="do"),
                          tool_call("task_progress", mode="continue"), tool_call("previous_target", operation="face"),
                          tool_call("craft", choice="planks"), tool_call("approach", choice="saved_home")):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    tools.decode(reply, menu)
        self.assertEqual(tools.decode(tool_call("task_progress", mode="continue")),
                         tools.Goal("", "continue"))

    def test_bad_calls_and_mixed_outputs_never_dispatch(self):
        jump = tool_call("player_control", choice="jump")["output"][0]
        prose = dict(type="message", content=[dict(type="output_text", text="jump")])
        for response in (
            tool_call("run", command="jump"),
            tool_call("approach", choice="shell"),
            tool_call("approach", choice="tree", x=2),
            tool_call("find", choice="tree", score=.85),
            tool_call("move", direction="left", seconds=True),
            tool_call("move", direction="right", seconds=11),
            tool_call("collect_resource", resource="diamonds", count=9, scope="total"),
            tool_call("sequence", steps=["jump", "kill that pig"]),
            tool_call("sequence", steps=["jump", "run arbitrary text"]),
            {"status": "completed", "output": [jump, jump]},
            {"status": "completed", "output": [prose]},
            {"status": "completed", "output": [jump, prose]},
            {"status": "completed", "output": [dict(jump, status="incomplete")]},
            {"status": "completed", "output": [dict(jump, arguments='{"choice":"jump","choice":"jump","confidence":1}')]},
            {"status": "incomplete", "output": [jump]},
        ):
            with self.subTest(reply=response), self.assertRaises(ValueError):
                tools.decode(response)
        self.assertEqual(tools.decode(dict(status="completed", output=[dict(type="reasoning"), jump])), ["jump"])

    def test_unrequested_actions_fail_local_validation_even_if_luna_selects_them(self):
        for text, action in (
            ("guide me to gather some timber", "mine that tree"),
            ("show me the steps to make a pickaxe", "craft a wooden pickaxe"),
            ("get my dropped wood", "mine that tree"),
            ("get me wood from the chest", "mine that tree"),
            ("show me my supplies", "go home"),
            ("get me close to that birch", "follow the path"),
            ("head over to the closest birch", "walk to that tree"),
            ("go over to the closest cow", "walk to that cow"),
            ("go near the house", "enter the house"),
            ("tell me whether we can make planks", "craft planks"),
            ("do we have enough for a crafting table", "craft a crafting table"),
            ("mine down two steps", "mine down 3 steps"),
            ("mine down two steps", "keep digging down"),
            ("get seven more cobblestone", "collect 7 cobblestone"),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                language._validate(text, [action])
        for text in ("I want to equip my pickaxe", "get a pickaxe made of stone", "get my dropped wood",
                     "get wood from my chest", "get the pickaxe from my inventory",
                     "resume my task to gather wood", "can we make a pickaxe yet"):
            with self.subTest(text=text):
                self.assertIsNone(language.goal_authority(text))

    def test_counted_digging_preserves_every_step(self):
        for count in range(1, 5):
            steps = tools.decode(tool_call("dig", choice=f"down_{count}"))
            self.assertEqual(language._validate(f"dig down {count} levels", steps), [f"mine down {count} steps"])

    def test_matching_independent_transcripts_and_disagreements(self):
        for text in ("i need something to mine stone with", "i need a tool to mine rocks",
                     "make me a survival kit", "give me a hand making my pickaxe",
                     "help me out with making a pickaxe", "can we craft a pickaxe yet",
                     "what is my current objective", "how many logs are we carrying",
                     "how much cobble are we carrying", "how are we on food",
                     "where did we leave off", "get me close to the birch",
                     "could you get me closer to that same one"):
            with self.subTest(text=text):
                heard = choose(text, "", text, direct=True, confidence=1.)
                self.assertTrue(heard.natural, heard.reason)
                self.assertEqual(heard.text, text)
        text = "i need something to mine stone with"
        for other, confidence in (("[unk]", 1.), (text, .6), ("guide me to a pickaxe", 1.),
                                  ("how do i mine stone", 1.), ("i need some wood", 1.)):
            self.assertFalse(choose(other, "", text, direct=True, confidence=confidence).text)


class ToolJourney(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals, "DIRECTORY", folder/"goals"))
        self.enterContext(patch.object(home, "HOMES", folder/"homes"))
        self.game = Clearing()
        self.s = self.game.session
        self.s.natural_request = self.s.verify_destination = False
        self.s.overlay = Mock()
        self.s.step_label = ""
        self.enterContext(patch.object(app.Profile, "read", return_value=self.s.profile))
        self.ask = self.enterContext(patch("ix.luna.Perception.ask"))

    def run_tool(self, text, name, **args):
        self.ask.reset_mock()
        self.ask.return_value = tool_call(name, **args), None
        app.act(self.s, text, None, SimpleNamespace(vision=True, debug=False, evidence=False))
        self.ask.assert_called_once()

    def test_recipe_then_six_step_pickaxe_then_progress(self):
        self.run_tool("can we craft a pickaxe yet", "check_recipe", item="wooden_pickaxe")
        self.assertIn("log", self.s.report.call_args.args[0])
        self.assertFalse(self.game.events or self.game.broken or goals.preview(self.game.read("tables")))
        self.s.natural_request = True
        self.run_tool("i need something to mine stone with", "start_goal", objective="pickaxe", mode="do")
        self.assertEqual(_inventory(self.game.read())["wooden_pickaxe"], 1)
        self.assertFalse(self.game.held or self.game.opened)
        self.run_tool("where did we leave off", "task_progress", mode="status")
        self.assertIn("6/6", self.s.report.call_args.args[0])
        self.assertEqual(len(self.game.broken), 3)

    def test_preview_guide_help_and_cancel(self):
        self.run_tool("what should we do to survive our first night", "preview_goal", objective="survival")
        self.assertIn("survival", self.s.report.call_args.args[0])
        self.run_tool("could you give me directions for collecting wood", "preview_goal", objective="wood")
        self.assertIn("Collect wood", self.s.report.call_args.args[0])
        self.assertFalse(goals.preview(self.game.read("tables")))
        self.run_tool("guide me through getting a basic pickaxe", "start_goal", objective="pickaxe", mode="guide")
        self.assertFalse(self.game.events or self.game.broken)
        self.run_tool("give me a hand making my pickaxe", "start_goal", objective="pickaxe", mode="help")
        self.assertEqual(_inventory(self.game.read()), {"oak_log": 3})
        self.assertFalse(self.game.held or self.game.placed)
        self.run_tool("please pick up where we left off", "task_progress", mode="continue")
        self.assertIn("oak_planks", self.game.items)
        self.assertNotIn("wooden_pickaxe", self.game.items)
        with patch.object(app, "execute") as execute:
            for error in (Fault("stale view"), Cancelled("stop")):
                self.ask.side_effect = error
                with self.assertRaises(type(error)):
                    self.run_tool("craft me a pickaxe from scratch", "start_goal", objective="pickaxe", mode="do")
                execute.assert_not_called()

    def test_ordinary_commands_and_failed_authority(self):
        with patch.object(app, "execute") as execute:
            for phrase, name, arguments, expected in (
                ("get me close to the birch", "approach", {"choice":"tree"}, "walk to that birch tree"),
                ("i am lost get me back to our base", "approach", {"choice":"saved_home"}, "go home"),
                ("how many logs are we carrying", "inspect", {"choice":"logs"}, "how many logs do i have"),
                ("how much cobble are we carrying", "inspect", {"choice":"cobblestone"}, "how much cobblestone do i have"),
                ("keep going backwards for three seconds", "move", {"direction":"back", "seconds":3}, "move backwards for 3 seconds"),
            ):
                with self.subTest(phrase=phrase):
                    execute.reset_mock()
                    self.run_tool(phrase, name, **arguments)
                    execute.assert_called_once()
                    self.assertEqual(execute.call_args.args[1], parse(expected))
            execute.reset_mock()
            for phrase in ("can we make a pickaxe yet", "get me a stone pickaxe", "help me get ready for my first night"):
                self.run_tool(phrase, "start_goal", objective="pickaxe", mode="do")
                self.assertEqual(self.s.overlay.show.call_args.args[0], "error")
                execute.assert_not_called()
            self.assertFalse(goals.preview(self.game.read("tables")))

    def test_reference_is_private_single_use_and_rechecked_after_the_call(self):
        pin = ("tree", (0, 64, 7))
        key = self.game.connection.world
        def select():
            self.s.memory.last_target = plans.LastTarget(time.monotonic()+20, key, pin, ("oak_log",))
        seen = []
        def record(s, cmd, *args):
            seen.append((s.plan_target, s.tree_signature, cmd))
        with patch.object(app, "execute", side_effect=record):
            select()
            text = "could you get me closer to that same one"
            self.run_tool(text, "previous_target", operation="approach")
            self.assertEqual(seen, [(pin, ("oak_log",), parse("walk to that tree"))])
            self.assertNotIn("oak_log", json.dumps(self.ask.call_args.args[1]))
            self.s.memory.last_target = None
            self.run_tool(text, "previous_target", operation="approach")
            select()
            self.ask.side_effect = lambda *args: (setattr(self.game.connection, "world", key+1) or
                                                   (tool_call("previous_target", operation="approach"), None))
            self.run_tool(text, "previous_target", operation="approach")
            self.assertEqual(len(seen), 1)
            self.assertIsNone(self.s.plan_target)
