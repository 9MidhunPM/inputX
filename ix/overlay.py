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
        self.next_layout = 0.
        self.error = ""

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
        width = min(456, game_width - 28)
        if width < 280:
            raise Fault("Make Minecraft a little wider for voice controls")
        self.placement = dict(monitor=monitor, width=width,
                              left=max(0, x + (game_width-width)//2), top=max(0, y + 16))
        self.next_layout = time.monotonic() + .75

    def sync(self, state, changed):
        """Display availability only over a foreground single-player window."""
        if self.pictures:
            self.pictures.sync(state)
        present = state.foreground != "-"
        arrived = self.foreground != state.foreground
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
        if changed and self.error:
            self.show("error", self.error, "Super + Shift + [ to arm again" if not self.armed else "Using local speech")
            self.error = ""
        elif changed and state.reason in {"live-on", "live-off"}:
            detail = "Super + Shift + [ to arm   ·   Mic off"
            if state.phase == "voice":
                detail = "Switching hands-free voice"
            elif self.armed:
                detail = "Super + Shift + ] for voice   ·   Mic off until then"
            self.show("ready", "GPT-Live enabled" if self.live else "Local speech enabled", detail)
        elif changed and state.reason == "mic-off":
            self.show("ready", "Microphone off", "Super + Shift + ] to listen   ·   Super + F9 to type")
        elif changed and state.phase == "idle" and state.reason in {"stopped", "disarmed", "manual-input"}:
            self.show("stopped", "Controls released", "Super + Shift + [ to arm again")
        elif state.phase == "idle" and (changed or arrived):
            self.show("ready", "Tap Arm InputX or press Super + Shift + [",
                      "Local speech   ·   Mic off" if self.voice_enabled else "Picture controls   ·   Offline")
        elif moved or arrived:
            self.show("idle")

    def show(self, mode, title="", detail="", level=0, *, stage=""):
        if self.mic and mode == "busy" and detail == "Ctrl + Shift + F10 to stop":
            detail = "Say stop or press Ctrl + Shift + F10"
        # Session.progress can prepend a step counter to the stage.
        cloud = stage == "Luna" or mode == "busy" and stage.endswith(("Luna", "Vision", "Verifying"))
        event = dict(self.placement, mode=mode, title=title[:260], detail=detail[:120], level=level,
                     voiceFocus=self.focus_voice, filtering=self.filtering, expanded=self.expanded,
                     source="Luna" if cloud else "Local",
                     armed=self.armed, live=self.live, mic=self.mic or mode == "listen", stage=stage[:18])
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
