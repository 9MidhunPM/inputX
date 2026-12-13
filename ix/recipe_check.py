"""Read-only recipe checks using the same plans as real crafting."""
from .blocks import craft_plan
from .desktop import Fault
from .station import _standing, _table, table_slot
from .workbench import TOOLS, plan_tools


RECIPE_ITEMS = ("planks", "stick", "crafting_table", "torch", *sorted(TOOLS))
_LABELS = {"planks": "4 planks", "stick": "4 sticks", "torch": "4 torches"}


def check_recipe(session, item):
    """Check one fresh snapshot. Never open a menu or reserve a workstation."""
    if item not in RECIPE_ITEMS:
        raise ValueError("Choose a supported recipe.")
    bridge = session.bridge
    tool = item in TOOLS
    if not bridge or tool and not bridge.supports_survival:
        return "Open the InputX single-player instance to check this recipe."
    if session.inventory_open or session.table_open:
        return "Close the menu before checking this recipe."

    session.check()
    view = bridge.read("tables" if tool else "state")
    session.check()
    label = _LABELS.get(item, item.replace("_", " "))
    try:
        if any(not isinstance(name, str) or (name == "air") != (count == 0)
               for name, count in zip(view["items"], view["counts"])):
            raise Fault("I couldn't check your inventory")
        plan = (plan_tools if tool else craft_plan)(view, [item])
        if tool:
            _standing(view)
            if not view["tables"] and "crafting_table" in view["items"]:
                return f"{label.capitalize()} · Place your crafting table first."
            _table(view, getattr(session.memory, "table", None))
            table_slot(view)
    except Fault as error:
        return f"{label.capitalize()} · {error}"
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise Fault("I couldn't check the inventory or crafting table.") from error

    first = {"planks": "planks", "stick": "sticks"}
    hint = f" · Make {first[plan[0]]} first" if len(plan) > 1 else ""
    return f"Ready to craft {label}{hint}"
