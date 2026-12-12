"""Guarded interactions with individually verified blocks and inventory slots."""
from collections import Counter
import math

from .commands import Command
from .craft_space import check_space
from .desktop import Fault
from .plant import _slot
from .routes import planned_door

SOIL = frozenset({"dirt", "rooted_dirt", "grass_block", "podzol", "coarse_dirt"})


def _point(obj):
    return obj["x"], obj["y"], obj["z"]


def _label(name):
    return name.replace("_", " ")


def block_pin(view):
    """Keep the original block private while its picture card is on screen."""
    hit = view["hit"]
    return "mining", view["world"], _point(hit), hit["id"], hit["face"]


def _block(session, bridge, placing, *, before=None, report=True):
    if before is None:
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
                if report:
                    session.report(message)
                return
            seen = True
        elif seen or block != original:
            break
    raise Fault("I couldn't confirm the block change. I won't try again automatically")


def _soil(session, bridge, multiple, start):
    """Mine the aimed soil, optionally its two neighbors on the same exposed face."""
    session.progress("Checking for dirt under the crosshair", "Planning")
    hit = start["hit"]
    if not hit or hit["id"] not in SOIL:
        raise Fault("Aim at dirt or a grass block within reach")
    if not multiple:
        _block(session, bridge, False, before=start)
        return
    x, y, z = _point(hit)
    face = hit["face"]
    # A short row across the visible surface. Never tunnel through the
    # first hole, search for new patches, or move the player to reach one.
    across_x = (face in {"north", "south"} or
                face in {"up", "down"} and abs(z+.5-start["z"]) >= abs(x+.5-start["x"]))
    dx, dz = (1, 0) if across_x else (0, 1)
    height = y + {"up": .97, "down": .03}.get(face, .5)
    slot = start["selected"]
    _block(session, bridge, False, before=start, report=False)
    count = 1
    for side in (-1, 1):
        session.check()
        target = x+side*dx, y, z+side*dz
        tx, _, tz = target
        if abs(start["x"]-tx-.5) < .8 and abs(start["z"]-tz-.5) < .8:
            continue
        session.waypoint(tx+.5, height, tz+.5)
        session.progress(f"Mined {count}   ·   Checking adjacent dirt", "Mining")
        bridge.face(tx+.5, height, tz+.5)
        view = bridge.read("block")
        # The first dirt drop can be picked up into a previously empty
        # hand while standing still. A different tool is never substituted.
        held = view["items"][slot]
        auto_pickup = start["items"][slot] == "air" and held in SOIL
        if (view["world"] != start["world"] or not view["grounded"] or view["flying"]
                or math.dist(_point(view), _point(start)) > .06 or view["selected"] != slot
                or (held != start["items"][slot] and not auto_pickup) or view["offhand"] != start["offhand"]):
            raise Fault(f"Mined {count}   ·   Stopped because your position or held item changed")
        next_hit = view["hit"]
        if (not next_hit or _point(next_hit) != target or next_hit["face"] != face
                or next_hit["id"] not in SOIL or view.get("safeBreak") is not True):
            continue
        _block(session, bridge, False, before=view, report=False)
        count += 1
    session.check()
    bridge.rotate(start["yaw"], start["pitch"])
    session.report(f"Mined {count} dirt block{'s' if count != 1 else ''} within reach")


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
    check_space(state, batches)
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
    if cmd.action == "break" and cmd.target in {"block", "dirt", "dirt_blocks"}:
        session.progress("Checking the block under your crosshair", "Planning")
        before = bridge.read("block")
        pin = getattr(session, "plan_target", None)
        if isinstance(pin, tuple) and pin[:1] == ("mining",) and (
                not before["hit"] or block_pin(before) != pin):
            raise Fault("Your crosshair moved. Choose the block again")
        if cmd.target == "block":
            _block(session, bridge, False, before=before)
        else:
            _soil(session, bridge, cmd.target == "dirt_blocks", before)
    elif cmd.action == "place" and cmd.target == "block":
        _block(session, bridge, True)
    elif cmd.action == "use" and cmd.target == "door":
        _door(session, bridge)
    elif (cmd.action == "equip" and cmd.target == "sapling"
          or cmd.action == "select" and cmd.target in tuple("123456789")):
        _equip(session, bridge, cmd.target)
    elif cmd.action == "craft" and cmd.target in _YIELD:
        _craft(session, bridge, cmd.target)
    else:
        raise Fault("I can't do that interaction")
