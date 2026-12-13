"""Pick the next mining leg and preserve a reversible route through corners."""
from dataclasses import dataclass
import math

from .desktop import Fault
from .terrain import _Grid


_DIRECTIONS = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
_NAMES = {v: k for k, v in _DIRECTIONS.items()}
MAX_BYTES = 4096
# Extended digging can follow a verified floor around a wider obstruction.
# Count consecutive pairs in the saved route, including after a restart.
MAX_BYPASS = 8


class BlockedEntrance(Fault):
    """An unsuitable place to begin, distinct from invalid or stale observations."""


class DeadEnd(Fault):
    """A checked passage has no unused exit. Observation errors never qualify."""


@dataclass(frozen=True)
class Leg:
    direction: tuple[int, int]
    level: bool


def heading(start, end):
    return end[0]-start[0], end[2]-start[2]


def tunnels(stair):
    depth = stair.path[0][1] - stair.path[-1][1]
    return len(stair.path)//2 - depth - stair.detours


def encode(stair):
    """Leave straight saves compatible. Each letter represents two crossed cells."""
    path = stair.path
    depth = path[0][1] - path[-1][1]
    tunnel = tunnels(stair)
    legs = []
    for i in range(0, len(path)-1, 2):
        direction = heading(path[i], path[i+1])
        letter = _NAMES[direction]
        legs.append(letter if path[i][1] > path[i+1][1] else letter.lower())
    if not stair.detours and all(_DIRECTIONS[k.upper()] == stair.direction for k in legs):
        return [*path[0], *stair.direction, depth] + ([tunnel] if tunnel else [])
    version = 2
    for i in range(1, len(legs)-tunnel):
        if legs[i].islower() and legs[i-1].islower() and (
                legs[i] == legs[i-1] or i >= 2 and legs[i-2].islower()):
            version = 3
            break
    return dict(v=version, start=path[0], heading=stair.direction, legs="".join(legs), tunnel=tunnel)


def _check_ints(values, size):
    if not isinstance(values, (list, tuple)) or len(values) != size or any(type(n) is not int for n in values):
        raise ValueError


def decode(record, max_steps, max_tunnel):
    """Decode only geometry. Headings may be different from the last completed leg."""
    max_flat = 2
    if isinstance(record, list):
        if len(record) == 6:
            record = [*record, 0]
        _check_ints(record, 7)
        x, y, z, dx, dz, depth, tunnel = record
        direction = dx, dz
        if (direction not in _NAMES or not 0 <= depth <= max_steps or not 0 <= tunnel <= max_tunnel):
            raise ValueError
        letter = _NAMES[direction]
        legs = letter*depth + letter.lower()*tunnel
    else:
        if (not isinstance(record, dict) or set(record) != {"v","start","heading","legs","tunnel"}
                or type(record["v"]) is not int or record["v"] not in (2, 3)):
            raise ValueError
        if record["v"] == 3:
            max_flat = MAX_BYPASS
        _check_ints(record["start"], 3)
        _check_ints(record["heading"], 2)
        x, y, z = record["start"]
        direction = tuple(record["heading"])
        legs, tunnel = record["legs"], record["tunnel"]
        if (direction not in _NAMES or not isinstance(legs, str) or not legs.isascii()
                or type(tunnel) is not int or not 0 <= tunnel <= min(max_tunnel, len(legs))
                or len(legs) > (max_flat+1)*max_steps+max_flat+max_tunnel):
            raise ValueError
    if max(abs(x),abs(z)) > 30_000_000 or abs(y) > 4096:
        raise ValueError
    path = [(x,y,z)]
    protected = {(x,z)}
    depth = detours = flat = 0
    for i, letter in enumerate(legs):
        if letter.upper() not in _DIRECTIONS:
            raise ValueError
        dx, dz = _DIRECTIONS[letter.upper()]
        if letter.isupper():
            if i >= len(legs)-tunnel or depth >= max_steps:
                raise ValueError
            depth += 1
            flat = 0
            y -= 1
            # Preserve the extra tile used to brake on the jump back up.
            protected.add((x-dx,z-dz))
        elif i < len(legs)-tunnel:
            flat += 1
            if flat > max_flat or (max_flat == 2 and flat == 2 and legs[i-1] == letter):
                raise ValueError
            detours += 1
        for _ in range(2):
            x, z = x+dx, z+dz
            if (x,z) in protected or max(abs(x),abs(z)) > 30_000_000 or abs(y) > 4096:
                raise ValueError
            protected.add((x,z))
            path.append((x,y,z))
    return path, direction, detours


def _reserved(path):
    # Never cut the floor of the exit, even where the route bends back near itself.
    occupied = {(x,z) for x,_,z in path}
    for start, end in zip(path, path[1:]):
        if end[1] < start[1]:
            occupied.add((2*start[0]-end[0], 2*start[2]-end[2]))
    return occupied


def options(view, level):
    """Read one observation. A missing modern tunnel result cannot grant permission."""
    if not level:
        return view.get("quarry", ())
    if "tunnel" in view or "remaining" in view:
        return view.get("tunnel", ())
    # Pre-tunnel companions verify a deeper column. Stop cutting at the
    # ground block (-1) and exclude an already open hole (3). Landing
    # height and both directions of travel are still checked before moving.
    return [dict(item, **{key: 3 if item[key] == -1 else item[key] for key in ("near","far")})
            for item in view.get("quarry", ()) if all(item.get(k) in range(-1,3) for k in ("near","far"))]


def _headings(view, level, origin, reserved):
    x,y,z = origin
    available = {}
    for item in options(view, level):
        if not isinstance(item, dict):
            raise Fault("I lost the mining observation")
        d = item.get("dx"),item.get("dz")
        if (any(type(v) is not int for v in d) or d not in _NAMES or d in available
                or any(type(item.get(k)) is not int or not (0 if level else -1) <= item[k] <= 3
                       for k in ("near", "far"))):
            raise Fault("I couldn't check the next landing")
        dx,dz = d
        if any((x+i*dx,z+i*dz) in reserved for i in (1,2)):
            continue
        available[d] = item
    return available


def flat_run(path):
    pairs = 0
    for i in range(len(path)-3, -1, -2):
        if path[i][1] != path[-1][1]:
            break
        pairs += 1
    return pairs


def choose_heading(terrain, view, stair, level, *, extended=False, avoid=()):
    """Prefer a descent, then consider only independently verified level passages."""
    grid = _Grid(terrain)
    x,y,z = stair.path[-1]
    here = x,z
    if (grid.floor.get(here) != y or here in grid.stairs or here in grid.ice
            or grid.ceiling[here] < y+1.8):
        raise Fault("I need solid footing to dig. Move off the edge, ice or stairs.")
    reserved = _reserved(stair.path)
    reserved.update(avoid)
    direct = _headings(view, level, stair.path[-1], reserved)
    preferred = stair.direction

    def rank(direction):
        dx,dz = direction
        yaw = math.degrees(math.atan2(-dx, dz))
        return (direction != preferred, abs((yaw-view["yaw"]+180)%360-180), direction)

    def return_jump(direction):
        dx,dz = direction
        behind = x-dx,z-dz
        # On the way out the jump starts one block LOWER than the current
        # feet. Mirror _Grid.edge's 3.08-block clearance from that height.
        return (grid.floor.get(behind) == y and behind not in grid.stairs and behind not in grid.ice
                and min(grid.ceiling[here], grid.ceiling[behind]) >= y-1+3.08)

    if level:
        if direct:
            return Leg(min(direct, key=rank), True)
        raise Fault("Every tunnel direction is blocked or crosses the way out. Say get back to the surface.")
    possible = [d for d in direct if return_jump(d)]
    if possible:
        # An exposed first step is easier than digging through a wall.
        # At depth an ordinary stone face is exactly what we expect.
        if not preferred:
            open_ground = [d for d in possible if direct[d].get("entry") is True]
            possible = open_ground or possible
        return Leg(min(possible, key=rank), False)
    # A narrow passage may leave a wall immediately behind a side turn.
    # Make a two-block level strip to stand on before the next drop.
    # Never let a blocked descent become an unbounded horizontal tunnel.
    first = len(stair.path) == 1
    flat = flat_run(stair.path)
    bypass = extended and not direct and "tunnel" in view
    if flat < (MAX_BYPASS if bypass else 2) and ("tunnel" in view or not first):
        turns = _headings(view, True, stair.path[-1], reserved)
        if flat == 1:
            previous = heading(stair.path[-2], stair.path[-1])
            # Keep the floor of the turn intact. It only needs to support a
            # flat passage, even if digging one block deeper would be unsafe.
            # Recheck the next descent from the far end after walking there.
            corners = {d: item for d, item in turns.items() if d != previous}
            if corners or not bypass:
                turns = corners
            if len(stair.path) >= 5:
                preferred = heading(stair.path[-4], stair.path[-3])
        if turns:
            return Leg(min(turns, key=lambda d: (d not in direct, *rank(d))), True)
    if first:
        raise BlockedEntrance("The ground is blocked here. Try a spot with two clear blocks nearby.")
    if direct:
        raise Fault("There's no room to jump back up at this turn. Say get back to the surface.")
    if flat >= MAX_BYPASS:
        raise Fault(f"After {2*flat} blocks at Y {y}, there's still no step down. Say get back to the surface.")
    message = "No new landing here without risking the way back. Say get back to the surface."
    if extended and isinstance(view.get("quarry"), list) and isinstance(view.get("tunnel"), list):
        raise DeadEnd(message)
    raise Fault(message)


def nearby_start(terrain, level=False):
    """Find a short, unobstructed walk to a better starting tile, without jumping."""
    grid = _Grid(terrain)
    x, z = math.floor(terrain["x"]), math.floor(terrain["z"])
    y = round(terrain["y"])
    origin = terrain["x"], terrain["z"]
    required = y + (1.8 if level else 2.08)
    choices = []
    for dx, dz in _NAMES:
        # After crafting under a low canopy the first two walkable tiles
        # often lack jumping clearance. Look just past them on the same
        # continuous, level strip. Never skip an unseen or blocked cell.
        for distance in range(1, 5):
            dest = x + dx*distance, z + dz*distance
            center = dest[0]+.5, dest[1]+.5
            if (grid.floor.get(dest) != y or dest in grid.ice or dest in grid.stairs
                    or not grid.flat(origin, center)):
                break
            if grid.ceiling[dest] < required:
                continue
            headings = []
            for u,v in _NAMES:
                behind = dest[0]-u, dest[1]-v
                if not level and (grid.floor.get(behind) != y or grid.ceiling[behind] < required
                                  or behind in grid.stairs or behind in grid.ice):
                    continue
                # Prefer a direction with a visible floor across the intended
                # landing. The next quarry observation still owns permission.
                open_tiles = sum(grid.floor.get((dest[0]+step*u, dest[1]+step*v)) == y for step in (1,2))
                angle = abs((math.degrees(math.atan2(-u,v))-terrain["yaw"]+180)%360-180)
                headings.append((-open_tiles, angle))
            if headings:
                choices.append((distance > 2, min(headings), distance, dest))
    return min(choices)[-1] if choices else None
