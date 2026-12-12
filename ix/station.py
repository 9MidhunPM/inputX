"""Place and open a specific nearby crafting table with normal player controls."""
import math

from .desktop import Fault
from .plant import _choose, _position


TABLE = "crafting_table"


def _standing(view, previous=None):
    if (not view["grounded"] or view["flying"]
            or view.get("signals", {}).get("crouching")):
        raise Fault("Stand still without crouching to use a crafting table")
    if view["offhand"] != "air":
        raise Fault("Empty your offhand first")
    if previous and (view["world"] != previous["world"] or view["tick"] <= previous["tick"]
                     or math.dist(_position(view), _position(previous)) > .06):
        raise Fault("You moved or the view of the crafting table expired")


def _can_place(view):
    return (view["safePlace"] is True and view["heldBlock"] == TABLE
            and view["items"][view["selected"]] == TABLE
            and view["hit"] and view["hit"]["face"] == "up")


def place(session, bridge):
    session.progress("Equipping the crafting table", "Building")
    initial = bridge.read()
    _standing(initial)
    bridge.equip(TABLE)
    view = bridge.read("block")
    _standing(view, initial)
    slot = view["selected"]
    if view["items"][slot] != TABLE:
        raise Fault("I couldn't equip a crafting table")
    direct = _can_place(view)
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
    session.progress("Placing one crafting table", "Building")
    if not direct:
        bridge.face(x+.5, y+1., z+.5)
    aimed = bridge.read("block")
    _standing(aimed, view)
    if (not _can_place(aimed) or aimed["selected"] != slot
            or _position(aimed["hit"]) != (x,y,z) or aimed["hit"]["id"] != soil):
        raise Fault("I couldn't confirm a clear spot for the crafting table")
    session.check()
    bridge.use()
    # Require a second observation after Minecraft's initial prediction.
    seen = False
    for _ in range(6):
        session.wait(.07)
        block = bridge.inspect(*destination)
        if block == TABLE:
            if seen:
                session.memory.table = destination
                session.report("Placed a crafting table")
                return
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


def open_table(session, bridge):
    session.progress("Finding your crafting table", "Scanning")
    view = bridge.read("tables")
    _standing(view)
    table = _table(view, getattr(session.memory, "table", None))
    pos = _position(table)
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
