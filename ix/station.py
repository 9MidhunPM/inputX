"""Place a workstation and open a specific table with normal player controls."""
import math

from .desktop import Fault
from .plant import _choose, _clear, _position


TABLE = "crafting_table"
_FACES = {"west": (0, 0), "east": (0, 1), "down": (1, 0), "up": (1, 1),
          "north": (2, 0), "south": (2, 1)}


def include_pointed_table(view):
    """A low canopy may hide both center rays while leaving a face in reach.

    Use the actual Fabric hit only when the measured crosshair distance and
    camera ray agree with that exact face. Never search behind an obstacle.
    """
    hit = view.get("hit") or {}
    sight = view.get("signals", {}).get("crosshair") or {}
    if (not isinstance(hit, dict) or hit.get("id") != TABLE or sight.get("kind") != "block"
            or sight.get("id") != TABLE or not isinstance(hit.get("face"), str)
            or hit["face"] not in _FACES):
        return
    pos = tuple(hit.get(k) for k in "xyz")
    if (not all(type(v) is int and abs(v) <= 30_000_000 for v in pos)
            or any(_position(t) == pos for t in view["tables"])):
        return
    distance, reach = sight.get("distance"), view.get("reach")
    measures = (distance, reach, *(view.get(k) for k in ("x", "eye", "z", "yaw", "pitch")))
    if (not all(type(n) in (float, int) and -1e9 < n < 1e9 for n in measures)
            or not 0 < distance <= min(reach, 6) or abs(view["pitch"]) > 90):
        return
    yaw, pitch = math.radians(view["yaw"]), math.radians(view["pitch"])
    horizontal = math.cos(pitch)
    ray = (-math.sin(yaw)*horizontal, -math.sin(pitch), math.cos(yaw)*horizontal)
    eye = view["x"], view["eye"], view["z"]
    axis, side = _FACES[hit["face"]]
    if ray[axis] * (1 - 2*side) <= 0:
        return
    depth = (pos[axis] + side - eye[axis]) / ray[axis]
    # The published Fabric distance is rounded to hundredths of a block.
    if not (0 < depth <= min(reach, 6) and abs(depth - distance) <= .01):
        return
    aim = tuple(e + depth*d for e, d in zip(eye, ray))
    if all(n - .001 <= v <= n + 1.001 for v, n in zip(aim, pos)):
        view["tables"].append(dict(x=pos[0], y=pos[1], z=pos[2], aimX=aim[0], aim=aim[1],
                                   aimZ=aim[2], underCrosshair=True))


def _standing(view, previous=None):
    if (not view["grounded"] or view["flying"]
            or view.get("signals", {}).get("crouching")):
        raise Fault("Stand still without crouching to use a workstation")
    if view["offhand"] != "air":
        raise Fault("Empty your offhand first")
    if previous and (view["world"] != previous["world"] or view["tick"] <= previous["tick"]
                     or math.dist(_position(view), _position(previous)) > .06):
        raise Fault("You moved or the view of the workstation expired")


def _can_place(view, item=TABLE):
    return (view["safePlace"] is True and view["heldBlock"] == item
            and view["items"][view["selected"]] == item
            and view["hit"] and view["hit"]["face"] == "up")


def _table_plot(view):
    """Prefer the forward patch, then a reachable opening beside the canopy."""
    try:
        return _choose(view)
    except Fault:
        choices = []
        for plot in view["plots"]:
            if not _clear(plot):
                continue
            x, y, z = _position(plot)
            dx, dz = x+.5-view["x"], z+.5-view["z"]
            if (math.hypot(dx,dz) < 1 or
                    math.hypot(dx,dz,view["eye"]-y-1) > view["reach"]):
                continue
            yaw = math.degrees(math.atan2(-dx,dz))
            turn = abs((yaw-view["yaw"]+180)%360-180)
            choices.append((turn, abs(math.hypot(dx,dz)-2.5), plot))
        if not choices:
            raise Fault("I need a clear patch of grass or dirt within reach for the table") from None
        return min(choices, key=lambda choice: choice[:2])[2]


def place(session, bridge, *, destination=None, item=TABLE):
    if item not in (TABLE, "furnace") or (item == "furnace" and destination is None):
        raise Fault("Choose a supported workstation and a safe spot")
    label = item.replace("_", " ")
    session.progress(f"Equipping the {label}", "Building")
    initial = bridge.read()
    _standing(initial)
    bridge.equip(item)
    if destination is not None:
        # A mining goal has reserved its exit. Never redirect this placement
        # to a garden plot or to a different block under the crosshair.
        x, y, z = destination
        bridge.face(x+.5, y, z+.5)
    view = bridge.read("block")
    _standing(view, initial)
    slot = view["selected"]
    if view["items"][slot] != item:
        raise Fault(f"I couldn't equip a {label}")
    direct = _can_place(view, item)
    if destination is not None and (not direct or _position(view["hit"]) != (x,y-1,z)):
        raise Fault(f"I couldn't verify the chosen spot for the {label}")
    if direct:
        base = view["hit"]
        soil = base["id"]
    else:
        plots = bridge.read("plot")
        _standing(plots, view)
        base = _table_plot(plots)
        soil = base["soil"]
        view = plots
    x, y, z = _position(base)
    destination = x, y+1, z
    session.waypoint(x+.5, y+1.5, z+.5)
    session.progress(f"Placing one {label}", "Building")
    if not direct:
        bridge.face(x+.5, y+1., z+.5)
    aimed = bridge.read("block")
    _standing(aimed, view)
    if (not _can_place(aimed, item) or aimed["selected"] != slot
            or _position(aimed["hit"]) != (x,y,z) or aimed["hit"]["id"] != soil):
        raise Fault(f"I couldn't confirm a clear spot for the {label}")
    session.check()
    bridge.use()
    # Require a second observation after Minecraft's initial prediction.
    seen = False
    for _ in range(6):
        session.wait(.07)
        block = bridge.inspect(*destination)
        if block == item:
            if seen:
                if item == TABLE:
                    session.memory.table = destination
                session.report(f"Placed a {label}")
                return destination
            seen = True
        elif seen or block != "air":
            break
    raise Fault("I couldn't confirm placement. Check the spot before trying again")


def _table(view, remembered):
    tables = {_position(t): t for t in view["tables"]}
    hit = view["hit"]
    if hit and hit["id"] == TABLE:
        if _position(hit) not in tables:
            raise Fault("That crafting table is out of reach")
        return tables[_position(hit)]
    if remembered in tables:
        return tables[remembered]
    if len(tables) == 1:
        return next(iter(tables.values()))
    if tables:
        raise Fault("Point at the crafting table you want")
    raise Fault("Stand within reach of a crafting table")


def table_slot(view):
    """Find a slot that cannot place a block if the table disappears."""
    hotbar = view["items"][:9]
    if hotbar[view["selected"]] == "air":
        return view["selected"]
    for item in ("air", "stick", "wooden_pickaxe", "stone_pickaxe", "coal", "charcoal"):
        if item in hotbar:
            return hotbar.index(item)
    raise Fault("Keep an empty hotbar slot or a stick handy to open the table")


def open_table(session, bridge, *, expected=None):
    session.progress("Finding your crafting table", "Scanning")
    view = bridge.read("tables")
    _standing(view)
    table = _table(view, getattr(session.memory, "table", None))
    pos = _position(table)
    if expected is not None and pos != expected:
        raise Fault("I lost the selected crafting table")
    aim = table["aimX"], table["aim"], table["aimZ"]
    session.waypoint(*aim)
    session.progress("Opening the crafting table", "Using")
    slot = table_slot(view)
    if slot != view["selected"]:
        bridge.select(slot)
    if not table.get("underCrosshair"):
        bridge.face(*aim)
    aimed = bridge.read("tables")
    _standing(aimed, view)
    hit = aimed["hit"]
    if (not hit or hit["id"] != TABLE or _position(hit) != pos
            or table.get("underCrosshair") and hit != view["hit"]
            or not any(_position(t) == pos for t in aimed["tables"])
            or aimed["selected"] != slot or aimed["items"][slot] != view["items"][slot]):
        raise Fault("I lost the selected crafting table")
    session.check()
    bridge.use()
    if not bridge.table_open():
        raise Fault("I couldn't confirm that the crafting table opened")
    session.table_open = True
    session.memory.table = pos
    session.report("Crafting table open")


def close_table(session, bridge):
    if not session.table_open:
        raise Fault("Open a crafting table with InputX first")
    session.check()
    bridge.close_table()
    session.table_open = False
    session.report("Crafting table closed")
