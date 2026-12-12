"""Dig reversible, two-block landings and retrace the exact walked stairs."""
from dataclasses import dataclass, replace
import json
import math
import os
import tempfile

from .blocks import _inventory
from .desktop import Fault
from .home import _identity
from .profile import ROOT
from .terrain import _Grid, Segment
from .travel import _move, _safe


_DIRT = {"dirt", "rooted_dirt", "grass_block", "podzol", "coarse_dirt"}
_ROCK = {"stone", "granite", "andesite", "diorite"}
_GRASS = {"short_grass", "tall_grass", "leaf_litter", "fern", "large_fern", "short_dry_grass", "tall_dry_grass"}
_PICKS = ("stone_pickaxe", "wooden_pickaxe")
_MAX_DEPTH = 8
_MINES = ROOT / ".local" / "mines"
_DIRECTIONS = {(1,0),(-1,0),(0,1),(0,-1)}


@dataclass
class Staircase:
    world: int
    path: list[tuple[int, int, int]]
    direction: tuple[int, int] | None = None
    save: str | None = None


def _record(view):
    # Older observations have no persistence. An empty key from a current
    # companion means it couldn't identify the save, so never descend.
    if "save" not in view and "survivalVersion" not in view:
        return None
    save, dimension, _ = _identity(view)
    return _MINES / f"{save}-{dimension}.json"


def _save(view, stair):
    """Keep an exit available after disarm. Never save or resume a pending action."""
    path = _record(view)
    if view.get("save") != stair.save:
        raise Fault("The saved world changed during mining")
    if path is None:
        return
    try:
        _MINES.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=_MINES, prefix=".stair-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump([*stair.path[0], *stair.direction, len(stair.path)//2], f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, path)
        finally:
            if os.path.exists(name):
                os.unlink(name)
    except OSError as error:
        raise Fault("I couldn't save the way back up. Stopped before descending") from error


def _restore(view):
    record = _record(view)
    if record is None:
        return None
    try:
        with record.open("rb") as f:
            values = json.loads(f.read(256))
        if not isinstance(values, list) or not all(type(n) is int for n in values):
            raise ValueError
        x,y,z,dx,dz,depth = values
        if (not 0 <= depth <= _MAX_DEPTH or (dx,dz) not in _DIRECTIONS
                or max(abs(x),abs(z)) > 30_000_000 or abs(y)>4096):
            raise ValueError
        path = [(x+i*dx,y-(i+1)//2,z+i*dz) for i in range(2*depth+1)]
        if _feet(view) in path:
            return Staircase(view["world"], path, (dx,dz), view["save"])
    except FileNotFoundError:
        return None
    except (ValueError, OSError) as error:
        raise Fault("I couldn't verify the recorded staircase") from error


def _feet(view):
    return math.floor(view["x"]), round(view["y"]), math.floor(view["z"])


def _check(view, stair):
    _safe(view)
    if (view["world"] != stair.world or view.get("save") != stair.save
            or view["signals"]["dimension"] != "overworld"
            or not view["grounded"] or abs(view["y"] - round(view["y"])) > .02):
        raise Fault("I need stable, dry ground in the same Overworld")
    if _feet(view) not in stair.path:
        raise Fault("Stand on the recorded steps before continuing")


def _centered(view, limit=.12):
    x, _, z = _feet(view)
    return math.hypot(view["x"]-x-.5, view["z"]-z-.5) <= limit


def _terrain(bridge, stair):
    view = bridge.read("terrain")
    _safe(view)
    if view["world"] != stair.world or view.get("save") != stair.save:
        raise Fault("The world changed during mining")
    return view


def _center(session, bridge, stair):
    """A takeoff or cut at the edge of a tile can undermine the player."""
    for attempt in range(4):
        view = _terrain(bridge, stair)
        _check(view, stair)
        if _centered(view):
            return view
        if attempt == 3:
            raise Fault("I couldn't center on the step")
        x,y,z = _feet(view)
        _move(session, bridge, lambda: _terrain(bridge, stair), view,
              Segment(x+.5,z+.5,y,"walk"))


def _cross(session, bridge, stair, goal):
    view = _center(session, bridge, stair)
    x,y,z = _feet(view)
    a,b,c = goal
    grid = _Grid(view)
    kind = grid.edge((x,z), (a,c))
    if (abs(a-x) + abs(c-z) != 1 or grid.floor.get((a,c)) != b or not kind
            or not grid.edge((a,c), (x,z))):
        raise Fault("The steps are blocked or the landing changed")
    session.waypoint(a+.5,b,c+.5)
    depth = stair.path[0][1] - y
    if stair.path.index(goal) < stair.path.index((x,y,z)):
        session.progress(f"Back to the surface   ·   {depth} blocks below", "Climbing")
    else:
        session.progress("Stepping down and picking up drops", "Going down")
    end = _move(session, bridge, lambda: _terrain(bridge, stair), view,
                Segment(a+.5,c+.5,b,kind))
    _check(end, stair)
    if _feet(end) != goal:
        raise Fault("I couldn't verify the next stair")
    return end


def _next_cut(view, stair):
    """Accept only the next opening in the selected direction."""
    _check(view, stair)
    if _feet(view) != stair.path[-1] or not _centered(view):
        raise Fault("Stay on the last step while digging")
    x,y,z = stair.path[-1]
    dx,dz = stair.direction
    option = next((o for o in view["quarry"] if (o["dx"],o["dz"]) == (dx,dz)), None)
    if option is None:
        raise Fault("No safe room for the next step. Say get back to the surface")
    for distance, field in ((1,"near"), (2,"far")):
        dy = option[field]
        if type(dy) is not int or dy not in range(-1,4):
            raise Fault("I couldn't check the next landing")
        if dy != 3:
            return x+distance*dx, y+dy, z+distance*dz
    return None


def _choose(view, terrain):
    grid = _Grid(terrain)
    x,y,z = _feet(view)
    if (grid.floor.get((x,z)) != y or grid.ceiling[(x,z)] < y+3.08
            or terrain["terrain"][z-grid.z0][x-grid.x0] != "."):
        raise Fault("Start on a full block outside with clear space above")
    choices = []
    for option in view["quarry"]:
        dx,dz = option["dx"],option["dz"]
        if (dx,dz) not in _DIRECTIONS:
            continue
        # Require clear ground on the far side of the return jump as well.
        back = x-dx,z-dz
        if grid.floor.get(back) != y or grid.ceiling[back] < y+3.08 or back in grid.stairs:
            continue
        if option["entry"] is not True:
            continue
        error = abs((math.degrees(math.atan2(-dx,dz))-view["yaw"]+180)%360-180)
        choices.append((error,(dx,dz)))
    if not choices:
        raise Fault("Stand on level ground with two clear blocks in front and one behind")
    return min(choices)[1]


def _cut(session, bridge, stair, target):
    x,y,z = target
    # At the front edge of the takeoff strip the center ray to the top
    # block can graze the one below. Aim higher on that face.
    bridge.face(x+.5, y+(.7 if y == stair.path[-1][1]+2 else .5), z+.5)
    view = bridge.read("block")
    _check(view, stair)
    hit = view["hit"]
    # A center ray passes straight over a thin patch of leaf litter. Look
    # down at its footprint, then require the exact same selected cell.
    if (not hit or (hit["x"],hit["y"],hit["z"]) != target) and y >= stair.path[-1][1]:
        for u, v in ((.5,.5),(.25,.25),(.75,.75),(.25,.75),(.75,.25)):
            bridge.face(x+u, y+.025, z+v)
            view = bridge.read("block")
            _check(view, stair)
            hit = view["hit"]
            if hit and (hit["x"],hit["y"],hit["z"]) == target:
                break
    if (not hit or (hit["x"],hit["y"],hit["z"]) != target
            or not view["safeBreak"] or hit["id"] not in _DIRT | _ROCK | _GRASS):
        raise Fault("I can't safely remove that block. " +
                    ("The route back is recorded" if len(stair.path) > 1 else "Still at the surface"))
    stone = hit["id"] in _ROCK
    if stone and view["items"][view["selected"]] not in _PICKS:
        pick = next((p for p in _PICKS if p in view["items"]), None)
        if not pick:
            raise Fault("Make a wooden or stone pickaxe to continue")
        bridge.equip(pick)
    elif not stone and view["items"][view["selected"]] in _PICKS and "air" in view["items"][:9]:
        # Save the pickaxe for rock. Dirt can be cleared by hand.
        bridge.select(view["items"][:9].index("air"))
    # Re-evaluate the support and neighboring blocks after aiming or equipping.
    if _next_cut(bridge.read("quarry"), stair) != target:
        raise Fault("The block changed while aiming")
    current = bridge.read("block")
    _check(current, stair)
    if (not current["safeBreak"] or current["hit"] != hit or not _centered(current)
            or _feet(current) != stair.path[-1] or current["tick"] <= view["tick"]
            or stone and current["items"][current["selected"]] not in _PICKS):
        raise Fault("Mining stopped because the block or tool changed")
    session.check()
    bridge.break_block(hit)
    if bridge.inspect(*target) != "air":
        raise Fault("I couldn't confirm that the block broke")
    return hit["id"] == "stone"


def _landing(view, start, direction):
    """Check both cells and the return jump, including on a resumed descent."""
    x, y, z = start
    dx, dz = direction
    grid = _Grid(view)
    first, last = (x+dx, z+dz), (x+2*dx, z+2*dz)
    if (grid.floor.get((x,z)) != y or grid.floor.get(first) != y-1 or grid.floor.get(last) != y-1
            or grid.edge((x,z), first) != "drop" or grid.edge(first, (x,z)) != "jump"
            or grid.edge(first, last) != "walk"):
        raise Fault("I couldn't confirm a safe landing and a way back up")
    return [(a,y-1,c) for a,c in (first,last)]


def _descend(session, bridge, stair, count):
    view = _center(session, bridge, stair)
    x,y,z = stair.path[-1]
    if _feet(view) != (x,y,z):
        raise Fault("Return to the last step before digging farther")
    stone = 0
    for cuts in range(9):
        view = bridge.read("quarry")
        target = _next_cut(view, stair)
        if target is None:
            break
        if cuts >= 8:
            raise Fault("The opening isn't getting clearer")
        held = _inventory(view)["cobblestone"]
        depth = stair.path[0][1] - y + 1
        title = f"Step {depth} below the surface"
        if count:
            title += f"   ·   {held}/{count} cobblestone"
        session.waypoint(*(n+.5 for n in target))
        session.progress(title, "Mining")
        stone += _cut(session, bridge, stair, target)
    terrain = _terrain(bridge, stair)
    _check(terrain, stair)
    if _feet(terrain) != stair.path[-1]:
        raise Fault("The starting step changed before descent")
    cells = _landing(terrain, stair.path[-1], stair.direction)
    # Keep the old route in memory until the new record replaces it on disk.
    candidate = replace(stair, path=stair.path + cells)
    _save(terrain, candidate)
    stair.path = candidate.path
    _cross(session, bridge, stair, stair.path[-2])
    view = _cross(session, bridge, stair, stair.path[-1])
    return view, stone


def mine(session, bridge, count=None):
    """One shallow dig or a bounded request for an inventory minimum."""
    if count is not None and (type(count) is not int or not 1 <= count <= 16):
        raise Fault("Choose between 1 and 16 cobblestone")
    state = bridge.read("terrain")
    inventory = _inventory(state)
    if count and inventory["cobblestone"] >= count:
        session.report(f'You already have {inventory["cobblestone"]} cobblestone')
        return
    if not any(inventory[p] for p in _PICKS):
        raise Fault("Craft a wooden or stone pickaxe first")
    if "air" not in state["items"]:
        raise Fault("Free space in your inventory for the drops")
    stair = getattr(session.memory, "mine", None) or _restore(state)
    if stair is None:
        stair = Staircase(state["world"], [_feet(state)], save=state.get("save"))
        _check(state, stair)
        state = _center(session, bridge, stair)
        options = bridge.read("quarry")
        _check(options, stair)
        stair.direction = _choose(options, state)
        # An interrupted first opening no longer counts as level ground.
        # Remember its starting point before changing the first block.
        _save(state, stair)
    session.memory.mine = stair
    _check(state, stair)
    here = _feet(state)
    first_depth = stair.path[0][1] - here[1]
    # A stop may occur between saving the completed landing and either move.
    # Only a new mining request can cross it. Don't repeat the previous cuts.
    resuming = here != stair.path[-1]
    if resuming:
        if here not in stair.path[-3:-1]:
            raise Fault("Return to the last step before digging farther")
        _landing(state, stair.path[-3], stair.direction)
        if here == stair.path[-3]:
            _cross(session, bridge, stair, stair.path[-2])
        state = _cross(session, bridge, stair, stair.path[-1])
    depth = stair.path[0][1] - stair.path[-1][1]
    previous = _inventory(state)["cobblestone"]
    if count and previous >= count:
        session.report(f"Collected cobblestone   ·   {previous} in inventory")
        return
    if not count and depth == _MAX_DEPTH and resuming:
        session.report(f"Reached {depth} blocks below the surface   ·   Say get back to the surface")
        return
    missed = 0
    for _ in range(_MAX_DEPTH - depth):
        state, stone = _descend(session, bridge, stair, count)
        depth = stair.path[0][1] - stair.path[-1][1]
        total = _inventory(state)["cobblestone"]
        if not count and (stone or depth - first_depth >= 2):
            session.report(f"Reached {depth} blocks below the surface   ·   Say get back to the surface")
            return
        if count and total >= count:
            session.report(f"Collected cobblestone   ·   {total} in inventory")
            return
        missed = missed + stone if total == previous else 0
        if missed >= 3:
            raise Fault("I couldn't collect the stone drops. Check the pickaxe and inventory")
        previous = total
    raise Fault(f"Reached the shallow digging limit   ·   {previous} cobblestone in inventory")


def surface(session, bridge):
    view = bridge.read("terrain")
    stair = getattr(session.memory, "mine", None) or _restore(view)
    if not stair:
        raise Fault("I couldn't find a recorded staircase here")
    _check(view, stair)
    index = stair.path.index(_feet(view))
    for target in reversed(stair.path[:index]):
        view = _cross(session, bridge, stair, target)
    if _feet(view) != stair.path[0]:
        raise Fault("I couldn't confirm the surface")
    session.memory.mine = None
    if view.get("save"):
        _record(view).unlink(missing_ok=True)
    session.report("Back at the surface")
