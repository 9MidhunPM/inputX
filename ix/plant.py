"""Plant one existing sapling on a verified, reachable block ahead."""
import math

from .desktop import Fault


# Vanilla 26.4 tree saplings. A held item wins, then hotbar, then storage.
SAPLINGS = {kind + "_sapling" for kind in (
    "oak", "birch", "spruce", "jungle", "acacia", "cherry", "poplar", "dark_oak", "pale_oak",
)}


def _position(point):
    return point["x"], point["y"], point["z"]


def _slot(view):
    items = view["items"]
    selected = view["selected"]
    if len(items) != 36 or not 0 <= selected < 9:
        raise Fault("I couldn't read your inventory")
    for src in (selected, *range(36)):
        if items[src] in SAPLINGS:
            if src < 9:
                return src, src
            for dest in (selected, *range(9)):
                if items[dest] == "air":
                    return src, dest
            raise Fault("Make room for the sapling by clearing one hotbar slot")
    raise Fault("I need a tree sapling in your inventory")


def _clear(plot):
    # The companion filters soil type, ray visibility, reach and collisions.
    return plot["clear"] is True and plot["top"] == "air"


def _choose(view):
    yaw = math.radians(view["yaw"])
    candidates = []
    for plot in view["plots"]:
        if not _clear(plot):
            continue
        x, y, z = _position(plot)
        dx, dz = x + .5 - view["x"], z + .5 - view["z"]
        ahead = dz*math.cos(yaw) - dx*math.sin(yaw)
        side = abs(dx*math.cos(yaw) + dz*math.sin(yaw))
        distance = math.hypot(dx, dz, view["eye"] - (y+1))
        if ahead >= 1 and side <= .58*ahead and distance <= view["reach"]:
            # Aim about 2.5 blocks ahead, favoring the center of the view.
            candidates.append((math.hypot(ahead - 2.5, side*1.6), plot))
    if not candidates:
        raise Fault("Face an empty patch of grass or dirt a few blocks ahead")
    return min(candidates, key=lambda choice: choice[0])[1]


def plant(session, bridge):
    session.progress("Looking for a sapling and clear ground", "Planning")
    initial = view = bridge.read("plot")
    if not initial["grounded"] or initial["flying"]:
        raise Fault("Stand still on the ground to plant a tree")
    if initial["offhand"] != "air":
        raise Fault("Empty your offhand before planting")
    src, slot = _slot(initial)
    item = initial["items"][src]
    plot = _choose(initial)
    x, y, z = _position(plot)

    def refresh(*, planted=False):
        nonlocal view
        current = bridge.read("plot")
        if current["world"] != initial["world"] or current["tick"] <= view["tick"]:
            raise Fault("I lost the live view of the planting spot")
        view = current
        if (not view["grounded"] or view["flying"] or
                math.dist(_position(view), _position(initial)) > .08):
            raise Fault("You moved away from the planting spot")
        match = next((p for p in view["plots"] if _position(p) == (x,y,z)), None)
        if not match or match["soil"] != plot["soil"]:
            raise Fault("The ground changed at the planting spot")
        if not planted:
            if not _clear(match):
                raise Fault("Something is blocking the planting spot")
            if view["items"][slot] != item or view["offhand"] != "air":
                raise Fault("I couldn't confirm the sapling in your hotbar")
        return match["top"]

    session.check()
    if src != slot:
        session.progress("Moving the sapling to an empty hotbar slot", "Inventory")
        bridge.prepare_sapling(view, src, slot)
        refresh()
    if view["selected"] != slot:
        session.progress("Equipping the sapling", "Inventory")
        session.check()
        bridge.select(slot)
        refresh()
        if view["selected"] != slot:
            raise Fault("I couldn't equip the sapling")

    session.progress("Aiming at clear ground", "Aiming")
    session.check()
    bridge.face(x+.5, y+1., z+.5)
    refresh()
    hit = view["hit"]
    if (view["selected"] != slot or not hit or _position(hit) != (x,y,z)
            or hit["id"] != plot["soil"] or hit["face"] != "up"):
        raise Fault("I couldn't confirm the ground under the crosshair")
    aimed = view
    session.progress("Planting one sapling", "Planting")
    session.check()
    bridge.use()

    # The client can predict placement before the server confirms it. Require
    # two fresh sightings of this species at this exact spot. Never click twice.
    seen = False
    for _ in range(8):
        session.wait(.065)
        top = refresh(planted=True)
        if top == item:
            if seen:
                break
            seen = True
        elif seen or top != "air":
            raise Fault("The planting spot changed. I won't click again")
    else:
        raise Fault("I couldn't confirm the sapling. I won't click again")

    # Lift the view a little, leaving the sapling visible. Respect a manual turn.
    if (view["pitch"] > 12 and abs(view["pitch"] - aimed["pitch"]) < 1
            and abs(view["yaw"] - aimed["yaw"]) < 1):
        session.check()
        bridge.rotate(view["yaw"], 12.)
    session.report("Planted one " + item.replace("_", " "))
