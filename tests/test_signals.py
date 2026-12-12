"""Offline signal transport, privacy and movement checks. Never connect to the game."""
import json
import os
import struct
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from ix import __main__ as app
from ix.companion import Bridge
from ix.desktop import Fault, Session
from ix.luna import Perception, _predicates
from ix.navigation import Controller
from ix.overlay import Overlay
from ix.signals import Feed, check_step, decode


def doorway(**changes):
    item = dict(kind="door", id="oak_door", open=False, x=123456, y=65, z=38,
                aimX=123456.5, aim=66.35, aimZ=38.9, text="private")
    item.update(changes)
    return item


def with_landmarks(*items):
    return dict(observation(), terrainVersion=1, x=123456.5, eye=66.35,
                yaw=0, pitch=0, landmarks=list(items))


def observation(tick=20, **changes):
    signals = dict(
        schema=1, health=17.5, maxHealth=20, food=19, armor=7, air=300, maxAir=300,
        onFire=False, inWater=False, inLava=False, sprinting=False, crouching=False,
        speed=.01, bearing="NE", dayTime=7000, dimension="overworld", weather="clear",
        durability=None, crosshair=dict(kind="block", id="oak_log", distance=2.53, text="private"),
        ahead=dict(kind="clear", id="grass_block", distance=3),
        entities=[dict(id="cow", distance=6, side="left", name="private")], title="private",
    )
    signals.update(changes)
    return dict(pid=os.getpid(), protocol=2, ok=True, tick=tick, world=42, signals=signals,
                x=123456, y=65, z=31, yaw=178, pitch=15, grounded=True, flying=False,
                hit=dict(id="oak_log", x=123456, y=64, z=33, face="up"), offhand="air",
                selected=1, items=["diamond", "dirt"]+["air"]*34, counts=[1, 5]+[0]*34)


class Measurements(unittest.TestCase):
    def test_distant_crosshair_is_exact_and_does_not_replace_a_close_hit(self):
        point = dict(kind="pointed", id="stone", x=123456, y=66, z=131,
                     aimX=123456.5, aim=66.35, aimZ=131.)
        v = dict(with_landmarks(), pointed=point, renderDistance=160)
        self.assertEqual(decode(v)["crosshair"]["id"], "oak_log")
        v["signals"]["crosshair"] = None
        self.assertEqual(decode(v)["crosshair"], dict(kind="block", id="stone", distance=100.))
        for changed in (dict(renderDistance=32), dict(pointed=dict(point, aimX=20)),
                        dict(pointed=dict(point, id="untrusted text"))):
            with self.assertRaises(Fault):
                decode(dict(v, **changed))

    def test_render_distance_applies_to_direction_marker_and_landmarks(self):
        view = with_landmarks(doorway(z=131, aimZ=131.9))
        view.update(renderDistance=160, focus=dict(doorway(z=131, aimZ=131.9), visible=True))
        signals = decode(view)
        self.assertEqual(signals["goal"]["distance"], 100.5)
        self.assertEqual(signals["landmarks"][0]["distance"], 100.9)
        for limit in (32, 513, -1):
            with self.assertRaises(Fault):
                decode(dict(view, renderDistance=limit))

    def test_goal_tracks_the_real_block_center_through_turns(self):
        view = with_landmarks()
        view["focus"] = dict(doorway(), visible=True)
        for yaw, angle, direction in ((0, 0, "ahead"), (90, -90, "left"), (270, 90, "right"),
                                      (-180, -180, "behind"), (362, -2, "ahead")):
            with self.subTest(yaw=yaw):
                goal = decode(dict(view, yaw=yaw))["goal"]
                self.assertEqual(goal, dict(id="oak_door", angle=angle, distance=7.5, direction=direction))
        view["focus"]["visible"] = False
        self.assertIsNone(decode(view)["goal"])
        self.assertNotIn("goal", decode(observation()))

    def test_landmarks_are_limited_to_coarse_visible_hints(self):
        items = [doorway(x=123456+dx, aimX=123456.5+dx) for dx in range(-5, 6)]
        sample = decode(with_landmarks(*items))
        self.assertEqual(len(sample["landmarks"]), 4)
        self.assertEqual(sample["landmarks"][0], dict(kind="door", distance=7.9, open=False, angle=0))
        self.assertGreater(sample["landmarks"][1]["angle"], 0)
        self.assertLess(sample["landmarks"][2]["angle"], 0)
        self.assertNotIn("123456", json.dumps(sample))
        self.assertNotIn("private", json.dumps(sample))
        self.assertEqual(decode(with_landmarks(doorway(id="iron_door")))["landmarks"], [])
        for invalid in (doorway(open=1), doorway(aim=float("nan")), doorway(aimX=0),
                        doorway(kind="player"), doorway(id="untrusted text")):
            with self.subTest(invalid=invalid), self.assertRaises(Fault):
                decode(with_landmarks(invalid))

    def test_command_step_prefix_does_not_hide_cloud_activity(self):
        overlay = Overlay()
        overlay.conn = Mock()
        for stage, source in (("1/3 · Vision", "Luna"), ("2/3 · Verifying", "Luna"),
                              ("3/3 · Walking", "Local"), ("Scanning", "Local")):
            overlay.show("busy", stage=stage)
            self.assertEqual(json.loads(overlay.conn.sendall.call_args.args[0])["source"], source)

    def test_unknown_fields_and_other_inventory_slots_never_leave_the_bridge(self):
        sample = decode(observation())
        self.assertEqual((sample["slot"], sample["held"], sample["count"]), (2, "dirt", 5))
        self.assertEqual(sample["entities"], [dict(id="cow", distance=6, side="left")])
        for word in ("private", "diamond", "123456", "pid", "yaw"):
            self.assertNotIn(word, json.dumps(sample))

    def test_bad_values_never_reach_display_or_model(self):
        with self.assertRaises(Fault):
            decode(dict(observation(), items="air"))
        for values in (dict(schema=True), dict(schema=2), dict(food=-1), dict(health=float("nan")),
                       dict(bearing="chat"), dict(inLava=0), dict(armor=False), dict(dayTime=24000),
                       dict(entities=[{}]*5), dict(entities=[dict(id="name\nnext", side="left", distance=1)]),
                       dict(crosshair=dict(id="chest", kind="block", distance=float("inf"))),
                       dict(durability=dict(max=5, remaining=9)),
                       dict(ahead=dict(kind="clear", id="air", distance=999))):
            with self.subTest(values=values), self.assertRaises(Fault):
                decode(observation(**values))

    def test_socket_reply_to_private_snapshot_and_independent_overlay_event(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = directory / "minecraft.json"
        overlay = Overlay()
        overlay.conn = Mock()
        overlay.armed = True
        overlay.show("busy", "Looking for a house", stage="Vision")
        self.assertEqual(json.loads(overlay.conn.sendall.call_args.args[0])["source"], "Luna")
        feed = Feed(overlay, path)
        session = Mock()
        session.state.pid = os.getpid()
        bridge = Bridge(session, feed)
        self.addCleanup(bridge.connection.close)
        client = self.enterContext(patch("ix.companion.socket.socket")).return_value
        client.getsockopt.return_value = struct.pack("3i", os.getpid(), os.getuid(), 0)
        initial = json.dumps(observation()).encode()
        client.recv.side_effect = [initial[:500], initial[500:]+b"\n",
                                   (json.dumps(observation(21, health=13))+"\n").encode(),
                                   (json.dumps(dict(observation(22), world=43))+"\n").encode()]
        bridge.observe()
        client.sendall.assert_called_with(b"near\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        snapshot = json.loads(path.read_text())
        self.assertGreater(snapshot["sampledAtMs"], 0)
        self.assertEqual(snapshot["tick"], 20)
        event = json.loads(overlay.conn.sendall.call_args.args[0])
        self.assertEqual(event, dict(mode="signals", signals=snapshot["signals"]))
        self.assertEqual(event["signals"], decode(observation()))
        self.assertNotIn("private", path.read_text())
        with path.open() as old:
            feed.next_update = 0
            bridge.read()
            client.sendall.assert_called_with(b"state\n")
            self.assertEqual(json.load(old), snapshot)
            self.assertEqual(json.loads(path.read_text())["signals"]["health"], 13)
        with self.assertRaises(Fault):
            bridge.read()
        self.assertEqual(json.loads(path.read_text())["tick"], 21)
        self.assertIsNone(bridge.connection.sock)
        feed.remove()
        self.assertFalse(path.exists())
        self.assertFalse(list(directory.glob(".minecraft-*")))

    def test_legacy_mod_and_unexpected_downgrade(self):
        bridge = Bridge(Mock(), Mock())
        bridge.connection = Mock()
        bridge.connection.request.side_effect = [{}, observation(), {}]
        self.assertEqual(bridge.read(), {})
        bridge.feed.publish.assert_not_called()
        bridge.read()
        with self.assertRaisesRegex(Fault, "Lost Minecraft"):
            bridge.read()
        bridge.feed.publish.assert_called_once()

    def test_unwritable_export_does_not_block_display(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        overlay = Mock(armed=True)
        with patch("sys.stderr") as error:
            feed = Feed(overlay, directory)
            feed.publish(decode(observation()), 20)
            self.assertTrue(error.write.called)
        overlay.signals.assert_called_once()


class VisualSignals(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("builtins.print"))
        self.session = Mock()
        self.bridge = self.session.bridge = Bridge(self.session)
        self.bridge.has_signals = True
        self.bridge.connection = Mock()
        self.frame = Image.new("RGB", (350, 250))
        self.post = self.enterContext(patch("ix.luna._post", return_value={"answer": 1}))
        self.enterContext(patch("ix.luna.world", return_value=self.frame))
        self.api = Perception(self.session)

    def test_survival_identity_and_waypoint_stay_out_of_luna(self):
        save = "a" * 64
        def live(tick):
            return dict(observation(tick), save=save, survivalVersion=1, survival=True,
                        focus=dict(visible=True, x=123456, y=65, z=34, id="birch_log"),
                        trackedAnimal=dict(entity=123, stamp=789), drops=[dict(name="private")])
        sample = decode(live(20))
        self.assertEqual(sample["goal"]["id"], "birch_log")
        for value in (save, "123456", "trackedAnimal", "private", "drops"):
            self.assertNotIn(value, json.dumps(sample))
        self.session.memory = None
        self.bridge.connection.request.side_effect = [live(20), live(21)]
        self.api.ask("decisions", _predicates("Question", [self.frame], {"clear": "Visible?"}), self.frame)
        wire = self.post.call_args.args[1]["input"][0]["content"][0]["text"]
        self.assertIn("oak_log", wire)
        for value in (save, "goal", "birch_log", "123456", "trackedAnimal", "private"):
            self.assertNotIn(value, wire)

    def test_local_to_visual_step_clears_minecraft_marker_before_capture(self):
        session = Session(Mock(), SimpleNamespace(pid=os.getpid()), Mock())
        session.profile = Mock()
        session.check, session.wait = Mock(return_value=session.state), Mock()
        bridge = session.bridge = Bridge(session)
        bridge.has_signals = bridge.supports_routes = bridge.supports_survival = True
        sock = self.enterContext(patch("ix.companion.socket.socket")).return_value
        sock.getsockopt.return_value = struct.pack("3i", os.getpid(), os.getuid(), 0)
        self.addCleanup(bridge.connection.close)
        sock.recv.side_effect = [(json.dumps(dict(observation(t), terrainVersion=1, survivalVersion=1))
                                  + "\n").encode() for t in range(20, 28)]
        events = []
        sock.sendall.side_effect = lambda line: events.append(line.decode().strip())

        def execute(s, cmd, image, args):
            if cmd.action == "left":
                s.waypoint(1, 64, 2)
                s.progress("Local cue", "Aiming")
            else:
                s.progress("Checking house", "Vision")
            s.bridge.read()

        self.enterContext(patch.object(app.Profile, "read", return_value=session.profile))
        self.enterContext(patch.object(app, "world", side_effect=lambda s: events.append("capture")))
        self.enterContext(patch.object(app, "execute", side_effect=execute))
        app.act(session, "turn left then face that house", self.frame, SimpleNamespace(vision=True))
        self.assertIn("state|1/2_Aiming Local_cue 1.000 64.000 2.000", events)
        capture = events.index("capture")
        self.assertEqual(events[capture-1], "state|-")
        self.assertTrue(events[capture+1:])
        self.assertTrue(all("|" not in event for event in events[capture+1:]))
        self.assertTrue(any("Checking house" in call.args for call in session.overlay.show.call_args_list))
        self.assertFalse(session.game_cues)

    def test_ray_tested_landmarks_go_to_visual_requests_without_positions(self):
        self.bridge.supports_routes = True
        chest = dict(kind="chest", id="chest", x=123452, y=66, z=35, aimX=123452.5, aim=66.35, aimZ=35)
        self.bridge.connection.request.side_effect = [with_landmarks(chest, doorway()),
                                                      with_landmarks(doorway(), chest)]
        self.post.return_value = {"answers": [dict(type="predicate", name="centered", probability=.99)]}
        self.api.confirm_centered(self.frame, "house")
        self.assertEqual([call.args[0] for call in self.bridge.connection.request.call_args_list],
                         ["landmarks", "landmarks"])
        text = self.post.call_args.args[1]["input"][0]["content"][0]["text"]
        self.assertIn('"kind":"door"', text)
        self.assertIn('"kind":"chest"', text)
        self.assertIn('"angle":45.0', text)
        for private in ("123456", "123452", "aimZ", "private", "name", "oak_door"):
            self.assertNotIn(private, text)

    def test_door_changes_invalidate_even_a_confident_answer(self):
        self.bridge.supports_routes = True
        self.bridge.connection.request.side_effect = [with_landmarks(doorway()), with_landmarks(doorway(open=True))]
        self.post.return_value = {"answers": [dict(type="predicate", name="centered", probability=.99)]}
        with self.assertRaisesRegex(Fault, "stale"):
            self.api.confirm_centered(self.frame, "door")
        self.session.press.assert_not_called()

    def test_visual_inputs_only_include_allowed_scene_facts(self):
        for endpoint in ("responses", "decisions"):
            self.bridge.connection.request.side_effect = [observation(), observation(21)]
            body = _predicates("Question", [self.frame], {"clear": "Visible?"})
            self.api.ask(endpoint, body, self.frame)
            content = self.post.call_args.args[1]["input"][0]["content"]
            self.assertEqual(content[1]["type"], "input_image")
            text = content[0]["text"]
            self.assertIn("oak_log", text)
            self.assertIn("cow", text)
            self.assertIn("grass_block", text)
            for word in ("123456", "private", "diamond", "health", "food", "pid", "tick", "overworld"):
                self.assertNotIn(word, text)
            self.assertEqual(body["input"][0]["content"][0]["text"], "Question")

    def test_text_classification_and_legacy_vision_are_unchanged(self):
        payload = dict(input="walk until you reach that house")
        self.api.ask("decisions", payload, self.frame)
        self.post.assert_called_once_with("decisions", payload)
        self.bridge.has_signals = False
        body = _predicates("Question", [self.frame], {"clear": "Visible?"})
        self.api.ask("decisions", body, self.frame)
        self.assertEqual(self.post.call_args.args[1], body)
        self.bridge.connection.request.assert_not_called()

    def test_changed_state_discards_result_even_with_identical_pixels(self):
        for after in (dict(observation(21), yaw=160), dict(observation(21), x=123457),
                      observation(21, ahead=dict(kind="lava", distance=1, id="lava")),
                      observation(21, crosshair=dict(kind="block", id="oak_log", distance=4)),
                      observation(21, crosshair=None), dict(observation(21), selected=0)):
            self.bridge.connection.request.side_effect = [observation(), after]
            body = _predicates("Question", [self.frame], {"clear": "Visible?"})
            with self.assertRaisesRegex(Fault, "stale"):
                self.api.ask("decisions", body, self.frame)
        self.session.press.assert_not_called()

    def test_visual_door_use_vetoed_if_hands_or_target_changed(self):
        self.session.profile.fov = 70
        self.session.profile.sensitivity = .5
        ctrl = Controller(self.session, Mock(), self.frame, Mock(), "door", False)
        ctrl.distance, ctrl.confirm = Mock(return_value=2), Mock()
        door = dict(visible=True, wood=True, open=False, x=3, y=62, z=-2)
        view = dict(observation(), selected=2, hit=dict(x=3, y=63, z=-2, id="oak_door"), doors=[door])
        with patch("ix.navigation.Profile.read", return_value=self.session.profile):
            for changes in (dict(selected=1), dict(offhand="dirt"), dict(doors=[dict(door, open=True)]),
                            dict(hit=None), dict(doors=[dict(door, wood=False)]), dict(doors=[dict(door, x=1)])):
                self.bridge.connection.request.return_value = dict(view, **changes)
                with self.subTest(changes=changes), self.assertRaisesRegex(Fault, "both hands empty"):
                    ctrl.open_door(Mock(calls=1))
        self.session.progress.assert_not_called()
        self.session.press.assert_not_called()

    def test_veto_near_hazard_before_forward_key(self):
        self.session.profile.fov = 70
        self.session.profile.sensitivity = .5
        ctrl = Controller(self.session, Mock(), self.frame, Mock(), "house", False)
        ctrl.target.foot = (100, 130)
        ctrl.align, ctrl.confirm = Mock(), Mock()
        ctrl.distance, ctrl.near_house = Mock(return_value=8), Mock(return_value=False)
        api = Mock()
        api.verify.return_value = True, self.frame
        for kind in ("lava", "drop", "blocked", "unknown", "water", "fire", "hazard", "step"):
            self.bridge.connection.request.return_value = observation(ahead=dict(kind=kind, id="air", distance=1))
            with self.subTest(kind=kind), self.assertRaisesRegex(Fault, "Stopped"):
                ctrl.approach(api, self.frame, ctrl.target)
        self.session.press.assert_not_called()
        self.bridge.connection.request.return_value = observation()
        check_step(self.session)
        self.session.press.assert_not_called()
