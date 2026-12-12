"""Dispatch reviewed resource goals to the local, observation-driven controller."""
import math
import time

from . import diamonds, goals, home
from .desktop import Fault


def current(session):
    """Use the last explicit objective in this save, never a pending movement."""
    bridge = session.bridge
    if not bridge or getattr(bridge, "supports_mining", False) is not True or session.inventory_open or session.table_open:
        return None
    key = home._identity(bridge.read("state"))
    resource, regular = diamonds._file(key), goals._path(key)
    if not resource.is_file() or regular.is_file() and regular.stat().st_mtime_ns > resource.stat().st_mtime_ns:
        return None
    return diamonds.status(session, bridge)


def run(session, command):
    bridge = session.bridge
    if getattr(bridge, "supports_mining", False) is not True:
        raise Fault("Restart the InputX instance with the updated Fabric companion for diamond searches.")
    if command.action == "ore_view":
        view = bridge.read("ores")
        visible = [o for o in view["ores"] if o["id"] in diamonds._ORES]
        if not visible:
            session.report("No exposed diamonds visible within reach. Say get diamonds to start mining.")
            return
        distance = min(math.dist((view["x"], view["eye"], view["z"]),
                                 (o["aimX"], o["aim"], o["aimZ"])) for o in visible)
        session.report(f'Exposed diamond ore   ·   {len(visible)} in reach   ·   nearest {distance:.1f} blocks')
        return
    if command.action != "diamonds":
        raise ValueError("Unknown resource goal")
    count = int(command.target)
    if command.after == "total":
        from .blocks import _inventory
        owned = _inventory(bridge.read("state"))["diamond"]
        if owned >= count:
            session.report(f"Already carrying {owned} diamonds")
            return
        count -= owned
    session.progress(f"Collect {count} new diamond{'s' if count != 1 else ''}   ·   Checking tools", "Goal")
    session.check()
    session.deadline = time.monotonic() + 20*60
    diamonds.run(session, bridge, count)


def prepare_pick(session, bridge):
    """Make a pick from supplies verified by the workbench controller."""
    from .mining_tools import craft_pick
    from .prospect import table
    table(session, bridge)
    craft_pick(session, bridge, "iron_pickaxe")
