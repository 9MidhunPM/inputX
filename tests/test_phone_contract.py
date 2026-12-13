"""Two clients use only the published JSON contract, in memory."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from ix.phone_api import COMMANDS, Relay, RelayError
from tests.phone_mock import Backend, ORIGIN, Phone


class Contract(unittest.TestCase):
    def setUp(self):
        self.now = 100.
        self.bus = Backend(clock=lambda: self.now)
        self.host = Relay(ORIGIN, self.bus)
        self.keys = self.host.session()
        self.host_token = self.keys.host
        self.url = ORIGIN + "/#pair=" + self.keys.pair
        self.one = Phone(self.bus)
        self.two = Phone(self.bus)

    def ready(self):
        self.one.pair(self.url)
        self.host.poll(self.host_token, True, False)

    def test_pairing_is_atomic_and_roles_are_separate(self):
        self.assertEqual(self.host.poll(self.host_token, False, False), (False,None))
        gate = Barrier(2)
        def connect(phone):
            gate.wait(timeout=2)
            try:
                phone.pair(self.url)
                return True
            except RelayError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(connect,[self.one,self.two])), 1)
        phone = self.one if self.one.token else self.two
        for p in (self.one,self.two):
            with self.assertRaises(RelayError):
                p.pair(self.url)
            with self.assertRaises(RelayError):
                p.press("TREE")
        with self.assertRaises(RelayError):
            self.host.poll(phone.token, True, False)
        with self.assertRaises(RelayError):
            self.bus.request("GET","/api/ix/status",token=self.host_token)
        with self.assertRaises(RelayError):
            self.host.end(phone.token)
        self.assertFalse(phone.status()["armed"])
        self.host.end(self.host_token)
        with self.assertRaises(RelayError):
            phone.status()

    def test_pair_window_host_expiry_and_no_desktop(self):
        self.now += 60
        with self.assertRaises(RelayError):
            self.one.pair(self.url)
        keys = self.host.session()
        self.one.pair(ORIGIN+"/#pair="+keys.pair)
        self.assertFalse(self.one.status()["online"])
        with self.assertRaises(RelayError):
            self.one.press("HOME")
        self.now += 900
        with self.assertRaises(RelayError):
            self.one.status()
        with self.assertRaises(RelayError):
            self.host.poll(keys.host, True, False)

    def test_two_concurrent_polls_claim_once_until_terminal_result(self):
        self.ready()
        identity = self.one.press("TREE")
        self.assertEqual(self.one.status()["last"]["state"], "pending")
        gate = Barrier(2)
        def poll(_):
            gate.wait(timeout=2)
            return self.host.poll(self.host_token, True, False)[1]
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = [c for c in pool.map(poll, range(2)) if c]
        self.assertEqual([(c.id,c.action,c.remaining_ms) for c in claims],[(identity,"TREE",3000)])
        self.assertTrue(self.one.status()["busy"])
        with self.assertRaises(RelayError):
            self.one.press("HOME")
        self.host.result(self.host_token, identity, "running", "Walking")
        self.now += 2
        self.host.poll(self.host_token, True, True)
        self.now += 2
        self.host.result(self.host_token, identity, "done", "Arrived")
        self.assertEqual(self.one.status()["last"]["state"],"done")
        with self.assertRaises(RelayError):
            self.host.result(self.host_token, identity, "running", "Late")
        self.one.press("HOME")

    def test_offline_expiry_disarm_and_stop_replacement(self):
        self.ready()
        self.one.press("HOME")
        self.now += 3
        self.assertEqual(self.one.status()["last"]["state"],"expired")
        self.assertFalse(self.one.status()["online"])
        self.assertIsNone(self.host.poll(self.host_token, True, False)[1])
        self.one.press("TREE")
        self.assertIsNone(self.host.poll(self.host_token, False, False)[1])
        self.assertEqual(self.one.status()["last"]["state"],"stopped")
        self.host.poll(self.host_token, True, False)
        self.one.press("TREE")
        stop = self.one.press("STOP")
        cmd = self.host.poll(self.host_token, True, True)[1]
        self.assertEqual(cmd.id,stop)
        self.host.result(self.host_token, stop, "stopped", "Stopped")
        self.assertIsNone(self.host.poll(self.host_token, True, False)[1])

    def test_stop_preempts_a_running_action_and_rejects_late_cross_session_results(self):
        self.ready()
        identity = self.one.press("TREE")
        self.host.poll(self.host_token, True, False)
        self.host.result(self.host_token, identity, "running", "Walking")
        other = self.host.session()
        with self.assertRaises(RelayError):
            self.host.result(other.host, identity, "done", "Wrong host")
        stop = self.one.press("STOP")
        with self.assertRaises(RelayError):
            self.host.result(self.host_token, identity, "done", "Superseded")
        self.assertEqual(self.host.poll(self.host_token, True, True)[1].id,stop)
        self.host.result(self.host_token, stop, "stopped", "Stopped")
        self.assertEqual(self.one.status()["last"],dict(id=stop,action="STOP",state="stopped",message="Stopped"))

    def test_no_arbitrary_commands_or_payloads(self):
        self.ready()
        self.assertEqual(COMMANDS, {
            "AHEAD":"what is ahead", "IDENTIFY":"what is that block", "TREE":"walk to that tree",
            "SPOT":"walk there", "HOME":"take me back home", "STOP":"stop"})
        for value in ("ARM","MIC","TREE; jump","walk to that tree","tree",None,True,3,[],{}):
            with self.subTest(value=value), self.assertRaises(RelayError):
                self.one.press(value)
        for extra in (dict(key="w"),dict(x=1),dict(url="https://other.invalid"),dict(command="jump")):
            with self.assertRaises(RelayError):
                self.bus.post("/api/ix/command", dict(action="TREE",**extra), self.one.token)
        self.assertIsNone(self.one.status()["last"])
