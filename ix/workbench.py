"""Plan a short run of 3×3 recipes before opening a crafting table."""
from .blocks import _inventory
from .craft_space import check_space
from .desktop import Fault


TOOLS = frozenset({"wooden_pickaxe", "wooden_axe", "stone_pickaxe", "stone_axe", "iron_pickaxe"})
RECIPES = TOOLS | {"stick", "planks", "furnace"}


def _check(products, limit):
    if (not isinstance(products, (list, tuple)) or not 1 <= len(products) <= limit
            or any(not isinstance(p, str) or p not in RECIPES for p in products)):
        raise Fault("Choose a supported crafting table recipe")


def plan_tools(state, products):
    """Reserve shared materials across recipes, including explicit sticks."""
    _check(products, 5)
    counts = _inventory(state)
    logs = sum(n for name,n in counts.items() if name.endswith("_log") and not name.startswith("stripped_"))
    boards = sum(n for name,n in counts.items() if name.endswith("_planks"))
    sticks = counts["stick"]
    needed = 3 * sum(p.startswith("stone_") for p in products) + 8 * products.count("furnace")
    if needed > counts["cobblestone"]:
        raise Fault(f"I need {needed} cobblestone for those recipes")
    ingots = 3 * products.count("iron_pickaxe")
    if ingots > counts["iron_ingot"]:
        raise Fault(f"I need {ingots} iron ingots for those tools")
    batches = []

    def make_planks():
        nonlocal logs, boards
        if logs < 1:
            raise Fault("I need more planks or an unstripped log")
        logs -= 1
        boards += 4
        batches.append("planks")

    def use_boards(n):
        nonlocal boards
        if boards < n:
            make_planks()
        boards -= n

    for product in products:
        if product == "planks":
            make_planks()
            continue
        if product == "furnace":
            batches.append(product)
            continue
        if product == "stick" or sticks < 2:
            use_boards(2)
            sticks += 4
            batches.append("stick")
        if product in TOOLS:
            if product.startswith("wooden_"):
                use_boards(3)
            sticks -= 2
            batches.append(product)
    check_space(state, batches, table=True)
    return tuple(batches)


def make_tools(session, bridge, products):
    """Execute the expanded batches while the same crafting table stays open."""
    _check(products, 15)
    made = []
    for index, product in enumerate(products, 1):
        session.check()
        if not session.table_open:
            raise Fault("Open a crafting table first")
        label = "sticks" if product == "stick" else product.replace("_", " ")
        session.progress(f"Making {label}   ·   {index}/{len(products)}", "Crafting")
        result = bridge.workbench(product)
        session.check()
        actual = result.get("product")
        count = 4 if product in {"stick", "planks"} else 1
        if result.get("craft") != "done":
            raise Fault(result.get("reason") or "Check the crafting table grid")
        if (type(result.get("count")) is not int or result["count"] != count
                or not isinstance(actual, str)
                or not (actual.endswith("_planks") if product == "planks" else actual == product)):
            raise Fault("I couldn't confirm the requested crafting result")
        made.append(label if count == 1 else f"{count} {label}")
    summary = ", ".join(made)
    session.report("Made " + summary)
    return summary
