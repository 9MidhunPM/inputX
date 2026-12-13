"""Remember one safe standing block per private save and dimension."""
from collections import Counter
from dataclasses import dataclass
import json
import math
import os
import re
import tempfile

from .desktop import Fault
from .profile import ROOT
from .terrain import _Grid, StartBlocked, plan
from .travel import _at, _clear_start, _move, _safe


HOMES = ROOT / ".local" / "homes"


def _identity(view):
    save = view.get("save")
    dimension = view.get("signals", {}).get("dimension")
    if (not isinstance(save, str) or not re.fullmatch("[a-f0-9]{64}", save)
            or not isinstance(dimension, str) or not re.fullmatch("[a-z0-9_]{1,64}", dimension)
            or type(view.get("world")) is not int):
        raise Fault("I need the updated InputX companion to identify this world")
    return save, dimension, view["world"]


def _point(x, y, z):
    if any(type(v) not in (int, float) or not abs(v) <= limit
           for v, limit in ((x, 30_000_000), (y, 4096), (z, 30_000_000))):
        raise Fault("Invalid home coordinates")
    return math.floor(x)+.5, y, math.floor(z)+.5


def observe(memory, view):
    """Keep only recent, grounded steps. A trail suggests a detour, never clearance."""
    if memory is None or not view.get("save") or not view.get("grounded"):
        return
    try:
        _safe(view)
        key = _identity(view)
        point = _point(*_at(view))
    except (Fault, KeyError, TypeError):
        return
    if getattr(memory, "trail_key", None) != key:
        memory.trail_key, memory.trail = key, []
    trail = memory.trail
    if trail and math.dist(trail[-1], point) > 8:
        trail.clear()
    if trail and math.dist(trail[-1], point) < 1.5 and abs(trail[-1][1]-point[1]) < .5:
        return
    if point in trail:
        del trail[trail.index(point)+1:]
    else:
        trail.append(point)
        del trail[:-256]


def _file(key):
    # The live world counter is process-local. The other two fields survive a restart.
    return HOMES / f"{key[0]}-{key[1]}.json"


def _load(key):
    try:
        with _file(key).open("rb") as f:
            data = json.loads(f.read(512))
        if (data["save"] != key[0] or data["dimension"] != key[1]
                or not isinstance(data["home"], list) or len(data["home"]) != 3):
            raise ValueError
        return _point(*data["home"])
    except FileNotFoundError as exc:
        raise Fault("Say “mark home” in this world and dimension first") from exc
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise Fault("I couldn't verify the saved home. Mark it again") from exc


def saved(key):
    try:
        return _load(key)
    except Fault as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            return None
        raise


@dataclass(frozen=True)
class MarkerReview:
    """A picture confirmation refers to one marker in one live world."""
    key: tuple
    tick: int
    destination: tuple | None
    standing: tuple

    def check(self, view, destination, *, marking=False):
        if (_identity(view) != self.key or view["tick"] <= self.tick
                or self.destination != destination
                or marking and self.standing != _point(*_at(view))):
            raise Fault("The home marker or your position changed. Open Actions to check again.")


def mark(session, bridge):
    session.progress("Checking where you're standing", "Checking")
    first = bridge.read("terrain")
    key = _identity(first)
    _safe(first)
    view = bridge.read("terrain")
    _safe(view)
    if (_identity(view) != key or view["tick"] <= first["tick"]
            or not first["grounded"] or not view["grounded"]
            or math.dist(_at(view), _at(first)) > .04):
        raise Fault("Stand still on clear ground to mark home")
    x, y, z = _point(*_at(view))
    # Require the block's center to be reachable from the actual foot position.
    plan(view, x, z, .3, target_y=y)
    session.check()
    review = getattr(session, "home_review", None)
    if isinstance(review, MarkerReview):
        review.check(view, saved(key), marking=True)
    try:
        HOMES.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=HOMES, prefix=".home-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(dict(save=key[0], dimension=key[1], home=[x,y,z]), f, allow_nan=False)
            os.replace(name, _file(key))
        finally:
            if os.path.exists(name):
                os.unlink(name)
    except OSError as exc:
        raise Fault("I couldn't save this home locally") from exc
    session.memory.trail_key, session.memory.trail = key, [(x,y,z)]
    session.report("Home saved here in this world")


def _route(view, goal, trail):
    x, y, z = goal
    here = _at(view)
    # Prefer a direct route in the observed map. At a wall, a recent
    # breadcrumb may lead back around its far end, even away from home.
    local = max(abs(x-here[0]), abs(z-here[2])) < 10 and abs(y-here[1]) < 4
    if local:
        floor = _Grid(view).floor.get((math.floor(x), math.floor(z)))
        if floor is None or abs(y-floor) > .6:
            raise Fault("The ground at home changed or is blocked")
        try:
            return plan(view, x, z, .35, target_y=y)
        except StartBlocked:
            raise
        except Fault:
            if not trail:
                raise
    for i, point in enumerate(trail):
        distance = math.dist(point, here)
        if distance < .85:
            del trail[i:]
            break
        if distance > 9 or abs(point[1]-here[1]) >= 4:
            continue
        try:
            route = plan(view, point[0], point[2], .35, target_y=point[1])
        except StartBlocked:
            raise
        except Fault:
            continue
        if route:
            return route
    return plan(view, x, z, .35, target_y=y)


def go_home(session, bridge):
    session.progress("Checking the route home", "Planning")
    view = bridge.read("terrain")
    key = _identity(view)
    _safe(view)
    goal = _load(key)
    review = getattr(session, "home_review", None)
    if isinstance(review, MarkerReview):
        review.check(view, goal)
    walk_to_marker(session, bridge, view, goal)


def walk_to_marker(session, bridge, view, goal, *, label="Home"):
    """Follow a checked route to a standing point without writing a home file."""
    key, tick = _identity(view), view["tick"]
    _safe(view)
    # Never follow new observations of our own return trip in reverse.
    trail = []
    if getattr(session.memory, "trail_key", None) == key and session.memory.trail:
        saved = session.memory.trail
        if math.dist(saved[0], goal) < 1 and math.dist(saved[-1], _at(view)) <= 3:
            trail = saved.copy()

    def sample():
        nonlocal tick
        current = bridge.read("terrain")
        if _identity(current) != key or current["tick"] <= tick:
            raise Fault("The world changed or the route home expired")
        tick = current["tick"]
        _safe(current)
        return current

    seen = Counter()
    for _ in range(64):
        session.check()
        try:
            route = _route(view, goal, trail)
        except StartBlocked:
            view = _clear_start(session, view, sample)
            route = _route(view, goal, trail)
        if not route:
            # Confirm that we stopped on the marker. Crossing it during
            # a skid or a manual walk is not a completed trip home.
            final = sample()
            if math.dist(_at(final), _at(view)) > .04 or not final["grounded"]:
                raise Fault("You're still moving. Stop on the home marker and try again.")
            if math.dist(goal, _at(final)) > .55 or _route(final, goal, []):
                raise Fault("The ground at home changed")
            session.memory.trail_key, session.memory.trail = key, [goal]
            session.report("You're home" if label == "Home" else f"Back at the {label.lower()}")
            return
        seg = route[0]
        visit = (tuple(round(v*4) for v in _at(view)), seg)
        seen[visit] += 1
        if seen[visit] >= 3:
            raise Fault("I couldn't make progress toward home")
        distance = math.dist(goal, _at(view))
        stage = {"jump":"Jumping up", "drop":"Going down", "step":"Stepping", "walk":"Walking"}
        if hasattr(session, "waypoint"):
            session.waypoint(*goal)
        session.progress(f"{label}   ·   {distance:.1f} blocks away", stage[seg.kind])
        start = _at(view)

        def onward(current):
            # Renew only a clear straight run. Settle before _move's own deadline.
            if math.dist(_at(current), start) > 25:
                return []
            return _route(current, goal, trail)

        view = _move(session, bridge, sample, view, seg, onward, path=route)
    raise Fault("Reached the walking limit. Say “take me home” to continue")
