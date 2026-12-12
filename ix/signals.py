"""Validate Fabric measurements once, before the HUD, JSON export or Luna see them."""
import json
import math
import os
import re
import sys
import tempfile
import time

from .desktop import Fault
from .profile import ROOT


def _integer(value, high, low=0):
    if type(value) is not int or not low <= value <= high:
        raise ValueError
    return value


def _number(value, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= high:
        raise ValueError
    return round(value, 2)


def _id(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", name):
        raise ValueError
    return name


def _choice(value, choices):
    if value not in choices:
        raise ValueError
    return value


def _target(obj, kinds, distance):
    return dict(id=_id(obj["id"]), kind=_choice(obj["kind"], kinds),
                distance=_number(obj["distance"], distance))


def _supplies(view):
    """Only selected totals leave the bridge. Never send slot lists to the display."""
    totals = dict(logs=0, planks=0, sticks=0, cobblestone=0, torches=0, freeSlots=0)
    for name, count in zip(view["items"], view["counts"]):
        _integer(count, 99)
        if not isinstance(name, str):
            raise ValueError
        if name == "air":
            totals["freeSlots"] += 1
        elif name.endswith("_log") and not name.startswith("stripped_"):
            totals["logs"] += count
        elif name.endswith("_planks"):
            totals["planks"] += count
        elif name in ("stick", "cobblestone", "torch"):
            totals[{"stick":"sticks", "cobblestone":"cobblestone", "torch":"torches"}[name]] += count
    return totals


def _bearing(view, x, z):
    """Minecraft yaw is clockwise from south. Angles here are relative to the camera."""
    dx, dz = x - view["x"], z - view["z"]
    angle = (math.degrees(math.atan2(-dx, dz)) - view["yaw"] + 180) % 360 - 180
    if not math.isfinite(angle):
        raise ValueError
    return round(angle, 1), math.hypot(dx, dz)


def _goal(view):
    # The route planner measures horizontal distance to the block center, even
    # when its ray hits an off-center door panel. A detour can put it behind us.
    focus = view.get("focus")
    if not focus or focus["visible"] is not True:
        return None
    angle, distance = _bearing(view, focus["x"] + .5, focus["z"] + .5)
    if distance < .05:
        angle = 0
    direction = ("ahead" if abs(angle) <= 8 else "behind" if abs(angle) >= 150
                 else "left" if angle < 0 else "right")
    # Terrain rechecks the ray against the live range. The HUD points at
    # the base, up to five blocks beyond the sampled leaf on the near side.
    limit = _integer(view["renderDistance"], 512, 1) + 5 if "renderDistance" in view else 36
    return dict(id=_id(focus["id"]), distance=_number(distance, limit), angle=angle, direction=direction)


def _landmarks(view):
    """Bound the visible hints. Only the dedicated, ray-tested query supplies these."""
    from .landmarks import _DOORS
    objects = view["landmarks"]
    limit = _integer(view.get("renderDistance", 32), 512, 1)
    if not isinstance(objects, list) or len(objects) > 160:
        raise ValueError
    visible = []
    for item in objects:
        kind = _choice(item["kind"], {"door", "chest"})
        if (any(type(item[k]) is not int for k in "xyz")
                or not item["x"] <= item["aimX"] <= item["x"] + 1
                or not item["z"] <= item["aimZ"] <= item["z"] + 1
                or not item["y"] <= item["aim"] <= item["y"] + (2 if kind == "door" else 1)):
            raise ValueError
        if (kind == "door" and type(item["open"]) is not bool
                or kind == "chest" and "open" in item):
            raise ValueError
        if _id(item["id"]) not in (_DOORS if kind == "door" else {"chest"}):
            continue
        angle, horizontal = _bearing(view, item["aimX"], item["aimZ"])
        distance = math.hypot(horizontal, item["aim"] - view["eye"])
        hint = dict(kind=kind, distance=_number(distance, limit), angle=angle)
        if kind == "door":
            hint["open"] = item["open"]
        visible.append(hint)
    return sorted(visible, key=lambda h: (abs(h["angle"]), h["distance"]))[:4]


def decode(view):
    """Build a new object at every level. Never forward arbitrary fields or player text."""
    try:
        s = view["signals"]
        slot = _integer(view["selected"], 8)
        if not all(isinstance(view[k], list) and len(view[k]) == 36 for k in ("items", "counts")):
            raise ValueError
        flags = {key: s[key] for key in ("onFire", "inWater", "inLava", "sprinting", "crouching")}
        flags.update(grounded=view["grounded"], flying=view["flying"])
        if not all(type(value) is bool for value in flags.values()):
            raise ValueError
        max_health = _number(s["maxHealth"], 1024)
        max_air = _integer(s["maxAir"], 100000, 1)
        if not max_health or not isinstance(s["entities"], list) or len(s["entities"]) > 4:
            raise ValueError
        durability = s["durability"]
        if durability is not None:
            limit = _integer(durability["max"], 2**31-1, 1)
            durability = dict(max=limit, remaining=_integer(durability["remaining"], limit))
        kinds = {"clear", "blocked", "step", "drop", "water", "lava", "fire", "hazard", "unknown"}
        sample = dict(
            schema=_integer(s["schema"], 1, 1), **flags,
            health=_number(s["health"], s["maxHealth"]), maxHealth=max_health,
            food=_integer(s["food"], 20), armor=_integer(s["armor"], 30),
            air=_integer(s["air"], max_air), maxAir=max_air,
            speed=_number(s["speed"], 1000000),
            bearing=_choice(s["bearing"], {"N", "NE", "E", "SE", "S", "SW", "W", "NW"}),
            dayTime=_integer(s["dayTime"], 23999), dimension=_id(s["dimension"]),
            weather=_choice(s["weather"], {"clear", "rain", "thunder"}),
            slot=slot+1, held=_id(view["items"][slot]), count=_integer(view["counts"][slot], 99),
            durability=durability, supplies=_supplies(view),
            crosshair=None if s["crosshair"] is None else _target(s["crosshair"], {"block", "entity"}, 64),
            ahead=_target(s["ahead"], kinds, 3),
            entities=[dict(id=_id(e["id"]), side=_choice(e["side"], {"left", "center", "right"}),
                           distance=_number(e["distance"], 12)) for e in s["entities"]],
        )
        if "focus" in view:
            sample["goal"] = _goal(view)
        # Only the dedicated local query can extend a missing block hit.
        # A closer vanilla interaction (including an entity) wins.
        point = view.get("pointed")
        if sample["crosshair"] is None and point is not None:
            if point["kind"] != "pointed" or any(type(point[k]) is not int for k in "xyz"):
                raise ValueError
            aim = point["aimX"], point["aim"], point["aimZ"]
            if not all(point[k] <= n <= point[k]+1 for k,n in zip("xyz", aim)):
                raise ValueError
            distance = math.dist((view["x"],view["eye"],view["z"]), aim)
            maximum = _integer(view["renderDistance"], 512, 1)
            sample["crosshair"] = dict(kind="block", id=_id(point["id"]), distance=_number(distance, maximum))
        if "landmarks" in view:
            sample["landmarks"] = _landmarks(view)
        return sample
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        raise Fault("Invalid Minecraft signals. Check the InputX mod version") from exc


def check_step(session):
    """Extra veto for short, visually guided forward pulses. Existing visual checks still apply."""
    bridge = session.bridge
    if not bridge or bridge.has_signals is not True:
        return
    sample = bridge.read()["signals"]
    if (not sample["grounded"] or sample["flying"] or sample["inWater"]
            or sample["inLava"] or sample["onFire"]):
        raise Fault("Stopped. I need dry, solid ground")
    ahead = sample["ahead"]
    if ahead["kind"] == "unknown":
        raise Fault("Stopped. I can't check the ground ahead")
    # Leave room for one pulse plus momentum and player width.
    if ahead["kind"] != "clear" and ahead["distance"] <= 2:
        from .readout import describe
        raise Fault("Stopped. " + describe(sample, "ahead"))


class Feed:
    """One bounded, owner-only snapshot. Never read a file to authorize input."""

    def __init__(self, overlay=None, path=ROOT / ".local" / "minecraft.json"):
        self.overlay, self.path = overlay, path
        self.next_update = 0.
        self.warned = False
        self.remove()

    def _warn(self, error):
        if not self.warned:
            print(f"Minecraft JSON export unavailable • {error}", file=sys.stderr)
            self.warned = True

    def remove(self):
        self.next_update = 0.
        try:
            self.path.unlink(missing_ok=True)
        except OSError as error:
            self._warn(error)

    def publish(self, sample, tick):
        now = time.monotonic()
        if now < self.next_update:
            return
        self.next_update = now + .2
        if self.overlay and self.overlay.armed:
            self.overlay.signals(sample)
        snapshot = dict(sampledAtMs=time.time_ns() // 1000000, tick=tick, signals=sample)
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".minecraft-")
            try:
                with os.fdopen(fd, "w") as temp:
                    json.dump(snapshot, temp, allow_nan=False, indent=2)
                    temp.write("\n")
                os.replace(name, self.path)
            except BaseException:
                os.unlink(name)
                raise
            self.warned = False
        except OSError as error:
            self._warn(error)
