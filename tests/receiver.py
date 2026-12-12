"""Test the Lua guard against an isolated SDL3 window owned by the test."""
import subprocess
import time
from ix.desktop import Guard, GUARD, binding_map, hypr_json, repl
from ix.profile import ROOT
from tests.live_bar import ShortcutKeyboard, wait_for


def verify():
    if binding_map():
        raise RuntimeError("Close InputX before running the receiver test.")
    keyboard = ShortcutKeyboard()
    guard = Guard()
    receiver = subprocess.Popen([ROOT / ".local" / "sdl-probe"], stdout=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: hypr_json("activewindow").get("pid") == receiver.pid, "SDL window")
        window = hypr_json("activewindow")
        assert window["title"] == "InputX release check"
        stable = window["stableId"]
        lua = GUARD.read_text().replace("INPUTX_SESSION_TOKEN", guard.owner)
        start, end = lua.index("local function match(w)"), lua.index("local function same(w)")
        lua = lua[:start] + f'''local function match(w)
            return w and w.pid == {receiver.pid} and w.title == "InputX release check"
                    and w.stable_id == "{stable}"
            end
        ''' + lua[end:]
        assert repl("do\n" + lua + "\nend") == "installed"
        guard.installed = True
        modes = ("normal", "stop", "watchdog", "stop-again", "stop-new-device", "stop-wtype",
                 "manual-wtype", "stop-tap-wtype")
        for mode in modes:
            if mode.endswith("-wtype"):
                if hypr_json("activewindow").get("pid") != receiver.pid:
                    raise RuntimeError("Lost the test window")
                subprocess.run(["wtype", "-k", "Return"], check=True, timeout=1)
            guard.select(stable)
            s = guard.rpc()
            guard.rpc(s.epoch, "arm")
            state = guard.rpc(s.epoch, "open")
            guard.rpc(state.epoch, "bar")
            guard.rpc(state.epoch, "submit")
            op = "down" if mode in ("normal", "watchdog", "stop-tap-wtype") else "hold"
            st = guard.rpc(state.epoch, op, "w", 220)
            assert st.key == "w", st
            time.sleep(.08)
            if mode == "stop-new-device":
                keyboard.sock.close()
                keyboard = ShortcutKeyboard()
            if mode.startswith("stop"):
                keyboard.chord("stop")
            elif mode == "manual-wtype":
                keyboard.tap(30)
            elif mode == "normal":
                guard.rpc(state.epoch, "up")
            time.sleep(.34)
            print(mode, guard.rpc(), flush=True)
            guard.rpc(op="stop")
        time.sleep(.25)
    finally:
        guard.close()
        keyboard.sock.close()
        receiver.terminate()
        output = receiver.communicate(timeout=3)[0].splitlines()
        print("SDL received", output, flush=True)
    expected = []
    for mode in modes:
        expected.append("down")
        if mode.startswith("stop") or mode == "watchdog":
            expected.extend(("esc-down","esc-up"))
        expected.append("up")
    if output != expected:
        raise RuntimeError("Missing or out-of-order SDL release, pause or excessive repeats")
    print("All releases verified, including the wtype keyboard transition")


if __name__ == "__main__":
    verify()
