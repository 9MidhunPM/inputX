"""One deliberate interaction with a verified target, never a repeat click."""
from collections import Counter
import math

from .commands import Command
from .desktop import Fault
from .plant import _slot
from .routes import planned_door


def _point(obj):
    return obj["x"], obj["y"], obj["z"]


def _label(name):
    return name.replace("_", " ")


def _block(session, bridge, placing):
    session.progress("Checking the block under your crosshair", "Planning")
    before = bridge.read("block")
    hit = before["hit"]
    if not hit:
        raise Fault("Aim directly at a nearby block")
    x,y,z = _point(hit)
    slot = before["selected"]
    held = before["items"][slot]
    if not before["grounded"] or before["flying"]:
        raise Fault("Stand on solid ground and hold still")

    # BlockView computes the allowlist and local collision, fluid, entity
    # and support checks for this exact hit, including placement above it.
    flag = "safePlace" if placing else "safeBreak"
    if placing:
        if hit["face"] != "up":
            raise Fault("Point at the top of a block")
        if before["offhand"] != "air" or held == "air" or before["heldBlock"] != held:
            raise Fault("Hold a building block and leave your other hand empty")
        if before.get(flag) is not True:
            raise Fault("Choose an empty spot on top of a solid block")
        expected, original, destination = held, "air", (x, y+1, z)
    else:
        if (before.get(flag) is not True or
                abs(before["x"] - x - .5) < .8 and abs(before["z"] - z - .5) < .8):
            raise Fault("Choose a safe block away from your feet")
        expected, original, destination = "air", hit["id"], (x, y, z)

    session.progress(("Placing " if placing else "Breaking ") + _label(held if placing else hit["id"]),
                     "Building" if placing else "Breaking")
    current = bridge.read("block")
    if (current["hit"] != hit or current.get(flag) is not True or current["world"] != before["world"]
            or current["tick"] <= before["tick"] or not current["grounded"] or current["flying"]
            or math.dist(_point(current), _point(before)) > .06 or current["selected"] != slot
            or current["items"][slot] != held or current["offhand"] != before["offhand"]
            or placing and current["heldBlock"] != held):
        raise Fault("Your aim or the block changed. Try again")
    session.check()
    if placing:
        bridge.use()
    else:
        bridge.break_block(hit)

    # Re-read the exact coordinates. The crosshair can be on the next block
    # after removal, or on an unrelated face after placing a block.
    seen = False
    for _ in range(6):
        session.wait(.07)
        block = bridge.inspect(*destination)
        if block == expected:
            if seen:
                message = "Placed one " + _label(held) if placing else "Broke one " + _label(hit["id"])
                session.report(message)
                return
            seen = True
        elif seen or block != original:
            break
    raise Fault("I couldn't confirm the block change. I won't try again automatically")


def _door(session, bridge):
    session.progress("Checking the door", "Planning")
    view = bridge.read("near")
    hit = view["hit"]
    if not hit or not hit["id"].endswith("_door"):
        raise Fault("Aim directly at a wooden door")
    door = next((d for d in view["doors"] if d["wood"] and d["visible"] and
                 hit["x"] == d["x"] and hit["z"] == d["z"] and hit["y"] in (d["y"], d["y"]+1)), None)
    if not door:
        raise Fault("I need a wooden door within reach")
    expected = planned_door(session)
    if expected is not None and _point(door) != expected:
        raise Fault("The crosshair moved to a different door")
    if door["open"]:
        session.report("The door is already open")
        return
    session.progress("Opening the door", "Using")
    session.check()
    bridge.use_door(door)
    after = bridge.read("near")
    if after["world"] != view["world"] or after["tick"] <= view["tick"] or not any(
            _point(d) == _point(door) and d["wood"] and d["open"] for d in after["doors"]):
        raise Fault("I couldn't confirm the door opened")
    session.report("Opened the door")


def _equip(session, bridge, target):
    session.progress("Checking your hotbar", "Inventory")
    state = bridge.read()
    if target == "sapling":
        src, slot = _slot(state)
    else:
        src = slot = int(target)-1
    item = state["items"][src]
    if src != slot:
        session.check()
        bridge.prepare_sapling(state, src, slot)
        if bridge.read()["items"][slot] != item:
            raise Fault("I couldn't move the sapling to your hotbar")
    session.check()
    bridge.select(slot)
    after = bridge.read()
    if after["selected"] != slot or after["items"][slot] != item:
        raise Fault("Your hotbar changed. Try again")
    session.report(f"Selected slot {slot+1}   ·   " + ("Empty" if item == "air" else _label(item)))


def _inventory(state):
    counts = Counter()
    if len(state["items"]) != 36 or len(state.get("counts", ())) != 36:
        raise Fault("I couldn't check your inventory")
    for item, n in zip(state["items"], state["counts"]):
        if type(n) is not int or n < 0:
            raise Fault("I couldn't check your inventory")
        if item != "air":
            counts[item] += n
    return counts


_YIELD = {"planks": 4, "stick": 4, "crafting_table": 1, "torch": 4}


def _ingredients(inventory, target):
    if target == "planks":
        if not any(item.endswith("_log") and not item.startswith("stripped_") for item in inventory):
            raise Fault("I need one unstripped log to make planks")
    elif target == "torch":
        if not inventory["stick"] or not (inventory["coal"] or inventory["charcoal"]):
            raise Fault("I need one stick and one coal or charcoal to make torches")
    else:
        needed = 4 if target == "crafting_table" else 2
        if sum(n for item, n in inventory.items() if item.endswith("_planks")) < needed:
            raise Fault(f"I need {needed} wooden planks to make " + ("a crafting table" if needed == 4 else "sticks"))


def craft_plan(state, requests):
    """Reserve materials through the entire run, including missing intermediates."""
    inventory = _inventory(state)
    logs = sum(n for k,n in inventory.items() if k.endswith("_log") and not k.startswith("stripped_"))
    planks = sum(n for k,n in inventory.items() if k.endswith("_planks"))
    sticks = inventory["stick"]
    fuel = inventory["coal"] + inventory["charcoal"]
    batches = []

    def make(product):
        nonlocal logs, planks, sticks, fuel
        if product == "planks":
            if not logs:
                raise Fault("I need one unstripped log to make planks")
            logs -= 1
            planks += 4
        elif product in {"stick", "crafting_table"}:
            needed = 2 if product == "stick" else 4
            if planks < needed:
                make("planks")
            planks -= needed
            if product == "stick":
                sticks += 4
        elif product == "torch":
            if not fuel:
                raise Fault("I need coal or charcoal for torches")
            if not sticks:
                make("stick")
            sticks -= 1
            fuel -= 1
        else:
            raise Fault("Unknown recipe")
        batches.append(product)

    for request in requests:
        make(request)
    if "air" not in state["items"]:
        raise Fault("Free an inventory slot before crafting")
    return batches


def _craft_batch(session, bridge, target, before):
    inventory = _inventory(before)
    _ingredients(inventory, target)
    session.check()
    result = bridge.craft(before, target)
    product, count = result["product"], result["count"]
    if (result["craft"] != "done" or type(count) is not int or count != _YIELD[target] or
            not (product.endswith("_planks") if target == "planks" else product == target)):
        raise Fault("I couldn't confirm the recipe")
    after = bridge.read()
    new = _inventory(after)
    spent = inventory - new
    if target == "planks":
        correct = spent == {product.removesuffix("_planks") + "_log": 1}
    elif target == "torch":
        correct = spent in ({"stick":1,"coal":1}, {"stick":1,"charcoal":1})
    else:
        needed = 4 if target == "crafting_table" else 2
        correct = spent.total() == needed and all(item.endswith("_planks") for item in spent)
    if (not correct or new - inventory != {product: count}
            or after["world"] != before["world"] or after["tick"] <= before["tick"]):
        raise Fault("I couldn't confirm the crafted items. Check your inventory")
    label = {"stick":"sticks", "torch":"torches"}.get(product, _label(product))
    return after, f"Made {count} {label}"


def _craft(session, bridge, target):
    before = bridge.read()
    batches = craft_plan(before, [target])
    for index, product in enumerate(batches):
        if index:
            current = bridge.read()
            if (current["world"] != before["world"] or current["tick"] <= before["tick"]
                    or _inventory(current) != _inventory(before)):
                raise Fault("Inventory changed between recipes. Check your items")
            before = current
        label = {"stick": "sticks", "torch": "torches"}.get(product, _label(product))
        detail = f"   ·   {index+1}/{len(batches)}" if len(batches) > 1 else ""
        session.progress("Making " + label + detail, "Crafting")
        before, message = _craft_batch(session, bridge, product, before)
    session.report(message)


def perform(session, bridge, cmd):
    if cmd != Command(cmd.action, target=cmd.target):
        raise Fault("One interaction at a time")
    if cmd.action in {"break", "place"} and cmd.target == "block":
        _block(session, bridge, cmd.action == "place")
    elif cmd.action == "use" and cmd.target == "door":
        _door(session, bridge)
    elif (cmd.action == "equip" and cmd.target == "sapling"
          or cmd.action == "select" and cmd.target in tuple("123456789")):
        _equip(session, bridge, cmd.target)
    elif cmd.action == "craft" and cmd.target in _YIELD:
        _craft(session, bridge, cmd.target)
    else:
        raise Fault("I can't do that interaction")
