"""Bounded local A* over the companion's observed Minecraft floor surfaces."""
from dataclasses import dataclass
from heapq import heappop, heappush
import math

from .desktop import Fault


class StartBlocked(Fault):
    """The current map cannot establish a walkable starting position."""


@dataclass(frozen=True)
class Segment:
    x: float
    z: float
    y: float  # Standing foot height at the endpoint.
    kind: str


class RouteHistory:
    """Remember intermediate destinations for just one approach, never walkable tiles."""

    def __init__(self):
        self.waypoint = None
        self.observations = set()

    def remember(self, grid, height, waypoint):
        self.observations.add((grid.x0, grid.z0, grid.x1, grid.z1, height))
        self.waypoint = (waypoint, grid.floor[waypoint]) if waypoint else None

    def explored(self, grid, cell, margin):
        """Was the area beyond this edge already inside an earlier scan?"""
        x, z = cell
        y = grid.floor[cell]
        # Look one column past the map, including the braking margin on ice.
        if x == grid.x0 + margin:
            x = grid.x0 - 1
        elif x == grid.x1 - margin:
            x = grid.x1 + 1
        if z == grid.z0 + margin:
            z = grid.z0 - 1
        elif z == grid.z1 - margin:
            z = grid.z1 + 1
        # A vertical limit that used to be inside a previous four-block
        # scan is not a new way down just because the player jumped up.
        return any(x0 <= x <= x1 and z0 <= z <= z1 and abs(y-h) < 3.875
                   for x0, z0, x1, z1, h in self.observations)


_FACING = {(1, 0): "east", (0, 1): "south", (-1, 0): "west", (0, -1): "north"}
_DIRECTIONS = (*_FACING, (1, 1), (-1, 1), (-1, -1), (1, -1))
_EXTRA = {"walk": 0, "step": .25, "jump": 2., "drop": 1.25, "terrace": 1.5}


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
    def __init__(self, view, *, terraces=False):
        self.terraces = terraces
        self.floor, self.ceiling = {}, {}
        self.x0, self.z0 = view["x0"], view["z0"]
        rows = view["terrain"]
        if not rows or len(rows) > 21 or not 1 <= len(rows[0]) <= 21:
            raise Fault("I couldn't check the local terrain")
        self.ice = set()
        if "slippery" in view:
            surface = view["slippery"]
            if (not isinstance(surface,list) or len(surface) != len(rows)
                    or any(not isinstance(r,str) or len(r) != len(rows[0]) or set(r)-set(".i")
                           for r in surface)):
                raise Fault("Invalid ice map")
            self.ice = {(self.x0+i, self.z0+j) for j,row in enumerate(surface)
                        for i,mark in enumerate(row) if mark == "i"}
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

    def flat(self, a, b, radius=.3):
        h = self.floor.get(_cell(a))
        if h is None:
            return False
        low = high = h
        top = math.inf
        icy = False
        for cell in _swept(a, b, radius):
            if cell not in self.floor or cell in self.stairs:
                return False
            icy |= cell in self.ice
            low, high = min(low, self.floor[cell]), max(high, self.floor[cell])
            top = min(top, self.ceiling[cell])
        if icy and radius < .6:
            # Allow for sideways drift. The movement loop separately
            # reserves enough level surface to coast after releasing W.
            return self.flat(a, b, .6)
        return high-low <= .125 and top-high >= 1.8

    def recenter(self, point):
        """Retreat from an overhanging toe without stepping off the high cell."""
        cell = _cell(point)
        if cell not in self.floor or cell in self.stairs:
            return False
        if self.ice and any(c in self.ice for c in _swept(point, _center(cell))):
            return self.flat(point, _center(cell))
        y = self.floor[cell]
        return all(c in self.floor and c not in self.stairs and
                   y-1 <= self.floor[c] <= y+.125 and self.ceiling[c] >= y+1.8
                   for c in _swept(point, _center(cell)))

    def retreat(self, point, y, anchor):
        """Move inward on a tile already supporting part of the player's feet."""
        if anchor not in self.floor or anchor not in _swept(point, point):
            return False
        height = self.floor[anchor]
        if abs(height-y) > .125:
            return False
        # The footprint must keep overlapping this tile all the way in.
        # An unknown column might be a hazard, not merely a lower step.
        return all(c in self.floor and c not in self.stairs and c not in self.ice
                   and height-1 <= self.floor[c] <= height
                   and self.ceiling[c] >= max(y, height)+1.8
                   for c in _swept(point, _center(anchor)))

    def start(self, point, y):
        origin = _cell(point)
        if origin in self.floor:
            if abs(self.floor[origin]-y) <= (.5 if origin in self.stairs else .125):
                return origin
            if self.floor[origin] < y:
                # Minecraft can still be grounded up to 0.30 blocks past
                # the edge. The center column alone then reports a drop.
                for anchor in sorted(_swept(point, point), key=lambda c: math.dist(point, _center(c))):
                    if self.retreat(point, y, anchor):
                        return anchor
        raise StartBlocked("No clear step here. Move onto open, level ground and try again.")

    def edge(self, a, b):
        if a not in self.floor or b not in self.floor:
            return None
        dx, dz = b[0]-a[0], b[1]-a[1]
        dy = self.floor[b]-self.floor[a]
        if (dx and dz) or a in self.ice or b in self.ice:
            # No jumping, stepping or dropping onto or off of ice.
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
        if beyond not in self.floor or beyond in self.stairs or beyond in self.ice:
            return None
        runout = self.floor[beyond]-self.floor[b]
        if self.terraces and dy == -1 and runout == -1:
            # A dry staircase of full blocks has a second, checked landing.
            # Stop on the FIRST one. Never assume the staircase continues.
            return "terrace" if self.ceiling[beyond] - self.floor[a] >= 1.8 else None
        if abs(runout) > .125:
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
        # A normal jump often settles 0.13 blocks past center. Leave
        # .04 block beyond the player radius without a reverse tap.
        if math.dist(current, _center(a)) > .16 or (len(cells) == 1 and current != _center(a)):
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


def plan(view, x, z, radius, *, target_y=None, history=None):
    """Return a path to the approach radius or a reachable observation edge."""
    if (not all(math.isfinite(v) for v in (x,z,radius)) or not 0 <= radius <= 10
            or target_y is not None and not math.isfinite(target_y)):
        raise Fault("Invalid destination")
    if view.get("flying") or not view.get("grounded", True):
        raise Fault("Stand on solid ground before walking")
    grid = _Grid(view, terraces=history is not None)
    position, goal = (view["x"], view["z"]), (x,z)
    origin, destination = grid.start(position, view["y"]), _cell(goal)
    prefix = []
    if origin != _cell(position):
        position = _center(origin)
        prefix.append(Segment(*position, grid.floor[origin], "walk"))
    focus = view.get("focus") or {}
    # Low foliage may touch the trunk on all sides. Ignore it only in
    # the gap *after* stopping, never for the swept body or any step.
    canopy = 0
    if (focus.get("visible") is True and focus.get("id","").endswith(("_log","_stem"))
            and (focus["x"], focus["z"]) == destination and focus["y"] == target_y):
        if focus.get("crown") is True or focus["aim"] - target_y <= 1.25:
            canopy = 2
        elif focus["aim"] - target_y > 2.25:
            # Upper bark is visible above the inner skirt of a spruce.
            canopy = 1

    def reached(point):
        if math.dist(point, goal) > radius:
            return False
        if target_y is not None and abs(grid.floor[_cell(point)]-target_y) > .6:
            return False
        if (focus.get("kind") == "pointed" and focus.get("visible") is True
                and (focus["x"], focus["z"]) == destination):
            # The chosen block can be part of a wall. Recheck the exact
            # face on arrival. Only the route to our feet needs support.
            return abs(grid.floor[_cell(point)]-focus["y"]) <= 3
        # A target block can itself be impassable, but don't stop on the
        # opposite side of a wall simply because it falls within the radius.
        return all(c in grid.floor or
                   max(abs(c[0]-destination[0]), abs(c[1]-destination[1])) <= canopy
                   for c in _swept(point, goal, .001))

    if reached(position):
        return prefix
    # On ice, retain the outermost ring for the wider swept body check.
    margin = 1 if grid.ice else 0
    distant = not (grid.x0+margin <= destination[0] <= grid.x1-margin
                   and grid.z0+margin <= destination[1] <= grid.z1-margin)
    # Aim down the actual bearing on a clear, level approach. A path
    # restricted to grid centers otherwise zigzags at each map boundary.
    if distant and (target_y is None or abs(target_y-view["y"]) <= .6 or grid.ice):
        dx, dz = x-position[0], z-position[1]
        distance = math.hypot(dx,dz)
        horizon = 10-margin
        length = min(distance-radius, horizon*distance/max(abs(dx),abs(dz)))
        endpoint = position[0]+length*dx/distance, position[1]+length*dz/distance
        if length > .1 and grid.flat(position,endpoint):
            if history:
                history.remember(grid, view["y"], None)
            return prefix + [Segment(*endpoint,grid.floor[_cell(endpoint)],"walk")]

    def boundary(cell):
        if distant and (cell[0] in (grid.x0+margin,grid.x1-margin)
                        or cell[1] in (grid.z0+margin,grid.z1-margin)):
            return True
        # The companion also has a four-block vertical observation limit.
        if target_y is None or abs(target_y-view["y"]) < 4:
            return False
        change = grid.floor[cell] - view["y"]
        if abs(change) >= 3.875 and change*(target_y-view["y"]) > 0:
            return True
        # On consecutive drops the lowest visible tile must remain in
        # reserve. Re-scan from the step just above it to see the runout.
        if grid.terraces and target_y < view["y"] and change <= -3:
            return any(grid.floor.get((cell[0]+dx,cell[1]+dz)) == grid.floor[cell]-1
                       for dx,dz in _FACING)
        return False

    def estimate(cell):
        return max(0., math.dist(_center(cell), goal) - radius)

    best = {origin: 0.}
    parent = {origin: None}
    queue = [(estimate(origin), estimate(origin), 0., origin)]
    frontier = None
    frontier_score = math.inf
    previous = None
    while queue:
        _, _, cost, a = heappop(queue)
        if cost != best[a]:
            continue
        if reached(_center(a)):
            if history:
                history.remember(grid, view["y"], None)
            break
        if history and a != origin and history.waypoint == (a, grid.floor[a]):
            # Only a waypoint reached by THIS search is eligible. A new
            # obstruction can change the route or discard the waypoint.
            previous = a
        if a != origin and boundary(a):
            # The cheapest edge of a frozen lake may lead away from the
            # hillside. Count the climbs still needed beyond this map, too.
            delta = 0. if target_y is None else target_y-grid.floor[a]
            score = cost + 1.35*estimate(a) + abs(delta)*_EXTRA["jump" if delta > 0 else "drop"]
            if history and history.explored(grid, a, margin):
                score += max(grid.x1-grid.x0, grid.z1-grid.z0)
            if score < frontier_score:
                frontier, frontier_score = a, score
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
        if previous is not None:
            frontier = previous
        if frontier is None:
            if history and canopy and abs(target_y - view["y"]) >= 2:
                direction = "below" if target_y < view["y"] else "above"
                raise Fault(f"The trunk is {abs(target_y - view['y']):.0f} blocks {direction} you. "
                            "No path here. Try a tree on your level.")
            raise Fault("I couldn't find a safe way through")
        if history:
            history.remember(grid, view["y"], frontier)
        a = frontier
    cells = []
    while a is not None:
        cells.append(a)
        a = parent[a]
    return prefix + _segments(grid, position, cells[::-1])


def ice_coast(before, view, ux, uz, speed=None, *, released=False):
    """Check an entire stopping lane and estimate residual travel in blocks."""
    if ("slippery" in before) != ("slippery" in view):
        raise Fault("Lost the ice map")
    if "slippery" not in view:
        return None
    grid = _Grid(view)
    here = view["x"], view["z"]

    def ahead(distance):
        return here[0]+ux*distance, here[1]+uz*distance

    # Allow for the current key lease even on a dry approach to ice.
    lane = set(_swept(here, ahead(1.6), .4))
    changed = grid.ice ^ _Grid(before).ice
    if lane & changed:
        raise Fault("The ice changed under the route")
    if not lane & grid.ice:
        return None
    # Friction comes from the block below the center. Once the center is
    # on dry ground and moving away, an overhanging heel is harmless.
    if not any(c in grid.ice for c in _swept(here, ahead(1.6), .1)):
        return None
    measured = view.get("signals", {}).get("speed",0) / 20
    moving = speed is not None
    if speed is None:
        # Turning to the next leg can take several client ticks.
        ticks = max(1, view.get("tick", 0) - before.get("tick", 0))
        speed = math.hypot(before["x"]-here[0],before["z"]-here[1]) / ticks
        if max(measured, speed) > .018:
            raise Fault("Wait until you stop sliding")
    # The first stride on dry ground can combine the previous tick's
    # ice momentum with the higher acceleration on a grippy surface.
    peak = max(measured, speed)
    if not view["grounded"] or peak > (.26 if _cell(here) in grid.ice else .32):
        raise Fault("I can't confirm a controlled slide")
    # At most four ticks of input plus ten ticks' worth of residual
    # distance at blue ice friction, with extra margin for the body.
    reserve = max(4.,peak*14) if not released else peak*10 + .2
    if changed and any(c in changed for c in _swept(here, ahead(reserve), .4)):
        raise Fault("The ice changed ahead")
    if not grid.flat(here, ahead(reserve), .6):
        # A verified dry landing can brake the player before the next
        # hillside. Require space for the entire remaining lease and at
        # least 1.25 blocks of grippy floor, including lateral drift.
        def dry_landing(stop, length):
            strip = _swept(ahead(stop-length), ahead(stop), .1)
            return not any(c in grid.ice for c in strip) and grid.flat(here, ahead(stop), .6)

        if not any(dry_landing(i/20, 1.25) for i in range(35, math.ceil(reserve*20))):
            # Release now on the verified dry strip instead of renewing
            # for another lease. The caller checks the landing every tick.
            if moving and not released and any(dry_landing(i/20, .85) for i in range(20, 36)):
                return math.inf
            raise Fault("I need a wide, level stopping area on the ice")
    # Simulate the release over the measured surfaces. A dry shore
    # absorbs momentum much more quickly than another tile of ice.
    coast = 0.
    for _ in range(48):
        speed *= .90 if _cell(ahead(coast)) in grid.ice else .546
        if speed < .003:
            break
        coast += speed
    return coast + .09


def validate(view, start, seg):
    """Recheck a segment against the latest observation, including in flight."""
    if (view.get("flying") or view.get("world") != start.get("world")
            or view.get("tick",0) < start.get("tick",0)):
        return False
    grid = _Grid(view, terraces=seg.kind == "terrace")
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
        if a != b and dst == _center(b) and b in _swept(src, src) and a in grid.floor and grid.floor[a] < seg.y-.125:
            return (start.get("grounded") is True and view.get("grounded") is True
                    and grid.retreat(src, start["y"], b) and grid.retreat(here, view["y"], b))
        if a == b and a in grid.stairs:
            return _cell(here) == a and abs(view["y"]-seg.y) <= .5
        if a == b and dst == _center(a) and _cell(here) == a:
            return abs(view["y"]-seg.y) <= .125 and grid.recenter(here)
        return abs(view["y"]-seg.y) <= .125 and grid.flat(here,dst)
    if (abs(a[0]-b[0])+abs(a[1]-b[1]) != 1 or math.dist(src,_center(a)) > .16
            or grid.edge(a,b) != seg.kind):
        return False
    # A center line can stay inside its tolerance while a shoulder moves
    # beyond the narrow landing strip. Check the body at its actual position.
    beyond = 2*b[0]-a[0], 2*b[1]-a[1]
    allowed = {a,b,beyond} if seg.kind in {"jump","drop","terrace"} else {a,b}
    if not set(_swept(here,here)) <= allowed:
        return False
    low, high = sorted((grid.floor[a],seg.y))
    if a in grid.stairs:
        low = min(low,grid.floor[a]-.5)
    if seg.kind == "jump":
        high = grid.floor[a]+1.30
    return low-.125 <= view["y"] <= high+.125
