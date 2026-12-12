"""Smelt a small iron shortfall in a real Survival furnace."""
import time
from collections import Counter

from .blocks import _inventory
from .desktop import Fault
from .mining_tools import _check, craft_pick, place_station
from .plant import _position


def _supplies(view, count):
    stock = _inventory(view)
    if stock["raw_iron"] < count:
        raise Fault(f"I need {count} raw iron to smelt this batch")
    if "air" not in view["items"]:
        raise Fault("Leave a free inventory slot for iron ingots")
    # The companion sees custom stack components and selects only plain fuel.
    # Keep all valid choices here to verify the actual cost after pickup.
    boards = (count * 2 + 2) // 3
    fuels = {k: 1 for k in ("coal", "charcoal") if stock[k]}
    fuels.update({k: boards for k,n in stock.items() if n >= boards and
                  k.endswith("_planks") and k not in ("crimson_planks", "warped_planks")})
    if not fuels:
        raise Fault(f"I need coal, charcoal or {boards} matching wooden planks for fuel")
    return stock, fuels


def _find(session, bridge, start, count):
    view = bridge.read("furnaces")
    _check(view, start)
    stock, _ = _supplies(view, count)
    if view["furnaces"]:
        hit = view["hit"]
        if hit and hit["id"] == "furnace":
            for furnace in view["furnaces"]:
                if _position(furnace) == _position(hit):
                    return view, furnace
            raise Fault("That furnace is lit or out of reach")
        return view, view["furnaces"][0]

    if not stock["furnace"]:
        craft_pick(session, bridge, "furnace")
        view = bridge.read()
        _check(view, start)
        stock, _ = _supplies(view, count)
        if stock["furnace"] != 1:
            raise Fault("I couldn't confirm the new furnace")
    expected = place_station(session, bridge, view, item="furnace", mining=True)
    placed = bridge.read("furnaces")
    _check(placed, view)
    for furnace in placed["furnaces"]:
        if _position(furnace) == expected:
            return placed, furnace
    raise Fault("I lost sight of the furnace I placed")


def _open(session, bridge, view, furnace, count):
    before, fuels = _supplies(view, count)
    hotbar = view["items"][:9]
    for item in ("air", "stick", "raw_iron", "iron_ingot", "coal", "charcoal",
                 "wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe"):
        if item in hotbar:
            slot = hotbar.index(item)
            break
    else:
        raise Fault("Keep an empty slot or a pickaxe in your hotbar to open the furnace")
    session.state = session.check("next")
    if slot != view["selected"]:
        bridge.select(slot)
    pos = _position(furnace)
    aim = furnace["aimX"], furnace["aim"], furnace["aimZ"]
    session.waypoint(*aim)
    session.progress("Opening the furnace", "Smelting")
    bridge.face(*aim)
    aimed = bridge.read("furnaces")
    _check(aimed, view)
    hit = aimed["hit"]
    if (not hit or hit["id"] != "furnace" or _position(hit) != pos
            or not any(_position(f) == pos for f in aimed["furnaces"])
            or aimed["selected"] != slot or aimed["items"][slot] != item
            or _inventory(aimed) != before):
        raise Fault("I lost the selected furnace or your supplies changed")
    session.check()
    bridge.use()
    # Wait for the server's initial container slots to replace client defaults.
    previous = aimed
    for _ in range(3):
        session.check()
        menu = bridge.connection.request("furnace")
        session.check()
        if menu.get("furnace") is not True:
            raise Fault("I couldn't confirm the furnace opened")
        _check(menu, previous)
        previous = menu
    if menu.get("empty") is not True or _inventory(menu) != before:
        bridge._action("closefurnace")
        raise Fault("Use a cold, empty furnace and check your supplies")
    return before, fuels


def _cook(session, bridge, count):
    # Only smeltcheck can continue this transaction. Each request blocks for
    # the next game tick and checks focus and cancellation on both sides.
    deadline = time.monotonic() + 50
    command = "smelt"
    previous = 0
    shown = -1
    while time.monotonic() < deadline:
        reply = bridge._action(command, str(count))
        status = reply.get("smelt")
        if status == "failed":
            raise Fault(reply.get("reason") or "Check the furnace")
        done, progress = reply.get("completed"), reply.get("progress")
        if (status not in ("waiting", "done") or reply.get("product") != "iron_ingot"
                or type(reply.get("count")) is not int or reply["count"] != count
                or type(done) is not int or not previous <= done <= count
                or type(progress) not in (float, int) or not 0 <= progress <= 1):
            raise Fault("I couldn't verify the iron batch. Check the furnace")
        if status == "done":
            if done != count:
                raise Fault("The furnace didn't finish this batch")
            return
        if int(progress * 20) > shown:
            shown = int(progress * 20)
            session.progress(f"Smelting iron  ·  {done}/{count}  ·  {shown * 5}%", "Smelting")
        previous = done
        command = "smeltcheck"
    raise Fault("Smelting took too long. Check the furnace")


def smelt(session, bridge, count):
    """Prepare one furnace, collect a verified batch and return the new view."""
    if type(count) is not int or not 1 <= count <= 3:
        raise Fault("Choose one to three iron ingots")
    session.check()
    start = bridge.read()
    if type(start.get("furnaceVersion")) is not int or start["furnaceVersion"] != 1:
        raise Fault("Update the InputX companion before smelting iron")
    _check(start)
    _supplies(start, count)
    view, furnace = _find(session, bridge, start, count)
    before, fuels = _open(session, bridge, view, furnace, count)
    _cook(session, bridge, count)
    bridge._action("closefurnace")
    session.wait(.15)
    after = bridge.read()
    _check(after, view)
    stock = _inventory(after)
    if (stock - before != Counter(iron_ingot=count) or
            not any(before - stock == Counter({"raw_iron": count, k: n}) for k,n in fuels.items())):
        raise Fault("I couldn't confirm the iron and fuel in your inventory")
    session.check()
    bridge.rotate(start["yaw"], start["pitch"])
    session.report(f"Smelted {count} iron ingot{'s' if count != 1 else ''}")
    return bridge.read()
