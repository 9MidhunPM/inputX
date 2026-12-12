"""Exercise real command dispatch with no compositor, game, microphone or API."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from ix import __main__ as app
from ix.commands import parse
from ix.desktop import Cancelled, Fault, Guard, Session, State


def reply(epoch, reason="running", focus="yes"):
    return f"IX|{epoch}|running|abc|42|{reason}|-|{focus}|off|abc"


STILL = dict(x=1., y=70., z=3., grounded=True, flying=False)


class Execution(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(vision=False, debug=False, evidence=False)
        self.image = object()
        overlay = Mock(mic=True)
        overlay.proc.poll.return_value = None
        guard = Guard()
        self.s = Session(guard, State.decode(reply(7)), overlay)
        self.s.bridge = Mock(supports_routes=True)
        self.s.bridge.read.return_value = STILL
        self.s.profile = SimpleNamespace(keys={"jump": "space", "inventory": "e"})
        self.s.wait = Mock()
        self.profile = self.enterContext(patch.object(app.Profile, "read", return_value=self.s.profile))
        self.world = self.enterContext(patch.object(app, "world"))
        self.capture = self.enterContext(patch.object(app, "capture"))
        self.real_execute = app.execute
        self.execute = self.enterContext(patch.object(app, "execute"))
        self.rpc = self.enterContext(patch.object(guard, "rpc", wraps=guard.rpc))
        self.repl = self.enterContext(patch("ix.desktop.repl", side_effect=self.respond))
        self.resolve = self.enterContext(patch("ix.intents.resolve"))
        self.epoch = 7

    def respond(self, lua):
        # Use the real Guard.rpc decoder and Session.check validation.
        if '"next"' in lua:
            self.epoch += 1
            return reply(self.epoch, "next")
        return reply(self.epoch)

    def act(self, text):
        app.act(self.s, text, self.image, self.args)

    def test_preflight_checks_all_steps_without_input_or_cloud_requests(self):
        for text in ("jump then run away", "jump then don't turn left", "jump then stop",
                     "jump then walk to that house", "jump then follow the path",
                     "jump then look towards the water", "jump then find a door",
                     "close inventory then jump", "open inventory then jump"):
            with self.subTest(text=text):
                self.act(text)
                self.assertEqual(self.s.overlay.show.call_args.args[0], "error")
        self.args.vision = True
        for attribute, value in (("inventory_open", True), ("natural_request", True),
                                 ("verify_destination", True), ("bridge", None),
                                 ("bridge", Mock(supports_routes=False))):
            with self.subTest(attribute=attribute, value=value), patch.object(self.s, attribute, value):
                self.act("jump then turn left")
                self.assertEqual(self.s.overlay.show.call_args.args[0], "error")
        self.execute.assert_not_called()
        self.resolve.assert_not_called()
        self.profile.assert_not_called()
        self.rpc.assert_not_called()
        self.s.bridge.read.assert_not_called()

    def test_new_epoch_before_fresh_view_and_shared_target_only_while_relevant(self):
        seen = []
        target = object()
        def observe(session, command, image, args):
            seen.append((command, image, session.state.epoch, session.step_label, session.plan_target))
            session.plan_target = target
            self.assertEqual(session.result, "")
            session.result = command.action
        self.execute.side_effect = observe
        self.world.side_effect = lambda session: f"frame {session.state.epoch}"
        self.act("look at that tree then walk to it then look up")
        self.assertEqual(seen, [
            (parse("look at that tree"), self.image, 7, "1/3 ", None),
            (parse("walk to that tree"), "frame 8", 8, "2/3 ", target),
            (parse("look up"), "frame 9", 9, "3/3 ", None)])
        self.assertEqual([c.args[:2] for c in self.rpc.call_args_list],
                         [(7, "poll"), (7, "next"), (8, "poll"), (8, "next"), (9, "poll")])
        self.assertIsNone(self.s.plan_target)
        self.assertEqual(self.s.step_label, "")
        self.assertEqual(self.s.overlay.show.call_args.args[0], "done")
        self.resolve.assert_not_called()

    def test_house_to_door_keeps_the_same_destination(self):
        self.args.vision = True
        target = object()
        def observe(session, command, image, args):
            if command.target == "house":
                session.plan_target = target
            else:
                self.assertIs(session.plan_target, target)
        self.execute.side_effect = observe
        self.act("walk to that house then walk to the door and open it")
        self.assertEqual(self.execute.call_count, 2)
        self.assertIsNone(self.s.plan_target)

    def test_jump_waits_for_a_stationary_landing_before_next_frame(self):
        self.s.bridge.read.side_effect = [
            STILL, dict(STILL, grounded=False, y=71.), dict(STILL, grounded=False),
            dict(STILL, x=.8), STILL, STILL, STILL]
        self.world.side_effect = lambda session: session.bridge.read.call_count
        self.act("jump then turn left")
        self.assertEqual(self.execute.call_args_list, [
            call(self.s, parse("jump"), self.image, self.args),
            call(self.s, parse("turn left"), 6, self.args)])

    def test_no_crafting_if_a_later_recipe_needs_missing_fuel(self):
        self.s.bridge.read.return_value = dict(items=["oak_log"]+["air"]*35, counts=[1]+[0]*35)
        with self.assertRaisesRegex(Fault, "coal"):
            self.act("craft planks then make torches")
        self.execute.assert_not_called()
        self.s.bridge.craft.assert_not_called()

    def test_no_next_step_when_flying_or_landing_cannot_be_confirmed(self):
        for view in (dict(STILL, flying=True), dict(STILL, grounded=False)):
            with self.subTest(view=view):
                self.execute.reset_mock()
                self.s.bridge.read.return_value = view
                with self.assertRaises(Fault):
                    self.act("jump then jump")
                self.execute.assert_called_once_with(self.s, parse("jump"), self.image, self.args)
        self.world.assert_not_called()

    def test_stale_epoch_or_focus_loss_cancels_without_a_new_frame_or_replay(self):
        for rejected in (reply(7, "next"), reply(9, "next"), reply(8, "other"), reply(8, "next", "no")):
            with self.subTest(rejected=rejected):
                self.execute.reset_mock()
                self.repl.side_effect = [reply(7), rejected]
                self.s.plan_target = object()
                with self.assertRaises(Cancelled):
                    self.act("turn left then jump")
                self.execute.assert_called_once_with(self.s, parse("turn left"), self.image, self.args)
                self.assertEqual(self.s.state.epoch, 7)
                self.assertIsNone(self.s.plan_target)
                self.assertEqual(self.s.step_label, "")
        self.world.assert_not_called()

    def test_cancellation_during_jump_releases_once_and_never_retries(self):
        self.execute.side_effect = self.real_execute
        self.s.wait.side_effect = Cancelled("stop")
        with self.assertRaises(Cancelled):
            self.act("jump then turn left")
        self.assertEqual([c.args[:2] for c in self.rpc.call_args_list], [(7, "down"), (7, "up")])
        self.execute.assert_called_once()
        self.world.assert_not_called()

    def test_profile_change_or_failed_second_action_does_not_replay_first_step(self):
        self.profile.side_effect = [self.s.profile, object()]
        with self.assertRaisesRegex(Fault, "Controls changed"):
            self.act("jump then turn left")
        self.execute.assert_called_once()
        self.execute.reset_mock()
        self.profile.side_effect = None
        self.execute.side_effect = [None, Cancelled("lost focus")]
        with self.assertRaises(Cancelled):
            self.act("turn right then turn left then jump")
        self.assertEqual([c.args[1].action for c in self.execute.call_args_list], ["right", "left"])
        self.assertNotIn("done", [c.args[0] for c in self.s.overlay.show.call_args_list])

    def test_inventory_uses_menu_capture_then_resumes_world_and_guard(self):
        self.execute.side_effect = self.real_execute
        self.act("open inventory then close it then jump")
        self.assertFalse(self.s.inventory_open)
        self.assertEqual(self.s.bridge.connection.request.call_args_list,
                         [call("inventory"), call("inventory")])
        self.capture.assert_called_once_with(self.s)
        self.world.assert_called_once_with(self.s)
        self.assertEqual([c.args[2] for c in self.execute.call_args_list],
                         [self.image, self.capture.return_value, self.world.return_value])
        self.assertIn(call(8, "resume", "", 0), self.rpc.call_args_list)
        self.assertEqual([c.args[2] for c in self.rpc.call_args_list if c.args[1] == "down"],
                         ["e", "space"])
