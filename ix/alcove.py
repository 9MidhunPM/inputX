"""Make room beside a mining landing without moving or extending the route."""
from dataclasses import replace

from . import dig_route, mining, mining_tools
from .desktop import Fault
from .terrain import _Grid


class _SideCut:
    """Narrow the existing mining controller's allowance for workstation cuts."""

    def __init__(self, bridge, start):
        self.bridge = bridge
        self.start = self.previous = start
        self.needed = 0

    def __getattr__(self, name):
        return getattr(self.bridge, name)

    def read(self, kind):
        view = self.bridge.read(kind)
        mining_tools._check(view, self.previous)
        mining_tools._check(view, self.start)
        if view["signals"]["health"] < self.start["signals"]["health"]:
            raise Fault("You took damage. I stopped preparing the workstation")
        self.previous = view
        if kind == "quarry" and "tunnel" not in view:
            raise Fault("I couldn't verify the floor beside the staircase")
        if kind == "block" and view["hit"]:
            material = view["hit"]["id"]
            if material not in mining._ROCK | mining._DIRT:
                raise Fault("I won't remove ore or other blocks to make room for a workstation")
            slot = mining._tool(view, material, False)
            item = view["items"][slot]
            if item != "air" and (item not in mining._PICKS or len(view.get("remaining", ())) != 36
                                  or view["remaining"][slot] < self.needed + 2):
                raise Fault("Equip a pickaxe with enough durability to clear the side alcove")
        return view


def prepare(session, bridge):
    """Return a verified station site. Only NoSite permits opening one side strip."""
    session.check()
    start = bridge.read("terrain")
    mining_tools._check(start)
    try:
        return mining_tools._site(session, bridge, start)
    except mining_tools.NoSite:
        pass

    stair = mining.current_route(session, start)
    if (not stair or len(stair.path) < 3 or not stair.direction
            or mining._feet(start) != stair.path[-1] or not mining._centered(start)):
        raise Fault("Stand at the center of the last mining landing")
    x,y,z = stair.path[-1]
    a,b,c = stair.path[-2]
    if b != y or _Grid(start).edge((x,z),(a,c)) != "walk":
        raise Fault("The way back along the mining landing changed")
    dx,dz = stair.direction
    reserved = dig_route._reserved(stair.path)
    reserved.update((x+i*dx,z+i*dz) for i in (-1,1,2))
    guard = _SideCut(bridge, start)
    view = guard.read("quarry")
    options = dig_route._headings(view, True, stair.path[-1], reserved)
    choices = []
    for direction in ((-dz,dx),(dz,-dx)):
        if direction in options:
            pair = options[direction]
            cuts = sum(dy+1 for dy in (pair["near"],pair["far"]) if dy != 3)
            if cuts:
                choices.append((cuts, direction))
    if not choices:
        raise Fault("No safe spot to open a side alcove beside the mining route")
    guard.needed, direction = min(choices)
    side = replace(stair, direction=direction)
    seen = set()
    while (target := mining._next_cut(view, side, level=True)) is not None:
        session.check()
        if guard.needed <= 0 or target in seen or "air" not in view["items"]:
            raise Fault("I couldn't safely finish clearing the side alcove")
        session.progress("Clearing a side alcove for the workstation", "Mining")
        session.waypoint(*(n+.5 for n in target))
        mining._cut(session, guard, side, target, level=True, diamonds=False)
        seen.add(target)
        guard.needed -= 1
        view = guard.read("quarry")
    session.check()
    terrain = guard.read("terrain")
    mining._landing(terrain, stair.path[-1], direction, level=True)
    return mining_tools._site(session, bridge, terrain)
