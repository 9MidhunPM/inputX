"""Main-thread bridge from the six phone choices to InputX's normal local controls."""
from contextlib import ExitStack
import math
import sys
import time
from types import SimpleNamespace

from .companion import Bridge, location
from . import desktop
from .desktop import Cancelled, Fault, Session
from .phone_api import REQUEST_TIMEOUT, Relay
from .phone_protocol import LIVE, failure, feedback
from .phone_link import Arm, PhoneLink
from .phone_terminal import PairingError, PrivateTerminal
from .profile import Profile
from .routes import Memory
from .screen import world


_LOCAL = SimpleNamespace(vision=False, debug=False, evidence=False)


def _focused(st):
    return st.focused and st.window != "-" and st.window == st.foreground and st.pid > 0 and st.key == "-"


def _disconnect_hint(reason):
    """Only fixed public guidance goes to the desktop, never a server body."""
    if "HTTP 503" in reason:
        return "Companion service unavailable (503). Controls released. Type pair in the terminal to reconnect."
    if reason == "Connection lost" or "timed out" in reason or "Connection failed" in reason:
        return "Companion lost its connection. Controls released. Check the network, then type pair in the terminal."
    if reason in {"Pairing expired", "Session expired", "Phone disconnected"}:
        return f"{reason}. Type pair in the terminal for a fresh code."
    if reason == "Stop arrived late. Controls released.":
        return "Stop arrived late. Controls released. Type pair in the terminal to reconnect."
    if reason in {"Stopped by phone", "stopped", "manual-input", "disarmed"}:
        return "Phone control stopped. Controls released."
    return ""


class _PhoneBridge(Bridge):
    """Catch relative mouse input even when Minecraft locks the desktop cursor."""
    home_saved = False

    def _record(self, view):
        if self.session.state.phase == "running":
            yaw, pitch = view["yaw"], view["pitch"]
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (yaw, pitch)):
                raise Cancelled("Camera reading unavailable")
            # A fresh Session per choice lets the player aim between commands.
            # Only a confirmed local rotation can move the reference mid-walk.
            expected = self.session.phone_aim
            if expected is None:
                self.session.phone_aim = yaw, pitch
            elif math.hypot((yaw-expected[0]+180)%360-180, pitch-expected[1]) > .55:
                raise Cancelled("Camera moved during phone control")
        checked = super()._record(view)
        if self.session.state.phase == "arming":
            # Only the laptop looks up this save and dimension. A missing
            # marker should not prevent the other five actions.
            from . import home
            try:
                self.home_saved = home.saved(home._identity(checked)) is not None
            except Fault:
                self.home_saved = False
        return checked

    def rotate(self, yaw, pitch):
        try:
            super().rotate(yaw, pitch)
        except Cancelled:
            raise
        except Fault:
            raise Cancelled("Phone camera movement interrupted") from None
        self.session.phone_aim = yaw, pitch

    def _action(self, name, args=""):
        if name not in {"aim", "pan"}:
            raise Cancelled("Unsupported phone control")
        return super()._action(name, args)


class Controller:
    """One pairing, one explicit local arm, one private world. No reattachment."""
    def __init__(self, guard, overlay, feed, dispatch, link, terminal):
        self.guard, self.overlay, self.feed = guard, overlay, feed
        self.dispatch, self.link, self.terminal = dispatch, link, terminal
        self.bridge = self.arm = self.profile = None
        self.memory = Memory()

    def _idle(self, epoch):
        st = self.guard.rpc()
        if st.epoch != epoch or st.phase != "idle":
            raise Cancelled("Pairing cancelled on the laptop")

    def _pair(self, epoch):
        self.terminal.prompt()
        while not self.terminal.confirmed():
            self._idle(epoch)
            time.sleep(.05)
        self._idle(epoch)
        print("Connecting to InputX Companion…", flush=True)
        self.link.start()
        invited = False
        while True:
            self._idle(epoch)
            self.terminal.check()
            paired, reason = self.link.status()
            if reason:
                raise Cancelled(reason)
            if paired:
                self.terminal.clear()
                if not invited:
                    raise Cancelled("Unexpected pairing before the code was shown")
                ready = self.guard.rpc(epoch, "phone-ready")
                if ready.phase != "idle" or ready.reason != "phone-paired" or ready.epoch != epoch:
                    raise Cancelled("Pairing cancelled on the laptop")
                desktop.notify("Phone paired • Resume first-person Minecraft, close menus, then press Super + Shift + [ to arm")
                return
            url = self.link.invitation()
            if url:
                self.terminal.show(url)
                invited = True
                del url
            time.sleep(.04)

    def _poll_stop(self):
        # Session.check also runs between individual movement renewals.
        if (self.overlay and self.overlay.mic or self.bridge and
                (self.bridge.session.inventory_open or self.bridge.session.table_open)):
            raise Cancelled("Local controls changed during phone control")
        return self.link.cancelled()

    def _session(self, st):
        session = Session(self.guard, st, self.overlay)
        session.memory, session.profile = self.memory, self.profile
        session.poll_stop = self._poll_stop
        session.phone_aim = None
        if self.bridge:
            session.bridge = self.bridge
            self.bridge.session = session
        return session

    def _arm(self, st):
        if st.phase != "arming" or st.reason != "phone" or not _focused(st):
            raise Cancelled("Companion requires local arming in the focused game")
        self.profile = Profile.read()
        session = self._session(st)
        # A phone cannot dismiss a menu, choose a different window or substitute
        # visual navigation if the local Fabric connection is missing.
        try:
            world(session, "arming")
        except Cancelled:
            raise
        except Fault:
            raise Cancelled("Close menus and show the hotbar in first-person Minecraft before arming.") from None
        if not location(st.pid).is_socket():
            raise Fault("Open the private, single-player InputX instance with Fabric")
        self.bridge = session.bridge = _PhoneBridge(session)
        self.bridge.observe()
        if not (self.bridge.has_signals and self.bridge.supports_routes and self.bridge.supports_survival):
            raise Fault("Update the InputX Fabric mod to use Companion")
        self.arm = Arm(st.epoch, st.window, st.pid, self.bridge.connection.world)
        armed = session.state = session.check("arm", phase="armed")
        self._validate(armed)
        self.bridge.feed = self.feed
        if self.overlay:
            self.overlay.phone_mode(True, armed)
            title = "Phone connected" if self.bridge.home_saved else "Phone connected • No verified home in this world"
            self.overlay.show("ready", title, "Ctrl + Shift + F10 to stop", stage="Companion")
        if not self.link.arm(self.arm):
            raise Cancelled("Phone session ended before arming")
        print("Companion armed • Mic off • Ctrl + Shift + F10 stops immediately", flush=True)
        if not self.bridge.home_saved:
            print("No home verified here. To save one, stop phone mode and use Super + F9 → mark home.", flush=True)

    def _validate(self, st):
        arm = self.arm
        if (not arm or st.phase != "armed" or st.reason != "phone" or not _focused(st)
                or (st.epoch, st.window, st.pid) != (arm.epoch, arm.window, arm.pid)
                or self.bridge.connection.world != arm.world or not self.bridge.connection.sock
                or self._poll_stop() or self.overlay and self.overlay.proc.poll() is not None):
            raise Cancelled("Local focus, world or controls changed")

    def execute(self, st, claim):
        self._validate(st)
        if claim.arm != self.arm:
            raise Cancelled("Phone request cancelled")
        action = claim.command.action
        # IDs, tokens and relay values never become command text or guard parameters.
        if action == "STOP" or action not in LIVE.actions:
            raise Cancelled("Stopped")
        running = self.guard.rpc(st.epoch, "phone-run", st.window, st.pid)
        if (not _focused(running) or running.phase != "running" or running.reason != "phone"
                or (running.epoch, running.window, running.pid) != (st.epoch, st.window, st.pid)):
            raise Cancelled("Local phone arm changed")
        session = self._session(running)
        image = world(session)
        self.bridge.read()
        if (self.bridge.connection.world != self.arm.world or not self.bridge.has_signals
                or not self.bridge.supports_routes or not self.bridge.supports_survival):
            raise Cancelled("Private Minecraft connection changed")
        session.check()
        if not self.link.begin(claim):
            session.state = session.check("finish", phase="armed")
            return
        choice = LIVE.actions[action]
        state, message = "failed", failure(action, home_saved=self.bridge.home_saved)
        try:
            if self.dispatch(session, choice.command, image, _LOCAL) is True:
                state, message = "done", feedback(action, getattr(session, "reading", None))
        except Cancelled:
            raise
        except (Fault, ValueError) as error:
            # An unreachable target is a failed choice. Recheck focus and the
            # same live connection before accepting anything else.
            if not self.bridge.connection.sock or session.check().key != "-":
                raise Cancelled("Lost the game during the action") from None
            self.bridge.read()
            message = failure(action, error, home_saved=self.bridge.home_saved)
        if session.check().key != "-":
            raise Cancelled("A control did not release")
        session.state = session.check("finish", phase="armed")
        self._validate(session.state)
        self.link.finish(claim, state, message)
        if state == "failed":
            print("Companion •", message, flush=True)
            if self.overlay:
                self.overlay.show("error", message, "Ctrl + Shift + F10 to stop", stage="Companion")

    def _confirmed(self):
        receipt = self.link.confirmation()
        if receipt:
            action, state = receipt
            # Only the fixed choice and terminal state. The QR is on the
            # private screen and is never copied to this status channel.
            print(f"Companion confirmed • {action} {state}", file=sys.stderr, flush=True)

    def _play(self, epoch):
        while True:
            st = self.guard.rpc()
            self._confirmed()
            _, reason = self.link.status()
            if reason:
                raise Cancelled(reason)
            if not self.arm:
                if st.phase == "idle" and st.epoch == epoch:
                    time.sleep(.04)
                    continue
                if st.epoch != epoch+1:
                    raise Cancelled("Local arm expired")
                self._arm(st)
                continue
            self._validate(st)
            self.bridge.observe()
            self._validate(st)
            if self.overlay and time.monotonic() >= self.overlay.next_layout:
                self.overlay.sync(st, False)
            claim = self.link.take(self.arm)
            if claim:
                self.execute(st, claim)
            else:
                time.sleep(.03)

    def _disconnect(self, reason):
        # Each cleanup must still run if the terminal, HUD or compositor is
        # already gone. Release locally before starting any network cleanup.
        released = False
        try:
            with ExitStack() as cleanup:
                if self.overlay:
                    cleanup.callback(self.overlay.phone_mode, False)
                cleanup.callback(self.feed.remove)
                if self.bridge:
                    cleanup.callback(self.bridge.connection.close)
                cleanup.callback(self.terminal.clear)
                cleanup.callback(self.link.close, reason)
                st = self.guard.rpc(op="phone-close")
                if st.phase != "idle" or st.key != "-" or st.reason == "release-failed":
                    raise Fault("Could not confirm control release. Restart InputX.")
                released = True
        finally:
            # If the guard itself failed, request removal and leave its watchdog
            # alone. Never keep a potentially active lease alive during teardown.
            if not released:
                self.guard.close()
            # A pending Stop is acknowledged before the end request.
            deadline = time.monotonic()+2*REQUEST_TIMEOUT+.2
            try:
                if released:
                    print("Companion disarmed •", reason, flush=True)
                    while not self.link.wait_closed(.04) and time.monotonic() < deadline:
                        self.guard.rpc()
            finally:
                self.link.wait_closed(max(0., deadline-time.monotonic()))
        if self.link.revoke_failed or not self.link.wait_closed(0):
            print("Revocation unconfirmed • This laptop will not accept the old session", flush=True)
        self._confirmed()
        print("Phone disconnected", flush=True)
        hint = _disconnect_hint(reason)
        if hint:
            desktop.notify(hint)

    def run(self):
        reason = "Disconnected"
        try:
            initial = self.guard.rpc()
            if initial.phase != "idle" or self.overlay and self.overlay.mic:
                raise Cancelled("Start Companion with controls disarmed and the microphone off")
            self._pair(initial.epoch)
            self._play(initial.epoch)
        except (Cancelled, PairingError) as exc:
            reason = self.link.status()[1] or str(exc) or "Stopped on the laptop"
        except (Fault, ValueError, OSError, KeyError):
            reason = "Check the private terminal, focused game and Fabric connection"
        finally:
            self._disconnect(reason)
        print("Local controls available • Type pair here and press Enter for a fresh invitation", flush=True)


def serve(url, guard, overlay, feed, dispatch):
    try:
        link = PhoneLink(Relay(url))
    except OSError:
        guard.rpc(op="phone-close")
        print("Companion unavailable • Check local TLS settings • Local controls available", flush=True)
        return
    Controller(guard, overlay, feed, dispatch, link, PrivateTerminal()).run()
