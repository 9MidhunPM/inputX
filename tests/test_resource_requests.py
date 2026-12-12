"""Exercise typed and spoken goal dispatch without a game, microphone or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import __main__ as app, diamonds, goals
from ix.hearing import choose
from ix.speech import accepted
from tests.test_language import response
from tests.test_natural_speech import recognition


SUPPLIES = "I really need three diamonds for my supplies"
TUNNEL = "could you carry on tunneling a little farther down please"
EXPLORE = "mine and explore until I find diamonds"


class ResourceRequests(unittest.TestCase):
    def setUp(self):
        self.frame = object()
        self.session = Mock(inventory_open=False, table_open=False, natural_request=False,
                            verify_destination=False, deadline=90., profile=object())
        self.bridge = self.session.bridge
        self.bridge.supports_survival = self.bridge.supports_mining = True
        self.bridge.supports_routes = True
        self.bridge.read.return_value = dict(
            save="a"*64, world=7, signals={"dimension": "overworld"}, ores=[],
            items=["diamond"] + ["air"]*35, counts=[4] + [0]*35)
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(diamonds, "DIRECTORY", tmp/"diamonds"))
        self.enterContext(patch.object(goals, "DIRECTORY", tmp/"goals"))
        self.enterContext(patch.object(app.Profile, "read", return_value=self.session.profile))
        self.ask = self.enterContext(patch("ix.luna.Perception.ask"))
        self.mine = self.enterContext(patch("ix.mining.mine", autospec=True))
        self.collect = self.enterContext(patch("ix.diamonds.run", autospec=True))

    def dispatch(self, text, *, spoken=False, reply=None):
        for m in (self.ask, self.mine, self.collect, self.session.overlay.show, self.session.report):
            m.reset_mock()
        self.session.natural_request = False
        if spoken:
            text = text.casefold()
            heard = choose(text, accepted(recognition(text)), text, direct=True, confidence=1.)
            self.assertTrue(heard.text, heard.reason)
            self.session.natural_request = heard.natural
            text = heard.text
        self.ask.return_value = reply, self.frame
        args = SimpleNamespace(vision=reply is not None, evidence=False, debug=False)
        app.act(self.session, text, self.frame, args)
        if reply is None:
            self.ask.assert_not_called()
        else:
            self.ask.assert_called_once()
            endpoint, payload, frame = self.ask.call_args.args
            self.assertEqual(endpoint, "responses")
            self.assertEqual(payload["input"], text)
            self.assertIs(frame, self.frame)

    def test_direct_requests_run_offline(self):
        for spoken in (False, True):
            with self.subTest(spoken=spoken):
                self.dispatch("keep digging down", spoken=spoken)
                self.mine.assert_called_once_with(self.session, self.bridge, continuous=True)
                self.collect.assert_not_called()
                self.dispatch("get diamonds", spoken=spoken)
                self.collect.assert_called_once_with(self.session, self.bridge, 1)
                self.mine.assert_not_called()
                self.dispatch("where are the diamonds", spoken=spoken)
                self.bridge.read.assert_called_with("ores")
                self.mine.assert_not_called()
                self.collect.assert_not_called()

    def test_luna_resource_requests_reach_the_reviewed_controllers(self):
        for spoken in (False, True):
            for text, count in ((SUPPLIES, 3), (EXPLORE, 1)):
                with self.subTest(text=text, spoken=spoken):
                    self.dispatch(text, spoken=spoken, reply=response(f"get {count} diamonds"))
                    self.collect.assert_called_once_with(self.session, self.bridge, count)
                    self.mine.assert_not_called()
            with self.subTest(text=TUNNEL, spoken=spoken):
                self.dispatch(TUNNEL, spoken=spoken, reply=response("keep digging down"))
                self.mine.assert_called_once_with(self.session, self.bridge, continuous=True)
                self.collect.assert_not_called()

    def test_mismatched_counts_actions_and_extra_steps_never_start(self):
        with patch.object(app, "execute") as execute:
            for text, steps in (
                (SUPPLIES, ("get 1 diamonds",)), (SUPPLIES, ("get 4 diamonds",)),
                (SUPPLIES, ("find diamonds",)), (SUPPLIES, ("collect 3 cobblestone",)),
                (SUPPLIES, ("get 3 diamonds", "jump")), (TUNNEL, ("look down",)),
                (TUNNEL, ("mine a staircase down",)), (TUNNEL, ("break that block",)),
                (EXPLORE, ("keep digging down",)),
            ):
                for spoken in (False, True):
                    with self.subTest(text=text, steps=steps, spoken=spoken):
                        self.dispatch(text, spoken=spoken, reply=response(*steps))
                        execute.assert_not_called()
                        self.assertEqual(self.session.overlay.show.call_args.args[0], "error")
                        self.mine.assert_not_called()
                        self.collect.assert_not_called()

    def test_status_is_read_only_and_continue_preserves_the_original_goal(self):
        # There were three diamonds before the task, and one new pickup.
        key = ("a"*64, "overworld", 7)
        diamonds._save(key, dict(save=key[0], dimension=key[1], phase="search", count=3, baseline=3))
        for spoken in (False, True):
            with self.subTest(spoken=spoken):
                self.dispatch("what was I doing", spoken=spoken)
                self.assertIn("1/3", self.session.report.call_args.args[0])
                self.mine.assert_not_called()
                self.collect.assert_not_called()
                self.dispatch("continue my task", spoken=spoken)
                self.collect.assert_called_once_with(self.session, self.bridge, 3)
                self.mine.assert_not_called()

    def test_no_resume_in_another_save(self):
        key = ("b"*64, "overworld", 7)
        diamonds._save(key, dict(save=key[0], dimension=key[1], phase="search", count=3, baseline=3))
        with patch.object(app, "_goal") as regular_goal:
            self.dispatch("continue my task", spoken=True)
            regular_goal.assert_called_once()
            self.assertEqual(regular_goal.call_args.args[1], ("", "continue"))
        self.mine.assert_not_called()
        self.collect.assert_not_called()

    def test_inventory_total_uses_the_shortfall_only(self):
        self.dispatch("dig until i have 6 diamonds")
        self.collect.assert_called_once_with(self.session,self.bridge,2)
        self.dispatch("dig until i have 4 diamonds")
        self.collect.assert_not_called()

    def test_language_checks_nouns_counts_and_information_requests(self):
        from ix.language import _validate
        for text in ("get diamonds and some food", "get diamonds in slot 2", "i want to know how to find diamonds",
                     "i need to check my diamonds", "mine diamonds at level 2", "get a pair of diamonds",
                     "mine diamonds and then turn left"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                _validate(text, ["get 2 diamonds" if "2" in text or "two" in text else "get 1 diamonds"])
        self.assertEqual(_validate("dig until we have two diamonds", ["get 2 diamonds"]),
                         ["dig until i have 2 diamonds"])
        for text in ("go down the mine", "continue down this tunnel"):
            for step in ("mine a staircase down", "keep digging down"):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    _validate(text, [step])
        for text in ("can you see any diamonds", "check if there are any diamonds nearby", "scan for diamonds"):
            self.assertEqual(_validate(text, ["find diamonds"]), ["find diamonds"])
        self.assertEqual(_validate("i need three diamonds for a pickaxe", ["get 3 diamonds"]), ["get 3 diamonds"])

    def test_resume_without_an_existing_staircase_does_not_start_digging(self):
        from ix.desktop import Fault
        with patch("ix.mining.current_route", return_value=None), self.assertRaisesRegex(Fault,"active staircase"):
            self.dispatch("continue digging")
        self.mine.assert_not_called()
