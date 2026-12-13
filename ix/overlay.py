"""Private status display. Picture callbacks accept only fixed, session-scoped buttons."""
import json
import os
import socket
import struct
import subprocess
import tempfile
import time

from .desktop import Fault, game_geometry
from .profile import ROOT


_INTERRUPTIONS = {
    "resume-blocked": "Couldn't resume Minecraft. Close the pause menu and try again.",
    "resume-failed": "Minecraft didn't accept Escape. Return to the world and restart InputX.",
    "overlay-lost": "The microphone indicator disappeared. Try push to talk again.",
    "ptt-lost": "Lost the bracket keys. Release both keys and try again.",
    "focus-lost": "Another window or menu took focus. Return to Minecraft and try again.",
    "stop-disabled": "The stop shortcut is unavailable. Restart InputX.",
    "heartbeat-lost": "InputX stopped responding. The command was cancelled.",
    "key-timeout": "The movement update timed out. Controls released.",
    "key-busy": "A control was already held. Release the keys and try again.",
    "jump-blocked": "Couldn't start the jump. Release the movement keys and try again.",
    "release-failed": "Couldn't release a key. Check your controls and restart InputX.",
    "send-failed": "Minecraft didn't receive the key. Check the control bindings.",
    "duplicate-use": "Stopped a repeated interaction. Check the block before trying again.",
    "use-failed": "Minecraft didn't receive the click. Check the Use control.",
    "guard-error": "The desktop controls failed. Restart InputX.",
}


class Overlay:
    def __init__(self):
        self.proc = self.conn = None
        self.placement = {}
        self.live = self.armed = self.mic = False
        self.focus_voice = False
        self.focus_paused = False
        self.filtering = False
        self.expanded = False
        self.foreground = "-"
        self.pictures = None
        self.voice_enabled = True
        self.phone = False
        self.luna = False
        self.showcase = False
        self.chapter = None
        self.next_layout = 0.
        self.error = ""
        self._clear_feedback()

    def _clear_feedback(self):
        self.transcript = self.outcome = self.verdict = ""
        self.transcript_label = "Heard"

    def heard(self, words):
        """Display only. Never feed the recognition result back to the parser."""
        self._clear_feedback()
        self.transcript = " ".join(words.split())[:360] or "No words recognized"
        self.verdict = "working"

    def submitted(self, text, *, picture=False):
        self._clear_feedback()
        if not picture:
            self.transcript_label = "Typed"
            self.transcript = " ".join(text.split())[:180]
        self.verdict = "working"

    def __enter__(self):
        env = os.environ.copy()
        env.pop("OPENAI_API_KEY", None)
        env["QS_DISABLE_FILE_WATCHER"] = "1"
        with tempfile.TemporaryDirectory(prefix="inputx-", dir=env["XDG_RUNTIME_DIR"]) as folder:
            path = os.path.join(folder, "status.sock")
            env["INPUTX_DISPLAY"] = path
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(path)
                server.listen(1)
                server.settimeout(.1)
                self.proc = subprocess.Popen(["qs", "--no-color", "-p", str(ROOT/"ix"/"Voice.qml")],
                                             env=env, stdin=subprocess.DEVNULL)
                try:
                    until = time.monotonic()+4
                    while self.proc.poll() is None and time.monotonic() < until:
                        try:
                            self.conn, _ = server.accept()
                        except TimeoutError:
                            continue
                        pid, uid, _ = struct.unpack("3i", self.conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                        if (pid, uid) != (self.proc.pid, os.getuid()):
                            raise Fault("Wrong overlay process")
                        self.conn.settimeout(.08)
                        return self
                    raise Fault("Could not start the Quickshell overlay")
                except BaseException:
                    self.close()
                    raise

    def place(self, state):
        monitor, x, y, game_width, _ = game_geometry(state)
        width = min(536 if game_width >= 1280 else 456, game_width - 28)
        if width < 280:
            raise Fault("Make Minecraft a little wider for InputX controls")
        self.placement = dict(monitor=monitor, width=width,
                              left=max(0, x + (game_width-width)//2), top=max(0, y + 16))
        self.next_layout = time.monotonic() + .75

    def phone_mode(self, enabled, state=None):
        """Keep emergency Stop on the laptop during an explicitly armed phone session."""
        if enabled:
            if (not state or not state.focused or state.foreground != state.window
                    or state.phase != "armed" or state.reason != "phone" or self.mic):
                raise Fault("Companion needs the focused game with the microphone off")
            self.phone = True
            self.sync(state, True)
        elif self.phone:
            self.phone = self.armed = False
            self.foreground = "-"
            self.show("off")

    def sync(self, state, changed):
        """Display availability only over a foreground single-player window."""
        if self.pictures:
            self.pictures.sync(state)
        present = state.foreground != "-"
        arrived = self.foreground != state.foreground
        if arrived:
            self._clear_feedback()
        self.live = state.live
        self.armed = state.phase not in {"idle", "arming"}
        if state.phase not in {"voice", "running"}:
            self.mic = False
        if not present:
            if arrived:
                self.show("off")
            self.foreground = "-"
            self.error = ""
            return
        moved = False
        if arrived or time.monotonic() >= self.next_layout:
            old = self.placement
            try:
                self.place(state)
            except Fault:
                # An ordinary workspace change can race the layout query.
                self.show("off")
                self.foreground = "-"
                if state.phase != "idle":
                    raise
                return
            moved = old != self.placement
        self.foreground = state.foreground
        ready_hint = "Ready for a new command   ·   Mic off" if self.voice_enabled else "Tap Actions to choose again"
        if changed and self.error:
            self.show("error", self.error, ready_hint)
            self.error = ""
        elif changed and state.reason in {"live-on", "live-off"}:
            detail = "Ready for a new command   ·   Mic off"
            if state.phase == "voice":
                detail = "Switching hands-free voice"
            elif self.armed:
                detail = "Super + Shift + ] for voice   ·   Mic off until then"
            self.show("ready", "GPT-Live enabled" if self.live else "Local speech enabled", detail)
        elif changed and state.reason == "mic-off":
            self.show("ready", "Microphone off", "Super + Shift + ] to listen   ·   Super + F9 to type")
        elif (changed and state.phase == "idle" and state.reason == "focus-lost"
              and not self.phone and self.verdict in {"done", "goal", "error", "stopped"}):
            # A later keyboard layer (e.g. a screenshot picker) can disarm an
            # idle controller while the game is still visible. Do not replace
            # the result of a request which has already ended.
            self.show("ready", "Controls released", ready_hint)
        elif changed and state.phase == "idle" and state.reason in _INTERRUPTIONS:
            self.show("error", _INTERRUPTIONS[state.reason],
                      "Controls stopped   ·   Mic off" if self.voice_enabled else "Controls stopped")
        elif changed and state.phase == "idle" and state.reason in {"stopped", "manual-input"}:
            title = "Stopped for manual input" if state.reason == "manual-input" else "Controls released"
            self.show("stopped", title, ready_hint)
        elif state.phase == "idle" and (changed or arrived):
            if self.showcase:
                self.show("ready", "Super + F8   ·   Choose a playthrough", "Five-minute demo   ·   Offline")
            else:
                self.show("ready", "Hold [ and ] to talk" if self.voice_enabled else "Tap Actions or press Super + F8",
                          "Local speech   ·   Mic off" if self.voice_enabled else "Choose a picture to begin")
        elif moved or arrived:
            self.show("idle")

    def show(self, mode, title="", detail="", level=0, *, stage=""):
        if mode in ("off", "exit"):
            self._clear_feedback()
        elif mode in ("done", "error", "stopped"):
            self.outcome, self.verdict = title[:260], mode
            # A completed Guide request can still have every task outstanding.
            if mode == "done" and stage == "Goal":
                self.verdict = "goal"
        elif mode == "busy" and (self.verdict == "working" or self.phone):
            self.verdict = "working"
            self.outcome = title[:260]
        if self.mic and mode == "busy" and detail == "Ctrl + Shift + F10 to stop":
            detail = "Say stop or press Ctrl + Shift + F10"
        elif (self.phone or not self.voice_enabled) and mode == "busy" and detail == "Ctrl + Shift + F10 to stop":
            detail = "Tap Stop or press Ctrl + Shift + F10"
        # Session.progress can prepend a step counter to the stage.
        cloud = stage == "Luna" or mode == "busy" and stage.endswith(("Luna", "Vision", "Verifying"))
        event = dict(self.placement, mode=mode, title=title[:260], detail=detail[:120], level=level,
                     transcript=self.transcript, transcriptLabel=self.transcript_label,
                     outcome=self.outcome, verdict=self.verdict, available=self.foreground != "-",
                     focusPaused=self.focus_paused, voiceEnabled=self.voice_enabled and not self.phone,
                     voiceFocus=self.focus_voice, filtering=self.filtering, expanded=self.expanded,
                     source="Phone" if self.phone else "Luna" if cloud else "Local",
                     lunaTest=self.luna and not self.phone,
                     armed=self.armed, live=self.live, mic=self.mic or mode == "listen", stage=stage[:18])
        if self.chapter and mode == "busy":
            label, number, total, until = self.chapter
            event["chapter"] = dict(label=label, number=number, total=total,
                                    seconds=max(0, int(until-time.monotonic()+.999)))
        self._send(event)

    def signals(self, sample):
        self._send(dict(mode="signals", signals=sample))

    def _send(self, event):
        try:
            self.conn.sendall((json.dumps(event)+"\n").encode())
        except OSError as exc:
            raise Fault("Voice overlay disconnected") from exc

    def close(self):
        if self.conn:
            try:
                self.show("exit")
                self.proc.wait(timeout=.4)
            except (Fault, subprocess.TimeoutExpired):
                pass
            self.conn.close()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=.3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def __exit__(self, *_):
        self.close()
