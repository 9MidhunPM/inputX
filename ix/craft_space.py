"""Simulate the vanilla slot changes of already planned crafting batches."""

from .desktop import Fault


# Both menus list storage before the hotbar. Quick-moving a crafting result
# scans those slots backwards, merging before filling an empty slot.
_MENU = (*range(9, 36), *range(9))
_RESULT = _MENU[::-1]
_EMPTY = ("air", 0)
_INPUTS = {
    "planks": ("log",),
    "stick": ("plank",) * 2,
    "crafting_table": ("plank",) * 4,
    "furnace": ("cobblestone",) * 8,
    "torch": ("fuel", "stick"),
    "wooden_pickaxe": ("plank",) * 3 + ("stick",) * 2,
    "wooden_axe": ("plank",) * 3 + ("stick",) * 2,
    "stone_pickaxe": ("cobblestone",) * 3 + ("stick",) * 2,
    "iron_pickaxe": ("iron_ingot",) * 3 + ("stick",) * 2,
    "stone_axe": ("cobblestone",) * 3 + ("stick",) * 2,
}


def _matches(item, kind):
    if kind == "log":
        return item.endswith("_log") and not item.startswith("stripped_")
    if kind == "plank":
        return item.endswith("_planks")
    if kind == "fuel":
        return item in {"coal", "charcoal"}
    return item == kind


def _take(slots, kind, order):
    for index in order:
        item, count = slots[index]
        if count and _matches(item, kind):
            slots[index] = (item, count - 1) if count > 1 else _EMPTY
            return item
    raise Fault("I couldn't reserve ordinary ingredients for the whole recipe")


def _store(slots, product, source):
    item = source.removesuffix("_log") + "_planks" if product == "planks" else product
    remaining = 4 if product in {"planks", "stick", "torch"} else 1
    if not product.endswith(("_pickaxe", "_axe")):
        for index in _RESULT:
            name, count = slots[index]
            if name == item and count < 64:
                amount = min(remaining, 64 - count)
                slots[index] = (name, count + amount)
                remaining -= amount
                if not remaining:
                    return tuple(slots)
    # Every output fits in one stack and the batch started with a free slot.
    index = next(i for i in _RESULT if slots[i] == _EMPTY)
    slots[index] = (item, remaining)
    return tuple(slots)


def check_space(state, batches, *, table=False):
    """The companion requires one free slot at the start of *each* batch."""
    items = state["items"]
    if items.count("air") >= len(batches):
        return
    layouts = {tuple(zip(items, state["counts"]))}
    for product in batches:
        outcomes = set()
        for layout in layouts:
            if _EMPTY not in layout:
                raise Fault("Free another inventory slot before crafting the whole recipe")
            slots = list(layout)
            chosen = [_take(slots, kind, _MENU) for kind in _INPUTS[product]]
            outcomes.add(_store(slots, product, chosen[0]))
            if table or state.get("creative") is True:
                continue
            # Craft.book may auto-fill the same ingredients from hotbar
            # stacks first. The unlocked recipes are known only in-game.
            slots = list(layout)
            for item in chosen:
                _take(slots, item, range(36))
            outcomes.add(_store(slots, product, chosen[0]))
        layouts = outcomes
