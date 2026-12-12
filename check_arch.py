#!/usr/bin/env python3
"""Desktop preflight. The optional probe is a local, input-free capture test."""
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import sys

from ix.desktop import Fault, hypr_json, repl, run, binding_map
from ix.pointer import WaylandPointer
from ix.profile import Profile


def probe():
    from ix.screen import read_window, screen_kind
    from ix.profile import ROOT
    import re
    import time
    try:
        run(["rofi", "-rasi-validate", str(ROOT / "ix" / "bar.rasi")])
        print("rofi theme valid")
        candidates = [w for w in hypr_json("clients") if w.get("class") == "com.mojang.minecraft"
                      and re.fullmatch(r"Minecraft\*? .+ - Singleplayer", w.get("title", ""))]
        if len(candidates) != 1:
            raise Fault("Probe requires exactly one single-player Minecraft window")
        target = candidates[0]["stableId"]
        start = time.monotonic()
        image = read_window(target)
        duration = time.monotonic() - start
        print("Window-only capture", target, image.size, f"{duration*1000:.0f} ms", screen_kind(image))
        WaylandPointer().close()
        print("Virtual pointer created and closed without sending motion")
    except (OSError, ValueError, Fault, KeyError) as e:
        print("Probe failed", e)
        return 1
    return 0


def check():
    issues = []
    print(f"InputX • {platform.system()} {platform.release()} • Python {platform.python_version()}")
    print("User mode", "regular" if os.geteuid() else "ROOT — refused")
    if not os.geteuid():
        issues.append("root")
    for cmd in ("hyprctl", "rofi", "grim", "luac", "notify-send", "wtype"):
        print(f"{cmd:16} {shutil.which(cmd) or 'missing'}")
        if not shutil.which(cmd) and cmd not in {"notify-send", "wtype"}:
            issues.append(cmd)
    from ix.speech import installed
    print("Local voice", "ready" if installed() else "optional • ./inputx --setup-voice")
    for cmd in ("qs", "pw-record", "wpctl"):
        print(f"{cmd:16} {shutil.which(cmd) or 'missing (optional for voice)'}")
    try:
        print("Default microphone", run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"]))
    except Fault:
        print("Default microphone unavailable")
    for mod in ("PIL", "cv2", "numpy", "onnxruntime", "silero_vad", "evdev"):
        available = importlib.util.find_spec(mod) is not None
        print(f"{mod:16} {'installed' if available else 'unavailable'}")
        if not available and mod == "PIL":
            issues.append(mod)
    for name in ("hyprland", "rofi", "grim", "multimc-bin", "python-pillow"):
        print("Package", next((x.name for x in Path("/var/lib/pacman/local").glob(name + "-[0-9]*")), "not registered: " + name))
    print("uinput", "writable" if os.access("/dev/uinput", os.W_OK) else "unavailable (optional)")
    try:
        from ix.luna import api_key
        print("OpenAI key", "configured" if api_key() else "unset (offline commands available)")
    except (Fault, OSError, ImportError, UnicodeError):
        print("OpenAI key check unavailable. Use a private .env file and install Pillow.")
    try:
        p = Profile.read()
        print("Bindings", p.keys, "pause on focus loss", p.pause, "sensitivity", p.sensitivity)
    except (OSError, ValueError, KeyError) as e:
        print("Minecraft profile error", e)
        issues.append("profile")
    try:
        print(run(["hyprctl", "version"]).splitlines()[0])
        targets = [w for w in hypr_json("clients") if w.get("class") == "com.mojang.minecraft"]
        print("Minecraft windows", len(targets))
        for w in targets:
            print(" ", w.get("stableId", w.get("stable_id")), w.get("title"), "XWayland" if w.get("xwayland") else "Wayland")
        print("Shortcuts", binding_map(voice=True) or "available")
        print("InputX session", repl('if __inputx then return table.concat({__inputx.epoch, __inputx.phase, __inputx.reason}, " / ") end return "inactive"'))
        print("Guard API", repl('local t = hl.dsp.send_key_state({key="space",mods="",state="down"}); return type(t) .. " / " .. type(hl.is_key_down("space"))'))
        print("Window API", repl('for _,w in ipairs(hl.get_windows()) do if w.class == "com.mojang.minecraft" then return w.address .. " / " .. w.stable_id .. " / " .. tostring(hl.get_window("address:" .. w.address) ~= nil) end end return "no selection"'))
    except (Fault, ValueError, IndexError) as e:
        print("Desktop IPC unavailable in this shell.", e)
        issues.append("Hyprland IPC")
    if os.environ.get("WAYLAND_DISPLAY"):
        try:
            WaylandPointer(probe=True).close()
            print("Wayland relative pointer protocol advertised")
        except (Fault, OSError, KeyError) as e:
            print("Wayland pointer unavailable.", e)
            issues.append("virtual pointer")
    if issues:
        print("Unavailable here:", ", ".join(issues))
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(check())
