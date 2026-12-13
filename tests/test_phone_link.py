"""Deterministic freshness tests and threaded races against the in-memory server."""
from threading import Event
import unittest
from unittest.mock import Mock

from ix.phone_api import Command, HTTPFailure, Relay
from ix.phone_link import Arm, PhoneLink
from tests.phone_mock import Backend, ORIGIN, Phone
from tests.phone_world import Simulation, wait_for


ARM = Arm(1,"abc",42,3)


class Timing(unittest.TestCase):
    def setUp(self):
        self.time = 100.
        self.relay = Mock()
        self.link = PhoneLink(self.relay,clock=lambda: self.time)
        self.link._receive(self.time,None,False,True,None)
        self.assertTrue(self.link.arm(ARM))

    def offer(self, key="a", action="TREE", ms=3000, *, rtt=0., arm=ARM, busy=False):
        self.link._receive(self.time-rtt,arm,busy,True,Command(key,action,ms))

    def send_updates(self):
        # Drive the same event loop one batch at a time with a frozen clock.
        self.link._updates.put_nowait(None)
        self.link._send()

    def accept(self):
        self.assertIsNone(self.link.take(ARM))
        self.send_updates()
        claim = self.link.take(ARM)
        self.assertIsNotNone(claim)
        return claim

    def test_subtracts_full_round_trip_and_local_wait(self):
        self.offer(ms=420,rtt=.27)
        self.time += .16
        self.assertIsNone(self.link.take(ARM))
        self.send_updates()
        self.assertEqual(self.relay.result.call_args.args[2],"failed")
        self.offer("b",ms=150,rtt=.2)
        self.assertIsNone(self.link.take(ARM))
        self.send_updates()
        self.assertEqual(self.relay.result.call_count,2)

    def test_deadline_is_checked_after_running_ack_and_game_validation(self):
        self.offer(ms=120)
        claim = self.accept()
        self.time += .15
        self.assertFalse(self.link.begin(claim))
        self.send_updates()
        self.assertEqual(self.relay.result.call_args.args[2],"failed")
        self.offer("b",ms=150)
        self.assertIsNone(self.link.take(ARM))
        self.time += .16
        self.send_updates()
        self.assertIsNone(self.link.take(ARM))
        self.send_updates()
        self.assertEqual(self.relay.result.call_args.args[2],"failed")

    def test_deadline_does_not_kill_a_started_walk(self):
        self.offer(ms=50)
        claim = self.accept()
        self.assertTrue(self.link.begin(claim))
        for _ in range(8):
            self.time += .9
            self.link._receive(self.time,ARM,True,True,None)
        self.assertFalse(self.link.cancelled())
        self.link.finish(claim,"done","Reached tree")
        self.assertIsNone(self.link.confirmation())
        self.send_updates()
        self.assertEqual(self.relay.result.call_args.args[2],"done")
        self.assertEqual(self.link.confirmation(),("TREE","done"))
        self.assertIsNone(self.link.confirmation())

    def test_no_duplicate_busy_or_stale_arm_queue(self):
        self.offer("before",arm=None)
        self.offer("prior",arm=Arm(0,"abc",42,3))
        self.offer("a")
        claim = self.accept()
        self.assertTrue(self.link.begin(claim))
        self.offer("while_busy",action="HOME",busy=True)
        self.offer("between_polls",action="HOME")
        self.offer("a")
        self.link.finish(claim,"done","Arrived")
        self.send_updates()
        for identity in ("a","prior","before","while_busy","between_polls"):
            self.offer(identity)
            self.assertIsNone(self.link.take(ARM))
        self.offer("new",action="HOME")
        newer = self.accept()
        self.assertEqual(newer.command.action,"HOME")
        self.link.finish(claim,"failed","Old result")
        self.send_updates()
        self.assertEqual(self.relay.result.call_count,3)

    def test_epoch_change_and_disconnect_permanently_invalidate_the_arm(self):
        self.offer()
        self.assertIsNone(self.link.take(Arm(2,"abc",42,3)))
        self.assertTrue(self.link.cancelled())
        self.assertFalse(self.link.arm(ARM))
        self.assertIsNone(self.link.take(ARM))

    def test_late_stop_from_old_arm_does_not_preempt_new_claim(self):
        self.offer("s1","STOP",ms=20,rtt=.04)
        self.assertFalse(self.link.cancelled())
        self.offer()
        claim = self.accept()
        self.assertTrue(self.link.begin(claim))
        self.offer("s1","STOP",busy=True)  # Reuse of the expired ID.
        self.offer("s2","STOP",arm=Arm(99,"abc",42,3))
        self.assertFalse(self.link.cancelled())
        self.offer("s3","STOP",busy=True)
        self.assertTrue(self.link.cancelled())
        self.link.finish(claim,"done","Late")
        self.send_updates()
        self.assertEqual(self.relay.result.call_count,1)

    def test_late_stop_ends_superseded_walk_without_accepting_expired_id(self):
        self.offer()
        claim = self.accept()
        self.assertTrue(self.link.begin(claim))
        self.offer("late","STOP",ms=20,rtt=.04,busy=True)
        self.assertTrue(self.link.cancelled())
        self.assertIsNone(self.link._stop_id)
        self.link.finish(claim,"done","Late arrival")
        self.send_updates()
        self.assertEqual(self.relay.result.call_count,1)
        self.assertIsNone(self.link.confirmation())
        self.assertFalse(self.link.arm(ARM))

    def test_three_seconds_without_a_heartbeat_cancels_work_even_when_poll_is_stuck(self):
        self.offer()
        self.assertTrue(self.link.begin(self.accept()))
        self.time += 3
        self.assertTrue(self.link.cancelled())
        self.offer("later")
        self.assertIsNone(self.link.take(ARM))

    def test_unavailable_idle_poll_cannot_extend_the_lease_or_run_a_command(self):
        unavailable = HTTPFailure("POST", "/api/ix/poll", 503)
        self.time += 2.5
        self.assertTrue(self.link._idle_unavailable(unavailable))
        self.assertFalse(self.link._idle_unavailable(unavailable))
        self.assertIsNone(self.link.take(ARM))
        self.time += .51
        self.offer()
        self.assertTrue(self.link.cancelled())
        self.assertIsNone(self.link.take(ARM))
        self.relay.result.assert_not_called()

    def test_no_gateway_grace_with_a_claim_or_an_auth_failure(self):
        self.assertFalse(self.link._idle_unavailable(HTTPFailure("POST","/api/ix/poll",401)))
        self.offer()
        unavailable = HTTPFailure("POST","/api/ix/poll",503)
        self.assertFalse(self.link._idle_unavailable(unavailable))
        claim = self.accept()
        self.assertFalse(self.link._idle_unavailable(unavailable))
        self.assertTrue(self.link.begin(claim))
        self.assertFalse(self.link._idle_unavailable(unavailable))

    def test_detached_phone_requires_fresh_session(self):
        self.offer()
        self.link._receive(self.time,ARM,False,False,None)
        self.assertTrue(self.link.cancelled())
        self.assertFalse(self.link.arm(ARM))

    def test_closed_link_cannot_recover_from_a_late_paired_response(self):
        self.offer()
        self.link.close("")
        self.offer("late")
        self.assertEqual(self.link.status(),(False,"Disconnected"))
        self.assertFalse(self.link.arm(ARM))
        self.assertIsNone(self.link.take(ARM))


class WorkerRaces(unittest.TestCase):
    def test_idle_503_and_terminal_receipt_do_not_repeat_game_input(self):
        class Contended(Backend):
            failed = False
            receipts = []
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/poll") and body["armed"] and not self.failed:
                    self.failed = True
                    raise HTTPFailure("POST",path,503)
                if path.endswith("/result"):
                    self.receipts.append((body["id"],body["state"]))
                    if len(self.receipts) == 2:
                        raise HTTPFailure("POST",path,503)
                return super().post(path,body,token,timeout)
        with Simulation(Contended()) as sim:
            sim.arm()
            result = sim.result("TREE")
            self.assertTrue(sim.bus.failed)
            self.assertEqual(result["state"], "done")
            self.assertEqual(sim.bus.receipts, [(result["id"], s) for s in ("running","done","done")])
            self.assertEqual(sim.game.ops.count("phone-run"),1)
            self.assertFalse(sim.game.motion.held)
            self.assertFalse(sim.link.cancelled())

    def test_repeated_idle_503_or_rejected_running_never_starts_a_walk(self):
        for route in ("poll", "result"):
            class Unavailable(Backend):
                failures = 0
                def post(self,path,body,token=None,timeout=1):
                    if (path.endswith("/"+route) and (body.get("armed") or body.get("state")=="running")):
                        self.failures += 1
                        raise HTTPFailure("POST",path,503)
                    return super().post(path,body,token,timeout)
            with self.subTest(route=route), Simulation(Unavailable()) as sim:
                wait_for(sim.game.ready.is_set)
                sim.game.local_arm()
                if route == "result":
                    wait_for(lambda: sim.phone.status()["armed"])
                    sim.phone.press("TREE")
                sim.join()
                self.assertTrue(sim.link.cancelled())
                self.assertFalse(sim.game.motion.events)
                self.assertEqual(sim.bus.failures,2 if route=="poll" else 1)
                self.assertFalse(sim.bus.sessions)

    def test_slow_creation_has_its_own_budget_but_never_extends_delivery_or_pairing(self):
        for latency in (3.2,5.1):
            now = [100.]
            class ColdStart(Backend):
                def post(self,path,body,token=None,timeout=1):
                    if path.endswith("/session"):
                        now[0] += latency
                    return super().post(path,body,token,timeout)
            backend = ColdStart()
            link = PhoneLink(Relay(ORIGIN,backend),clock=lambda:now[0])
            with self.subTest(latency=latency):
                link.start()
                try:
                    if latency < 5:
                        self.assertTrue(wait_for(link.invitation))
                        self.assertFalse(link.cancelled())
                        now[0] = 160.
                        self.assertEqual(link.status()[1],"Pairing expired")
                    else:
                        wait_for(link.cancelled)
                        self.assertIsNone(link.invitation())
                finally:
                    link.close()
                    self.assertTrue(link.wait_closed(2))
                self.assertFalse(backend.sessions)

    def test_transient_503_revokes_without_repolling_or_repeating_the_action(self):
        class Provider(Backend):
            outage = False
            calls_after_loss = []
            def post(self,path,body,token=None,timeout=1):
                if self.outage:
                    self.calls_after_loss.append(path)
                    if path.endswith("/poll") or self.calls_after_loss.count("/api/ix/end")==1:
                        raise HTTPFailure("POST",path,503)
                return super().post(path,body,token,timeout)
        with Simulation(Provider()) as sim:
            sim.game.tick_delay = .025
            sim.arm()
            sim.phone.press("TREE")
            wait_for(sim.game.moving.is_set)
            sim.bus.outage = True
            sim.join()
            self.assertFalse(sim.game.motion.held)
            self.assertFalse(sim.bus.sessions)
            self.assertFalse(sim.link.revoke_failed)
            self.assertEqual(sim.game.ops.count("phone-run"),1)
            self.assertEqual(sim.bus.calls_after_loss,["/api/ix/poll","/api/ix/result","/api/ix/end","/api/ix/end"])

    def test_expired_pair_or_session_is_never_reused(self):
        for pair in (False, True):
            now = [100.]
            backend = Backend()
            relay = Relay(ORIGIN,backend)
            link = PhoneLink(relay,clock=lambda:now[0])
            link.start()
            try:
                url = wait_for(link.invitation)
                self.assertIsNone(link.invitation())
                if pair:
                    Phone(backend).pair(url)
                    wait_for(lambda:link.status()[0])
                    self.assertTrue(link.arm(ARM))
                now[0] += 900 if pair else 60
                self.assertTrue(link.cancelled())
                self.assertIn("expired",link.status()[1])
                self.assertIsNone(link.invitation())
            finally:
                link.close()
                self.assertTrue(link.wait_closed(2))
            self.assertFalse(backend.sessions)
            with self.assertRaises(RuntimeError):
                link.start()

    def test_stop_is_not_blocked_by_result_io_and_late_ack_never_launches_input(self):
        class Delayed(Backend):
            blocked, release, returned = Event(), Event(), Event()
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/result") and body.get("state")=="running":
                    self.blocked.set()
                    self.release.wait(4)
                    try:
                        return super().post(path,body,token,timeout)
                    finally:
                        self.returned.set()
                return super().post(path,body,token,timeout)
        with Simulation(Delayed()) as sim:
            sim.arm()
            sim.phone.press("TREE")
            self.assertTrue(sim.bus.blocked.wait(2))
            try:
                stop = sim.phone.press("STOP")
                wait_for(sim.link.cancelled,1)
                self.assertTrue(sim.link.wait_closed(1))
            finally:
                sim.bus.release.set()
            self.assertTrue(sim.bus.returned.wait(2))
            sim.join()
            self.assertFalse(sim.game.motion.events)
            self.assertNotIn("phone-run",sim.game.ops)
            self.assertEqual([(r["id"],r["state"]) for r in sim.bus.results],[(stop,"stopped")])

    def test_late_creation_is_revoked_even_if_exit_happened_during_request(self):
        class Delayed(Backend):
            blocked, release = Event(), Event()
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/session"):
                    self.blocked.set()
                    self.release.wait(2)
                return super().post(path,body,token,timeout)
        backend = Delayed()
        link = PhoneLink(Relay(ORIGIN,backend))
        link.start()
        self.assertTrue(backend.blocked.wait(1))
        link.close()
        backend.release.set()
        self.assertTrue(link.wait_closed(2))
        self.assertFalse(backend.sessions)
        self.assertIsNone(link.invitation())
        self.assertEqual([r[1] for r in backend.requests],["/api/ix/session","/api/ix/end"])

    def test_malformed_poll_invalidates_host_and_cannot_start_a_second_session(self):
        class Broken(Backend):
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/poll") and body["armed"]:
                    return {"paired":True,"command":{"action":"TREE","id":"a","remainingMs":2500,"url":"bad"}}
                return super().post(path,body,token,timeout)
        with Simulation(Broken()) as sim:
            wait_for(sim.game.ready.is_set)
            sim.game.local_arm()
            sim.join()
            self.assertFalse(sim.game.motion.events)
            self.assertFalse(sim.bus.sessions)
            self.assertEqual(sum(r[1]=="/api/ix/session" for r in sim.bus.requests),1)
