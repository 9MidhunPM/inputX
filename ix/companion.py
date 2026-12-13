"""Local Fabric observations pinned to the selected Minecraft process and world."""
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


_DIAMOND_ORES = {"diamond_ore", "deepslate_diamond_ore"}
_VISIBLE_ORES = _DIAMOND_ORES | {"iron_ore", "deepslate_iron_ore"}
_DIAMOND_PICKS = {"iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe"}


def _check_mining(kind, view):
    """Validate the bounded observations before any aiming, digging or stepping."""
    try:
        for key, expected in (("remaining", int), ("silkTouch", bool)):
            values = view[key]
            if (not isinstance(values, list) or len(values) != 36
                    or any(type(v) is not expected for v in values)):
                raise ValueError
        if not all(0 <= n < 2**31 for n in view["remaining"]):
            raise ValueError
        if kind == "quarry":
            options = view["tunnel"]
            if not isinstance(options, list) or len(options) > 4:
                raise ValueError
            for step in options:
                if (any(type(step[k]) is not int for k in ("dx","dz","near","far"))
                        or abs(step["dx"])+abs(step["dz"]) != 1
                        or step["near"] not in range(4) or step["far"] not in range(4)):
                    raise ValueError
            if len({(s["dx"],s["dz"]) for s in options}) != len(options):
                raise ValueError
        elif kind == "ores":
            ores = view["ores"]
            eye = view["x"], view["eye"], view["z"]
            reach = view["reach"]
            if (not isinstance(ores, list) or len(ores) > 32 or reach <= 0
                    or any(type(n) not in (float,int) or not math.isfinite(n) for n in (*eye,reach))):
                raise ValueError
            for ore in ores:
                aim = ore["aimX"], ore["aim"], ore["aimZ"]
                if (ore["id"] not in _VISIBLE_ORES
                        or any(type(ore[k]) is not int or type(n) not in (float,int)
                               or not ore[k] <= n <= ore[k]+1 for k,n in zip("xyz",aim))
                        or math.dist(eye,aim) > min(6,reach)+.001):
                    raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise Fault("Invalid mining observation. Check the InputX mod version") from exc


def _diamond_ready(view):
    hit = view.get("hit")
    if (not hit or hit["id"] not in _DIAMOND_ORES or view.get("safeBreak") is not True
            or view.get("grounded") is not True or view.get("flying") is not False):
        return False
    if view.get("creative") is True:
        return True  # Preserve manual Creative block removal without promising a drop.
    slot = view.get("selected")
    return (view.get("survival") is True and view.get("canHarvest") is True
            and type(slot) is int and 0 <= slot < 9 and view["remaining"][slot] > 0
            and view["items"][slot] in _DIAMOND_PICKS)


def location(pid):
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / f"inputx-{pid}" / "view"


class Connection:
    def __init__(self, pid):
        self.pid = pid
        self.sock = self.world = None
        self.last = 0.
        self.tick = -1
        self.hud = None

    def close(self):
        self.hud = None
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
            raise Fault("The companion is not the selected Minecraft process")

    def request(self, query):
        try:
            cue, self.hud = self.hud, None
            if cue and len(cue) <= 150 and cue.isascii() and cue.isprintable() and "|" not in cue:
                query += "|" + cue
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
            if obj.get("ok") is False and query.partition(" ")[0] in {"dig", "mine"}:
                raise Fault("Mining interrupted. Check the block, tool and game focus before retrying")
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
        self.monitor = None
        self.supports_routes = False
        self.supports_survival = False
        self.supports_livestock = False
        self.supports_animal_tracking = False
        self.supports_mining = False
        self._diamond_hit = None

    def _record(self, view):
        self.supports_routes = view.get("terrainVersion") == 1
        self.supports_survival = view.get("survivalVersion") == 1
        self.supports_livestock = view.get("livestockVersion") == 1
        self.supports_animal_tracking = view.get("animalTrackingVersion") == 1
        self.supports_mining = type(view.get("miningVersion")) is int and view["miningVersion"] == 1
        if "signals" in view:
            view["signals"] = decode(view)
            if self.monitor is not None:
                self.monitor(view)
            if self.supports_survival:
                from .home import observe
                observe(self.session.memory, view)
            self.has_signals = True
            if self.feed:
                self.feed.publish(view["signals"], view["tick"])
        elif self.has_signals:
            raise Fault("Lost Minecraft signals. Return to the game and try again")
        return view

    def observe(self):
        """Reuse the doorway poll for the display. Never poll during an action lease."""
        if time.monotonic() >= self.next_sample:
            if self.session.table_open is True:
                if not self.connection.request("table").get("table"):
                    raise Fault("Crafting table closed unexpectedly")
            else:
                self.session.memory.observe(self._record(self.connection.request("near")))
            self.next_sample = time.monotonic() + .22

    def read(self, kind="state"):
        if kind not in {"state", "near", "trees", "plot", "block", "landmarks", "terrain", "ground", "pointed",
                        "tables", "furnaces", "drops", "quarry", "ores", "animal", "livestock", "table"}:
            raise Fault("Unknown observation")
        self._diamond_hit = None
        self.session.check()
        view = self.connection.request(kind)
        self.session.check()
        if kind == "table" and view.get("table") is not True:
            raise Fault("The crafting table is no longer open")
        mining = type(view.get("miningVersion")) is int and view["miningVersion"] == 1
        if kind == "ores" and not mining:
            raise Fault("Update the InputX mod before looking for diamonds")
        if mining and kind in {"ores", "quarry", "block"}:
            _check_mining(kind,view)
        self._record(view)
        if kind == "tables":
            from .station import include_pointed_table
            include_pointed_table(view)
        if kind == "block" and (mining or view.get("creative") is True) and _diamond_ready(view):
            self._diamond_hit = (view["world"],view["tick"],view["hit"].copy())
        return view

    def terrain(self, target):
        coords = tuple(target[k] for k in ("x","y","z"))
        if not all(type(n) is int and abs(n) <= 30_000_000 for n in coords):
            raise Fault("Invalid destination")
        self.session.check()
        suffix = {"ground":" ground", "pointed":" pointed"}.get(target.get("kind"), "")
        view = self.connection.request("terrain %d %d %d" % coords + suffix)
        self.session.check()
        return self._record(view)

    def _action(self, name, args=""):
        self.session.check()
        c = self.connection
        if c.world is None or name not in {"aim", "pan", "craft", "check", "dig", "mine", "equip",
                                          "interactanimal", "trackanimal", "bench", "benchcheck", "closetable",
                                          "smelt", "smeltcheck", "closefurnace", "fullbright"}:
            raise Fault("Missing a fresh Minecraft observation")
        reply = c.request(f"{name} {c.world} {c.tick} {args}".rstrip())
        self.session.check()
        return reply

    def fullbright(self, enabled):
        if self.read().get("fullbrightVersion") != 1:
            raise Fault("Restart Minecraft with InputX 1.8.2 to change fullbright.")
        result = self._action("fullbright", "on" if enabled else "off")
        if result.get("fullbright") is not enabled:
            raise Fault("Couldn't save the brightness setting in this Minecraft instance.")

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
        if hit["id"] in _DIAMOND_ORES:
            # A visible ore sample is not sufficient to start a dig. Require a
            # fresh crosshair and tool check, consumed once even on cancellation.
            checked, self._diamond_hit = self._diamond_hit, None
            if checked != (self.connection.world,self.connection.tick,hit):
                raise Fault("Check the diamond ore under the crosshair and equip an iron or better pickaxe")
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

    def equip(self, item, src=None):
        choices = {material+"_"+kind for material in ("wooden","stone","iron","diamond","netherite","golden","copper")
                   for kind in ("axe","pickaxe")}
        if item not in {"crafting_table", "furnace"} and item not in choices:
            raise Fault("Unsupported equipment")
        state = self.read()
        if item not in state["items"]:
            raise Fault("I need a " + item.replace("_"," "))
        if src is None:
            src = state["items"].index(item)
        elif type(src) is not int or not 0 <= src < 36 or state["items"][src] != item:
            raise Fault("Your equipment changed")
        slot = src
        if src >= 9:
            hotbar = state["items"][:9]
            old = next((v for v in ("air", "leaf_litter", "dirt", "cobblestone") if v in hotbar), None)
            if old is None:
                raise Fault("Free a hotbar slot for the " + item.replace("_"," "))
            slot = hotbar.index(old)
            self._action("equip",f"{src} {slot} {item}" + (f" {old}" if old != "air" else ""))
            self.session.wait(.1)
            swapped = self.read()["items"]
            if swapped[slot] != item or swapped[src] != old:
                raise Fault("I couldn't confirm the hotbar change")
        self.select(slot)
        current = self.read()
        if current["selected"] != slot or current["items"][slot] != item:
            raise Fault("Your hotbar changed")

    def track_animal(self, entity, stamp):
        if (type(entity) is not int or not 0 <= entity < 2**31
                or type(stamp) is not int or not -(2**31) <= stamp < 2**31):
            raise Fault("Invalid animal identity")
        return self._action("trackanimal", f"{entity} {stamp}")

    def interact_animal(self, entity):
        if type(entity) is not int or not 0 <= entity < 2**31:
            raise Fault("Invalid animal selection")
        return self._action("interactanimal",str(entity))

    def table_open(self):
        self.session.check()
        view = self.connection.request("table")
        self.session.check()
        return view.get("table") is True

    def close_table(self):
        if not self.table_open():
            raise Fault("The crafting table was closed")
        self._action("closetable")
        self.session.wait(.15)
        self.read()

    def workbench(self, target):
        from .workbench import RECIPES
        if target not in RECIPES or not self.session.table_open:
            raise Fault("Choose a supported recipe at an open table")
        self.read("table")
        for turn in range(22):
            result = self._action("benchcheck" if turn else "bench", target)
            if result.get("craft") == "done":
                return result
            if result.get("craft") != "waiting":
                raise Fault(result.get("reason") or "Check the crafting table")
        raise Fault("Crafting took too long. Check your table")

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
