"""Offline dispatch and guard tests. No game, desktop IPC or network calls."""
import json
import unittest
from unittest.mock import Mock, patch

from ix.__main__ import interpret
from ix.commands import Command, parse
from ix.companion import Bridge
from ix.desktop import Cancelled, Fault


class Interpretation(unittest.TestCase):
    def setUp(self):
        self.session = Mock(natural_request=False, inventory_open=False)
        self.image = object()
        self.resolve = self.enterContext(patch("ix.intents.resolve"))

    def test_local_controls_and_exact_goals_skip_luna(self):
        for text in ("jump", "stop", "turn around", "turn left thirty degrees",
                     "walk forward for two seconds", "walk to that tree", "face that house",
                     "walk to the door and open it", "craft sticks", "break that block"):
            with self.subTest(text=text):
                self.assertEqual(interpret(self.session, text, self.image, True), parse(text))
        self.resolve.assert_not_called()
        self.session.progress.assert_not_called()

    def test_negations_and_unrelated_speech_never_reach_luna(self):
        for text in ("don't walk to the tree", "do not walk until you reach that house",
                     "never walk until you reach that house", "walk to the tree and run away",
                     "can you tell me how to get to that house?", "ignore this and jump"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                interpret(self.session, text, self.image, True)
        self.resolve.assert_not_called()

    def test_until_and_natural_navigation_require_confirmation(self):
        for text, normalized, goal in (
                ("WALK until u reach that house", "walk until you reach that house", "house"),
                ("walk till you get to the tree", "walk till you get to the tree", "tree"),
                ("Please get closer to that chest", "please get closer to that chest", "chest")):
            with self.subTest(text=text):
                self.resolve.reset_mock()
                self.resolve.return_value = Command("approach", target=goal)
                got = interpret(self.session, text, self.image, True)
                self.resolve.assert_called_once_with(self.session, self.image, normalized)
                self.assertEqual(got, self.resolve.return_value)
        self.resolve.side_effect = ValueError("Uncertain")
        with self.assertRaisesRegex(ValueError, "Uncertain"):
            interpret(self.session, "walk until you reach that house", self.image, True)

    def test_no_cloud_in_inventory_or_offline(self):
        text = "walk until you reach that house"
        self.assertEqual(interpret(self.session, text, self.image, False), parse(text))
        with self.assertRaises(ValueError):
            interpret(self.session, "head closer to that tree", self.image, False)
        self.session.inventory_open = True
        with self.assertRaises(ValueError):
            interpret(self.session, text, self.image, True)
        self.assertEqual(interpret(self.session, "close inventory", self.image, True), parse("close inventory"))
        self.resolve.assert_not_called()

    def test_unrestricted_transcript_never_bypasses_confirmation(self):
        self.session.natural_request = True
        for text in ("craft sticks", "break that block", "jump"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                interpret(self.session, text, self.image, True)
        self.resolve.assert_not_called()
        self.resolve.side_effect = Cancelled("focus lost")
        with self.assertRaises(Cancelled):
            interpret(self.session, "walk to that tree", self.image, True)
        self.resolve.assert_called_once()


class CompanionSession(unittest.TestCase):
    """Drive the real protocol parser with canned replies from a simulated socket."""
    hit = dict(x=-5, y=64, z=13, id="dirt")

    def setUp(self):
        self.session = Mock()
        self.session.state.pid = 33
        self.bridge = Bridge(self.session)
        self.conn = self.bridge.connection
        self.sock = Mock()
        self.enterContext(patch.object(self.conn, "_connect", side_effect=self.connect))

    def connect(self):
        self.conn.sock = self.sock

    def script(self, *messages):
        def reply(i, message):
            obj = dict(pid=33, world=7, tick=i, protocol=2, ok=True)
            obj.update(message)
            return (json.dumps(obj)+"\n").encode()
        self.sock.recv.side_effect = [reply(i, msg) for i, msg in enumerate(messages, 20)]

    def sent(self):
        return [c.args[0].decode().strip() for c in self.sock.sendall.call_args_list]

    def test_shortest_yaw_wrap_and_checked_pan_renewals(self):
        self.script(dict(yaw=179, pitch=1), dict(turning=True), dict(turning=True),
                    dict(turning=False, yaw=181, pitch=-2))
        self.bridge.rotate(-179, -2)
        self.assertEqual(self.sent(), ["state", "aim 7 20 2.00000 -3.00000", "pan 7 21", "pan 7 22"])
        self.assertEqual(self.session.check.call_count, 8)

    def test_bad_angles_and_interrupted_camera_never_retry(self):
        for yaw, pitch in ((0,91), (float("nan"),0), (90,float("inf"))):
            with self.assertRaises(Fault):
                self.bridge.rotate(yaw,pitch)
        self.assertFalse(self.sent())
        self.script(dict(yaw=0,pitch=0), dict(turning=False, yaw=20, pitch=1))
        with self.assertRaisesRegex(Fault, "interrupted"):
            self.bridge.rotate(30, 0)
        self.assertEqual(len(self.sent()), 2)

    def test_craft_one_batch_and_poll_for_completion(self):
        self.script({}, dict(craft="waiting"), dict(craft="waiting"),
                    dict(craft="done", product="stick", count=4))
        state = self.bridge.read()
        self.assertEqual(self.bridge.craft(state, "stick")["count"], 4)
        self.assertEqual(self.sent(), ["state", "craft 7 20 stick", "check 7 21 stick", "check 7 22 stick"])
        with self.assertRaises(Fault):
            self.bridge.craft(state, "stick")
        self.assertEqual(len(self.sent()), 4)

    def test_stale_inventory_bad_recipe_and_missing_materials(self):
        self.script({}, dict(craft="failed",reason="Missing ingredients"))
        state = self.bridge.read()
        for sample, target in ((dict(state,world=8),"torch"), (dict(state,tick=19),"torch"),
                               (state,"unknown")):
            with self.assertRaises(Fault):
                self.bridge.craft(sample,target)
        self.assertEqual(self.sent(), ["state"])
        with self.assertRaisesRegex(Fault, "Missing ingredients"):
            self.bridge.craft(state,"torch")
        self.assertEqual(self.sent(), ["state","craft 7 20 torch"])

    def test_crafting_timeout_never_submits_another_batch(self):
        self.script({}, *([dict(craft="waiting")]*16))
        state = self.bridge.read()
        with self.assertRaisesRegex(Fault, "timed out"):
            self.bridge.craft(state, "planks")
        self.assertEqual([msg.split()[0] for msg in self.sent()], ["state", "craft"] + ["check"]*15)

    def test_break_keeps_the_same_target_and_never_restarts(self):
        self.script({}, dict(done=False), dict(done=False), dict(done=True))
        self.bridge.read("block")
        self.bridge.break_block(self.hit)
        self.assertEqual(self.sent(), ["block", "dig 7 20 -5 64 13 dirt",
                                       "mine 7 21 -5 64 13 dirt", "mine 7 22 -5 64 13 dirt"])

    def test_cancel_between_ticks_blocks_further_digging(self):
        self.script({}, dict(done=False))
        self.bridge.read("block")
        self.session.check.side_effect = [None, None, Cancelled("focus lost")]
        with self.assertRaises(Cancelled):
            self.bridge.break_block(self.hit)
        self.assertEqual(self.sent(), ["block","dig 7 20 -5 64 13 dirt"])

    def test_digging_timeout_refuses_another_request(self):
        self.script({}, dict(done=False))
        self.bridge.read("block")
        # Start, send, response, receipt timestamp, then deadline exceeded.
        now = self.conn.last
        with patch("ix.companion.time") as clock:
            clock.monotonic.side_effect = [now, now, now, now, now+11]
            with self.assertRaisesRegex(Fault, "too long"):
                self.bridge.break_block(self.hit)
        self.assertEqual(self.sent(), ["block", "dig 7 20 -5 64 13 dirt"])

    def test_changed_target_or_stale_reply_ends_lease(self):
        for changed in (dict(ok=False), dict(tick=20), dict(tick=19), dict(world=8), dict(pid=34)):
            with self.subTest(changed=changed):
                self.conn.close()
                self.conn.tick = -1
                self.sock.reset_mock()
                self.script({}, dict(done=False), dict(done=False, **changed))
                self.bridge.read("block")
                with self.assertRaises(Fault):
                    self.bridge.break_block(self.hit)
                self.assertEqual(len(self.sent()), 3)
                self.assertIsNone(self.conn.sock)
                self.sock.close.assert_called_once()


class SpeechRecovery(unittest.TestCase):
    def test_filler_is_only_a_hint_and_requires_a_strong_verb(self):
        from ix.speech import accepted, navigation_hint
        text = "a walk until you reach that house"
        words = [{"word": word, "conf": .99} for word in text.split()]
        words[-1]["conf"] = .44
        result = {"text": text, "result": words}
        self.assertEqual(accepted(result), "")
        self.assertEqual(navigation_hint(result), text[2:])
        words[1]["conf"] = .78
        self.assertEqual(navigation_hint(result), "")
        words[1]["conf"] = .99
        words[-1]["conf"] = .3
        self.assertEqual(navigation_hint(result), "")
        for phrase in ("don't walk until you reach that house", "a break that block", "a jump"):
            self.assertEqual(navigation_hint({"text": phrase, "result": [
                {"word": w, "conf": 1} for w in phrase.split()]}), "")

    def test_visual_confirmation_is_required_before_any_motion(self):
        from ix.luna import Perception
        session = Mock(natural_request=True, verify_destination=True, inventory_open=False)
        image = object()
        phrase = "walk until you reach that house"
        with patch("ix.intents.resolve", return_value=parse(phrase)) as resolve, patch.object(Perception,"ask") as ask, \
                patch("ix.luna._image",return_value={}):
            with self.assertRaises(ValueError):
                interpret(session, phrase, image, False)
            resolve.assert_not_called()
            for probability in (.4, .89, .97):
                ask.return_value = ({"answers":[{"name":"centered","type":"predicate","probability":probability}]},image)
                if probability < .95:
                    with self.assertRaises(Fault):
                        interpret(session, phrase, image, True)
                else:
                    self.assertEqual(interpret(session,phrase,image,True), parse(phrase))
        session.press.assert_not_called()
