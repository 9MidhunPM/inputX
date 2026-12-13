"""The optional phone mode cannot change normal startup or own the mic."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

from ix import __main__ as app, phone
from ix.desktop import Cancelled, Fault, Guard
from ix.profile import ROOT
from ix.phone_terminal import PrivateTerminal
from tests.phone_mock import Backend, ORIGIN
from tests.phone_world import Simulation, wait_for


class Startup(unittest.TestCase):
    def cli(self, *args):
        with (patch.object(sys,"argv",["inputx",*args]), patch.object(app.signal,"signal"),
              patch.object(app,"run",return_value=0) as launch):
            self.assertEqual(app.main(),0)
            return launch.call_args.args[0]

    def test_disabled_by_default_and_opt_in_with_or_without_local_voice(self):
        self.assertIsNone(self.cli().companion)
        self.assertIsNone(self.cli("--voice").companion)
        self.assertFalse(self.cli("--companion",ORIGIN).voice)
        self.assertTrue(self.cli("--voice","--companion",ORIGIN).voice)
        self.assertEqual(self.cli("--companion",ORIGIN+"/","--pictures").companion, ORIGIN)

    def test_bare_companion_uses_only_the_local_site_and_an_explicit_origin_wins(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app,"ROOT",root))
        path = root/".local"/"companion-origin"
        path.parent.mkdir()
        path.write_text(ORIGIN+"/\n")
        path.chmod(0o600)
        self.assertEqual(self.cli("--pictures","--companion").companion,ORIGIN)
        self.assertEqual(self.cli("--voice","--companion").companion,ORIGIN)
        self.assertEqual(self.cli("--companion","https://another.invalid").companion,"https://another.invalid")
        with (patch.object(sys,"argv",["inputx","--check-companion"]),
              patch("ix.phone_check.run",return_value=0) as check):
            self.assertEqual(app.main(),0)
            check.assert_called_once_with(ORIGIN)
        for invalid in ("malformed","http://example.invalid",ORIGIN+"/#pair=hidden",ORIGIN+"\n"+ORIGIN):
            path.write_text(invalid)
            with redirect_stderr(io.StringIO()) as output,self.assertRaises(SystemExit):
                self.cli("--companion")
            self.assertNotIn("hidden",output.getvalue())
        path.unlink()
        other=root/"other"
        other.write_text(ORIGIN)
        path.symlink_to(other)
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            self.cli("--companion")
        self.assertIsNone(self.cli().companion)

    def test_invalid_argument_refusal_never_echoes_credentials_or_preselects_a_window(self):
        for args in (("--companion","https://name:secret@host.invalid"),("--companion","http://host"),
                     ("--companion",ORIGIN,"--arm","abc"),("--check","--companion",ORIGIN),
                     ("--companion",ORIGIN,"--enroll-voice")):
            stream=io.StringIO()
            with patch.object(sys,"argv",["inputx",*args]), patch.object(app,"run") as run, \
                    redirect_stderr(stream), self.assertRaises(SystemExit) as error:
                app.main()
            self.assertEqual(error.exception.code,2)
            self.assertNotIn("secret",stream.getvalue())
            run.assert_not_called()

    def test_clean_process_offline_startup_never_imports_optional_modules(self):
        # A new process prevents previously imported test helpers from masking
        # an accidental dependency or network initialization during startup.
        script = '''
import sys
from unittest.mock import patch
from ix import __main__ as app
class End(Exception): pass
args=type("Args",(),dict(voice=False,pictures=False,single=False,arm=None,evidence=False))()
with patch.object(app,"Guard") as guard,patch.object(app,"Feed"),patch.object(app,"notify"):
    guard.return_value.__enter__.return_value.rpc.side_effect=End()
    try: app.run(args)
    except End: pass
    else: raise AssertionError("ordinary startup path was lost")
assert not any(s.startswith("ix.phone") for s in sys.modules)
'''
        subprocess.run([sys.executable,"-c",script],cwd=ROOT,check=True,env={"PATH":os.defpath},capture_output=True)

    def test_local_pair_word_needs_a_private_terminal_and_never_reads_a_command(self):
        terminal = PrivateTerminal()
        with (patch.object(terminal,"_tty",return_value=True) as foreground,
              patch.object(terminal,"_display") as display,
              patch("ix.phone_terminal.select.select",return_value=([1],[],[])),
              patch("ix.phone_terminal.os.read") as read):
            for line in (b"\n",b"yes\n",b"pair now\n",b"walk there\n",b"pair\nexit\n",b""):
                read.return_value=line
                self.assertFalse(terminal.requested())
            display.assert_not_called()
            read.return_value=b"pair\n"
            self.assertTrue(terminal.requested())
            display.side_effect=Fault("mirrored display")
            self.assertFalse(terminal.requested())
            foreground.return_value=False
            read.reset_mock()
            self.assertFalse(terminal.requested())
            read.assert_not_called()

    def test_local_setup_does_not_request_or_reveal_an_invitation(self):
        terminal = PrivateTerminal()
        with (patch("ix.phone_terminal.select.select",return_value=([1],[],[])),
              patch("ix.phone_terminal.os.read",return_value=b"local\n"),
              patch.object(terminal,"_display") as show,
              self.assertRaisesRegex(Fault,"mark home")):
            terminal.confirmed()
        show.assert_not_called()
        self.assertFalse(terminal._visible)

    def test_explicit_repair_disposes_first_guard_before_creating_another(self):
        order=[]
        with (patch.object(sys,"argv",["inputx","--companion",ORIGIN]),patch.object(app.signal,"signal"),
              patch.object(app,"Guard") as make_guard,patch.object(app,"Feed"),patch.object(app,"notify"),
              patch.object(phone,"serve") as serve,patch.object(PrivateTerminal,"requested",return_value=True)):
            def launch(**kwargs):
                self.assertTrue(kwargs["phone"])
                guard=Mock()
                guard.__enter__=Mock(return_value=guard)
                guard.__exit__=Mock(side_effect=lambda *_: order.append("closed"))
                guard.rpc.return_value=Mock(phase="idle",foreground="-")
                order.append("new")
                return guard
            make_guard.side_effect=launch
            serve.side_effect=[None,KeyboardInterrupt]
            self.assertEqual(app.main(),0)
            self.assertEqual(order,["new","closed","new","closed"])
            self.assertEqual(serve.call_count,2)
            self.assertIsNot(serve.call_args_list[0].args[1],serve.call_args_list[1].args[1])

    def test_wait_for_previous_launcher_does_not_remove_or_signal_it(self):
        from ix import desktop
        occupied={k:[v] for k,v in desktop.BINDINGS.items()}
        with (patch.dict(os.environ,{"WAYLAND_DISPLAY":"test","HYPRLAND_INSTANCE_SIGNATURE":"test"}),
              patch("os.geteuid",return_value=1000),patch.object(desktop,"run"),
              patch.object(desktop,"binding_map",return_value=occupied),
              patch.object(desktop,"repl") as repl,patch.object(desktop.time,"sleep",side_effect=KeyboardInterrupt),
              patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stdout,"isatty",return_value=True),
              self.assertRaises(KeyboardInterrupt)):
            with Guard(phone=True):
                self.fail("Handed out a second guard")
        repl.assert_not_called()

    def test_service_returns_to_local_loop_without_selecting_or_starting_voice(self):
        for use_voice in (False,True):
            args=self.cli("--companion",ORIGIN,*(["--voice"] if use_voice else []))
            class End(Exception):
                pass
            with (patch.object(app,"Guard") as guard,patch.object(app,"Feed") as feed,
                  patch.object(app,"notify"),patch("ix.overlay.Overlay"),patch("ix.pictures.Pictures"),
                  patch("ix.speech.Decoder"),patch("ix.voice.microphone") as mic,
                  patch.object(phone,"serve") as serve, self.assertRaises(End)):
                selected=guard.return_value.__enter__.return_value
                selected.rpc.side_effect=End()
                app.run(args)
            self.assertTrue(guard.call_args.kwargs["phone"])
            self.assertIs(serve.call_args.args[1],selected)
            self.assertIs(serve.call_args.args[3],feed.return_value)
            self.assertIs(serve.call_args.args[4],app.act)
            selected.select.assert_not_called()
            mic.assert_not_called()

    def test_guard_rejects_mismatched_target_and_ordinary_guards_refuse_phone_ops(self):
        with self.assertRaises(ValueError):
            Guard().rpc(2,"phone-run","abc",42)
        guard=Guard(phone=True)
        with patch("ix.desktop.repl") as repl:
            for epoch,window,pid in ((1,"not an id",42),(1,"abc",-1),(-1,"abc",42),(1,"abc",True)):
                with self.assertRaises(ValueError):
                    guard.rpc(epoch,"phone-run",window,pid)
            repl.assert_not_called()
            for response in ("IX|5|armed|abc|42|phone|-|yes|off|abc",
                             "IX|6|running|abc|42|phone|-|yes|off|abc",
                             "IX|5|running|abc|42|phone|-|no|off|def",
                             "IX|5|running|def|42|phone|-|yes|off|def",
                             "IX|5|running|abc|43|phone|-|yes|off|abc"):
                repl.return_value=response
                with self.assertRaises(Cancelled):
                    guard.rpc(5,"phone-run","abc",42)

    def test_no_local_tls_or_no_private_terminal_returns_to_local_controls(self):
        for failure in ("tls","terminal"):
            guard,feed = Mock(),Mock()
            guard.rpc.return_value = Mock(phase="idle",epoch=3,reason="ready",key="-")
            with (self.subTest(failure=failure), patch.object(phone,"Relay") as relay,
                  patch.object(phone.PrivateTerminal,"_tty",return_value=False),
                  redirect_stdout(io.StringIO()) as output):
                if failure=="tls":
                    relay.side_effect=OSError("sensitive details")
                phone.serve(ORIGIN,guard,None,feed,app.act)
                guard.rpc.assert_any_call(op="phone-close")
                guard.select.assert_not_called()
                self.assertIn("Local controls available",output.getvalue())
                self.assertNotIn("sensitive details",output.getvalue())
                relay.return_value.session.assert_not_called()

    def test_lua_guard_against_a_simulated_compositor(self):
        subprocess.run(["lua","tests/phone_guard.lua"],cwd=ROOT,check=True,capture_output=True,env={"PATH":os.defpath})


class Lifecycle(unittest.TestCase):
    def test_laptop_cancel_after_pairing_before_local_arm(self):
        with Simulation() as sim:
            wait_for(sim.game.ready.is_set)
            sim.game.interrupt("stopped")
            sim.join()
            self.assertTrue(sim.terminal.cleared.is_set())
            self.assertFalse(sim.terminal.visible)
            self.assertFalse(sim.bus.sessions)
            self.assertFalse(sim.game.calls)

    def test_visible_qr_is_cleared_on_laptop_cancel_or_expiry(self):
        for expired in (False,True):
            sim = Simulation()
            now = [10.]
            sim.link._now = lambda: now[0]
            sim.terminal.show = lambda _: setattr(sim.terminal,"visible",True)
            with self.subTest(expired=expired), sim:
                wait_for(lambda:sim.terminal.visible)
                self.assertFalse(sim.game.ready.is_set())
                if expired:
                    now[0] += 60
                else:
                    sim.game.interrupt("stopped")
                sim.join()
                self.assertFalse(sim.terminal.visible)
                self.assertTrue(sim.terminal.cleared.is_set())
                self.assertFalse(sim.bus.sessions)
                self.assertFalse(sim.game.calls)
                self.assertNotIn("phone-ready",sim.game.ops)

    def test_interrupted_pairing_revokes_and_erases_before_propagating_exit(self):
        sim = Simulation()
        def interrupt(_):
            sim.terminal.visible=True
            raise KeyboardInterrupt
        sim.terminal.show=interrupt
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(KeyboardInterrupt), sim:
            sim.join()
        self.assertNotIn("Local controls available",out.getvalue())
        self.assertFalse(sim.terminal.visible)
        self.assertTrue(sim.link.wait_closed(0))
        self.assertFalse(sim.bus.sessions)
        self.assertIn("phone-close",sim.game.ops)
        sim.feed.remove.assert_called_once()

    def test_cleanup_and_revoke_complete_even_when_terminal_disappears(self):
        class SlowEnd(Backend):
            ending, release = Event(), Event()
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/end"):
                    self.ending.set()
                    self.release.wait(2)
                return super().post(path,body,token,timeout)
        sim=Simulation(SlowEnd())
        with self.assertRaises(BrokenPipeError), sim:
            sim.arm()
            sim.terminal.clear = Mock(side_effect=BrokenPipeError())
            sim.game.interrupt("stopped")
            try:
                self.assertTrue(sim.bus.ending.wait(1))
                n=sim.game.ops.count("poll")
                wait_for(lambda:sim.game.ops.count("poll")>=n+2,1)
            finally:
                sim.bus.release.set()
            sim.join()
        self.assertIsNone(sim.game.connection.sock)
        sim.feed.remove.assert_called_once()
        self.assertTrue(sim.link.wait_closed(0))
        self.assertFalse(sim.bus.sessions)

    def test_guard_loss_requests_removal_and_revokes_without_a_fake_ready_message(self):
        sim = Simulation()
        original = sim.game.rpc
        def guard_lost(epoch=-1,op="poll",key="",ms=0):
            if op == "phone-close":
                raise Fault("Guard unavailable")
            return original(epoch,op,key,ms)
        with redirect_stdout(io.StringIO()) as out, self.assertRaises(Fault), sim:
            sim.arm()
            sim.game.close = Mock()
            sim.game.rpc = guard_lost
            sim.game.interrupt("stopped")
            sim.join()
        sim.game.close.assert_called_once()
        sim.feed.remove.assert_called_once()
        self.assertFalse(sim.bus.sessions)
        self.assertNotIn("Local controls available",out.getvalue())

    def test_pairing_before_invitation_is_rejected(self):
        class AlreadyPaired(Backend):
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/poll"):
                    return {"paired":True,"command":None}
                return super().post(path,body,token,timeout)
        sim = Simulation(AlreadyPaired())
        start = sim.link.start
        def early_pair():
            start()
            wait_for(lambda:sim.link.status()[0])
        sim.link.start = early_pair
        with sim:
            sim.join()
            self.assertNotIn("phone-ready",sim.game.ops)
            self.assertFalse(sim.bus.sessions)
            self.assertEqual(sim.terminal.shows,0)

    def test_failed_session_creation_does_not_expose_exception_or_retry(self):
        class Outage(Backend):
            attempts=0
            def post(self,*args):
                self.attempts+=1
                raise OSError("do not show this body")
        with redirect_stdout(io.StringIO()) as out, Simulation(Outage()) as sim:
            sim.join()
        self.assertEqual(sim.bus.attempts,1)
        self.assertIn("/api/ix/session",out.getvalue())
        self.assertIn("Local controls available",out.getvalue())
        self.assertNotIn("do not show",out.getvalue())
        self.assertFalse(sim.terminal.visible)

    def test_host_poll_is_off_the_control_thread_and_cancellation_works_while_stalled(self):
        class Blocked(Backend):
            started, release = Event(),Event()
            def post(self,path,body,token=None,timeout=1):
                if path.endswith("/poll"):
                    self.started.set()
                    self.release.wait(3)
                return super().post(path,body,token,timeout)
        with Simulation(Blocked()) as sim:
            try:
                self.assertTrue(sim.bus.started.wait(1))
                n=sim.game.ops.count("poll")
                wait_for(lambda:sim.game.ops.count("poll")>=n+3,1)
                self.assertEqual(sim.terminal.shows, 0, "A stalled relay must not offer a pairing code")
                self.assertIsNone(sim.link.invitation())
                sim.game.interrupt("stopped")
                sim.join()
                self.assertTrue(sim.terminal.cleared.is_set())
                self.assertFalse(sim.bus.sessions)
            finally:
                sim.bus.release.set()

    def test_scene_or_identity_change_before_dispatch_cannot_reuse_arm(self):
        for changed in (dict(epoch=9),dict(window="def"),dict(pid=12),dict(foreground="-"),
                        dict(focused=False),dict(key="w"),dict(phase="voice"),dict(phase="bar")):
            with self.subTest(change=changed), Simulation() as sim:
                sim.arm()
                sim.game.state=replace(sim.game.state,**changed)
                sim.join()
                self.assertFalse(sim.game.motion.events)
                self.assertFalse(sim.bus.sessions)

    def test_no_local_arm_when_menu_is_open(self):
        with Simulation() as sim:
            wait_for(sim.game.ready.is_set)
            sim.game.gameplay=False
            sim.game.local_arm()
            sim.join()
            self.assertFalse(sim.game.calls)
            self.assertFalse(sim.bus.sessions)
            self.assertNotIn("arm",sim.game.ops)

    def test_replacement_world_is_not_authorized_on_the_same_pid(self):
        with Simulation() as sim:
            sim.arm()
            sim.game.connection.world+=1
            sim.join()
            self.assertFalse(sim.game.motion.events)
            self.assertFalse(sim.bus.sessions)
