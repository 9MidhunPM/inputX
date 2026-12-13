"""Desktop IPC. Never interpolate player text or model output into a dispatcher."""
from dataclasses import dataclass
import json
import html
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

from .profile import ROOT, KEY

GUARD = ROOT / "ix" / "guard.lua"
BINDINGS = {(64, "F9"): "InputX bar", (5, "F10"): "InputX stop"}
PICTURE_BIND = {(64, "F8"): "InputX pictures"}
VOICE_BIND = PICTURE_BIND | {(65, "BRACKETRIGHT"): "InputX voice"}
PHONE_BIND = {(65, "BRACKETLEFT"): "InputX phone"}


class Fault(RuntimeError):
    pass


class Cancelled(Fault):
    pass


def run(argv, timeout=1.0, binary=False):
    try:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fault(f"{argv[0]} unavailable or timed out") from e
    if proc.returncode:
        msg = (proc.stderr or proc.stdout).decode(errors="replace")[:240].strip()
        raise Fault(f"{argv[0]} failed ({proc.returncode}) {msg}")
    return proc.stdout if binary else proc.stdout.decode().strip()


def notify(message):
    print(message, flush=True)
    if shutil.which("notify-send") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        try:
            subprocess.run(["notify-send", "-a", "InputX", "-t", "2800", "--", "InputX", html.escape(message)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=0.45)
        except (OSError, subprocess.TimeoutExpired):
            pass


def hypr_json(query):
    return json.loads(run(["hyprctl", "-j", query]))


def game_geometry(state):
    """Get the foreground game rectangle in logical units relative to its output."""
    w = hypr_json("activewindow")
    if (state.foreground == "-" or w.get("stableId") != state.foreground or
            state.phase != "idle" and (state.foreground != state.window or w.get("pid") != state.pid)):
        raise Fault("Game selection changed")
    output = next((m for m in hypr_json("monitors") if m["id"] == w["monitor"]), None)
    if not output:
        raise Fault("Selected monitor unavailable")
    return (output["name"], w["at"][0] - output["x"], w["at"][1] - output["y"], *w["size"])


def bar_placement(state):
    # rofi's default anchor is relative to the entire output, even in a tile.
    monitor, x, y, width, height = game_geometry(state)
    bar_width = min(500, width - 28)
    if bar_width < 280:
        raise Fault("Make Minecraft a little wider for typed commands")
    left = max(0, x + (width - bar_width)//2)
    top = max(0, y + (height - 100)//2)
    style = (f"window {{ location: northwest; anchor: northwest; width: {bar_width}px; "
             f"x-offset: {left}px; y-offset: {top}px; }}")
    return ["-monitor", monitor, "-theme-str", style]


def binding_map(voice=False, pictures=False, phone=False):
    binds = {}
    expected = BINDINGS | (VOICE_BIND if voice else PICTURE_BIND if pictures else {})
    if phone:
        expected.update(PHONE_BIND)
    for b in hypr_json("binds"):
        combo = (int(b["modmask"]), b["key"].upper())
        if combo in expected:
            binds.setdefault(combo, []).append(b.get("description", ""))
    return binds


def repl(lua):
    out = run(["hyprctl", "repl", lua])
    if out.startswith("error:"):
        raise Fault(out[:350])
    return out


@dataclass(frozen=True)
class State:
    epoch: int
    phase: str
    window: str
    pid: int
    reason: str
    key: str
    focused: bool
    live: bool
    foreground: str

    @classmethod
    def decode(cls, raw):
        fields = raw.split("|")
        if len(fields) != 10 or fields[0] != "IX" or fields[8] not in {"on", "off"}:
            raise Fault("InputX guard unavailable. Restart InputX. " + raw[:180])
        if any(i != "-" and not re.fullmatch("[a-fA-F0-9]+", i) for i in (fields[3], fields[9])):
            raise Fault("Invalid capture identifier")
        return cls(int(fields[1]), fields[2], fields[3], int(fields[4]),
                   fields[5], fields[6], fields[7] == "yes", fields[8] == "on", fields[9])


class Guard:
    def __init__(self, voice=False, live=False, hands_free=False, pictures=False, phone=False):
        self.voice = voice
        self.phone = phone
        self.pictures = pictures or voice
        self.live = live
        self.hands_free = hands_free
        self.owner = secrets.token_hex(16)
        self.installed = False

    def __enter__(self):
        if os.geteuid() == 0:
            raise Fault("Run InputX as your regular desktop user")
        if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not os.environ.get("WAYLAND_DISPLAY"):
            raise Fault("Launch ./inputx in your Hyprland session (Wayland and Hyprland IPC required)")
        run(["luac", "-p", str(GUARD)])
        occupied = binding_map(self.voice, self.pictures, self.phone)
        if self.phone and all(occupied.get(key) == [label] for key,label in BINDINGS.items()):
            # Never interrupt a different launcher or steal its guard. Wait for
            # the operator to close it before installing the temporary shortcuts.
            if sys.stdin.isatty() and sys.stdout.isatty():
                print("InputX is running. Press Ctrl+C in its original terminal to close that launcher.",
                      flush=True)
                print("Keep Minecraft open. This terminal will continue when the shortcuts are free.",
                      flush=True)
                while all(occupied.get(key) == [label] for key,label in BINDINGS.items()):
                    time.sleep(.4)
                    occupied = binding_map(self.voice, self.pictures, self.phone)
        if occupied:
            shortcuts = "Super+Shift+], Super+F8, Super+F9, Ctrl+Shift+F10"
            if self.phone:
                shortcuts += ", Super+Shift+["
            raise Fault(f"InputX already running or conflicting shortcut ({shortcuts})")
        self.installed = True
        try:
            source = GUARD.read_text().replace("INPUTX_SESSION_TOKEN", self.owner)
            if self.voice:
                source = source.replace("false -- INPUTX_VOICE", "true -- INPUTX_VOICE")
            if self.pictures:
                source = source.replace("false -- INPUTX_PICTURES", "true -- INPUTX_PICTURES")
            if self.hands_free:
                source = source.replace("false -- INPUTX_HANDS_FREE", "true -- INPUTX_HANDS_FREE")
            if self.phone:
                source = source.replace("false -- INPUTX_PHONE", "true -- INPUTX_PHONE")
            result = repl("do\n" + source + "\nend")
            if result != "installed":
                raise Fault("Could not install temporary bindings. " + result[:300])
            actual = binding_map(self.voice, self.pictures, self.phone)
            expected = BINDINGS | (VOICE_BIND if self.voice else PICTURE_BIND if self.pictures else {})
            if self.phone:
                expected.update(PHONE_BIND)
            if any(actual.get(combo) != [label] for combo, label in expected.items()):
                raise Fault(f"InputX shortcut registration failed. Seen {actual}")
            self.rpc()
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *_):
        self.close()

    def select(self, stable_id):
        if not re.fullmatch("[0-9a-f]+", stable_id):
            raise Fault("Select the exact single-player window ID from ./inputx --check")
        if repl(f'if __inputx and __inputx.owner == "{self.owner}" then return __inputx.select("{stable_id}") end') != "arming":
            raise Fault("Selected single-player Minecraft window must already have focus")

    def close(self):
        if self.installed:
            self.installed = False
            try:
                repl(f'if __inputx and __inputx.owner == "{self.owner}" then return __inputx.remove() end')
            except Fault as e:
                print(f"Guard lost. Watchdog cleanup requested. {e}", file=sys.stderr)

    def rpc(self, epoch=-1, op="poll", key="", ms=0):
        if op in {"phone-ready", "phone-run", "phone-close"}:
            if not self.phone:
                raise ValueError("Phone control is off")
        elif op not in {"poll", "arm", "open", "stop", "cancel", "bar", "owner", "submit", "finish", "pictures", "picturebar",
                      "voice-on", "voice-off",
                      "resume", "down", "hold", "renew", "up", "use", "listen", "heard", "local", "again", "leap", "next"}:
            raise ValueError("Invalid guard operation")
        if op == "phone-run":
            if not re.fullmatch("[0-9a-f]+", key) or type(ms) is not int or ms <= 0 or epoch < 0:
                raise ValueError("Invalid local phone target")
        elif op in {"pictures", "voice-on"} and key:
            if not re.fullmatch("[0-9a-f]+", key):
                raise ValueError("Invalid window ID")
        elif key and key != "Escape" and not KEY.fullmatch(key):
            raise ValueError("Invalid key")
        code = (f'if __inputx and __inputx.owner == "{self.owner}" then '
                f'return __inputx.rpc({int(epoch)}, "{op}", "{key}", {int(ms)}) end')
        state = State.decode(repl(code))
        if op == "phone-run":
            if (state.epoch != epoch or state.phase != "running" or state.reason != "phone"
                    or not state.focused or state.window != key or state.foreground != key or state.pid != ms):
                raise Cancelled("Phone arm changed")
        elif op == "next":
            if state.epoch != epoch+1 or state.phase != "running" or state.reason != "next":
                raise Cancelled(state.reason)
        elif op == "again":
            if state.epoch != epoch+1 or state.phase != "voice" or state.reason != "listening":
                raise Cancelled(state.reason)
        elif epoch >= 0 and state.epoch != epoch and op not in {"cancel", "stop", "open", "pictures", "voice-on", "voice-off"}:
            raise Cancelled(state.reason)
        return state


class Session:
    """One command and one selected target. Stale tokens cannot issue input."""
    def __init__(self, guard, state, overlay=None):
        self.guard, self.state = guard, state
        self.deadline = time.monotonic() + 90
        self.hard_deadline = None
        self.profile = None
        self.evidence = None
        self.overlay = overlay
        self.result = ""
        self.poll_stop = None
        self.memory = None
        self.bridge = None
        self.inventory_open = False
        self.table_open = False
        self.marker = None
        self.game_cues = False
        self.natural_request = False
        self.verify_destination = False
        self.step_label = ""
        self.plan_target = None
        self.animal_aim = None

    def waypoint(self, x, y, z):
        self.marker = (x,y,z)

    def progress(self, title, stage="Working"):
        if self.game_cues and self.bridge and self.bridge.supports_survival is True:
            from .hud import publish
            publish(self.bridge, title, self.step_label + stage, self.marker)
        if self.overlay:
            self.overlay.show("busy", title, "Ctrl + Shift + F10 to stop", stage=self.step_label + stage)

    def report(self, message):
        self.result = message
        if self.overlay:
            print(message, flush=True)
        else:
            notify(message)

    def check(self, op="poll", key="", ms=0, phase="running", *, observe=True):
        now = time.monotonic()
        if self.hard_deadline is not None and now >= self.hard_deadline:
            raise Fault("Demo time limit reached. Controls released.")
        if now >= self.deadline:
            raise Fault("Command expired")
        # The compositor guards the microphone layer. A typed command with
        # the HUD enabled must also stop if Quickshell exits mid-command.
        if self.overlay and self.overlay.proc.poll() is not None:
            raise Cancelled("Voice overlay disconnected")
        if self.poll_stop and self.poll_stop():
            self.guard.rpc(self.state.epoch, "stop")
            raise Cancelled("Spoken stop")
        st = self.guard.rpc(self.state.epoch, op, key, ms)
        if st.phase != phase or (phase != "bar" and not st.focused):
            raise Cancelled("Minecraft lost focus or the command expired")
        if (st.pid, st.window) != (self.state.pid, self.state.window):
            raise Cancelled("Selected Minecraft window changed")
        if observe and self.bridge and not self.inventory_open and phase == "voice" and op == "poll":
            self.bridge.observe()
        return st

    def wait(self, seconds, phase="running"):
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            time.sleep(min(0.04, remaining))
            self.check(phase=phase)

    def press(self, key, seconds, *, travel=False):
        if not 0.02 <= seconds <= 10:
            raise ValueError("Invalid key duration")
        if seconds > .55 and not travel:
            raise ValueError("Only travel keys can be held for long intervals")
        # Check long, direct walks at renewal time. The route follower
        # handles its own short strides and validates every landing.
        previous = (self.bridge.read() if travel and seconds > .55 and self.bridge
                    and self.bridge.has_signals is True else None)
        end = time.monotonic() + seconds
        self.check("hold" if travel else "down", key, min(700, int(seconds * 1000) + 130))
        try:
            while (remaining := end - time.monotonic()) > .55:
                self.wait(.36)
                if previous is not None:
                    current = self.bridge.read()
                    if current["world"] != previous["world"] or current["tick"] <= previous["tick"]:
                        raise Fault("The world changed. Movement stopped.")
                    if current["tick"] - previous["tick"] >= 4:
                        if (current["grounded"] and previous["grounded"] and
                                math.hypot(current["x"] - previous["x"], current["z"] - previous["z"]) < .04):
                            raise Fault("The way is blocked. Try turning or choosing a destination.")
                        previous = current
                remaining = end - time.monotonic()
                if remaining <= 0:
                    break
                self.check("renew", key, min(700, int(remaining*1000) + 130))
            self.wait(max(0, remaining))
        finally:
            # Even an expired Python command can release its own key. The
            # guard checks the epoch and cannot release a later session's input.
            self.guard.rpc(self.state.epoch, "up")


def command_bar(session):
    placement = bar_placement(session.state)
    session.check("bar", phase="bar")
    prompt = "Luna" if getattr(session, "luna", False) is True else "InputX"
    args = ["rofi", "-no-config", "-theme", str(ROOT / "ix" / "bar.rasi"), "-dmenu",
            "-p", prompt, "-format", "f", "-no-show-icons", "-no-sort", "-disable-history", *placement]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            session.check("owner", ms=proc.pid, phase="bar")
            while proc.poll() is None:
                session.wait(.06, phase="bar")
            output, errors = proc.communicate()
            if proc.returncode not in (0, 1):
                raise Fault("rofi failed. " + errors.decode(errors="replace")[:250])
            if proc.returncode == 1 and errors:
                print(errors.decode(errors="replace")[:200], file=sys.stderr)
            text = output.decode().strip() if proc.returncode == 0 else ""
        finally:
            if proc.poll() is None:
                proc.kill()
    if text.casefold() == "stop":
        session.guard.rpc(op="stop")
        raise Cancelled("stopped")
    # rofi is a Wayland layer. Its destruction must return keyboard focus to
    # the original client. Never steal focus back from an unrelated window.
    for _ in range(20):
        if session.check(phase="bar").focused:
            session.check("submit")
            session.wait(.08)
            return text
        time.sleep(.025)
    raise Fault("Minecraft did not regain focus")
