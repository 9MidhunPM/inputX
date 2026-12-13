"""Dig reversible, two-block landings and retrace the exact walked stairs."""
from dataclasses import dataclass, replace
import json
import math
import os
import tempfile

from . import dig_route
from .blocks import SOIL, _inventory, block_refusal
from .desktop import Fault
from .home import _identity
from .profile import ROOT
from .terrain import _Grid, Segment, validate
from .travel import _move, _safe


_DIRT = SOIL
_ROCK = {"stone", "granite", "andesite", "diorite", "deepslate", "tuff", "calcite"}
_ORES = {prefix + mineral + "_ore" for prefix in ("", "deepslate_")
         for mineral in ("coal", "copper", "iron", "lapis", "redstone", "gold", "emerald", "diamond")}
_DIAMONDS = {"diamond_ore", "deepslate_diamond_ore"}
_GRASS = {"short_grass", "tall_grass", "leaf_litter", "fern", "large_fern", "short_dry_grass", "tall_dry_grass", "snow"}
_PICKS = tuple(f"{material}_pickaxe" for material in
               ("stone", "wooden", "copper", "iron", "diamond", "netherite", "golden"))
_MAX_DEPTH = 8
_MIN_Y = -54
_MAX_STEPS = 384
_MAX_TUNNEL = 64
_BATCH = 4
_STRONG = {"iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe"}
_MINES = ROOT / ".local" / "mines"


@dataclass
class Staircase:
    world: int
    path: list[tuple[int, int, int]]
    direction: tuple[int, int] | None = None
    save: str | None = None
    detours: int = 0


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
                json.dump(dig_route.encode(stair), f)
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
            raw = f.read(dig_route.MAX_BYTES+1)
        if len(raw) > dig_route.MAX_BYTES:
            raise ValueError
        path, direction, detours = dig_route.decode(json.loads(raw), _MAX_STEPS, _MAX_TUNNEL)
        # A side pickup or an interrupted move can leave the player off the
        # path. Keep a completed exit so _start cannot replace it after rearm.
        if len(path) > 1 or _feet(view) in path:
            return Staircase(view["world"], path, direction, view["save"], detours)
    except FileNotFoundError:
        return None
    except (ValueError, OSError, RecursionError) as error:
        raise Fault("I couldn't verify the recorded staircase") from error


def _feet(view):
    return math.floor(view["x"]), round(view["y"]), math.floor(view["z"])


def _check(view, stair):
    _safe(view)
    if (view["world"] != stair.world or view.get("save") != stair.save
            or view["signals"]["dimension"] != "overworld"
            or not view["grounded"] or abs(view["y"] - round(view["y"])) > .02):
        raise Fault("I need stable, dry ground in the same Overworld")
    here = _feet(view)
    if here not in stair.path:
        x,y,z = min(stair.path, key=lambda p: math.dist(here,p))
        raise Fault(f"Rejoin the saved steps near X {x} Y {y} Z {z} and say get back to the surface")


def _centered(view, limit=.12):
    x, _, z = _feet(view)
    return math.hypot(view["x"]-x-.5, view["z"]-z-.5) <= limit


def _terrain(bridge, stair):
    view = bridge.read("terrain")
    _safe(view)
    if view["world"] != stair.world or view.get("save") != stair.save:
        raise Fault("The world changed during mining")
    return view


def _tap_to_center(session, bridge, stair, view, target):
    """Use a single short tap when waiting for a movement sample would overshoot."""
    x, _, z = _feet(view)
    if (x,z) in _Grid(view).ice or not validate(view, view, target):
        raise Fault("The edge of the step changed")
    yaw = math.degrees(math.atan2(view["x"]-target.x, target.z-view["z"]))
    bridge.rotate(yaw, max(-12., min(16., view["pitch"])))
    before = _terrain(bridge, stair)
    _check(before, stair)
    if ((x,z) in _Grid(before).ice or not validate(before, view, target) or before["tick"] <= view["tick"]
            or abs((before["yaw"]-yaw+180)%360-180) > .8
            or math.hypot(before["x"]-view["x"], before["z"]-view["z"]) > .04):
        raise Fault("Hold still while I line up on the step")
    if _centered(before):
        return
    # One walking tick and its inertia cover about .21 blocks. Release
    # independently of rendering latency, then wait for movement to settle.
    session.press(session.profile.keys["forward"], .042, travel=True)
    current = before
    for _ in range(14):
        previous, current = current, _terrain(bridge, stair)
        _check(current, stair)
        if (not 1 <= current["tick"]-previous["tick"] <= 3 or not validate(current, before, target)
                or abs((current["yaw"]-yaw+180)%360-180) > 1.25):
            raise Fault("The landing changed during the adjustment")
        if (current["tick"]-before["tick"] >= 2
                and math.hypot(current["x"]-previous["x"], current["z"]-previous["z"]) < .009):
            return
    raise Fault("I couldn't verify that movement stopped")


def _center(session, bridge, stair):
    """A takeoff or cut at the edge of a tile can undermine the player."""
    start = None
    for attempt in range(6):
        view = _terrain(bridge, stair)
        _check(view, stair)
        if start is not None and _feet(view) != start:
            raise Fault("I left the step while centering")
        start = _feet(view)
        if _centered(view):
            return view
        if attempt == 5:
            raise Fault("I couldn't center on the step")
        x,y,z = _feet(view)
        target = Segment(x+.5,z+.5,y,"walk")
        distance = math.hypot(view["x"]-target.x,view["z"]-target.z)
        if distance <= .40 and (attempt or distance < .16):
            _tap_to_center(session, bridge, stair, view, target)
            continue
        end = _move(session, bridge, lambda: _terrain(bridge, stair), view, target)
        if math.dist((end["x"],end["z"]), (view["x"],view["z"])) < .01:
            raise Fault("The path to the center of the step is blocked")


def _cross(session, bridge, stair, goal, *, rerouting=False):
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
    if rerouting:
        session.progress("Dead end   ·   Checking another passage", "Retracing steps")
    elif stair.path.index(goal) < stair.path.index((x,y,z)):
        session.progress(f"Back to the surface   ·   {depth} blocks below", "Climbing")
    elif y == b:
        session.progress(f"Crossing the landing   ·   Y {y}", "Mining")
    else:
        session.progress("Stepping down and picking up drops", "Going down")
    end = _move(session, bridge, lambda: _terrain(bridge, stair), view,
                Segment(a+.5,c+.5,b,kind))
    _check(end, stair)
    if _feet(end) != goal:
        raise Fault("I couldn't verify the next stair")
    return end


def _next_cut(view, stair, level=False):
    """Accept only the next opening in the selected direction."""
    _check(view, stair)
    if _feet(view) != stair.path[-1] or not _centered(view):
        raise Fault("Stay on the last step while digging")
    x,y,z = stair.path[-1]
    dx,dz = stair.direction
    options = dig_route.options(view, level)
    option = next((o for o in options if (o["dx"],o["dz"]) == (dx,dz)), None)
    if option is None:
        raise Fault("The opening changed while I was aiming. Stopped before breaking the block.")
    for distance, field in ((1,"near"), (2,"far")):
        dy = option[field]
        if type(dy) is not int or dy not in range(0 if level else -1,4):
            raise Fault("I couldn't check the next landing")
        if dy != 3:
            return x+distance*dx, y+dy, z+distance*dz
    return None


def _choose(view, terrain, level=False):
    entrance = Staircase(view["world"], [_feet(view)])
    return dig_route.choose_heading(terrain, view, entrance, level).direction


def _reserve(view):
    """Reserve two uses of a single pick that will actually drop diamonds."""
    remaining = view.get("remaining", ())
    silk = view.get("silkTouch", ())
    if len(remaining) != 36 or len(silk) != 36:
        raise Fault("I couldn't check the pickaxes for a diamond search")
    spare = [i for i, item in enumerate(view["items"])
             if item in _STRONG and not silk[i] and remaining[i] >= 2]
    if not spare:
        raise Fault("Bring an iron or better pickaxe with two uses left and no Silk Touch")
    return min(spare, key=remaining.__getitem__)


def _tool(view, material, diamonds, *, cobble=False):
    held = view["selected"]
    items = view["items"]
    uses = view.get("remaining")
    reserve = _reserve(view) if diamonds else None
    if material not in _ROCK | _ORES:
        if items[held] not in _PICKS:
            return held
        if "air" in items[:9]:
            return items[:9].index("air")
        if held == reserve and uses[held] <= 2:
            raise Fault("Free a hotbar slot to protect the last pickaxe")
        return held
    choices = []
    for i,item in enumerate(items):
        if item not in _PICKS or uses and uses[i] <= (2 if i == reserve else 0):
            continue
        if cobble and material == "stone" and view.get("silkTouch") and view["silkTouch"][i]:
            continue  # Silk Touch drops stone instead of cobblestone.
        if material in _ORES:
            # The companion confirms the actual harvest tier after equipping.
            if material.endswith(("gold_ore","emerald_ore","redstone_ore","diamond_ore")):
                if item not in _STRONG:
                    continue
            elif not material.endswith("coal_ore") and item in {"wooden_pickaxe","golden_pickaxe"}:
                continue
        choices.append((diamonds and item in _STRONG, i != held, _PICKS.index(item), i))
    if not choices:
        if cobble and material == "stone":
            raise Fault("I need a usable pickaxe without Silk Touch to collect cobblestone")
        raise Fault("Reached rock. Bring a suitable pickaxe to dig farther or say get back to the surface")
    return min(choices)[-1]


def _cut(session, bridge, stair, target, *, level=False, diamonds=False, cobble=False):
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
    if not hit or (hit["x"],hit["y"],hit["z"]) != target:
        raise Fault("I can't safely remove that block. The crosshair missed the next step.")
    if view["safeBreak"] is not True:
        raise Fault(block_refusal(view))
    if hit["id"] not in _DIRT | _ROCK | _GRASS | _ORES:
        material = hit["id"].replace("_", " ")
        raise Fault(f"I can't safely remove {material} while digging stairs. Clear it first.")
    if hit["id"] in _DIAMONDS:
        if diamonds:
            return None  # Let the visible-ore controller verify the drop.
        raise Fault("Diamond ore ahead. Say collect diamonds to mine it")
    slot = _tool(view, hit["id"], diamonds, cobble=cobble)
    selected = view["items"][slot]
    if slot != view["selected"]:
        if slot < 9:
            bridge.select(slot)
        else:
            bridge.equip(selected, src=slot)
    # Re-evaluate the support and neighboring blocks after aiming or equipping.
    if _next_cut(bridge.read("quarry"), stair, level) != target:
        raise Fault("The block changed while aiming")
    current = bridge.read("block")
    _check(current, stair)
    if current["hit"] == hit and current["safeBreak"] is not True:
        raise Fault(block_refusal(current))
    if (current["hit"] != hit or not _centered(current)
            or _feet(current) != stair.path[-1] or current["tick"] <= view["tick"]
            or current["items"][current["selected"]] != selected
            or _tool(current, hit["id"], diamonds, cobble=cobble) != current["selected"]
            or hit["id"] in _ORES and current.get("canHarvest") is not True):
        raise Fault("Mining stopped because the block or tool changed")
    session.check()
    bridge.break_block(hit)
    if bridge.inspect(*target) != "air":
        raise Fault("I couldn't confirm that the block broke")
    return hit["id"] == "stone"


def _landing(view, start, direction, level=False):
    """Check both cells and the return jump, including on a resumed descent."""
    x, y, z = start
    dx, dz = direction
    grid = _Grid(view)
    first, last = (x+dx, z+dz), (x+2*dx, z+2*dz)
    height = y if level else y-1
    if grid.floor.get((x,z)) != y:
        raise Fault("The way back is blocked. Check the floor and headroom on the previous step.")
    if grid.floor.get(first) != height or grid.floor.get(last) != height:
        raise Fault(f"The landing needs two clear spaces with a floor at Y {height} for the way back.")
    if grid.edge((x,z), first) != ("walk" if level else "drop"):
        raise Fault("The first step onto the landing is blocked. Check the edge and headroom.")
    if grid.edge(first, (x,z)) != ("walk" if level else "jump"):
        raise Fault("The way back from this landing is blocked. Check the space above the step.")
    if grid.edge(first, last) != "walk" or grid.edge(last, first) != "walk":
        raise Fault("The landing is blocked between its two spaces. Clear the way back first.")
    return [(a,height,c) for a,c in (first,last)]


def _opening(session, bridge, stair, level, extended, avoided):
    terrain = _center(session, bridge, stair)
    if _feet(terrain) != stair.path[-1]:
        raise Fault("Return to the last step before digging farther")
    session.check()
    view = bridge.read("quarry")
    _check(view, stair)
    if view["tick"] <= terrain["tick"]:
        raise Fault("The ground check is out of date. Try again.")
    if _feet(view) != stair.path[-1] or not _centered(view):
        raise Fault("Stay on the last step while digging")
    leg = dig_route.choose_heading(terrain, view, stair, level, extended=extended, avoid=avoided)
    return terrain, view, leg


def _fork(session, bridge, stair, avoided):
    """Walk back over verified flat pairs. Keep the old exit until a fork is confirmed."""
    remaining = dig_route.MAX_BYPASS - len(avoided)//2
    for pairs in range(1, min(remaining, dig_route.flat_run(stair.path)) + 1):
        cut = len(stair.path) - 2*pairs
        avoided.update((x,z) for x,_,z in stair.path[cut:cut+2])
        for goal in (stair.path[cut], stair.path[cut-1]):
            session.check()
            _cross(session, bridge, stair, goal, rerouting=True)
        branch = replace(stair, path=stair.path[:cut], detours=stair.detours-pairs)
        try:
            terrain, view, leg = _opening(session, bridge, branch, False, True, avoided)
        except dig_route.DeadEnd:
            continue
        branch.direction = leg.direction
        session.check()
        _save(terrain, branch)
        stair.path, stair.detours, stair.direction = branch.path, branch.detours, branch.direction
        return terrain, view, leg
    raise Fault("No open branch along this landing. Say get back to the surface.")


def _descend(session, bridge, stair, count, *, level=False, diamonds=False, continuous=False, progress=""):
    """Choose a new heading only between landings, never during a break."""
    total = 0
    extended = diamonds or continuous
    limit = dig_route.MAX_BYPASS if extended else 2
    avoided = set()
    for attempt in range(limit + 1):
        try:
            terrain, view, leg = _opening(session, bridge, stair, level, extended, avoided)
        except dig_route.DeadEnd:
            if not dig_route.flat_run(stair.path) or attempt >= limit:
                raise
            terrain, view, leg = _fork(session, bridge, stair, avoided)
        detour = leg.level and not level
        if detour and attempt >= limit:
            raise Fault("The side passage is blocked. Say get back to the surface.")
        if leg.direction != stair.direction:
            session.progress("Turning around the obstruction", "Mining")
            _save(terrain, replace(stair, direction=leg.direction))
            stair.direction = leg.direction
        label = "Making room to turn" if detour else progress
        if detour and extended:
            blocks = 2 * (dig_route.flat_run(stair.path) + 1)
            label = f"Looking for a step down at Y {stair.path[-1][1]}   ·   {blocks}/{2*limit} blocks"
        state, stone = _open_pair(session, bridge, stair, count, view, level=leg.level,
                                  detour=detour, diamonds=diamonds, progress=label)
        total += stone
        if not detour or state.get("oreAhead"):
            return state, total


def _open_pair(session, bridge, stair, count, view, *, level, detour, diamonds, progress):
    y = stair.path[-1][1]
    stone = 0
    for cuts in range(9):
        session.check()
        if cuts:
            view = bridge.read("quarry")
        target = _next_cut(view, stair, level)
        if diamonds:
            _reserve(view)
        if target is None:
            break
        if "air" not in view["items"]:
            raise Fault("Free space in your inventory for the drops")
        if cuts >= 8:
            raise Fault("The opening isn't getting clearer")
        held = _inventory(view)["cobblestone"]
        depth = stair.path[0][1] - y + 1
        title = progress or (f"Exploring at Y {y}" if level else f"Step {depth} below the surface")
        if count:
            title += f"   ·   {held}/{count} cobblestone"
        session.waypoint(*(n+.5 for n in target))
        session.progress(title, "Mining")
        result = _cut(session, bridge, stair, target, level=level, diamonds=diamonds, cobble=bool(count))
        if result is None:
            terrain = _terrain(bridge, stair)
            _check(terrain, stair)
            return dict(terrain, oreAhead=target), stone
        stone += result
    terrain = _terrain(bridge, stair)
    _check(terrain, stair)
    if _feet(terrain) != stair.path[-1]:
        raise Fault("The starting step changed before descent")
    cells = _landing(terrain, stair.path[-1], stair.direction, level)
    # Keep the old route in memory until the new record replaces it on disk.
    candidate = replace(stair, path=stair.path + cells, detours=stair.detours + int(detour))
    _save(terrain, candidate)
    stair.path, stair.detours = candidate.path, candidate.detours
    _cross(session, bridge, stair, stair.path[-2])
    view = _cross(session, bridge, stair, stair.path[-1])
    return view, stone


def current_route(session, view):
    """Preserve the recorded exit and only continue from a verified step."""
    stair = getattr(session.memory, "mine", None) or _restore(view)
    if stair is not None:
        _check(view, stair)
        session.memory.mine = stair
    return stair


def _return_to_end(session, bridge, state, stair):
    """Recheck recorded pairs in order, including a partially crossed turn."""
    index = stair.path.index(_feet(state))
    while index < len(stair.path)-1:
        session.check()
        src = index - index % 2
        start, first, last = stair.path[src:src+3]
        direction = dig_route.heading(start, first)
        _landing(state, start, direction, start[1] == last[1])
        if index == src:
            _cross(session, bridge, stair, first)
        state = _cross(session, bridge, stair, last)
        index = src+2
    return state


def _entrance(session, bridge, state, level):
    """Try one nearby, dry starting tile when the first opening is blocked."""
    stair = Staircase(state["world"], [_feet(state)], save=state.get("save"))
    _check(state, stair)
    bearing = state["yaw"]
    for attempt in range(2):
        state = _center(session, bridge, stair)
        options = bridge.read("quarry")
        _check(options, stair)
        if _feet(options) != stair.path[-1] or not _centered(options):
            raise Fault("The starting spot changed while checking the ground")
        try:
            stair.direction = _choose(dict(options, yaw=bearing), state, level)
            return stair, state
        except dig_route.BlockedEntrance:
            if attempt or options.get("survival") is False:
                raise
            target = dig_route.nearby_start(state, level)
            if target is None:
                raise
        x, z = target
        y = stair.path[0][1]
        session.waypoint(x+.5,y,z+.5)
        session.progress("Moving to open ground nearby", "Mining")
        view = _move(session, bridge, lambda: _terrain(bridge, stair), state,
                     Segment(x+.5,z+.5,y,"walk"))
        if _feet(view) != (x,y,z):
            raise Fault("The path to the new starting spot changed")
        stair.path = [(x,y,z)]
        _check(view, stair)


def _start(session, bridge, state, *, level=False):
    stair = current_route(session, state)
    if stair is None:
        stair, state = _entrance(session, bridge, state, level)
        # An interrupted first opening no longer counts as level ground.
        # Remember its starting point before changing the first block.
        _save(state, stair)
    session.memory.mine = stair
    _check(state, stair)
    here = _feet(state)
    # A stop may occur between saving the completed landing and either move.
    # Only a new mining request can cross it. Don't repeat the previous cuts.
    resuming = here != stair.path[-1]
    if resuming:
        state = _return_to_end(session, bridge, state, stair)
    return stair, state, resuming


def _depth(stair):
    return stair.path[0][1] - stair.path[-1][1]


def _can_descend(stair):
    if dig_route.tunnels(stair):
        raise Fault("The route already has a level tunnel. Say get back to the surface")
    if stair.path[-1][1] <= _MIN_Y or _depth(stair) >= _MAX_STEPS:
        raise Fault("Reached the lower digging limit. Say get back to the surface")


def travel(session, bridge, target_y=-54, *, limit=4):
    """Yield after each reversible advance, or stop facing exposed diamond ore."""
    if type(target_y) is not int or not _MIN_Y <= target_y <= 319:
        raise Fault("Choose a safe diamond search height")
    if type(limit) is not int or not 1 <= limit <= _BATCH:
        raise Fault("Choose one to four search steps")
    state = bridge.read("terrain")
    if state.get("creative") or "air" not in state["items"] or state["y"] < _MIN_Y:
        raise Fault("Search in Survival above the digging limit with room for drops")
    _reserve(bridge.read("quarry"))
    stair, state, resumed = _start(session, bridge, state, level=state["y"] <= target_y)
    if resumed:
        yield state
    for _ in range(limit-int(resumed)):
        level = stair.path[-1][1] <= target_y
        if not level:
            _can_descend(stair)
        elif dig_route.tunnels(stair) >= _MAX_TUNNEL:
            raise Fault("Reached the tunnel limit. Say get back to the surface")
        state, _ = _descend(session, bridge, stair, None, level=level, diamonds=True)
        yield state
        if state.get("oreAhead"):
            return


def mine(session, bridge, count=None, *, continuous=False, more=False, prepare=None, steps=None):
    """Dig a short stair, continue up to four landings, or meet a cobblestone goal."""
    if type(continuous) is not bool or continuous and count is not None:
        raise Fault("Choose either a staircase or a cobblestone goal")
    if steps is not None and (type(steps) is not int or not 1 <= steps <= _BATCH
                              or continuous or count is not None):
        raise Fault("Choose one to four steps down as a separate request")
    if count is not None and (type(count) is not int or not 1 <= count <= 16):
        raise Fault("Choose between 1 and 16 cobblestone")
    if type(more) is not bool or more and count is None:
        raise Fault("Choose how much more cobblestone to gather")
    state = bridge.read("terrain")
    inventory = _inventory(state)
    initial = inventory["cobblestone"]
    if more:
        count += initial
    if count and inventory["cobblestone"] >= count:
        session.report(f'You already have {inventory["cobblestone"]} cobblestone')
        return
    if state.get("creative"):
        raise Fault("Dig down needs Survival mode. Aim at one block and say mine in Creative")
    if "air" not in state["items"]:
        raise Fault("Free space in your inventory for the drops")
    if count:
        session.progress(f"Need {count-initial} more cobblestone   ·   {initial}/{count}", "Checking tools")
        if not any(inventory[p] for p in _PICKS):
            if prepare is None or state.get("survival") is not True:
                raise Fault("I need a pickaxe. Say “get ready to mine” to make one.")
            key = _identity(state)
            _safe(state)
            if key[1] != "overworld" or not state["grounded"]:
                raise Fault("Stand on dry ground in the Survival Overworld before gathering stone")
            if current_route(session, state) is not None:
                raise Fault("Bring a pickaxe to these steps or say “get back to the surface” first.")
            # Reuse the bounded first-pickaxe task once. No saved goal is
            # replaced, and no excavation begins until a fresh inventory agrees.
            session.check()
            session.progress("Making a wooden pickaxe for cobblestone", "Preparing")
            session.deadline += 90
            prepare()
            session.check()
            ready = bridge.read("terrain")
            if (_identity(ready) != key or ready["tick"] <= state["tick"] or
                    ready.get("survival") is not True or ready.get("creative")):
                raise Fault("The world changed while preparing the pickaxe")
            if not _inventory(ready)["wooden_pickaxe"]:
                raise Fault("I couldn't make a pickaxe. Aim toward a tree with room to place a table.")
            if "air" not in ready["items"]:
                raise Fault("Free space in your inventory for the drops")
            state = ready
            session.state = session.check("next")
        if getattr(bridge, "supports_mining", False) is True:
            _tool(bridge.read("quarry"), "stone", False, cobble=True)
    else:
        session.progress("Digging a staircase down", "Checking ground")
    start_y = _feet(state)[1]
    if steps is not None:
        route = current_route(session, state)
        # Resuming an earlier point can itself descend several levels. Do
        # not cross recorded ground beyond the player's requested depth.
        if route and _feet(state) != route.path[-1]:
            raise Fault("Return to the last landing before asking for an exact number of steps.")
        if start_y-steps < _MIN_Y or route and _depth(route)+steps > _MAX_STEPS:
            raise Fault("That many steps would pass the lower digging limit.")
    stair, state, resuming = _start(session, bridge, state)
    depth = _depth(stair)
    first_depth = stair.path[0][1] - start_y
    if continuous or steps is not None:
        limit = steps or _BATCH
        completed = int(resuming)
        while completed < limit:
            if continuous and completed and (stair.path[-1][1] <= _MIN_Y or _depth(stair) >= _MAX_STEPS):
                break
            _can_descend(stair)
            _descend(session, bridge, stair, None, continuous=True,
                     progress=f"Digging down   ·   {completed+1}/{limit} landings")
            completed += 1
            if steps is not None and stair.path[-1][1] != start_y-completed:
                raise Fault("I couldn't verify the requested depth. Say get back to the surface.")
        session.report(f"Completed {completed}/{limit} landings   ·   Y {stair.path[-1][1]}   ·   Say get back to the surface")
        return
    previous = _inventory(state)["cobblestone"]
    def collected(total):
        session.report(f"Collected {total-initial} cobblestone   ·   {total} in inventory")

    if count and previous >= count:
        collected(previous)
        return
    if not count and depth == _MAX_DEPTH and resuming:
        session.report(f"Reached {depth} blocks below the surface   ·   Say get back to the surface")
        return
    missed = 0
    for _ in range(_MAX_DEPTH - depth):
        _can_descend(stair)
        state, stone = _descend(session, bridge, stair, count)
        depth = stair.path[0][1] - stair.path[-1][1]
        total = _inventory(state)["cobblestone"]
        if not count and (stone or depth - first_depth >= 2):
            session.report(f"Reached {depth} blocks below the surface   ·   Say get back to the surface")
            return
        if count and total >= count:
            collected(total)
            return
        missed = missed + stone if total == previous else 0
        if missed >= 3:
            raise Fault("I couldn't collect the stone drops. Check the pickaxe and inventory")
        previous = total
    raise Fault(f"Reached the shallow digging limit   ·   {previous} cobblestone in inventory. "
                "Say “keep digging down” or “get back to the surface”.")


def surface(session, bridge):
    view = bridge.read("terrain")
    stair = current_route(session, view)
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
