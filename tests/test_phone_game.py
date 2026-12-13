"""The real parser, Fabric bridge, route planner and stop checks, with simulated I/O."""
import json
import math
import time
import unittest
from unittest.mock import Mock, patch

from ix.phone import feedback
from ix.phone_api import RelayError
from tests.phone_mock import Backend
from tests.phone_world import Simulation, wait_for
from tests.test_terrain import cell


class Gameplay(unittest.TestCase):
    def test_phone_ahead_tree_then_home(self):
        with Simulation() as sim:
            wait_for(sim.game.ready.is_set)
            self.assertFalse(sim.terminal.visible)
            self.assertEqual(sim.terminal.shows,1)
            self.assertFalse(sim.phone.status()["armed"])
            with self.assertRaises(RelayError):
                sim.phone.press("TREE")
            self.assertNotIn("phone-run",sim.game.ops)
            self.assertFalse(sim.game.calls)
            sim.arm()
            self.assertEqual(sim.result("AHEAD")["message"],"The way ahead looks clear")
            self.assertFalse(sim.game.motion.events)
            self.assertEqual(sim.result("TREE")["state"],"done")
            distance = 10.5 - sim.game.motion.z
            self.assertGreater(distance, 0.)
            self.assertLessEqual(distance,3.25)
            self.assertFalse(sim.game.motion.held)
            self.assertEqual(sim.result("HOME")["state"],"done")
            self.assertLess(abs(sim.game.motion.z-.5), .55)
            self.assertFalse(sim.game.motion.held)
            self.assertEqual(sim.result("IDENTIFY")["message"],"Oak log")
            self.assertEqual(sim.result("SPOT")["state"],"done")
            self.assertLess(abs(sim.game.motion.z-6.5), .63)
            self.assertTrue(sim.feed.publish.called)
            self.assertEqual(sim.game.ops.count("phone-run"), 5)
            actions = ("AHEAD","TREE","HOME","IDENTIFY","SPOT")
            self.assertEqual([(r["action"],r["state"]) for r in sim.bus.results],
                             [(a,stage) for a in actions for stage in ("running","done")])
            self.assertTrue(all(len(r["message"])<=96 for r in sim.bus.results))
        self.assertFalse(sim.bus.sessions)
        self.assertFalse(sim.game.motion.held)

    def test_visits_aimed_tree_past_a_nearer_one_and_detours_both_ways(self):
        with Simulation() as sim:
            def landscape(view):
                view["trees"].insert(0,dict(sim.game.tree,x=-3,z=3,id="birch_log"))
                cell(view,-3,3,None)
                for x in (-1,0,1):
                    for z in (3,4):
                        cell(view,x,z,None)
            motion = sim.game.motion
            motion.disturb = landscape
            sim.arm()
            self.assertEqual(sim.result("AHEAD")["state"],"done")
            self.assertEqual(sim.result("TREE")["state"],"done")
            self.assertLessEqual(math.hypot(motion.x-.5,motion.z-10.5),3.25)
            outbound = len(motion.path)
            self.assertEqual(sim.result("HOME")["state"],"done")
            self.assertLess(math.hypot(motion.x-.5,motion.z-.5),.55)
            for path in (motion.path[:outbound],motion.path[outbound:]):
                crossing = [x for x,z in path if 2.7 < z < 5.3]
                self.assertTrue(crossing)
                self.assertTrue(all(abs(x-.5)>=1.8 for x in crossing))
            self.assertFalse(motion.held)

    def test_status_never_includes_player_fields_world_coordinates_or_arbitrary_text(self):
        with Simulation() as sim:
            def confidential(signals):
                signals["ahead"].update(kind="hazard",id="private",distance=2.29)
                signals["crosshair"].update(kind="entity",id="player",name="private player")
            sim.game.signal = confidential
            sim.arm()
            self.assertEqual(sim.result("AHEAD")["message"],"Hazard ahead")
            self.assertEqual(sim.result("IDENTIFY")["message"],"No block under the crosshair")
            for field in ("private","health","coordinates","title","diamond","17.5","2.29","oak_log"):
                self.assertNotIn(field,json.dumps(sim.bus.results))
            for method, path, protected, keys in sim.bus.requests:
                self.assertEqual(keys, {
                    "/api/ix/session": set(), "/api/ix/pair":{"pairToken"}, "/api/ix/status":set(),
                    "/api/ix/poll":{"armed","busy"}, "/api/ix/result":{"id","state","message"},
                    "/api/ix/command":{"action"}, "/api/ix/end":set(),
                }[path])
                self.assertEqual(protected, path not in {"/api/ix/pair","/api/ix/session"})
        for text in ("hello\nthere", "X 999 Y 60", "123", "a"*128):
            self.assertEqual(feedback("IDENTIFY",dict(kind="block",id=text)), "Block detected")

    def test_missing_tree_and_missing_home_fail_without_movement_or_leaking_exception(self):
        with Simulation(mark=False) as sim:
            sim.game.show_tree = False
            sim.arm()
            for action in ("TREE","HOME"):
                answer=sim.result(action)
                self.assertEqual(answer["state"],"failed")
                if action=="HOME":
                    self.assertIn("mark home",answer["message"])
                self.assertFalse(sim.game.motion.events)
            self.assertEqual(sim.result("AHEAD")["state"],"done")

    def test_stop_is_polled_during_a_walk_and_supersedes_completion(self):
        with Simulation() as sim:
            sim.game.tick_delay = .025
            sim.arm()
            identity = sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            self.assertTrue(sim.phone.status()["busy"])
            with self.assertRaises(RelayError):
                sim.phone.press("HOME")
            stop = sim.phone.press("STOP")
            sim.join()
            self.assertTrue(sim.game.released.is_set())
            self.assertFalse(sim.game.motion.held)
            self.assertEqual([(r["id"],r["state"]) for r in sim.bus.results],
                             [(identity,"running"),(stop,"stopped")])
            self.assertEqual(sim.game.ops.count("phone-run"),1)
            self.assertFalse(sim.bus.sessions)

    def test_expired_stop_for_this_walk_releases_controls_without_a_false_receipt(self):
        class LastMillisecond(Backend):
            def post(self, path, body, token=None, timeout=1):
                result = super().post(path, body, token, timeout)
                if path.endswith("/poll") and (result.get("command") or {}).get("action") == "STOP":
                    result["command"]["remainingMs"] = 0
                return result

        with Simulation(LastMillisecond()) as sim:
            sim.game.tick_delay = .025
            sim.arm()
            sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            sim.phone.press("STOP")
            sim.join()
            self.assertTrue(sim.game.released.is_set())
            self.assertFalse(sim.game.motion.held)
            self.assertEqual([r["state"] for r in sim.bus.results], ["running"])
            self.assertEqual(sim.game.ops.count("phone-run"), 1)
            self.assertFalse(sim.bus.sessions)

    def test_blocked_footing_reports_a_fixed_hint_and_never_moves_or_shares_the_map(self):
        with Simulation() as sim:
            sim.game.motion.disturb = lambda view: cell(view,0,0,None)
            sim.arm()
            result = sim.result("TREE")
            self.assertEqual(result["state"],"failed")
            self.assertIn("level dry ground",result["message"])
            self.assertLessEqual(len(result["message"]),96)
            self.assertFalse(sim.game.motion.events)
            self.assertEqual(sim.game.ops.count("phone-run"),1)

    def test_late_game_update_releases_walk_with_a_retry_hint_without_replaying(self):
        with Simulation() as sim:
            motion = sim.game.motion
            def lag(view):
                if motion.held:
                    motion.connection.tick += 4
                    view["tick"] = motion.connection.tick
            motion.disturb = lag
            sim.arm()
            result = sim.result("TREE")
            self.assertEqual(result["state"], "failed")
            self.assertIn("Minecraft to catch up", result["message"])
            self.assertLessEqual(len(result["message"]), 96)
            self.assertFalse(motion.held)
            self.assertEqual([op for op, _ in motion.events], ["hold", "up"])
            self.assertEqual(sim.result("AHEAD")["state"], "done")
            self.assertEqual([item["state"] for item in sim.bus.results if item["action"] == "TREE"],
                             ["running", "failed"])
            self.assertEqual([op for op, _ in motion.events], ["hold", "up"])

    def test_offline_host_mid_walk_discards_the_action_and_releases_the_key(self):
        class Lost(Backend):
            disconnected = False
            def post(self,path,body,token=None,timeout=1):
                if self.disconnected:
                    raise OSError("network unavailable")
                return super().post(path,body,token,timeout)
        with Simulation(Lost()) as sim:
            sim.game.tick_delay = .025
            sim.arm()
            sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            sim.bus.disconnected = True
            sim.join()
            self.assertFalse(sim.game.motion.held)
            self.assertTrue(sim.game.released.is_set())
            self.assertTrue(sim.link.revoke_failed)
            self.assertTrue(sim.link.cancelled())
            self.assertFalse(sim.link.arm(sim.ctrl.arm))
            self.assertEqual([r["state"] for r in sim.bus.results],["running"])
            self.assertEqual(sim.game.ops.count("phone-run"),1)

    def test_game_disconnect_during_a_walk_aborts_without_a_retry(self):
        with Simulation() as sim:
            sim.game.tick_delay=.02
            sim.arm()
            sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            sim.game.connected=False
            sim.join()
            self.assertFalse(sim.game.motion.held)
            self.assertTrue(sim.game.released.is_set())
            self.assertFalse(sim.bus.sessions)
            self.assertEqual(sim.game.ops.count("phone-run"),1)
            self.assertNotIn("done",[r["state"] for r in sim.bus.results])

    def test_closed_tab_when_relay_reports_phone_status_stale(self):
        clock = [0.]
        backend = Backend(clock=lambda:clock[0],phone_timeout=3)
        with Simulation(backend) as sim:
            sim.game.tick_delay = .03
            sim.arm()
            sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            # Host polls continue, but the phone tab stops requesting status.
            clock[0] = 2.
            wait_for(lambda: backend.sessions[0]["seen"]==2.)
            clock[0] = 3.01
            sim.join()
            self.assertEqual(sim.link.status()[1],"Phone disconnected")
            self.assertTrue(sim.game.released.is_set())
            self.assertFalse(sim.game.motion.held)
            self.assertFalse(backend.sessions)

    @unittest.skipUnless(hasattr(time, "CLOCK_BOOTTIME"), "Linux suspend-aware clock")
    def test_resuming_a_laptop_cannot_resume_a_stale_walk(self):
        for pause in (3.1, 901.):
            clock = [400.]
            with (self.subTest(seconds=pause),
                  patch("ix.phone_api.time.clock_gettime",side_effect=lambda _:clock[0]), Simulation() as sim):
                sim.game.tick_delay = .02
                sim.arm()
                sim.phone.press("TREE")
                wait_for(sim.game.moving.is_set)
                clock[0] += pause
                sim.join()
                self.assertTrue(sim.game.released.is_set())
                self.assertFalse(sim.game.motion.held)
                self.assertFalse(sim.link.arm(sim.ctrl.arm))
                self.assertFalse(sim.bus.sessions)
                self.assertNotIn("done",[r["state"] for r in sim.bus.results])

    def test_no_resume_after_manual_input_or_loss_of_focus(self):
        for reason in ("focus-lost","manual-input","stopped"):
            with self.subTest(reason=reason), Simulation() as sim:
                sim.game.tick_delay=.02
                sim.arm()
                sim.phone.press("TREE")
                wait_for(sim.game.moving.is_set)
                sim.game.interrupt(reason)
                sim.join()
                self.assertFalse(sim.game.motion.held)
                self.assertFalse(sim.bus.sessions)
                self.assertEqual(sim.game.ops.count("phone-run"),1)
                self.assertNotIn("done",[r["state"] for r in sim.bus.results])

    def test_relative_mouse_takeover_during_motion_revokes_even_with_a_locked_cursor(self):
        for axis in ("pitch", "yaw"):
            with self.subTest(axis=axis), Simulation() as sim:
                sim.game.tick_delay = .02
                sim.arm()
                sim.phone.press("TREE")
                wait_for(sim.game.moving.is_set)
                setattr(sim.game.motion,axis,4.)
                wait_for(sim.game.released.is_set)
                wait_for(lambda: sim.link.cancelled() or len(sim.bus.results)>1)
                self.assertTrue(sim.link.cancelled())
                sim.join()
                self.assertFalse(sim.game.motion.held)
                self.assertFalse(sim.bus.sessions)
                self.assertEqual([r["state"] for r in sim.bus.results],["running","stopped"])

    def test_may_aim_freely_between_choices(self):
        with Simulation() as sim:
            sim.arm()
            self.assertEqual(sim.result("AHEAD")["state"],"done")
            sim.game.motion.rotate(-175,33)
            self.assertEqual(sim.result("IDENTIFY")["state"],"done")
            sim.game.motion.rotate(0,0)
            self.assertEqual(sim.result("TREE")["state"],"done")
            self.assertFalse(sim.link.cancelled())

    def test_listening_state_cannot_overlap_a_phone_walk(self):
        sim = Simulation()
        overlay = sim.ctrl.overlay = Mock(mic=False,next_layout=float("inf"))
        overlay.proc.poll.return_value = None
        def change_mode(_):
            if sim.game.motion.held:
                overlay.mic = True
        sim.game.signal = change_mode
        with sim:
            sim.arm()
            sim.phone.press("TREE")
            sim.join()
            self.assertFalse(sim.game.motion.held)
            self.assertEqual([op for op,_ in sim.game.motion.events],["hold","up"])
            self.assertFalse(sim.bus.sessions)
            self.assertNotIn("listen",sim.game.ops)

    def test_non_game_screen_cannot_be_dismissed_or_bypassed(self):
        with Simulation() as sim:
            sim.arm()
            sim.game.gameplay=False
            sim.phone.press("HOME")
            sim.join()
            self.assertFalse(sim.game.motion.events)
            self.assertFalse(sim.bus.sessions)
            self.assertNotIn("resume",sim.game.ops)

    def test_unsupported_local_modes_invalidate_phone(self):
        for field in ("inventory_open","table_open"):
            with self.subTest(field=field), Simulation() as sim:
                sim.arm()
                setattr(sim.ctrl.bridge.session,field,True)
                sim.join()
                self.assertFalse(sim.bus.sessions)
                self.assertFalse(sim.game.motion.events)
