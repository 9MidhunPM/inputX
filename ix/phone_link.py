"""One short-lived phone session. Only the desktop thread can consume a choice."""
from dataclasses import dataclass
from queue import Queue
from threading import Event, Lock, Thread
from urllib.parse import quote

from .phone_api import CREATE_TIMEOUT, Command, HTTPFailure, RelayError, elapsed
from .phone_protocol import LIVE


@dataclass(frozen=True)
class Arm:
    epoch: int
    window: str
    pid: int
    world: int


@dataclass(frozen=True, repr=False)
class Claim:
    command: Command
    arm: Arm
    deadline: float


class PhoneLink:
    """A single claim slot, concurrent STOP polling and ordered host acknowledgements."""

    def __init__(self, relay, *, clock=elapsed):
        self.relay = relay
        self._now = clock
        self._lock = Lock()
        self._wake = Event()
        self._updates = Queue()
        self._confirmation = None
        self._closed = self._paired = False
        self._reason = ""
        self._arm = self._claim = self._stop_id = None
        self._phase = ""
        self._host = self._pair = None
        self._can_invite = False
        self._seen = set()
        self._expires = self._pair_by = self._heartbeat = float("inf")
        self._idle_outage = False
        self._workers = []
        self._revoked = Event()
        self.revoke_failed = False

    def start(self):
        with self._lock:
            if self._workers or self._closed:
                raise RuntimeError("Start a new Companion session to pair again")
            self._heartbeat = self._now()+CREATE_TIMEOUT
            self._workers = [Thread(target=func, name="InputX-"+name, daemon=True)
                             for name, func in (("poll", self._poll), ("results", self._send))]
        for thread in self._workers:
            thread.start()

    def _stop(self, reason):
        if not self._reason:
            self._reason = reason or "Disconnected"
            self._paired = False
            self._arm = self._pair = None
            self._wake.set()

    def _alive(self):
        # Called under the lock, including on each local input check. A stuck
        # network worker can never extend the lifetime of an arm or a pairing.
        if self._closed or self._reason:
            return False
        now = self._now()
        if now >= self._expires:
            self._stop("Session expired")
        elif not self._paired and now >= self._pair_by:
            self._stop("Pairing expired")
        elif now >= self._heartbeat:
            self._stop("Connection lost")
        return not self._reason

    def status(self):
        with self._lock:
            self._alive()
            return self._paired, self._reason

    def confirmation(self):
        """A single acknowledged result for the local terminal, without an ID or body."""
        with self._lock:
            confirmed, self._confirmation = self._confirmation, None
            return confirmed

    def invitation(self):
        with self._lock:
            if self._alive() and self._can_invite and not self._paired and self._pair:
                token, self._pair = self._pair, None
                return self.relay.origin + "/#pair=" + quote(token, safe="-._~")
        return None

    def arm(self, arm):
        """Called once, after the compositor and the private world both confirm."""
        with self._lock:
            if not self._alive() or not self._paired or self._arm is not None:
                return False
            self._arm = arm
            self._wake.set()
            return True

    def cancelled(self):
        with self._lock:
            return not self._alive()

    def _receive(self, sent, arm, busy, paired, command):
        """Validate the response against the state advertised at send time."""
        with self._lock:
            if not self._alive():
                return
            self._idle_outage = False
            # An idle session must hear from the relay every three seconds.
            # As soon as work is possible, charge the entire network trip
            # against its lease as well as the separate delivery deadline.
            active = busy or self._claim is not None or command is not None
            self._heartbeat = (sent if active else self._now())+3
            if self._paired and not paired:
                self._stop("Phone disconnected")
                return
            self._paired = paired
            if paired:
                self._pair = None
            elif arm is None and not busy and command is None:
                # Session creation alone cannot prove that the authenticated
                # heartbeat works. Keep the QR private until the first reply.
                self._can_invite = True
            if command is None or command.id in self._seen:
                return
            self._seen.add(command.id)
            if arm is None or arm != self._arm:
                return
            # remainingMs is the server's budget. Starting at request send
            # subtracts the entire round trip, including a slow response.
            claim = Claim(command, arm, sent+command.remaining_ms/1000)
            if command.action == "STOP":
                if self._now() < claim.deadline:
                    self._stop_id = command.id
                    self._stop("Stopped by phone")
                elif self._claim is not None and self._phase != "finishing":
                    # The relay has already superseded this arm's command.
                    # Reject the expired ID without reporting it as executed,
                    # but never keep moving under a withdrawn authorization.
                    self._stop("Stop arrived late. Controls released.")
                return
            if busy or self._claim is not None:
                return  # A faulty relay cannot queue a second action.
            self._claim, self._phase = claim, "offered"

    def _idle_unavailable(self, error):
        """A single HTTP 503 between choices cannot authorize an action.

        Keep the original heartbeat deadline. A transport failure, any
        unfinished game action or a second 503 ends the session immediately.
        A terminal result is queued only after the local controls released.
        """
        with self._lock:
            if (error.status != 503 or self._phase not in {"", "finishing"}
                    or self._idle_outage or not self._alive()):
                return False
            self._idle_outage = True
            return True

    def _poll(self):
        published = False
        try:
            if self.cancelled():
                return
            sent = self._now()
            keys = self.relay.session()
            with self._lock:
                closed = self._closed
                if not closed:
                    self._host, self._pair = keys.host, keys.pair
                    self._expires = sent+keys.seconds
                    self._pair_by = sent+60
                    # Retain a late host key just long enough to revoke it.
                    if self._now()-sent >= CREATE_TIMEOUT:
                        self._stop("Session creation timed out")
                    self._heartbeat = self._now()+3
                    published = True
            host = keys.host
            del keys
            if closed:
                self._revoke(host, None)
                return
            while True:
                with self._lock:
                    if not self._alive():
                        return
                    arm, busy = self._arm, self._claim is not None
                    self._wake.clear()
                sent = self._now()
                try:
                    paired, command = self.relay.poll(host, arm is not None, busy)
                except HTTPFailure as error:
                    if not self._idle_unavailable(error):
                        raise
                    self._wake.wait(.12)
                    continue
                self._receive(sent, arm, busy, paired, command)
                # Schedule from the request start so a slow round trip
                # doesn't add another full sleep before checking for Stop.
                interval = .18 if busy else .32 if arm else .65
                delay = max(.045, interval - (self._now()-sent))
                if command is not None and command.action != "STOP":
                    # Give the independent running receipt a head start.
                    # A stalled receipt can never block the Stop poll.
                    delay = .26
                self._wake.wait(delay)
        except RelayError as error:
            with self._lock:
                self._stop(str(error))
        except Exception:
            with self._lock:
                self._stop("Relay unavailable")
        finally:
            self.relay.close_connection()
            if not published:
                self._revoked.set()

    def _update(self, state, message):
        self._phase = "starting" if state == "running" else "finishing"
        self._updates.put_nowait((self._claim, state, message))

    def take(self, arm):
        """Wait for a successful running acknowledgement without blocking the main loop."""
        with self._lock:
            claim = self._claim
            if not self._alive() or claim is None or self._phase not in {"offered", "starting", "ready"}:
                return None
            if self._arm != arm or arm != claim.arm:
                self._stop("Local arm changed")
            elif self._now() >= claim.deadline:
                self._update("failed", "Request expired. Tap again.")
            elif self._phase == "offered":
                self._update("running", LIVE.actions[claim.command.action].running)
            elif self._phase == "ready":
                self._phase = "executing"
                return claim
            return None

    def begin(self, claim):
        """Recheck after local world capture. The deadline only governs starting."""
        with self._lock:
            if not self._alive() or self._claim is not claim or self._phase != "executing":
                return False
            if self._now() >= claim.deadline:
                self._update("failed", "Request expired. Tap again.")
                return False
            self._phase = "running"
            return True

    def finish(self, claim, state, message):
        with self._lock:
            if (self._alive() and self._claim is claim and self._phase in {"running", "executing"}
                    and state in {"done", "failed"}):
                self._update(state, message)

    def _send(self):
        try:
            while (update := self._updates.get()) is not None:
                claim, state, message = update
                with self._lock:
                    if not self._alive() or self._claim is not claim:
                        continue
                    if state == "running" and self._phase != "starting":
                        continue
                    host = self._host
                try:
                    self.relay.result(host, claim.command.id, state, message)
                except HTTPFailure as error:
                    # A terminal receipt contains no input. Only confirm the
                    # same immutable ID/state if still owned after a 503. Do
                    # not retry running, revive an old arm or repeat the action.
                    if state == "running" or error.status != 503:
                        raise
                    self._revoked.wait(.16)
                    with self._lock:
                        if not self._alive() or self._claim is not claim or self._phase != "finishing":
                            continue
                    self.relay.result(host, claim.command.id, state, message)
                with self._lock:
                    if not self._alive() or self._claim is not claim:
                        continue
                    if state == "running":
                        if self._phase == "starting":
                            self._phase = "ready"
                    else:
                        self._confirmation = claim.command.action, state
                        self._claim, self._phase = None, ""
                        self._wake.set()
        except RelayError as error:
            with self._lock:
                self._stop(str(error))
        except Exception:
            with self._lock:
                self._stop("Could not confirm the action")
        finally:
            self.relay.close_connection()

    def _revoke(self, host, stopped):
        try:
            if stopped:
                try:
                    self.relay.result(host, stopped, "stopped", LIVE.actions["STOP"].done)
                    if stopped == self._stop_id:
                        with self._lock:
                            self._confirmation = "STOP", "stopped"
                except Exception:
                    pass  # Revocation remains necessary even if the report failed.
            try:
                self.relay.end(host)
            except HTTPFailure as error:
                # A hosted 503 sometimes also affects the first /end
                # after a failed poll.
                # Never poll again, reacquire control or resend a movement.
                if error.status not in (502, 503, 504):
                    raise
                self._revoked.wait(.35)
                self.relay.end(host)
        except Exception:
            self.revoke_failed = True
        finally:
            self.relay.close_connection()
            self._revoked.set()

    def close(self, reason="Disconnected"):
        """Invalidate locally first. Never wait for a slow poll or a late result to release input."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._stop(reason)
            stopped = self._stop_id
            if not stopped and self._claim and self._phase != "finishing":
                stopped = self._claim.command.id
            host, self._host = self._host, None
            self._claim = None
            self._updates.put_nowait(None)
            if not self._workers:
                self._revoked.set()
        if host:
            Thread(target=self._revoke, args=(host,stopped), name="InputX-end", daemon=True).start()

    def wait_closed(self, timeout):
        return self._revoked.wait(timeout)
