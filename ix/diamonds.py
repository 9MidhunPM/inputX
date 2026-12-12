"""Search from the player's camera and verify each new diamond in inventory."""
import json
import math
import os
import tempfile
import time
from dataclasses import replace

from . import mining
from .blocks import _inventory, _point, _underfoot, block_refusal
from .companion import Bridge
from .desktop import Fault
from .home import _identity
from .profile import ROOT
from .terrain import _Grid, Segment
from .travel import _aim, _move, _pos, _safe

DIRECTORY = ROOT / ".local" / "diamonds"
_TARGET = -54
_LIMIT = 192
_PHASES = {"iron": "Gather iron", "smelt": "Smelt iron", "prepare": "Check gear", "search": "Look for exposed diamonds",
           "descend": "Descend the staircase", "tunnel": "Explore the tunnel",
           "extract": "Mine visible ore", "pickup": "Verify the pickup", "done": "Complete"}
_PICKS = {"iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe"}
_ORES = {"diamond_ore", "deepslate_diamond_ore"}


def _file(key):
    return DIRECTORY / f"{key[0]}-{key[1]}.json"


def _load(key):
    try:
        with _file(key).open("rb") as stream:
            raw = stream.read(1025)
        if len(raw) > 1024:
            raise ValueError
        data = json.loads(raw)
        if (set(data) != {"save", "dimension", "phase", "count", "baseline"}
                or (data["save"], data["dimension"]) != key[:2]
                or data["phase"] not in _PHASES
                or type(data["count"]) is not int or not 1 <= data["count"] <= 8
                or type(data["baseline"]) is not int or not 0 <= data["baseline"] <= 36*64):
            raise ValueError
        return data if data["phase"] != "done" else None
    except FileNotFoundError:
        return None
    except (OSError, TypeError, KeyError, ValueError, RecursionError) as exc:
        raise Fault("I couldn't verify the saved diamond task") from exc


def _save(key, data):
    # No target coordinates, keypresses or actions can come from this file.
    try:
        DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, path = tempfile.mkstemp(dir=DIRECTORY, prefix=".task-")
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(data, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(path, _file(key))
        finally:
            if os.path.exists(path):
                os.unlink(path)
    except OSError as exc:
        raise Fault("I couldn't save the diamond task locally") from exc


def _gained(view, task):
    return max(0, _inventory(view)["diamond"] - task["baseline"])


def status(session, bridge):
    """Read-only. Never equip, rotate, move or resume an old command here."""
    session.check()
    view = bridge.read("state")
    task = _load(_identity(view))
    if task is None:
        return None
    count, phase = task["count"], task["phase"]
    gained = _gained(view, task)
    if gained >= count:
        return None
    return dict(count=count, gained=gained, phase=phase,
                text=f"Diamonds   ·   {gained}/{count}   ·   {_PHASES[phase]}")


def _suitable_slots(view):
    return [i for i, item in enumerate(view["items"]) if item in _PICKS
            and view["counts"][i] > 0 and view["remaining"][i] >= 2 and view["silkTouch"][i] is False]


def _pick(view):
    slots = _suitable_slots(view)
    if not slots:
        raise Fault("Bring an iron, diamond or netherite pickaxe with durability and no Silk Touch")
    if view["selected"] in slots:
        return view["selected"]
    return max(slots, key=lambda i: view["remaining"][i])


class _RouteBridge:
    """Apply the diamond search's safety checks inside each mining leg."""
    def __init__(self, search):
        self.search = search
        self.tick = search.tick

    def __getattr__(self, name):
        action = getattr(self.search.bridge, name)
        # These helpers read player state internally. Bind them to this
        # guard while keeping the connection and dig lease on the bridge.
        method = getattr(action, "__func__", None)
        if method in (Bridge.face, Bridge.rotate, Bridge.equip, Bridge.select):
            return method.__get__(self)
        return action

    def read(self, kind="state"):
        view = self.search.bridge.read(kind)
        if view["tick"] <= max(self.tick, self.search.tick):
            raise Fault("The mining observation expired")
        # The movement controller checks takeoff and landing. A terrain
        # sample can legitimately arrive while crossing a one-block drop.
        self.search.watch(view, moving=kind == "terrain")
        self.tick = view["tick"]
        return view

    def landed(self, view):
        if view["tick"] < self.tick:
            raise Fault("The landing observation expired")
        return self.search.check(view)


class _Search:
    def __init__(self, session, bridge, count):
        self.session, self.bridge = session, bridge
        first = bridge.read("state")
        self.key = _identity(first)
        self.tick, self.health = -1, 0
        self.check(first)
        self.route = _RouteBridge(self)
        if not bridge.supports_mining:
            raise Fault("Update the InputX companion and restart Minecraft for diamond searches")
        task = _load(self.key)
        if task is None or task["count"] != count:
            task = dict(save=self.key[0], dimension=self.key[1], phase="prepare",
                        count=count, baseline=_inventory(first)["diamond"])
            _save(self.key, task)
        self.task = task
        self.origin = first
        self.protected = set()

    def watch(self, view, *, moving=False):
        self.session.check()
        _safe(view)
        if (_identity(view) != self.key or self.key[1] != "overworld"
                or view.get("survival") is not True or view.get("creative") or not moving and not view["grounded"]):
            raise Fault("Stand on dry ground in the same Survival Overworld before mining")
        health = view["signals"].get("health")
        if type(health) not in (int, float) or not math.isfinite(health) or health < self.health or health <= 6:
            raise Fault("Paused the search. Get to safety and recover your health")
        self.health = health

    def check(self, view):
        if view["tick"] <= self.tick:
            raise Fault("The mining observation expired")
        self.watch(view)
        self.tick = view["tick"]
        return view

    def read(self, kind):
        return self.check(self.bridge.read(kind))

    def phase(self, phase, view):
        if self.task["phase"] != phase:
            self.task["phase"] = phase
            _save(self.key, self.task)
        label = f"Diamonds   ·   {_gained(view, self.task)}/{self.task['count']}   ·   Y {math.floor(view['y'])}"
        self.session.progress(label, _PHASES[phase])

    def complete(self, view):
        gained = _gained(view, self.task)
        if gained < self.task["count"]:
            return False
        self.phase("done", view)
        self.session.report(f"Verified {gained} new diamond{'s' if gained != 1 else ''}   ·   "
                            f"{_inventory(view)['diamond']} in inventory")
        return True

    def protect(self, stair):
        """Every landing and the extra tile needed to brake after a jump back."""
        if stair:
            self.protected.update((x,y-1,z) for x,y,z in stair.path)
            for (x,y,z), (a,b,c) in zip(stair.path, stair.path[1:]):
                if b < y:
                    self.protected.add((2*x-a, y-1, 2*z-c))

    def scan(self, view, ahead=None):
        # Only the companion's in-frame, ray-tested, reachable faces. At
        # depth also look along both walls and back up the open corridor.
        start = view["yaw"]
        angles = [(0, view["pitch"])]
        if not ahead and view["y"] <= 16:
            angles.extend(((90, 48), (90, -17), (180, 12), (270, -17), (270, 48)))
        blocked = False
        for i, (angle, pitch) in enumerate(angles):
            if i:
                self.route.rotate(start + angle, pitch)
                view = self.read("ores")
            candidates = []
            for o in view["ores"]:
                if o["id"] not in _ORES or ahead and _point(o) != ahead:
                    continue
                if _point(o) in self.protected or _underfoot(view, _point(o)):
                    blocked = True
                    continue
                candidates.append(o)
            if candidates:
                return min(candidates, key=lambda o: math.dist(_point(view), _aim(o)))
        if blocked or ahead:
            raise Fault("The ore ahead changed or supports the return route")
        return None

    def walk(self, start, x, z, drop=None):
        # Side excursions never step off a ledge or require breaking more
        # blocks to return. Revalidate the same flat lane each game tick.
        grid = _Grid(start)
        if not grid.flat(_pos(start), (x,z)):
            raise Fault("I couldn't verify a clear, level route for the pickup")
        if math.dist(_pos(start), (x,z)) <= .15:
            return start

        class PickedUp(Exception):
            pass

        def observe():
            now = self.read("terrain")
            if drop is not None:
                if _inventory(now)[drop["id"]] > before:
                    raise PickedUp
                match = next((d for d in now["drops"] if d["id"] == drop["id"]
                              and d["entity"] == drop["entity"]), None)
                if match is None or math.dist(_point(match), _point(drop)) > 1.25:
                    raise Fault("I lost sight of the drop before pickup")
            return now

        before = _inventory(start)[drop["id"]] if drop else 0
        seg = Segment(x, z, grid.floor[math.floor(x),math.floor(z)], "walk")
        self.session.waypoint(x, seg.y, z)
        self.session.progress("Picking up " + drop["id"].replace("_", " ") if drop else "Checking the tunnel", "Walking")
        try:
            end = _move(self.session, self.route, observe, start, seg)
        except PickedUp:
            # _move releases forward in its finally block. Wait for momentum
            # to settle before checking the way back.
            last = self.read("terrain")
            for _ in range(18):
                now = self.read("terrain")
                if math.dist(_point(now), _point(last)) < .009:
                    return now
                last = now
            raise Fault("I couldn't confirm a safe stop after collecting the item")
        if math.dist(_pos(end), (x,z)) > .35:
            raise Fault("The pickup route is blocked")
        return end

    def collect(self, view, previous, at, stair=None, *, item_id="diamond"):
        """A vanished block or missing item entity is not a pickup."""
        self.phase("pickup" if item_id == "diamond" else "iron", view)
        start = _pos(view)
        for _ in range(15):
            state = self.read("terrain")
            if _inventory(state)[item_id] > previous:
                return state
        drops = [d for d in state["drops"] if d["id"] == item_id
                 and math.dist(_point(d), at) <= 2 and math.dist(_point(d),_point(state)) <= 6]
        if not drops:
            raise Fault(f"I couldn't verify a {item_id.replace('_',' ')} pickup. Check your tool and inventory")
        item = min(drops, key=lambda d: math.dist(_point(d), at))
        dx, dz = item["x"]-state["x"], item["z"]-state["z"]
        distance = math.hypot(dx,dz)
        lower = stair and item["y"] < state["y"]-.5
        if lower:
            # The last cut may itself have exposed a diamond on a lower
            # landing. Never open another block to get to a missing drop.
            state = self.lower_pickup(state, stair, item)
        elif distance > .8:
            # Pick up from the near side, never walk into the hole.
            factor = 1 - .8/distance
            state = self.walk(state, state["x"]+factor*dx, state["z"]+factor*dz, item)
        for _ in range(12):
            state = self.read("terrain")
            if _inventory(state)[item_id] > previous:
                return state if lower else self.walk(state, *start)
        raise Fault(f"I couldn't confirm the {item_id.replace('_',' ')} in your inventory")

    def lower_pickup(self, state, stair, drop):
        """A single reversible descent, only onto the finished stair."""
        if (state["y"] <= _TARGET or mining._feet(state) != stair.path[-1]
                or mining._next_cut(self.read("quarry"), stair) is not None):
            raise Fault("I can't reach the diamond safely from this step")
        now = self.read("terrain")
        cells = mining._landing(now, stair.path[-1], stair.direction)
        def verify(view):
            seen = next((d for d in view["drops"] if d["id"] == "diamond"
                         and d["entity"] == drop["entity"]), None)
            if not seen or mining._feet(seen) not in cells:
                raise Fault("The diamond moved off the landing")
        verify(now)
        candidate = replace(stair, path=stair.path + cells)
        mining._save(now, candidate)
        stair.path = candidate.path
        self.protect(stair)
        for cell in cells:
            now = self.route.landed(mining._cross(self.session, self.route, stair, cell))
            if _inventory(now)["diamond"] > _inventory(state)["diamond"]:
                return now
            verify(now)
        return now

    def extract(self, ore, stair=None):
        here = self.read("ores")
        ore = next((o for o in here["ores"] if o["id"] == ore["id"]
                    and _point(o) == _point(ore)), None)
        if ore is None:
            raise Fault("I lost sight of the diamond")
        slot = _pick(here)
        pick = here["items"][slot]
        if slot != here["selected"]:
            self.route.equip(pick, src=slot)
        self.session.waypoint(*_aim(ore))
        self.phase("extract", here)
        self.route.face(*_aim(ore))
        before = self.read("block")
        hit = before.get("hit")
        for view in (before, self.read("block")):
            held = view["selected"]
            if (not hit or _point(hit) != _point(ore) or hit["id"] != ore["id"]
                    or view["hit"] != hit or view["canHarvest"] is not True
                    or held != before["selected"] or view["items"][held] != pick or held != _pick(view)
                    or math.dist(_point(here), _point(view)) > .08):
                raise Fault("The diamond, footing or pickaxe changed. I stopped before breaking it")
            if view["safeBreak"] is not True:
                raise Fault(block_refusal(view))
        previous = _inventory(view)["diamond"]
        self.session.check()
        self.bridge.break_block(hit)
        if self.bridge.inspect(*_point(hit)) != "air":
            raise Fault("I couldn't verify removal of the diamond ore")
        at = tuple(n+.5 for n in _point(hit))
        return self.collect(view, previous, at, stair)

    def explore(self, start):
        """Check short connected side passages before starting a new staircase."""
        grid = _Grid(start)
        for dx, dz in ((1,0), (0,1), (-1,0), (0,-1)):
            x, z = start["x"]+dx*3, start["z"]+dz*3
            if (not grid.flat(_pos(start), (x,z))
                    or start["terrain"][math.floor(z)-grid.z0][math.floor(x)-grid.x0] != "i"):
                continue
            self.walk(self.read("terrain"), x, z)
            ore = self.scan(self.read("ores"))
            if ore:
                self.extract(ore)
            returned = self.walk(self.read("terrain"), *_pos(start))
            if ore:
                return returned
        return None

    def search(self):
        first = self.origin
        view = self.read("ores")
        if self.complete(view):
            return
        if _inventory(view)["diamond"] < self.task["baseline"]:
            raise Fault("Your starting diamonds changed. Restore them before continuing this task")
        # A loose item can satisfy the goal without breaking blocks or spending supplies.
        loose = next((d for d in view["drops"] if d["id"] == "diamond"
                      and math.dist(_point(d), _point(view)) <= 5), None)
        if loose:
            if self.complete(self.collect(view, _inventory(view)["diamond"], _point(loose))):
                return
            view = self.read("ores")
        if (not _suitable_slots(view) and _inventory(view)["iron_ingot"] < 3
                and view.get("furnaceVersion") == 1):
            from .prospect import prepare
            prepare(self, view)
            view = self.read("ores")
        if not _suitable_slots(view) and _inventory(view)["iron_ingot"] >= 3:
            # Prepare at most once per explicit request. Never spend more
            # materials automatically if a tool wears out during excavation.
            from .resource_goals import prepare_pick
            self.phase("prepare", view)
            prepare_pick(self.session, self.bridge)
            view = self.read("ores")
            _pick(view)
        stair = mining.current_route(self.session, view)
        self.protect(stair)
        ahead, explored = None, False
        for _ in range(_LIMIT):
            self.session.check()
            if time.monotonic() + 25 >= self.session.deadline:
                raise Fault("Diamond search paused. Say continue my task when you're ready")
            _pick(view)
            if "air" not in view["items"]:
                raise Fault("Free inventory space for diamonds and mined blocks")
            self.phase("search", view)
            loose = [d for d in view["drops"] if d["id"] == "diamond"
                     and math.dist(_point(d), _point(view)) <= 5]
            if loose and not ahead:
                found = self.collect(view, _inventory(view)["diamond"], _point(loose[0]))
            else:
                ore = self.scan(view, ahead)
                found = self.extract(ore, stair if ahead else None) if ore else None
            if not found and not explored and not stair and view["y"] <= 16:
                explored = True
                found = self.explore(self.read("terrain"))
            if found:
                if self.complete(found):
                    return
                ahead = None
                view = self.read("ores")
                continue

            # Preserve the initial bearing before choosing the first dig.
            if not stair:
                self.route.rotate(first["yaw"], first["pitch"])
            self.phase("descend" if view["y"] > _TARGET else "tunnel", view)
            landing = next(mining.travel(self.session, self.route, _TARGET, limit=1), None)
            if landing is None:
                raise Fault("No safe progress toward diamonds")
            self.route.landed(landing)
            ahead = landing.get("oreAhead")
            if not ahead and mining._feet(landing) == mining._feet(view):
                raise Fault("Stopped because the tunnel isn't advancing")
            stair = mining.current_route(self.session, landing)
            self.protect(stair)
            view = self.read("ores")
            if self.complete(view):
                return
        raise Fault("Search limit reached. Your progress is saved")


def run(session, bridge, count=1):
    if type(count) is not int or not 1 <= count <= 8:
        raise Fault("Choose one to eight diamonds")
    session.check()
    _Search(session, bridge, count).search()
