"""Local Fabric observations pinned to the armed Minecraft process and world."""
import json
import math
import os
from pathlib import Path
import socket
import struct
import time

from .desktop import Fault
from .profile import KEY, Profile
from .signals import decode


def location(pid):
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / f"inputx-{pid}" / "view"


class Connection:
    def __init__(self, pid):
        self.pid = pid
        self.sock = self.world = None
        self.last = 0.
        self.tick = -1

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def _connect(self):
        s = socket.socket(socket.AF_UNIX)
        self.sock = s
        s.settimeout(.45)
        s.connect(str(location(self.pid)))
        pid, uid, _ = struct.unpack("3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if pid != self.pid or uid != os.getuid():
            raise Fault("The companion is not the armed Minecraft process")

    def request(self, query):
        try:
            now = time.monotonic()
            if now - self.last > .75:
                self.close()
            if self.sock is None:
                self._connect()
            self.sock.sendall(query.encode("ascii") + b"\n")
            data = bytearray()
            while not data.endswith(b"\n"):
                block = self.sock.recv(32768)
                if not block or len(data) + len(block) > 65536 or time.monotonic()-now > .45:
                    raise Fault("Minecraft observation expired")
                data.extend(block)
            obj = json.loads(data)
            if (obj.get("ok") is not True or obj["protocol"] != 2 or obj["pid"] != self.pid
                    or type(obj["world"]) is not int or type(obj["tick"]) is not int
                    or obj["tick"] <= self.tick or self.world is not None and obj["world"] != self.world):
                raise Fault("Return to focused, private single-player gameplay in first person")
            self.tick, self.world = obj["tick"], obj["world"]
            self.last = time.monotonic()
            return obj
        except Fault:
            self.close()
            raise
        except (OSError, TypeError, AttributeError, ValueError, KeyError) as exc:
            self.close()
            raise Fault("Could not reach the InputX companion in Minecraft") from exc


class Bridge:
    def __init__(self, session, feed=None):
        self.session = session
        self.connection = Connection(session.state.pid)
        self.next_sample = 0.
        self.feed = feed
        self.has_signals = False
        self.supports_routes = False

    def _record(self, view):
        self.supports_routes = view.get("terrainVersion") == 1
        if "signals" in view:
            view["signals"] = decode(view)
            self.has_signals = True
            if self.feed:
                self.feed.publish(view["signals"], view["tick"])
        elif self.has_signals:
            raise Fault("Lost Minecraft signals. Arm again")
        return view

    def observe(self):
        """Reuse the doorway poll for the display. Never poll during an action lease."""
        if time.monotonic() >= self.next_sample:
            self.session.memory.observe(self._record(self.connection.request("near")))
            self.next_sample = time.monotonic() + .22

    def read(self, kind="state"):
        if kind not in {"state", "near", "trees", "plot", "block", "landmarks", "terrain", "ground"}:
            raise Fault("Unknown observation")
        self.session.check()
        view = self.connection.request(kind)
        self.session.check()
        return self._record(view)

    def terrain(self, target):
        coords = tuple(target[k] for k in ("x","y","z"))
        if not all(type(n) is int and abs(n) <= 30_000_000 for n in coords):
            raise Fault("Invalid destination")
        self.session.check()
        suffix = " ground" if target.get("kind") == "ground" else ""
        view = self.connection.request("terrain %d %d %d" % coords + suffix)
        self.session.check()
        return self._record(view)

    def _action(self, name, args=""):
        self.session.check()
        c = self.connection
        if c.world is None or name not in {"aim", "pan", "craft", "check", "dig", "mine"}:
            raise Fault("Missing a fresh Minecraft observation")
        reply = c.request(f"{name} {c.world} {c.tick} {args}".rstrip())
        self.session.check()
        return reply

    def rotate(self, yaw, pitch):
        if not math.isfinite(yaw) or not -90 <= pitch <= 90:
            raise Fault("Camera angle out of range")
        view = self.read()
        dx, dy = (yaw-view["yaw"]+180)%360-180, pitch-view["pitch"]
        if math.hypot(dx,dy) <= .35:
            return
        view = self._action("aim", f"{dx:.5f} {dy:.5f}")
        for _ in range(24):
            if not view["turning"]:
                break
            view = self._action("pan")
        if not view["turning"] and math.hypot((yaw-view["yaw"]+180)%360-180, pitch-view["pitch"]) <= .5:
            return
        raise Fault("Camera interrupted. Hold still and try again")

    def inspect(self, x, y, z):
        self.session.check()
        value = self.connection.request(f"inspect {x:d} {y:d} {z:d}")["id"]
        self.session.check()
        return value

    def break_block(self, hit):
        args = f"{hit['x']:d} {hit['y']:d} {hit['z']:d} {hit['id']}"
        end = time.monotonic() + 10
        if self._action("dig", args)["done"]:
            return
        while time.monotonic() < end:
            if self._action("mine", args)["done"]:
                return
        raise Fault("Breaking took too long. Check the block and your tool")

    def craft(self, state, target):
        if (target not in {"planks", "crafting_table", "stick", "torch"}
                or state["world"] != self.connection.world or state["tick"] != self.connection.tick):
            raise Fault("The inventory changed")
        for i in range(16):
            result = self._action("check" if i else "craft", target)
            if result["craft"] == "done":
                return result
            if result["craft"] != "waiting":
                raise Fault(result.get("reason") or "Crafting stopped")
        raise Fault("Crafting timed out. Check the crafting grid")

    def face(self, x, y, z):
        v = self.read()
        dx, dz = x - v["x"], z - v["z"]
        self.rotate(math.degrees(math.atan2(-dx, dz)),
                    math.degrees(math.atan2(v["eye"] - y, math.hypot(dx, dz))))

    def walk_to(self, x, z):
        v = self.read()
        dx, dz = x - v["x"], z - v["z"]
        distance = math.hypot(dx, dz)
        if distance < .075:
            return
        self.rotate(math.degrees(math.atan2(-dx,dz)), v["pitch"])
        before = self.read()
        if (before["flying"] or not before["grounded"] or
                math.hypot(before["x"]-v["x"], before["z"]-v["z"]) > .09):
            raise Fault("Wait until you're standing still on the ground")
        seconds = max(.045, min(.29, distance/4.32))
        self.session.press(self.session.profile.keys["forward"], seconds, travel=True)
        self.session.wait(.12)
        old = self.read()
        for _ in range(6):
            new = self.read()
            if (new["grounded"] and not new["flying"] and
                    math.hypot(new["x"]-old["x"],new["z"]-old["z"]) < .023):
                print(f"Moved {math.hypot(new['x']-v['x'],new['z']-v['z']):.2f} blocks", flush=True)
                return
            old = new
        raise Fault("I couldn't verify that movement stopped")

    def select(self, index):
        if type(index) is not int or not 0 <= index < 9:
            raise Fault("Invalid hotbar slot")
        if self.read()["selected"] == index:
            return
        key = self.session.profile.hotbar[index]
        if not KEY.fullmatch(key) or key in self.session.profile.keys.values():
            raise Fault("Check Minecraft's hotbar key bindings")
        self.session.press(key,.07)
        self.session.wait(.07)
        if self.read()["selected"] != index:
            raise Fault("I couldn't equip the requested hotbar slot")

    def prepare_sapling(self, state, src, dest):
        if (type(src) is not int or type(dest) is not int or not 9 <= src < 36 or not 0 <= dest < 9
                or not state["items"][src].endswith("_sapling") or state["items"][dest] != "air"
                or state["world"] != self.connection.world or state["tick"] != self.connection.tick):
            raise Fault("The inventory changed")
        self.session.check()
        self.connection.request(f"sapling {state['world']} {state['tick']} {src} {dest}")
        self.session.wait(.12)

    def use(self):
        p = self.session.profile
        if p != Profile.read():
            raise Fault("Minecraft controls changed")
        if p.use == "key.mouse.right":
            self.session.check("use")
        elif KEY.fullmatch(p.use) and p.use not in p.keys.values():
            self.session.press(p.use, .065)
        else:
            raise Fault("Check Minecraft's Use binding")
        self.session.wait(.25)

    def use_door(self, door):
        if not door["wood"] or door["open"] or not door["visible"]:
            raise Fault("I need a closed wooden door")
        v = self.read()
        if v["offhand"] != "air" or "air" not in v["items"][:9]:
            raise Fault("Leave an empty hand and one hotbar slot free")
        if v["items"][v["selected"]] != "air":
            self.select(v["items"][:9].index("air"))
        self.face(door["x"]+.5, door["y"]+1.35, door["z"]+.5)
        now = self.read("near")
        hit = now["hit"]
        if (not hit or not hit["id"].endswith("_door") or
                hit["x"] != door["x"] or hit["z"] != door["z"] or
                hit["y"] not in (door["y"],door["y"]+1) or door not in now["doors"]
                or now["items"][now["selected"]] != "air" or now["offhand"] != "air"):
            raise Fault("The crosshair isn't on that closed door")
        self.use()
