"""Fell one confirmed, reachable trunk and walk to observed item drops."""
import math

from .blocks import _inventory, _point, block_refusal
from .desktop import Fault
from .terrain import _Grid, _swept, StartBlocked, plan
from .travel import _clear_start, _move, _safe, approach
from .tree_goal import _plan_tree


_UNDERGROWTH = {"short_grass", "tall_grass", "short_dry_grass", "tall_dry_grass",
                "leaf_litter", "fern", "large_fern"}


def _log(name):
    return name.endswith("_log") and not name.startswith("stripped_")


def _harvest_limit(session):
    # Only present for the duration of a goal's material step.
    limit = vars(session).get("harvest_limit")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 6):
        raise Fault("Choose between one and six logs")
    return limit


def _room(state, name):
    return any(item == "air" or item == name and count < 64
               for item, count in zip(state["items"], state["counts"]))


class _Gone(Exception):
    """Unwind a movement lease immediately, even if pickup is expected."""


def _fetch(session, bridge, drop, start):
    name = drop["id"]
    previous = _inventory(start)[name]
    if not _room(start, name):
        raise Fault("Make room in the inventory first")

    def observe():
        view = bridge.read("terrain")
        _safe(view)
        item = next((d for d in view["drops"] if d["entity"] == drop["entity"]), None)
        if item is None:
            raise _Gone
        if item["id"] != name or math.dist(_point(item), _point(drop)) > 1.5:
            raise Fault("The item moved too far")
        return view, item

    session.waypoint(*_point(drop))
    session.progress("Picking up " + name.replace("_", " "), "Collecting")
    try:
        for _ in range(10):
            view, item = observe()
            height = item["y"]
            # A single log can land on the stump under the next log.
            # Collect it from beside the stump, without climbing into it.
            if (_log(name) and .6 < height-view["y"] <= 1.1
                    and (math.floor(item["x"]),math.floor(item["z"])) not in _Grid(view).floor):
                height = view["y"]
            try:
                path = plan(view, item["x"], item["z"], 1.05, target_y=height)
            except StartBlocked:
                _clear_start(session, view, lambda: observe()[0])
                continue  # The drop may have rolled or entered the inventory.
            if not path:
                break
            _move(session, bridge, lambda: observe()[0], view, path[0])
        else:
            raise Fault("I couldn't get close enough to pick up the item")
    except _Gone:
        pass
    # Disappearance alone can also mean a despawn, an occlusion or another
    # entity picking up the stack. Require a fresh inventory increase.
    last = bridge.read("drops")
    for _ in range(20):
        view = bridge.read("drops")
        _safe(view)
        if (view["grounded"] and math.dist(_point(last), _point(view)) < .025
                and _inventory(view)[name] > previous):
            return view
        last = view
    raise Fault("I couldn't confirm the pickup in your inventory")


def pickup(session, bridge, items=("wood",), limit=16, *, radius=8, until=None):
    """Collect nearby visible stacks and return the verified inventory gain."""
    wanted = {items} if isinstance(items, str) else set(items)
    if not 1 <= limit <= 32 or not 0 < radius <= 10:
        raise Fault("Pickup is limited to nearby items")

    def matches(name):
        return name in wanted or "wood" in wanted and _log(name)

    def count(state):
        return sum(n for key,n in _inventory(state).items() if matches(key))

    start = view = bridge.read("drops")
    _safe(start)
    if not start["grounded"]:
        raise Fault("Stand still before picking up items")
    before = count(start)
    if until is None and wanted == {"wood"}:
        limit_logs = _harvest_limit(session)
        if limit_logs is not None:
            until = before + limit_logs
    for _ in range(limit):
        session.check()
        # The dropped stack may have merged or arrived during the scan.
        # Stop before pursuing unrelated drops once this tree is accounted for.
        if until is not None and count(view) >= until:
            break
        drops = [d for d in view["drops"] if matches(d["id"])
                 and math.dist(_point(d), _point(start)) <= radius
                 and abs(d["y"] - view["y"]) <= 1.1]
        if not drops:
            break
        target = min(drops, key=lambda d: math.dist(_point(view), _point(d)))
        view = _fetch(session, bridge, target, view)
    return count(view) - before


def pick_up_wood(session, bridge):
    gained = pickup(session, bridge, limit=32)
    state = bridge.read("drops")
    logs = sum(n for k,n in _inventory(state).items() if _log(k))
    message = f"Picked up {gained}" if gained else "No loose logs in reach"
    session.report(f"{message}   ·   {logs} logs in inventory")


def _verify_log(view, tree):
    focus = view["focus"]
    if (not focus["visible"] or _point(focus) != _point(tree)
            or focus["id"] != tree["id"]):
        raise Fault("I lost sight of the selected trunk")


def _in_front(view, hit, tree, reach):
    x, y, z = _point(tree)
    return (hit["y"] in (y, y+1) and 0 < max(abs(hit["x"]-x), abs(hit["z"]-z)) <= reach
            and (hit["x"], hit["z"]) in _swept((view["x"], view["z"]), (x+.5, z+.5), .001))


def _break(session, bridge, hit, title, axe=None):
    """Recheck the crosshair after updating the HUD. Never repeat a break."""
    session.waypoint(*(n+.5 for n in _point(hit)))
    session.progress(title, "Harvesting")
    fresh = bridge.read("block")
    _safe(fresh)
    if (fresh["hit"] != hit or not fresh["grounded"]
            or fresh["creative"] or axe and fresh["items"][fresh["selected"]] != axe
            or hit["id"].endswith("_leaves") and not fresh.get("naturalLeaf")):
        raise Fault("The block or your tool changed. Harvesting stopped")
    if fresh["safeBreak"] is not True:
        raise Fault(block_refusal(fresh))
    session.check()
    bridge.break_block(hit)
    for _ in range(5):
        state = bridge.inspect(*_point(hit))
        if state == "air":
            return
        if state != hit["id"]:
            break
    raise Fault("I couldn't confirm the block was removed")


def _line_up(session, bridge, tree, view):
    """Approach a low canopy head-on, leaving enough width to walk in."""
    x,y,z = _point(tree)
    dx,dz = view["x"]-x-.5,view["z"]-z-.5
    # A high crown can hide the entire lower trunk. Use the same radial
    # clearance as approach(), including when arriving diagonally.
    if ((not view["focus"].get("crown") and view["focus"]["aim"]-y > 1.25)
            or math.hypot(dx,dz) < 4.5):
        return
    # A diagonal ray can clear leaves but still leave the player's shoulders
    # caught on the corners. Only slide sideways along a verified clear lane.
    a,b = x+.5,z+.5
    if abs(dx) >= abs(dz):
        a += math.copysign(5,dx)
    else:
        b += math.copysign(5,dz)
    if math.hypot(a-view["x"],b-view["z"]) < .2:
        return
    def sample():
        fresh = bridge.terrain(tree)
        _safe(fresh)
        _verify_log(fresh,tree)
        return fresh
    try:
        route = plan(view,a,b,.2,target_y=y)
    except Fault:
        return
    if len(route) == 1 and route[0].kind == "walk":
        session.progress("Lining up with the trunk", "Walking")
        _move(session,bridge,sample,view,route[0])


def _clear(session, bridge, tree):
    """Only trim a matching low natural canopy or grass directly in the ray."""
    x,y,z = _point(tree)
    leaves = tree["id"].removesuffix("_log") + "_leaves"
    for _ in range(5):
        _verify_log(bridge.terrain(tree), tree)
        bridge.face(x+.5, y+1.5, z+.5)
        view = bridge.read("block")
        hit = view["hit"]
        if not hit or (hit["id"] == tree["id"] and hit["x"] == x and hit["z"] == z):
            return
        if view["safeBreak"] is not True:
            raise Fault("The tree is blocked. " + block_refusal(view))
        if not _in_front(view, hit, tree, 2):
            raise Fault("Something is blocking the selected tree")
        if hit["id"] == leaves and view.get("naturalLeaf"):
            _break(session,bridge,hit,"Clearing low leaves")
        elif hit["id"] in _UNDERGROWTH:
            _break(session,bridge,hit,"Clearing grass in front of the trunk")
        else:
            raise Fault("The way to the trunk is blocked")
    raise Fault("The canopy is too dense to reach this trunk")


def _beneath(session, bridge, tree):
    """Stand under the remaining trunk only after the first two blocks are gone."""
    x,y,z = _point(tree)
    overhead = dict(tree, y=y+2)

    def sample():
        view = bridge.terrain(overhead)
        _safe(view)
        _verify_log(view, overhead)
        return view

    session.progress("Moving under the remaining logs", "Collecting")
    for _ in range(5):
        view = sample()
        try:
            route = plan(view, x+.5,z+.5,.30,target_y=y)
        except StartBlocked:
            view = _clear_start(session, view, sample)
            route = plan(view, x+.5,z+.5,.30,target_y=y)
        if not route:
            next_view = sample()
            if (view["grounded"] and next_view["grounded"]
                    and math.dist(_point(view), _point(next_view)) < .025
                    and math.hypot(next_view["x"]-x-.5,next_view["z"]-z-.5) <= .30):
                # Preserve yaw rather than spinning toward a nearly vertical ray.
                bridge.rotate(next_view["yaw"], -89.9)
                return
            raise Fault("I couldn't confirm steady footing under the tree")
        if route[0].kind != "walk" or math.hypot(view["x"]-x-.5,view["z"]-z-.5) > 2:
            raise Fault("I need clear, level ground under the tree")
        _move(session,bridge,sample,view,route[0])
    raise Fault("I couldn't reach the rest of the trunk")


def collect(session, bridge, axe=False, selector="", species=""):
    """Take at most six contiguous logs from a single natural tree."""
    session.progress("Checking the trunk and your inventory", "Scanning")
    start = bridge.read("trees")
    _safe(start)
    if start.get("creative") is not False:
        raise Fault("Collect logs in Survival with the updated InputX mod")
    if not start["grounded"]:
        raise Fault("Stand on the ground in Survival to collect logs")
    tree = _plan_tree(session, start, selector=selector, species=species, harvesting=True)
    x,y,z = _point(tree)
    name = tree["id"]
    # A material goal only needs its shortfall. Leave ordinary harvest
    # requests at the existing one-trunk limit.
    limit = _harvest_limit(session)
    total = min(limit or 6, tree["height"])
    capacity = sum(64 if item == "air" else 64-n for item,n in zip(start["items"],start["counts"])
                   if item in {"air",name})
    if not _log(name) or tree["height"] < 2 or capacity < total:
        raise Fault("I need a natural tree and room for logs")
    before = _inventory(start)[name]
    tool = None
    if axe:
        held = start["items"][start["selected"]]
        tool = held if held.endswith("_axe") else next(
            (n for n in start["items"] if n.endswith("_axe")), None)
        if not tool:
            raise Fault("Craft an axe first")
        bridge.equip(tool)
    elif start["items"][start["selected"]].endswith(("_pickaxe", "_shovel", "_hoe", "_sword")):
        if "air" not in start["items"][:9]:
            raise Fault("Select your axe or free a hotbar slot first")
        bridge.select(start["items"][:9].index("air"))
    session.waypoint(x+.5,tree["aim"],z+.5)
    view = approach(session, bridge, tree, "tree", 3.25)
    _line_up(session,bridge,tree,view)
    _clear(session, bridge, tree)
    near = approach(session, bridge, tree, "trunk", 1.65)
    _verify_log(near, tree)
    # Remove eye-level wood first so the player's ray can reach the base.
    # Never aim at a branch or walk into a trunk that still occupies headroom.
    offsets = (1,0,*range(2,total))[:total]
    for index, offset in enumerate(offsets, 1):
        if offset == 2:
            _beneath(session,bridge,tree)
        elif offset < 2:
            bridge.face(x+.5,y+offset+.5,z+.5)
        view = bridge.read("block")
        hit = view["hit"]
        # Looking down after removing the eye-level log can expose grass
        # below the earlier ray. Clear at most one plant beside this stump.
        if offset == 0 and hit and hit["id"] in _UNDERGROWTH:
            if view["safeBreak"] is not True:
                raise Fault(block_refusal(view))
            if (not _in_front(view, hit, tree, 1)
                    or math.dist(_point(near), _point(view)) > .08 or bridge.inspect(x,y,z) != name):
                raise Fault("I couldn't confirm the log behind the grass")
            _break(session, bridge, hit, "Clearing grass in front of the trunk", tool)
            view = bridge.read("block")
            hit = view["hit"]
        if not hit or _point(hit) != (x,y+offset,z) or hit["id"] != name:
            raise Fault("The crosshair missed the next log in that trunk.")
        if view["safeBreak"] is not True:
            raise Fault(block_refusal(view))
        if not _room(view,name):
            raise Fault("Make room in your inventory for another log.")
        _break(session,bridge,hit,f"Collecting log {index} of {total}",tool)

    bridge.rotate(near["yaw"], 15.)
    # A new item initially falls and has a pickup delay. Watch the inventory
    # before routing to any remaining nearby stacks.
    for _ in range(24):
        session.check()
        view = bridge.read("drops")
        _safe(view)
        if _inventory(view)[name] - before >= total:
            break
    else:
        pickup(session,bridge,{name},limit=total,radius=4,until=before+total)
        view = bridge.read()
    gained = _inventory(view)[name] - before
    if gained < total:
        raise Fault(f"Collected {max(0,gained)} of {total} logs. Check for loose wood")
    species = name.removesuffix("_log").replace("_", " ")
    session.report(f"Collected {gained} {species} log{'s' if gained != 1 else ''}")
