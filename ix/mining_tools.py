"""Prepare mining equipment without building over the way out."""
import math

from . import dig_route, mining, station
from .blocks import _inventory
from .desktop import Fault
from .home import _identity
from .terrain import _Grid
from .travel import _safe
from .workbench import make_tools, plan_tools


class NoSite(Fault):
    """All reachable level sites outside the mining route were ruled out."""


def _check(view, previous=None):
    _safe(view)
    station._standing(view, previous)
    key = _identity(view)
    if (view.get("survival") is not True or view.get("creative") or key[1] != "overworld"
            or previous is not None and key != _identity(previous)):
        raise Fault("Stand on dry ground in the same Survival Overworld")


def _site(session, bridge, view):
    grid = _Grid(view)
    x, y, z = mining._feet(view)
    here = x, z
    if grid.floor.get(here) != y or here in grid.ice or here in grid.stairs:
        raise Fault("Move onto solid level ground to place a workstation")
    stair = mining.current_route(session, view)
    reserved = dig_route._reserved(stair.path) if stair else {here}
    if stair and stair.direction:
        # Keep the next two cuts and the runout behind the landing clear.
        a, _, b = stair.path[-1]
        dx, dz = stair.direction
        reserved.update((a+i*dx,b+i*dz) for i in (-1,1,2))

    exits = {(x+dx,z+dz) for dx,dz in ((0,1),(0,-1),(1,0),(-1,0))
             if grid.edge(here, (x+dx,z+dz))}
    if not exits:
        raise Fault("I couldn't confirm a way out before placing a workstation")
    choices = []
    eye = view["x"], view["eye"], view["z"]
    for (a,b), floor in grid.floor.items():
        cell = a,b
        if (floor != y or cell in reserved or cell in grid.ice or cell in grid.stairs
                or not exits - {cell}):
            continue
        distance = math.dist(eye, (a+.5,y,b+.5))
        if (distance <= min(4., view["reach"]) and
                grid.flat((view["x"],view["z"]), (a+.5,b+.5))):
            # Prefer an open corner. Fill side alcoves from the back so
            # another station can still be placed in the nearest cell.
            inline = a == x or b == z
            choices.append((inline, -distance if inline else distance, (a,y,b)))
    for _, _, pos in sorted(choices):
        if bridge.inspect(*pos) == "air":
            return pos
    raise NoSite("I need a clear spot beside the mining route to place a workstation")


def place_station(session, bridge, start, item=station.TABLE, *, mining=False):
    """Reserve one placement. Each subsequent Use requires a fresh guard epoch."""
    session.check()
    _check(start)
    if item not in (station.TABLE, "furnace"):
        raise Fault("Choose a crafting table or a furnace")
    count = _inventory(start)[item]
    if count < 1:
        raise Fault("Bring a " + item.replace("_", " ") + " or stand within reach of one")
    terrain = bridge.read("terrain")
    _check(terrain, start)
    try:
        pos = _site(session, bridge, terrain)
    except NoSite:
        if mining is not True:
            raise
        from .alcove import prepare
        pos = prepare(session, bridge)
        fresh = bridge.read("terrain")
        _check(fresh, terrain)
        if _inventory(fresh)[item] != count or _site(session, bridge, fresh) != pos:
            raise Fault("I couldn't confirm the new workstation site")
        terrain = fresh
    session.state = session.check("next")
    station.place(session, bridge, destination=pos, item=item)
    after = bridge.read("state")
    _check(after, terrain)
    if _inventory(after)[item] != count-1:
        raise Fault("I couldn't confirm the workstation left your inventory")
    return pos


def craft_pick(session, bridge, product):
    """Use one reachable table or place one from inventory before crafting."""
    if product not in ("stone_pickaxe", "iron_pickaxe", "furnace"):
        raise Fault("Choose a stone pickaxe, iron pickaxe or furnace")
    session.check()
    start = bridge.read("tables")
    _check(start)
    before = _inventory(start)[product]
    batches = plan_tools(start, (product,))
    label = product.replace("_", " ")
    article = "an" if product == "iron_pickaxe" else "a"
    session.progress(f"Making {article} {label} from your supplies", "Goal")
    if start["tables"]:
        table = station._table(start, getattr(session.memory, "table", None))
        pos = station._position(table)
    else:
        pos = place_station(session, bridge, start, mining=True)
        placed = bridge.read("tables")
        _check(placed, start)
        if (not any(station._position(t) == pos for t in placed["tables"])
                or _inventory(placed)[product] != before
                or plan_tools(placed, (product,)) != batches):
            raise Fault("Check the new crafting table and your supplies")
    session.state = session.check("next")
    station.open_table(session, bridge, expected=pos)
    make_tools(session, bridge, batches)
    station.close_table(session, bridge)
    after = bridge.read("state")
    _check(after, start)
    if _inventory(after)[product] != before+1:
        raise Fault(f"I couldn't confirm a new {label}. Check your inventory.")
    session.check()
    bridge.rotate(start["yaw"], start["pitch"])
    session.report(f"Made {article} {label}")
