"""Prepare a harvestable pick using only the Survival inventory and exposed rock."""
import math
import time

from . import mining
from .blocks import _craft, _inventory, _point
from .desktop import Fault
from .mining_tools import craft_pick
from .travel import _aim

_IRON = {"iron_ore", "deepslate_iron_ore"}
_PICKS = {"stone_pickaxe", "copper_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe"}


def _slot(view):
    slots = [i for i, item in enumerate(view["items"]) if item in _PICKS
             and view["counts"][i] and view["remaining"][i] > 1 and not view["silkTouch"][i]]
    return max(slots, default=None, key=lambda i: view["remaining"][i])


def table(session, bridge):
    view = bridge.read("tables")
    if not view["tables"] and not _inventory(view)["crafting_table"]:
        _craft(session, bridge, "crafting_table")


def _exposed(search, view):
    """Try exposed walls in reach. Keep the floor and the way back intact."""
    yaw, pitch = view["yaw"], view["pitch"]
    for rotation in (0, 90, -90, 180):
        if rotation:
            search.route.rotate(yaw+rotation, 7)
            view = search.read("ores")
        targets = [o for o in view["ores"] if o["id"] in _IRON
                   and _point(o) not in search.protected and o["y"] >= view["y"]
                   and math.hypot(o["x"]+.5-view["x"],o["z"]+.5-view["z"]) > .8]
        if targets:
            return min(targets, key=lambda o: math.dist(_aim(o), _point(view)))
    search.route.rotate(yaw, pitch)
    return None


def _extract(search, target):
    view = search.read("ores")
    slot = _slot(view)
    if slot is None or not any(o["id"] == target["id"] and _point(o) == _point(target)
                               for o in view["ores"]):
        raise Fault("I lost the iron or the pickaxe before mining")
    item = view["items"][slot]
    if view["selected"] != slot:
        search.route.equip(item, src=slot)
    search.session.waypoint(*_aim(target))
    search.route.face(*_aim(target))
    previous = None
    for _ in range(2):
        now = search.read("block")
        hit = now.get("hit")
        selected = now["selected"]
        if (not hit or hit["id"] != target["id"] or _point(hit) != _point(target)
                or previous is not None and hit != previous or not now["safeBreak"]
                or not now["canHarvest"] or now["items"][selected] != item
                or selected != _slot(now) or math.dist(_point(view), _point(now)) > .08):
            raise Fault("The iron, footing or pickaxe changed. I stopped before breaking it")
        previous = hit
    before = _inventory(now)["raw_iron"]
    search.session.check()
    search.bridge.break_block(hit)
    if search.bridge.inspect(*_point(hit)) != "air":
        raise Fault("I couldn't verify removal of the iron ore")
    search.collect(now, before, tuple(c+.5 for c in _point(hit)), item_id="raw_iron")


def prepare(search, view):
    """Work toward three ingots, making a stone pick before harvesting iron."""
    from .smelting import smelt

    session, bridge = search.session, search.bridge
    made_stone = 0
    for _ in range(96):
        session.check()
        if time.monotonic()+50 >= session.deadline:
            raise Fault("Iron search paused. Say continue my task to keep going.")
        stock = _inventory(view)
        missing = 3-stock["iron_ingot"]
        if missing <= 0:
            return
        if "air" not in view["items"]:
            raise Fault("Free inventory space for iron and mined blocks")
        stair = mining.current_route(session, view)
        search.protect(stair)
        if stock["raw_iron"] >= missing:
            search.phase("smelt", view)
            # If the last planks are needed for a table, prepare spare fuel
            # from a log before opening the inventory or placing anything.
            supplies = search.read("tables")
            if not (stock["coal"] or stock["charcoal"]):
                boards = sum(n for name,n in stock.items() if name.endswith("_planks")
                             and name not in {"warped_planks", "crimson_planks"})
                fuel = (missing*2+2)//3
                needed = fuel + (0 if supplies["tables"] or stock["crafting_table"] else 4)
                logs = sum(n for name,n in stock.items() if name.endswith("_log")
                           and not name.startswith("stripped_"))
                if boards + 4*logs < needed:
                    raise Fault("I need more wood or coal for the furnace and crafting table")
                while boards < needed:
                    _craft(session, bridge, "planks")
                    boards += 4
            table(session, bridge)
            smelt(session, bridge, missing)
            if _inventory(search.read("ores"))["iron_ingot"] < 3:
                raise Fault("I couldn't confirm three iron ingots")
            return
        search.phase("iron", view)
        if _slot(view) is None:
            if stock["cobblestone"] >= 3:
                if made_stone >= 4:
                    raise Fault("Four stone picks used. Check your supplies before continuing.")
                table(session, bridge)
                craft_pick(session, bridge, "stone_pickaxe")
                made_stone += 1
                view = search.read("ores")
                if _slot(view) is None:
                    raise Fault("I couldn't confirm a usable stone pickaxe")
                continue
            if not stock["wooden_pickaxe"]:
                raise Fault("I need a wooden pickaxe or three cobblestone for a stone pickaxe")
        else:
            target = _exposed(search, view)
            if target:
                _extract(search, target)
                view = search.read("ores")
                continue
        if view["y"] <= 0:
            raise Fault("No more iron in reach. Bring three iron ingots or a working iron pickaxe.")
        route = search.route
        stair, state, resumed = mining._start(session, route, route.read("terrain"))
        if not resumed:
            mining._can_descend(stair)
            progress = f"Looking for iron   ·   {3-missing+stock['raw_iron']}/3   ·   Y {math.floor(view['y'])}"
            state, _ = mining._descend(session, route, stair, None, progress=progress)
        route.landed(state)
        if mining._feet(state) == mining._feet(view):
            raise Fault("The route to iron stopped advancing")
        view = search.read("ores")
    raise Fault("Iron search paused. Say continue my task to keep looking.")
