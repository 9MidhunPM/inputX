"""Opt-in live QA. Fixed local requests, real Survival controls, no microphone."""
import argparse
from collections import Counter
from contextlib import ExitStack, suppress
import json
import math
import re
import time
from types import SimpleNamespace
from unittest.mock import patch

from ix import __main__ as app
from ix.commands import parse
from ix.companion import Bridge
from ix.desktop import Cancelled, Fault, Guard, Session, repl
from ix.overlay import Overlay
from ix.plans import split_plan
from ix.profile import Profile
from ix.routes import Memory
from ix.screen import capture, resume, world
from ix.signals import Feed
from tests.game_capture import Recording
from tests.live_bar import ShortcutKeyboard, wait_for


class ObservedBridge(Bridge):
    """Measure travel and target changes from live observations without extra polls."""
    def __init__(self, session):
        super().__init__(session)
        self.reset_trace()

    def reset_trace(self):
        self.previous = None
        self.distance = 0.
        self.subject = None

    def _record(self, view):
        view = super()._record(view)
        if "x" not in view or "z" not in view:
            return view
        pos = view["x"], view["z"]
        if self.previous is not None:
            self.distance += math.dist(self.previous, pos)
        self.previous = pos
        mob = view.get("trackedAnimal") or view.get("animal")
        if mob:
            state = mob["id"], mob["entity"], mob["health"], mob["dead"]
            if state != self.subject:
                print(f"Tick {view['tick']}  {self.distance:.1f} blocks  "
                      f"{state[0]} #{state[1]}  health {state[2]}  dead {state[3]}", flush=True)
                self.subject = state
        return view


STEPS = {
    "home": "this is home remember this spot",
    "walk": "walk to that tree",
    "face": "face that tree",
    "look": "look at that tree",
    "harvest": "collect some wood from that tree",
    "pickup": "pick up all the wood",
    "table": "craft a crafting table",
    "place_table": "place the crafting table",
    "open_table": "open the crafting table",
    "close_table": "close the crafting table",
    "tools": "open the crafting table and make some sticks and then a pickaxe",
    "pickaxe": "make a pickaxe",
    "mine": "mine down",
    "cobble": "collect cobble stone atleast 12 of it",
    "surface": "get back to surface",
    "stone": "craft new stone pickaxe and axe",
    "animal": "kill that animal",
    **{name: "walk to that " + name for name in ("cow", "sheep", "pig", "chicken")},
    **{"look_" + name: "look at that " + name for name in ("cow", "sheep", "pig", "chicken")},
    "axe": "collect more wood with that axe",
    "return": "take me back home",
    "here": "walk there",
    "left": "turn left",
    "left_eight": "turn left eight degrees",
    "down_five": "look down five degrees",
    "scan": "turn right ninety degrees",
    "right": "turn right",
    "around": "turn around",
    "up": "look up",
    "down": "look down",
    "jump": "jump",
    "status": "check my status",
}


def plan(steps):
    if not 1 <= len(steps) <= 18 or ("animal" in steps and len(steps) != 1):
        raise Fault("Choose 1 to 18 steps. The animal case must run alone.")
    commands = []
    for step in steps:
        text = STEPS[step]
        if split_plan(text) != [text]:
            raise Fault(f"Expected one complete local command for {step}")
        commands.append((step, text, parse(text)))
    return commands


def snapshot(session, label):
    view = session.bridge.read("table" if session.table_open else "state")
    if view.get("survival") is not True or view.get("survivalVersion") != 1:
        raise Fault("Use the updated InputX companion in a private Survival world")
    items = Counter()
    for item, n in zip(view["items"], view["counts"], strict=True):
        if item != "air":
            items[item] += n
    summary = dict(tick=view["tick"], pos=[round(view[k], 3) for k in "xyz"],
                   yaw=round(view["yaw"], 1), pitch=round(view["pitch"], 1),
                   held=view["items"][view["selected"]], items=dict(items),
                   table=session.table_open, hit=view["hit"])
    print(label, json.dumps(summary, separators=(",", ":")), flush=True)
    if label.startswith("After") and view.get("signals",{}).get("entities"):
        print("Visible creatures", view["signals"]["entities"], flush=True)


def execute_step(session, step, text, command):
    session.bridge.reset_trace()
    session.result = ""
    session.marker = None
    session.deadline = time.monotonic() + 90
    session.state = session.check("heard")
    snapshot(session, "Before " + step)
    image = (capture if session.table_open else world)(session)
    options = SimpleNamespace(vision=False, debug=False, evidence=False)
    executed = False
    execute = app.execute

    def checked(s, cmd, frame, args):
        nonlocal executed
        if executed or s is not session or cmd != command:
            raise Fault("Unexpected action during Survival check")
        execute(s, cmd, frame, args)
        executed = True

    try:
        with patch.object(app, "execute", checked):
            app.act(session, text, image, options)
    except Cancelled:
        raise
    except (Fault, ValueError):
        # Read the outcome of a partial command only if the guard still
        # owns the same session and all inputs have already been released.
        with suppress(Fault, OSError, ValueError):
            if session.check().key == "-":
                snapshot(session, "Stopped " + step)
        raise
    if not executed or session.check().key != "-":
        raise Fault("Command was skipped or an input remained held")
    if command.action == "jump":
        app._settle(session.bridge)
    snapshot(session, "After " + step)
    if session.bridge.distance > .1:
        print(f"Observed travel {session.bridge.distance:.2f} blocks", flush=True)


def test(target, steps, record):
    commands = plan(steps)
    if not re.fullmatch("[0-9a-f]+", target):
        raise Fault("Select the exact foreground single-player stable ID")

    def focused():
        return repl(f'''local w=hl.get_active_window()
            return tostring(w and w.class=="com.mojang.minecraft" and w.stable_id=="{target}"
                and w.title:match("^Minecraft%*? .+ %- Singleplayer$")~=nil)''') == "true"

    def finish_recording():
        try:
            recording.finish()
        except Fault as exc:
            print("Recording incomplete", exc, flush=True)

    with ExitStack() as outer, ExitStack() as stack:
        if not focused():
            raise Fault("Focus the selected single-player window first")
        overlay = stack.enter_context(Overlay())
        guard = stack.enter_context(Guard(voice=True, hands_free=True))
        guard.select(target)
        session = Session(guard, guard.rpc(), overlay)
        session.profile = Profile.read()
        resume(session, "arming")
        session.memory = Memory()
        session.bridge = ObservedBridge(session)
        stack.callback(session.bridge.connection.close)
        session.bridge.observe()
        state = session.check("arm", phase="armed")
        overlay.sync(state, True)
        overlay.show("ready", "Survival test", "Mic off   ·   Ctrl + Shift + F10 to stop")
        session.bridge.feed = Feed(overlay)
        stack.callback(session.bridge.feed.remove)
        wait_for(lambda: repl(f'''for _,l in ipairs(hl.get_layers()) do
            if l.mapped and l.namespace=="inputx-voice" and l.pid=={overlay.proc.pid}
                and l.keyboard_interactivity==0 then return "shown" end
            end return "absent"''') == "shown", "guarded display")
        # Only trigger the actual registered shortcut. The harness supplies
        # fixed text at the listener boundary and never opens a recorder.
        keyboard = ShortcutKeyboard()
        stack.callback(keyboard.sock.close)
        session.check(phase="armed")
        keyboard.chord("voice")
        wait_for(lambda: guard.rpc().phase == "voice", "InputX command mode")
        session.state = guard.rpc()
        session.check("listen", ms=overlay.proc.pid, phase="voice")
        if record:
            recording = Recording(target, focused, "survival-"+steps[0], overlay=True)
            recording.thread.start()
            outer.callback(finish_recording)
        for index, (step, text, command) in enumerate(commands, 1):
            print(f"Step {index}/{len(commands)}  {text}", flush=True)
            execute_step(session, step, text, command)
            if index < len(commands):
                session.state = guard.rpc(session.state.epoch, "again")
        result = guard.rpc(session.state.epoch, "stop")
        if result.phase != "idle" or result.reason != "stopped" or result.key != "-":
            raise Fault("Unable to verify the final disarm")
        print("Survival checks passed, controls released and disarmed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", required=True, help="Foreground single-player stable ID")
    parser.add_argument("--record", action="store_true", help="Record up to 60 seconds with the HUD")
    parser.add_argument("steps", nargs="+", choices=tuple(STEPS))
    args = parser.parse_args()
    try:
        test(args.arm, args.steps, args.record)
    except (Fault, ValueError, OSError, KeyboardInterrupt) as exc:
        raise SystemExit(f"Survival check stopped • {exc}")


if __name__ == "__main__":
    main()
