"""Bounded local A* over the companion's observed Minecraft floor surfaces."""
from dataclasses import dataclass
from heapq import heappop, heappush
import math

from .desktop import Fault


@dataclass(frozen=True)
class Segment:
    x: float
    z: float
    y: float  # Standing foot height at the endpoint.
    kind: str


_FACING = {(1, 0): "east", (0, 1): "south", (-1, 0): "west", (0, -1): "north"}
_DIRECTIONS = (*_FACING, (1, 1), (-1, 1), (-1, -1), (1, -1))
_EXTRA = {"walk": 0, "step": .25, "jump": 2., "drop": 1.25}


def _cell(point):
    return math.floor(point[0]), math.floor(point[1])


def _center(cell):
    return cell[0]+.5, cell[1]+.5


def _swept(a, b, radius=.3):
    """All columns touched by a moving square, including diagonal corners.

    Intersect the center line with each tile expanded by the player radius.
    Merely touching the boundary of a block is allowed by Minecraft.
    """
    dx, dz = b[0]-a[0], b[1]-a[1]
    for x in range(math.floor(min(a[0], b[0])-radius), math.floor(max(a[0], b[0])+radius)+1):
        for z in range(math.floor(min(a[1], b[1])-radius), math.floor(max(a[1], b[1])+radius)+1):
            lo, hi = 0., 1.
            for delta, offset in ((dx, x-a[0]), (dz, z-a[1])):
                left, right = offset-radius, offset+1+radius
                if abs(delta) < 1e-9:
                    if left >= -1e-9 or right <= 1e-9:
                        break
                else:
                    t0, t1 = left/delta, right/delta
                    lo, hi = max(lo, min(t0, t1)), min(hi, max(t0, t1))
                    if hi-lo <= 1e-9:
                        break
            else:
                yield x, z


class _Grid:
    def __init__(self, view):
        self.floor, self.ceiling = {}, {}
        self.x0, self.z0 = view["x0"], view["z0"]
        rows = view["terrain"]
        if not rows or len(rows) > 21 or not 1 <= len(rows[0]) <= 21:
            raise Fault("I couldn't check the local terrain")
        self.x1 = self.x0 + len(rows[0]) - 1
        self.z1 = self.z0 + len(rows) - 1
        for j, row in enumerate(rows):
            if len(row) != len(rows[0]):
                raise Fault("Incomplete terrain row")
            for i, tile in enumerate(row):
                if tile not in (".", "i"):
                    continue
                h, c = view["heights"][j][i], view["ceiling"][j][i]
                if h is None or c is None or not math.isfinite(h) or not math.isfinite(c) or c-h < 1.8:
                    continue
                cell = self.x0+i, self.z0+j
                self.floor[cell], self.ceiling[cell] = h, c
        self.stairs = {(s["x"], s["z"]): s["facing"] for s in view.get("steps", ())}

    def flat(self, a, b):
        h = self.floor.get(_cell(a))
        if h is None:
            return False
        low = high = h
        top = math.inf
        for cell in _swept(a, b):
            if cell not in self.floor or cell in self.stairs:
                return False
            low, high = min(low, self.floor[cell]), max(high, self.floor[cell])
            top = min(top, self.ceiling[cell])
        return high-low <= .125 and top-high >= 1.8

    def recenter(self, point):
        """Retreat from an overhanging toe without stepping off the high cell."""
        cell = _cell(point)
        if cell not in self.floor or cell in self.stairs:
            return False
        y = self.floor[cell]
        return all(c in self.floor and c not in self.stairs and
                   y-1 <= self.floor[c] <= y+.125 and self.ceiling[c] >= y+1.8
                   for c in _swept(point, _center(cell)))

    def edge(self, a, b):
        if a not in self.floor or b not in self.floor:
            return None
        dx, dz = b[0]-a[0], b[1]-a[1]
        dy = self.floor[b]-self.floor[a]
        if dx and dz:
            # Both neighboring columns must admit the entire player.
            return "walk" if abs(dy) <= .125 and self.flat(_center(a), _center(b)) else None
        head = min(self.ceiling[a], self.ceiling[b])
        if head - max(self.floor[a], self.floor[b]) < 1.8:
            return None
        if a in self.stairs or b in self.stairs:
            # Straight bottom stairs are reported at their *upper* level.
            # Cross them along the rise, never sideways from a lower tile.
            high = b if dy > 0 else a
            uphill = (dx, dz) if dy > 0 else (-dx, -dz)
            if abs(dy) > .6:
                if abs(dy) > 1.0625 or self.stairs.get(high) != _FACING[uphill]:
                    return None
            directions = {_FACING[dx, dz], _FACING[-dx, -dz]}
            return "step" if all(self.stairs.get(c) in directions for c in (a,b) if c in self.stairs) else None
        if abs(dy) <= .125:
            return "walk"
        if abs(dy) <= .6:
            return "step"
        if not -1 <= dy <= 1:
            return None
        # A landing at the lip of a hole isn't safe. Reserve the next column
        # for residual horizontal movement before and just after landing.
        beyond = b[0]+dx, b[1]+dz
        if beyond not in self.floor or beyond in self.stairs or abs(self.floor[beyond]-self.floor[b]) > .125:
            return None
        if dy > 0:
            # ~1.25 block jump apex plus the player's 1.8 block height.
            return "jump" if min(head, self.ceiling[beyond]) - self.floor[a] >= 3.08 else None
        return "drop" if self.ceiling[beyond] - self.floor[a] >= 1.8 else None


def _segments(grid, start, cells):
    """Keep vertical transitions separate. Straighten only checked level runs."""
    result = []
    current = start
    i = 0
    while i < len(cells):
        a = cells[i]
        j = i
        while j+1 < len(cells) and grid.edge(cells[j], cells[j+1]) == "walk":
            j += 1
        if j > i:
            for k in range(j,i,-1):
                if grid.flat(current, _center(cells[k])):
                    result.append(Segment(*_center(cells[k]), grid.floor[cells[k]], "walk"))
                    current, i = _center(cells[k]), k
                    break
            else:
                # Start very near a corner. Return to this tile's center
                # before following a path proven clear from there.
                if current == _center(a) or not grid.recenter(current):
                    raise Fault("I couldn't get clear of the corner")
                current = _center(a)
                result.append(Segment(*current, grid.floor[a], "walk"))
            continue
        if math.dist(current, _center(a)) > .10 or (len(cells) == 1 and current != _center(a)):
            if a not in grid.stairs and not grid.recenter(current):
                raise Fault("Move a little farther from the edge")
            current = _center(a)
            result.append(Segment(*current, grid.floor[a], "walk"))
        if i+1 == len(cells):
            break
        b = cells[i+1]
        current = _center(b)
        result.append(Segment(*current, grid.floor[b], grid.edge(a,b)))
        i += 1
    return result


def plan(view, x, z, radius, *, target_y=None):
    """Return a path to the approach radius or a reachable observation edge."""
    if (not all(math.isfinite(v) for v in (x,z,radius)) or not 0 <= radius <= 10
            or target_y is not None and not math.isfinite(target_y)):
        raise Fault("Invalid destination")
    if view.get("flying") or not view.get("grounded", True):
        raise Fault("Stand on solid ground before walking")
    grid = _Grid(view)
    position, goal = (view["x"], view["z"]), (x,z)
    origin, destination = _cell(position), _cell(goal)
    if origin not in grid.floor or abs(grid.floor[origin]-view["y"]) > (.5 if origin in grid.stairs else .125):
        raise Fault("I couldn't confirm your footing")
    focus = view.get("focus") or {}
    # An oak's first two rings can be entirely unwalkable. The companion
    # has already ray-tested the low trunk from the current eye position.
    # Allow leaves only in the gap *after* the stopping point. They remain
    # obstacles to every movement edge and the full swept player body.
    canopy = (focus.get("visible") is True and focus.get("id","").endswith(("_log","_stem"))
              and (focus["x"], focus["z"]) == destination and focus["y"] == target_y
              and focus["aim"] - target_y <= 1.25)

    def reached(point):
        if math.dist(point, goal) > radius:
            return False
        if target_y is not None and abs(grid.floor[_cell(point)]-target_y) > .6:
            return False
        # A target block can itself be impassable, but don't stop on the
        # opposite side of a wall simply because it falls within the radius.
        return all(c == destination or c in grid.floor or
                   canopy and max(abs(c[0]-destination[0]), abs(c[1]-destination[1])) <= 2
                   for c in _swept(point, goal, .001))

    if reached(position):
        return []
    distant = not (grid.x0 <= destination[0] <= grid.x1 and grid.z0 <= destination[1] <= grid.z1)
    # Aim down the actual bearing on a clear, level approach. A path
    # restricted to grid centers otherwise zigzags at each map boundary.
    if distant and (target_y is None or abs(target_y-view["y"]) <= .6):
        dx, dz = x-position[0], z-position[1]
        distance = math.hypot(dx,dz)
        length = min(distance-radius, 10*distance/max(abs(dx),abs(dz)))
        endpoint = position[0]+length*dx/distance, position[1]+length*dz/distance
        if length > .1 and grid.flat(position,endpoint):
            return [Segment(*endpoint,grid.floor[_cell(endpoint)],"walk")]

    def boundary(cell):
        if distant and (cell[0] in (grid.x0,grid.x1) or cell[1] in (grid.z0,grid.z1)):
            return True
        # The companion also has a four-block vertical observation limit.
        if target_y is None or abs(target_y-view["y"]) < 4:
            return False
        change = grid.floor[cell] - view["y"]
        return abs(change) >= 3.875 and change*(target_y-view["y"]) > 0

    def estimate(cell):
        return max(0., math.dist(_center(cell), goal) - radius)

    best = {origin: 0.}
    parent = {origin: None}
    queue = [(estimate(origin), estimate(origin), 0., origin)]
    frontier = None
    while queue:
        _, _, cost, a = heappop(queue)
        if cost != best[a]:
            continue
        if reached(_center(a)):
            break
        if frontier is None and a != origin and boundary(a):
            frontier = a
        for dx,dz in _DIRECTIONS:
            b = a[0]+dx, a[1]+dz
            base = cost + math.hypot(dx,dz)
            if base >= best.get(b, math.inf):
                continue
            kind = grid.edge(a,b)
            if not kind:
                continue
            new = base + _EXTRA[kind]
            if new < best.get(b, math.inf):
                parent[b], best[b] = a, new
                remaining = estimate(b)
                heappush(queue, (new+remaining, remaining, new, b))
    else:
        if frontier is None:
            raise Fault("I couldn't find a safe way through")
        a = frontier
    cells = []
    while a is not None:
        cells.append(a)
        a = parent[a]
    return _segments(grid, position, cells[::-1])


def validate(view, start, seg):
    """Recheck a segment against the latest observation, including in flight."""
    if (view.get("flying") or view.get("world") != start.get("world")
            or view.get("tick",0) < start.get("tick",0)):
        return False
    grid = _Grid(view)
    src, dst = (start["x"],start["z"]), (seg.x,seg.z)
    a, b = _cell(src), _cell(dst)
    if grid.floor.get(b) != seg.y:
        return False
    here = view["x"],view["z"]
    dx, dz = dst[0]-src[0], dst[1]-src[1]
    length = math.hypot(dx,dz)
    if not .001 < length <= 30:
        return False
    mx, mz = here[0]-src[0], here[1]-src[1]
    progress = (mx*dx + mz*dz) / length
    if abs(mx*dz-mz*dx)/length > .18 or not -.12 <= progress <= length+.48:
        return False
    if seg.kind == "walk":
        if a == b and a in grid.stairs:
            return _cell(here) == a and abs(view["y"]-seg.y) <= .5
        if a == b and dst == _center(a) and _cell(here) == a:
            return abs(view["y"]-seg.y) <= .125 and grid.recenter(here)
        return abs(view["y"]-seg.y) <= .125 and grid.flat(here,dst)
    if (abs(a[0]-b[0])+abs(a[1]-b[1]) != 1 or math.dist(src,_center(a)) > .13
            or grid.edge(a,b) != seg.kind):
        return False
    # A center line can stay inside its tolerance while a shoulder moves
    # beyond the narrow landing strip. Check the body at its actual position.
    beyond = 2*b[0]-a[0], 2*b[1]-a[1]
    allowed = {a,b,beyond} if seg.kind in {"jump","drop"} else {a,b}
    if not set(_swept(here,here)) <= allowed:
        return False
    low, high = sorted((grid.floor[a],seg.y))
    if a in grid.stairs:
        low = min(low,grid.floor[a]-.5)
    if seg.kind == "jump":
        high = grid.floor[a]+1.30
    return low-.125 <= view["y"] <= high+.125
