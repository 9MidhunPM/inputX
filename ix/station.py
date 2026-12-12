"""Place a workstation and open a specific table with normal player controls."""
import math

from .desktop import Fault
from .plant import _choose, _position


TABLE = "crafting_table"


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
        base = _choose(plots)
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
    # Avoid accidental placement if the target disappears. Even a full
    # hotbar can work when it has a stick or a vanilla pickaxe.
    slot = view["selected"]
    if view["items"][slot] != "air":
        hotbar = view["items"][:9]
        for item in ("air", "stick", "wooden_pickaxe", "stone_pickaxe", "coal", "charcoal"):
            if item in hotbar:
                slot = hotbar.index(item)
                if slot != view["selected"]:
                    bridge.select(slot)
                break
        else:
            raise Fault("Keep an empty hotbar slot or a stick handy to open the table")
    bridge.face(*aim)
    aimed = bridge.read("tables")
    _standing(aimed, view)
    hit = aimed["hit"]
    if (not hit or hit["id"] != TABLE or _position(hit) != pos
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
