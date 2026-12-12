"""Short, local routes through one wooden doorway in a private game."""
from collections import deque
from dataclasses import dataclass
import math

from .desktop import Fault
from .glide import glide


def _pos(view):
    return view["x"], view["z"]


def _cell(view):
    return tuple(map(math.floor, _pos(view)))


def _identity(door):
    return door["x"], door["y"], door["z"], door["axis"]


def planned_door(session):
    """Both house and door commands select the lower half of the entrance."""
    match getattr(session, "plan_target", None):
        case ("door" | "house", coords):
            return coords
    return None


def _along(door, n):
    if door["axis"] == "x":
        return door["x"] + n, door["z"]
    return door["x"], door["z"] + n


def _center(cell, door=None):
    x, z = cell
    if door:
        # An open door still occupies 3/16 of a block on its hinge side.
        offset = door["panelOffset"]
        if abs(offset) > .1:
            raise Fault("Can't tell which side the door opens toward")
        if door["axis"] == "x":
            z += offset
        else:
            x += offset
    return x + .5, z + .5


def _tile(view, cell):
    col, row = cell[0] - view["x0"], cell[1] - view["z0"]
    grid = view["terrain"]
    if 0 <= row < len(grid) and 0 <= col < len(grid[row]):
        return grid[row][col], view["heights"][row][col]
    return "#", None


def _exterior(view, door):
    """Find the nearest open sky on one side, allowing for a covered stoop."""
    sides = []
    for sign in (1, -1):
        if _tile(view, _along(door, -sign))[0] != "i":
            continue
        for distance in (1, 2, 3):
            tile, _ = _tile(view, _along(door, sign*distance))
            if tile == ".":
                sides.append(sign*distance)
            if tile != "i":
                break
    return sides[0] if len(sides) == 1 else None


class Memory:
    """Remember a witnessed entry, never a guess based on a nearby door."""
    def __init__(self):
        self.world = self.entry = self.previous = None
        self.table = self.mine = None
        self.last_target = None

    def observe(self, view):
        if self.world != view.get("world"):
            self.__init__()
            self.world = view.get("world")
        previous, self.previous = self.previous, _pos(view)
        if previous is None or math.dist(previous, self.previous) > 4:
            self.entry = None
            return
        for door in view["doors"]:
            if not (door["wood"] and door["open"]) or abs(door["y"] - view["y"]) > 1.1:
                continue
            axis = 0 if door["axis"] == "x" else 1
            center = _center(_along(door, 0))
            a, b = previous[axis] - center[axis], self.previous[axis] - center[axis]
            if (a >= 0) == (b >= 0):
                continue
            # Intersect the actual motion segment with the doorway plane.
            left, right = previous[1-axis], self.previous[1-axis]
            if abs(left + a/(a-b)*(right-left) - center[1-axis]) > .42:
                continue
            side = _exterior(view, door)
            if side:
                self.entry = _identity(door) if (b-a)*side < 0 else None
                break


def _passable(view, a, b):
    """Require a supported, dry landing with headroom, even through the door."""
    _, start = _tile(view, a)
    _, end = _tile(view, b)
    if start is None or end is None:
        return False
    if abs(end-start) <= .6:
        return True
    # A straight stair can raise the player one block in two half steps.
    # A dirt path is itself one sixteenth of a block lower than grass.
    if abs(end-start) > 1.0625:
        return False
    low, high = (a, b) if start < end else (b, a)
    delta = high[0] - low[0], high[1] - low[1]
    facing = {(1,0):"east", (-1,0):"west", (0,1):"south", (0,-1):"north"}.get(delta)
    return any(_pos(step) == high and step.get("facing") == facing
               for step in view.get("steps", ()))


def _approach(view, target, entering):
    """Only four-way movement. Do not cut through corners or other doors."""
    start = _cell(view)
    allowed = {".", "i"} if entering else {"i"}
    todo, seen = deque([[start]]), {start}
    while todo:
        path = todo.popleft()
        x,z = path[-1]
        if (x,z) == target:
            return path
        if len(path) > 12:
            continue
        for cell in ((x+1,z), (x-1,z), (x,z+1), (x,z-1)):
            if (cell not in seen and _tile(view,cell)[0] in allowed
                    and _passable(view, (x,z), cell)):
                seen.add(cell)
                todo.append(path + [cell])
    return None


@dataclass
class Route:
    door: dict
    approach: list
    crossing: list


def _select(view, entering, memory, expected=None):
    origin = _cell(view)
    position = _tile(view, origin)[0]
    if position not in (".", "i", "d"):
        raise Fault("Stand on clear ground beside the doorway")
    if not entering and position == ".":
        raise Fault("You already appear to be outside")
    choices = []
    for door in view["doors"]:
        if not door["wood"] or not door["visible"]:
            continue
        if expected is not None and _identity(door)[:3] != expected:
            continue
        if not entering and memory.entry and _identity(door) != memory.entry:
            continue
        side = _exterior(view, door)
        if not side:
            continue
        x,z = _center(_pos(door))
        yaw = math.degrees(math.atan2(view["x"]-x, z-view["z"]))
        angle = abs((yaw - view["yaw"] + 180) % 360 - 180)
        on_threshold = position == "d"
        if on_threshold and (_pos(door) != origin or not door["open"]):
            continue
        if entering and angle > 35 and not on_threshold:
            continue
        outward = 1 if side > 0 else -1
        direction = -outward if entering else outward
        staging = _along(door, -direction)
        path = [origin] if on_threshold else _approach(view, staging, entering)
        if not path:
            continue
        end = 1 if entering else abs(side)
        crossing = [_along(door, n*direction) for n in range(0 if on_threshold else -1, end+1)]
        if not all(_passable(view, a,b) for a,b in zip(crossing, crossing[1:])):
            continue
        choices.append((angle, Route(door, path, crossing)))
    if not choices:
        if expected is not None:
            raise Fault("I can't confirm a safe route through the selected door")
        if not entering and memory.entry:
            raise Fault("I can't confirm the way back through your last door")
        raise Fault("I need a clear wooden doorway with safe ground on both sides")
    choices.sort(key=lambda option: option[0])
    if len(choices) > 1 and choices[1][0] - choices[0][0] < 12:
        raise Fault("Two doors look possible. Face the one you want")
    return choices[0][1]


def traverse(session, bridge, entering):
    """Keep the original doorway and check a fresh observation after each step."""
    session.progress("Checking the house entrance" if entering else "Finding the way back outside", "Planning")
    memory = session.memory
    view = bridge.read("near")
    memory.observe(view)
    route = _select(view, entering, memory, planned_door(session) if entering else None)
    door = route.door
    remaining = 30

    def refresh():
        nonlocal view, door
        current = bridge.read("near")
        if current.get("world") != view.get("world"):
            raise Fault("World changed")
        view = current
        memory.observe(view)
        match = next((d for d in view["doors"] if _identity(d) == _identity(door)), None)
        if not match or not match["wood"] or (door["open"] and not match["open"]):
            raise Fault("The doorway changed. Movement stopped")
        door = match

    def follow(cells, crossing=False):
        nonlocal remaining
        goal = _center(cells[-1], door if crossing or cells[-1] == route.crossing[0] else None)

        def check_path():
            if _cell(view) not in cells:
                raise Fault("Moved off the route to the door")
            for cell in cells:
                tile, _ = _tile(view, cell)
                if tile not in {".","i"} and not (crossing and cell == _pos(door) and tile == "d"):
                    raise Fault("Something is blocking the doorway")
            if not all(_passable(view, a,b) for a,b in zip(cells, cells[1:])):
                raise Fault("The ground by the door changed")

        def verify():
            refresh()
            check_path()
            return view, True

        stalls = 0
        tolerance = .1 if not crossing and cells[-1] == route.crossing[0] else .21
        while (distance := math.dist(_pos(view), goal)) > tolerance:
            session.check()
            # Along the travel axis walking to the exact staging point can
            # produce a needless turn. Across it the hinge leaves little room.
            lateral = 1 if door["axis"] == "x" else 0
            if tolerance == .1 and distance <= .25 and abs(_pos(view)[lateral]-goal[lateral]) <= .075:
                return
            if not remaining:
                raise Fault("Reached the door movement limit")
            remaining -= 1
            check_path()
            # Keep short, individually checked steps for stairs and precise
            # final corrections. A level run uses a single guarded key hold.
            if (distance > .65 and hasattr(bridge, "rotate")
                    and all(abs(_tile(view, c)[1] - view["y"]) <= .125 for c in cells)):
                glide(bridge, *goal, verify)
            else:
                bridge.walk_to(*goal)
                refresh()
            improvement = distance - math.dist(_pos(view), goal)
            stalls = stalls + 1 if improvement < .03 else 0
            if stalls >= 2 or improvement < -.2:
                raise Fault("I couldn't move closer to the door")

    session.progress("Walking to the door", "Walking")
    # Stop at each turn, with a straight approach to the middle of the gap.
    path = route.approach
    i = 0
    if path[0] != _pos(door) and (len(path) == 1 or math.dist(_pos(view), _center(path[0])) > .25):
        follow(path[:1])
    while i < len(path)-1:
        j = i+1
        while j+1 < len(path) and (path[i][0] == path[j+1][0] or path[i][1] == path[j+1][1]):
            j += 1
        follow(path[i:j+1])
        i = j
    if not door["visible"]:
        raise Fault("I lost sight of the door")
    if not door["open"]:
        if not all(_passable(view, a,b) for a,b in zip(route.crossing, route.crossing[1:])):
            raise Fault("The way through the doorway is blocked")
        session.check()
        session.progress("Opening the wooden door", "Using")
        bridge.use_door(door)
        refresh()
    if not door["open"]:
        raise Fault("The door didn't open")
    session.progress("Going inside" if entering else "Going outside", "Walking")
    follow(route.crossing, crossing=True)
    if _tile(view, _cell(view))[0] != ("i" if entering else "."):
        raise Fault("I couldn't confirm the other side of the door")
    memory.entry = _identity(door) if entering else None
    session.report("You're inside the house" if entering else "You're back outside")
