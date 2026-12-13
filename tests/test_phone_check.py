"""The isolated relay check must never authorize gameplay or use a player's credentials."""
from contextlib import redirect_stderr, redirect_stdout
import io
import sys
import unittest
from unittest.mock import patch

from ix import __main__ as app, phone_check
from ix.phone_api import Relay, RelayError
from tests.phone_mock import Backend, ORIGIN


class ServerCheck(unittest.TestCase):
    def test_serial_check_refreshes_host_before_commands_on_a_slow_link(self):
        class Slow(Backend):
            def __init__(self):
                self.now = 0.
                super().__init__(clock=lambda: self.now)

            def request(self, method, path, body=None, token=None):
                # Three serialized calls exceed the server's host lease.
                self.now += 1.05
                return super().request(method, path, body, token)

        bus = Slow()
        phone_check.check(Relay(ORIGIN, bus), bus, lambda _: None)
        self.assertEqual([r["action"] for r in bus.results if r["state"] != "running"],
                         ["AHEAD", "TREE", "HOME", "IDENTIFY", "STOP"])
        self.assertEqual(bus.results[-2]["action"], "SPOT")
        self.assertEqual(bus.results[-1]["state"], "stopped")
        self.assertFalse(bus.sessions)

    def test_cli_uses_only_fresh_in_memory_roles_and_never_enters_game(self):
        bus = Backend(phone_timeout=3)
        with (patch.object(sys,"argv",["inputx","--check-companion",ORIGIN]),
              patch.object(phone_check,"Relay",return_value=Relay(ORIGIN,bus)),
              patch.object(phone_check,"HTTPS",return_value=bus),
              patch.object(app,"run",side_effect=AssertionError("Unexpected game activation")),
              patch.object(app,"Guard",side_effect=AssertionError("Unexpected guard")),
              redirect_stdout(io.StringIO()) as output):
            self.assertEqual(app.main(),0)
        self.assertIn("All seven",output.getvalue())
        self.assertNotIn("Token",output.getvalue())
        self.assertFalse(bus.sessions)
        self.assertEqual(sum(path=="/api/ix/session" for _,path,*_ in bus.requests),1)
        self.assertEqual([r["action"] for r in bus.results if r["state"]=="running"],
                         ["AHEAD","TREE","HOME","IDENTIFY","SPOT"])

    def test_failed_checks_revoke_with_no_retry_or_error_body(self):
        for bad in ("pair","command","status"):
            class Incompatible(Backend):
                def request(self,method,path,body=None,token=None):
                    result = super().request(method,path,body,token)
                    if path.endswith("/"+bad):
                        return dict(result,bad="confidential text")
                    return result
            bus = Incompatible()
            with self.subTest(bad=bad), self.assertRaises(RelayError) as error:
                phone_check.check(Relay(ORIGIN,bus),bus,lambda _:None)
            self.assertNotIn("confidential",str(error.exception))
            self.assertIn("/api/ix/"+bad,str(error.exception))
            self.assertFalse(bus.sessions)
            self.assertEqual(len([1 for _,path,*_ in bus.requests if path.endswith("/"+bad)]),1)
            self.assertEqual(bus.requests[-1][1],"/api/ix/end")

    def test_checker_rejects_unsafe_combinations_before_creating_a_session(self):
        for args in (["--arm","abc"],["--companion",ORIGIN],["--voice"],["--pictures"],["--probe"]):
            with (patch.object(sys,"argv",["inputx","--check-companion",ORIGIN,*args]),
                  patch.object(phone_check,"run") as launch,
                  redirect_stderr(io.StringIO()),self.assertRaises(SystemExit)):
                app.main()
            launch.assert_not_called()
