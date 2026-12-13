"""Local-only tests. No desktop, API account or game is required."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from ix.commands import Command, parse
from ix.desktop import Cancelled, Fault, Guard, Session, State
from ix.pointer import degrees_per_count, move
from ix.profile import Profile


class Parsing(unittest.TestCase):
    def test_pointed_block_is_separate_from_walking_on_ground_and_breaking(self):
        for phrase in ("walk to that block", "go to that block", "approach that block"):
            self.assertEqual(parse(phrase), Command("approach", target="pointed"))
        for phrase in ("look at that block", "face that block"):
            self.assertEqual(parse(phrase), Command("face", target="pointed"))
        self.assertEqual(parse("walk there"), Command("approach", target="ground"))
        self.assertEqual(parse("break that block"), Command("break", target="block"))
        self.assertEqual(parse("what is that block"), Command("status", target="focus"))
        for phrase in ("don't walk to that block", "do not face that block", "look at that block or break it",
                       "walk to that block and break it", "go to that clock", "don't break that block"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)

    def test_movement_direction_is_distinct_from_turning(self):
        for phrase, expected in {
            "move forward for 3 seconds": Command("forward", 3),
            "Move forward for three seconds.": Command("forward", 3),
            "walk forwards three seconds": Command("forward", 3),
            "go forward for a second": Command("forward", 1),
            "go back 0.1s": Command("back", .1),
            "move backward 3 secs": Command("back", 3),
            "walk backwards for ten seconds": Command("back", 10),
            "move left for 3 seconds": Command("strafe_left", 3),
            "walk to the right for two seconds": Command("strafe_right", 2),
            "step left": Command("strafe_left", .6),
            "turn left": Command("left"),
            "turn right": Command("right"),
        }.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase), expected)

    def test_reject_unsafe_or_incomplete_movement(self):
        for phrase in ("do not move forward for three seconds", "don't go back for two seconds",
                       "move forwards for zero seconds", "move forward for 0.09s", "move left for 11s",
                       "walk forward for -3 seconds", "move forward for three", "move forward for 3 minutes",
                       "move forward for three seconds or four", "move forward until I say stop",
                       "move forward three times", "move forward for three seconds and stop"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)

    def test_local_commands(self):
        for phrase, result in {
            "Jump!": Command("jump"), "  walk  forward": Command("forward", 1),
            "walk forward for 2 seconds": Command("forward", 2),
            "move backwards": Command("back", 1), "move back for 0.175s": Command("back", .175),
            "turn left": Command("left"), "turn right": Command("right"),
            "look up": Command("up"), "look down": Command("down"),
            "turn right 10 degrees": Command("right", degrees=10),
            "open inventory": Command("inventory"), "STOP": Command("stop")
        }.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase), result)

    def test_visual_commands(self):
        for phrase, result in {
            "What am I looking at?": Command("describe"),
            "Find a tree": Command("find", target="tree"),
            "Look at that tree": Command("face", target="tree"),
            "Face that house": Command("face", target="house"),
            "Look towards the water": Command("face", target="water"),
            "Walk to that tree": Command("approach", target="tree"),
            "Walk towards that house.": Command("approach", target="house"),
            "Approach that chest": Command("approach", target="chest"),
            "Walk to the door and open it": Command("approach", target="door", after="open"),
            "Stop near that tree and look up": Command("approach", target="tree", after="up"),
        }.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase), result)

    def test_reject_unbounded_or_unlisted_actions(self):
        for phrase in ("walk forward for 0s", "move back for 11 seconds", "walk forward for -2s",
                       "walk forward for nan seconds", "jump; run shell", "jump && stop",
                       "approach water", "walk to that tree and open it", "open it",
                       "turn left 360 degrees", "look up 80 degrees",
                       "press F3", "jump\nstop", "x"*181, ""):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)


class Config(unittest.TestCase):
    def test_read_real_bindings_and_override(self):
        with tempfile.TemporaryDirectory() as d:
            options, config = Path(d)/"options.txt", Path(d)/"minecraft.toml"
            options.write_text("key_key.jump:key.keyboard.space\nkey_key.forward:key.keyboard.up\n"
                               "key_key.back:key.keyboard.s\nkey_key.inventory:key.keyboard.i\n"
                               "key_key.use:key.mouse.right\ninvertYMouse:true\nfov:0.25\n"
                               "pauseOnLostFocus:false\nmouseSensitivity:0.5")
            config.write_text(f'options = "{options}"\n[bindings]\nback = "Down"\n')
            p = Profile.read(config)
            self.assertEqual(p.keys, dict(jump="space", forward="Up", back="Down", inventory="i"))
            self.assertEqual(p.use, "key.mouse.right")
            self.assertEqual((p.invert, p.pause, p.fov), ((1,-1), False, 80))
            self.assertAlmostEqual(degrees_per_count(p), .15)
            for key in ("space", "Escape", "Up", "shell command"):
                config.write_text(f'options = "{options}"\n[bindings]\nback = "{key}"\n')
                with self.assertRaises(ValueError):
                    Profile.read(config)


class Controls(unittest.TestCase):
    def setUp(self):
        self.state = State.decode("IX|2|running|18000035|123|selected|-|yes|off|18000035")
        self.guard = Mock()
        self.guard.rpc.return_value = self.state
        self.session = Session(self.guard, self.state)

    def test_window_and_epoch(self):
        for raw in ("IX|2|idle|-|0|stopped|-|no|off|-", "IX|2|running|18|124|selected|-|yes|off|18000035",
                    "IX|2|running|18000035|123|selected|-|no|off|-"):
            self.guard.rpc.return_value = State.decode(raw)
            with self.assertRaises(Cancelled):
                self.session.check()
        with patch("ix.desktop.repl", return_value="IX|3|armed|18000035|123|selected|-|yes|off|18000035"):
            with self.assertRaises(Cancelled):
                Guard().rpc(2, "down", "w", 200)
        with self.assertRaises(Fault):
            State.decode("IX|2|running|not_an_id|123|selected|-|yes|off|18000035")

    def test_releases_on_exception(self):
        self.session.wait = Mock(side_effect=RuntimeError("interrupted"))
        with self.assertRaises(RuntimeError):
            self.session.press("w", .2, travel=True)
        self.assertEqual(self.guard.rpc.call_args_list[-1].args, (2, "up"))

    def test_no_arbitrary_dispatch(self):
        for op,key in (("exec","w"), ("down",'a")'), ("up","F8")):
            with self.assertRaises(ValueError):
                Guard().rpc(2,op,key)

    def test_relative_motion_is_split_and_cancelled(self):
        device = Mock()
        self.session.profile = Mock(invert=(1,-1))
        self.session.wait = Mock()
        with patch("ix.pointer.time.sleep"):
            move(self.session, device, 56, 32)
        calls = [c.args for c in device.move.call_args_list]
        self.assertEqual(tuple(map(sum, zip(*calls))), (56,-32))
        self.assertLessEqual(max(abs(n) for c in calls for n in c), 18)
        self.guard.rpc.side_effect = Cancelled("stopped")
        with self.assertRaises(Cancelled):
            move(self.session, device, -500, 0)
        self.assertEqual(device.move.call_count, len(calls))


class TimedTravel(unittest.TestCase):
    def setUp(self):
        state = State.decode("IX|2|running|18000035|123|selected|-|yes|off|18000035")
        self.guard = Mock()
        self.guard.rpc.return_value = state
        self.session = Session(self.guard, state)
        self.session.bridge = Mock(has_signals=True)
        self.clock = 0.
        self.enterContext(patch("ix.desktop.time.monotonic", lambda: self.clock))
        self.session.wait = self.wait

    def wait(self, seconds):
        self.clock += seconds

    def position(self, x, **changes):
        return dict(dict(x=x, z=5., tick=100+round(self.clock*20), world=8, grounded=True), **changes)

    def test_wall_releases_early_after_forward_motion(self):
        self.session.bridge.read.side_effect = lambda: self.position(min(1., self.clock*4))
        with self.assertRaisesRegex(Fault, "blocked"):
            self.session.press("w", 3, travel=True)
        self.assertLess(self.clock, 1.)
        self.assertEqual([c.args[1] for c in self.guard.rpc.call_args_list], ["hold", "renew", "up"])

    def test_moving_walk_uses_requested_time_with_observation_cost(self):
        def sample():
            self.clock += .05
            return self.position(self.clock*4)
        self.session.bridge.read.side_effect = sample
        self.session.press("s", 2, travel=True)
        self.assertAlmostEqual(self.clock, 2.05)
        self.assertEqual(self.guard.rpc.call_args.args, (2, "up"))

    def test_no_renewal_on_lost_world_or_stale_frame(self):
        for bad in (self.position(1.), self.position(1., world=10, tick=107), Fault("Offline")):
            self.guard.reset_mock()
            self.session.bridge.read.side_effect = [self.position(0.), bad]
            with self.assertRaises(Fault):
                self.session.press("a", 2, travel=True)
            self.assertEqual([c.args[1] for c in self.guard.rpc.call_args_list], ["hold", "up"])
