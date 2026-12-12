"""Opt-in desktop QA for real InputX shortcuts, rofi and cancellation.

This helper never sends a game control. It drives the actual InputX bindings and
types a fixed test phrase only into the bar owned by the child process.
"""
import argparse
import os
import re
import socket
import struct
import subprocess
import time

from ix.desktop import Fault, BINDINGS, VOICE_BIND, binding_map, repl
from ix.profile import ROOT
from ix.pointer import WaylandPointer, _pack, _uint
from tests.game_capture import Recording

SHARED_CASES = {
    "combo": "jump then turn left", "trek": "look at that tree then walk to it",
    "here": "walk there", "journey": "walk to that house then go inside",
    "craft-table": "craft planks then make a crafting table", "status": "check my status",
    "doorway": "walk to the door and open it", "luna-health": "how much health do i have",
}
SHARED_VISUAL = {"trek", "journey", "doorway", "luna-health"}
PHRASES = {**SHARED_CASES, "jump": "jump", "stop-walk": "walk forward for 2 seconds", "stop-typed": "stop",
           "plant": "plant a tree", "enter": "enter the house", "exit":"take me back outside",
           "inventory": "open inventory", "forward": "walk forward for 2 seconds",
           "face": "look at that tree", "approach": "walk to that tree", "describe": "what am i looking at",
           "tree-up":"stop near that tree and look up", "chest":"approach that chest",
           "door":"walk to the door and open it", "house":"walk towards that house", "path":"follow the visible path",
           "water":"look towards the water", "around":"turn around", "slot":"select slot nine",
           "build":"place a block", "break":"break that block", "craft":"craft planks"}
VISUAL = SHARED_VISUAL | {"plant","enter","exit", "face", "approach", "describe", "tree-up", "chest", "door", "house", "path", "water"}


class ShortcutKeyboard:
    """Send the InputX shortcut chords using a standard US keymap.

    wtype uses a custom symbol table, unsuitable for Hyprland's physical binds.
    """
    _read = WaylandPointer._read
    _until = WaylandPointer._until
    interface = b"zwp_virtual_keyboard_manager_v1\0"

    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(.4)
        self.sock.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
        self.sock.sendall(_pack(1, 1, _uint(2)) + _pack(1, 0, _uint(3)))
        found = {}
        while True:
            obj, word = struct.unpack("=II", self._read(8))
            payload = self._read((word >> 16) - 8)
            if obj == 3:
                break
            if obj == 2 and word & 65535 == 0:
                name, n = struct.unpack_from("=II", payload)
                found[bytes(payload[8:8+n])] = name
        def bind(interface, index):
            field = _uint(len(interface)) + interface.ljust((len(interface)+3) & ~3, b"\0")
            return _pack(2, 0, _uint(found[interface]) + field + _uint(1) + _uint(index))
        self.sock.sendall(bind(self.interface, 4) + bind(b"wl_seat\0", 5)
                          + _pack(4, 0, _uint(5) + _uint(6)))
        keymap = subprocess.check_output(["xkbcli", "compile-keymap", "--layout", "us"], timeout=.5) + b"\0"
        fd = os.memfd_create("InputX shortcut test")
        try:
            os.write(fd, keymap)
            os.lseek(fd, 0, 0)
            self.sock.sendmsg([_pack(6, 0, _uint(1) + _uint(len(keymap)))],
                              [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", fd))])
        finally:
            os.close(fd)
        self.sock.sendall(_pack(1, 0, _uint(7)))
        self._until(7)

    def chord(self, name):
        mods, key = {"voice": (65,27), "arm": (65,26), "bar": (64,67), "stop": (5,68),
                     "live": (65,25)}[name]
        self.tap(key, mods)

    def tap(self, key, mods=0):
        def state(mask):
            return _pack(6, 2, struct.pack("=IIII", mask, 0, 0, 0))
        def event(value):
            now = int(time.monotonic()*1000) & 0xffffffff
            return _pack(6, 1, struct.pack("=III", now, key, value))
        self.sock.sendall(state(mods) + event(1) + event(0) + state(0))

    def phrase(self, text, ours):
        codes = {" ":57, "\n":28}
        for start, row in [(2, "1234567890"), (16,"qwertyuiop"), (30,"asdfghjkl"), (44,"zxcvbnm")]:
            codes.update({c:start+i for i,c in enumerate(row)})
        for c in text+"\n":
            if not ours():
                raise Fault("Lost InputX bar")
            self.tap(codes[c])


def wait_for(predicate, description, timeout=3.0):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(.012)
    raise Fault("Timed out waiting for " + description)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", required=True, help="Exact foreground single-player stable id")
    parser.add_argument("--native", action="store_true", help="Use a single keyboard throughout instead of switching to wtype")
    parser.add_argument("--hold-ms", type=int, default=0, choices=range(0, 1001), metavar="0..1000")
    parser.add_argument("--record", action="store_true", help="Save a timestamped Minecraft-only MP4")
    parser.add_argument("--overlay", action="store_true", help="Enable the voice HUD and include it in any recording")
    parser.add_argument("case", choices=(*PHRASES, "stop-bar","control"))
    parser.add_argument("--command", help="One bounded local control to test with the control case")
    args = parser.parse_args()
    if args.case == "control":
        from ix.commands import parse
        cmd = parse(args.command or "")
        if cmd.action not in {"left","right","up","down","forward","back"} or cmd.seconds > 2:
            raise Fault("Use a single short movement or look command")
        PHRASES["control"] = args.command
    target = args.arm
    if not re.fullmatch("[0-9a-f]+", target) or binding_map(args.overlay):
        raise Fault("Use a valid window ID and close the running InputX instance first")

    def focused():
        return repl(f'''local w=hl.get_active_window()
            return tostring(w and w.class=="com.mojang.minecraft" and w.stable_id=="{target}"
                and w.title:match("^Minecraft%*? .+ %- Singleplayer$")~=nil)''') == "true"

    def status():
        return repl('if __inputx then return __inputx.phase .. "/" .. __inputx.reason .. "/" .. (__inputx.key or "-") end return "absent"')

    def ours():
        return repl(f"""local n,own=0,false
            for _,l in ipairs(hl.get_layers()) do
              if l.mapped and l.keyboard_interactivity == 1 then
                n = n + 1
                if l.namespace == "rofi" and l.pid == __inputx.bar then own=true end
              end
            end
            return tostring(own and n == 1 and __inputx.phase=="bar" and __inputx.id=="{target}")""") == "true"

    def shortcut(name):
        if not focused():
            raise Fault("Selected single-player window lost focus")
        keyboard.chord(name)

    if not focused() or os.geteuid() == 0:
        raise Fault("Focus the selected single-player window first")
    keyboard = ShortcutKeyboard()
    extra = ["--vision", "--debug"] if args.case in VISUAL else []
    if args.overlay:
        extra.append("--voice")
    expected = BINDINGS | VOICE_BIND if args.overlay else BINDINGS
    app = subprocess.Popen([ROOT / "inputx", "--evidence", *extra])
    recording = None
    try:
        def ready():
            return binding_map(args.overlay) == {k:[v] for k,v in expected.items()} and status() == "idle/ready/-"
        wait_for(ready, "InputX registrations", 7 if args.overlay else 3)
        if args.record and args.overlay:
            recording = Recording(target, focused, args.case, overlay=True)
            recording.thread.start()
            time.sleep(.65)
        shortcut("arm")
        wait_for(lambda: status().startswith("armed/"), "Super+Shift+[")
        shortcut("bar")
        wait_for(ours, "Super+F9 and InputX rofi")
        if args.record and not recording:
            recording = Recording(target, focused, args.case)
            recording.thread.start()
        if args.case != "stop-bar":
            text = PHRASES[args.case]
            if args.native:
                keyboard.phrase(text, ours)
            else:
                subprocess.run(["wtype", "--", text], check=True, timeout=1)
                if recording and args.overlay:
                    time.sleep(.55)
                if not ours():
                    raise Fault("Lost InputX bar")
                subprocess.run(["wtype", "-k", "Return"], check=True, timeout=1)
            if args.case == "stop-walk":
                wait_for(lambda: status().startswith("running/") and status().endswith("/w"), "W down")
                time.sleep(args.hold_ms / 1000)
            elif args.case != "stop-typed":
                def finished():
                    state = status()
                    if state.startswith("idle/") or state == "absent":
                        raise Fault("Command stopped before completion " + state)
                    return state.startswith("armed/")
                wait_for(finished, "command completion", 95 if args.case in VISUAL else 25)
                if recording and args.overlay:
                    time.sleep(.6)
        started = time.monotonic()
        if args.case != "stop-typed":
            shortcut("stop")
        wait_for(lambda: status() == "idle/stopped/-", "disarm and release")
        print(f"Verified {args.case} • disarmed with empty ledger after {(time.monotonic()-started)*1000:.0f} ms", flush=True)
        if args.case == "stop-walk":
            from ix.screen import read_window, screen_kind
            from ix.luna import unchanged
            folder = ROOT / ".local" / "evidence"
            frames = []
            for idx, delay in enumerate((.05, .4, .95, 1.5)):
                time.sleep(max(0, started+delay-time.monotonic()))
                if not focused() or status() != "idle/stopped/-":
                    raise Fault("Selection changed after stop")
                image = read_window(target)
                if idx >= 1 and screen_kind(image) != "pause":
                    print("Observed", screen_kind(image), "after", delay, "seconds", flush=True)
                    raise Fault("Minecraft did not pause on emergency stop")
                frames.append(image)
                image.save(folder / f"stop-{idx}.png", compress_level=1)
            if not all(unchanged(frames[1], f) for f in frames[2:]):
                raise Fault("View continued changing after stop")
            print("Stable pause menu from 400 to 1500 ms after emergency stop", flush=True)
    finally:
        time.sleep(.18)  # allow child to report the stop reason
        app.terminate()
        app.wait(timeout=3)
        keyboard.sock.close()
        if recording:
            time.sleep(.35)
            recording.finish()


if __name__ == "__main__":
    main()
