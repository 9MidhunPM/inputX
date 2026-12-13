"""Track one visible tree by its base, even when only the crown is visible."""
import math

from .commands import TREE_SPECIES, tree_species
from .desktop import Fault
from .glide import glide
from .luna import Target
from .pointer import turn
from .screen import world
from .vision import preview


def _center(tree):
    return tree.get("aimX", tree["x"] + .5), tree["aim"], tree.get("aimZ", tree["z"] + .5)


def _matches_crown(tree, hit):
    return (tree.get("crown") is True and hit["id"].endswith("_leaves")
            and tuple(math.floor(n) for n in _center(tree)) == (hit["x"], hit["y"], hit["z"]))


def _camera(view, point):
    """Position relative to the camera in Minecraft's right, up, forward axes."""
    x, y, z = point
    x, y, z = x-view["x"], y-view["eye"], z-view["z"]
    yaw, pitch = math.radians(view["yaw"]), math.radians(view["pitch"])
    forward = z*math.cos(yaw) - x*math.sin(yaw)
    return (-x*math.cos(yaw) - z*math.sin(yaw),
            y*math.cos(pitch) + forward*math.sin(pitch),
            forward*math.cos(pitch) - y*math.sin(pitch))


def _angle(view, tree):
    right, up, depth = _camera(view, _center(tree))
    return math.degrees(math.atan2(math.hypot(right, up), depth))


def _hit(tree, hit):
    return (hit["x"] == tree["x"] and hit["z"] == tree["z"]
            and tree["y"] <= hit["y"] < tree["y"] + tree["height"]) or _matches_crown(tree, hit)


def _select(view, pin=None, *, harvesting=False, selector="", species=""):
    """Keep a pinned tree. Otherwise use the requested selection rule once."""
    if selector not in {"", "nearest"}:
        raise Fault("Unknown tree selection")
    if species != "" and species not in TREE_SPECIES:
        raise Fault("Unknown tree species")
    candidates = view["trees"]
    if species:
        candidates = [t for t in candidates if tree_species(t.get("id")) == species]
    if pin:
        for t in candidates:
            if pin == ("tree", (t["x"], t["y"], t["z"])):
                return t
        raise Fault("The selected tree changed between steps")
    if harvesting and selector == "nearest" and candidates:
        # Only a fresh request for wood can skip unsuitable trunks. Never
        # redirect a pinned tree or substitute a neighbor for a pointed one.
        candidates = [t for t in candidates if "id" not in t or tree_species(t["id"])]
        if not candidates:
            raise Fault("I can't see a tree with unstripped logs. Try another view.")
    if not candidates:
        if species:
            raise Fault(f"I can't see any {species.replace('_', ' ')} trees. Try another view.")
        raise Fault("I can't see a tree in this view. Try “look around for a tree”.")
    hit = view.get("hit")
    if selector == "nearest":
        # Crown aim coordinates can move as leaves obscure a trunk. Measure
        # from the player's feet to the center of the trunk at ground level.
        distances = [math.hypot(_distance(view, t), t["y"] - view["y"]) for t in candidates]
        closest = min(distances)
        group = [t for t,d in zip(candidates, distances) if d - closest < .05]
        if len(group) == 1:
            return group[0]
        pointed = [t for t in group if hit and _hit(t, hit)]
        if len(pointed) == 1:
            return pointed[0]
        raise Fault("Two trees are equally close. Aim at one and say “that tree”")
    if hit:
        pointed = [t for t in candidates if _hit(t, hit)]
        if len(pointed) > 1:
            raise Fault("Two trees share that aim point. Aim at a trunk")
        if pointed:
            return pointed[0]
    elif len(candidates) > 1 and abs(view["pitch"]) < 89:
        # Beyond interaction reach Minecraft returns no hit. A player can
        # point directly at the base of a visible tree even when its sampled
        # bark point is higher than another tree's. Check the trunk itself.
        yaw = math.radians(view["yaw"])
        slope = math.tan(math.radians(view["pitch"]))
        pointed = []
        for tree in candidates:
            x, z = tree["x"]+.5-view["x"], tree["z"]+.5-view["z"]
            across = x*math.cos(yaw) + z*math.sin(yaw)
            ahead = z*math.cos(yaw) - x*math.sin(yaw)
            height = view["eye"] - ahead*slope - tree["y"]
            if ahead > 0 and abs(across) <= .45 and 0 <= height < tree["height"]:
                pointed.append(tree)
        if len(pointed) == 1:
            return pointed[0]
    ranked = sorted(candidates, key=lambda t: _angle(view, t))
    first = _angle(view, ranked[0])
    group = [t for t in ranked if _angle(view, t) - first < max(2, .2*first)]
    if len(group) == 1:
        return group[0]
    # Looking down while walking can put an entire distant treeline just
    # above the crosshair. Prefer its foreground, preserving precise aim.
    if not harvesting and view.get("renderDistance"):
        if first >= 2:
            group.sort(key=lambda t: _distance(view, t))
        a, b = group[:2]
        if (_distance(view, a) + 1 < _distance(view, b)
                or abs(_angle(view, a) - _angle(view, b)) > .1
                or (a.get("id") == b.get("id") and a["y"] == b["y"]
                    and max(abs(a["x"]-b["x"]), abs(a["z"]-b["z"])) <= 1)):
            return a
    raise Fault("Two trees look possible. Aim closer to the one you want")


def _identity(tree):
    return tree["x"], tree["y"], tree["z"], tree["height"], tree.get("id")


def _plan_tree(session, view, *, selector="", species="", harvesting=False):
    tree = _select(view, session.plan_target, selector=selector, species=species, harvesting=harvesting)
    identity = _identity(tree)
    signature = (view["world"], identity)
    previous = getattr(session, "tree_signature", None)
    if session.plan_target and isinstance(previous, tuple) and previous != signature:
        raise Fault("The selected tree changed between steps")
    session.plan_target = ("tree", identity[:3])
    session.tree_signature = signature
    return tree


def _projection(view, tree, size, fov):
    """Project a short section of trunk around the actual visible aim point."""
    w, h = size
    focal = h / (2 * math.tan(math.radians(fov/2)))

    def pixel(point):
        right, up, depth = _camera(view, point)
        depth = max(.001, depth)
        return (min(w-1, max(0, w/2 + right*focal/depth)),
                min(h-1, max(0, h/2 - up*focal/depth)))

    x, y, z = _center(tree)
    bottom = y-.5 if tree.get("crown") else tree["y"]
    top = y+.5 if tree.get("crown") else min(bottom+tree["height"], y+.35)
    xs, ys = zip(*(pixel((x+dx, height, z+dz))
                   for dx in (-.5, .5) for dz in (-.5, .5) for height in (bottom, top)))
    return Target((min(xs), min(ys), max(xs), max(ys)), pixel((x, y, z)), pixel((x, bottom, z)))


def _check_lane(view, dx, dz):
    """Check the player's full footprint along the next stride and coast."""
    if view["flying"] or not view["grounded"]:
        raise Fault("Stand on solid ground before walking to a tree")
    distance = math.hypot(dx, dz)
    # 0.30 block player radius, with enough margin to cover the gaps between
    # samples. The extra quarter block accounts for coasting after release.
    count = math.ceil((distance+.25)/.09)
    cells = set()
    for i in range(count+1):
        fraction = i * (distance+.25) / (count * distance)
        x, z = view["x"] + dx*fraction, view["z"] + dz*fraction
        for a in (math.floor(x-.35), math.floor(x+.35)):
            for b in (math.floor(z-.35), math.floor(z+.35)):
                cells.add((a-view["x0"], b-view["z0"]))
    for col, row in cells:
        if not (0 <= row < len(view["terrain"]) and 0 <= col < len(view["terrain"][row])):
            raise Fault("The ground ahead is out of view")
        floor = view["heights"][row][col]
        if (view["terrain"][row][col] not in {".", "i"} or floor is None
                or not abs(floor - view["y"]) <= .125):
            raise Fault("The route to the tree is blocked or uneven")


def _distance(view, tree):
    return math.hypot(tree["x"]+.5-view["x"], tree["z"]+.5-view["z"])


def _stride(view, tree, stop, size, fov):
    """Choose a clear next segment that keeps the same trunk in sight."""
    distance = _distance(view, tree)
    length = min(1.3, distance-stop+.15)
    half = math.atan(math.tan(math.radians(fov*.5))*size[0]/size[1])
    x,_,z = _center(tree)
    angle = math.atan2(x-view["x"],z-view["z"])
    options = [0] + [sign*a for a in range(6,43,6) for sign in (1,-1)]
    for offset in options:
        # Parallax during this stride can shift the tree further off-center.
        delta = math.radians(offset)
        error = math.atan2(distance*abs(math.sin(delta)),distance*math.cos(delta)-length)
        if error > half - .08:
            continue
        dx, dz = math.sin(angle+delta)*length, math.cos(angle+delta)*length
        try:
            _check_lane(view,dx,dz)
        except Fault:
            continue
        return dx, dz, offset
    raise Fault("The route to the tree is blocked or uneven")


def scan(session, bridge):
    """An explicit, camera-only search. Never turn back after cancellation."""
    from .travel import _angle as yaw_error, _at, _safe
    start = view = bridge.read("trees")
    _safe(start)
    if not start["grounded"]:
        raise Fault("Stand still before looking around.")

    def turn_to(yaw, pitch):
        nonlocal view
        session.check()
        bridge.rotate(yaw, pitch)
        current = bridge.read("trees")
        _safe(current)
        if (current["world"] != start["world"] or current["tick"] <= view["tick"]
                or not current["grounded"] or math.dist(_at(current), _at(start)) > .08
                or abs(yaw_error(current["yaw"], yaw)) > .6 or abs(current["pitch"] - pitch) > .6):
            raise Fault("The view changed. I stopped looking around.")
        view = current

    for i in range(6):
        session.progress(f"Looking for a tree   ·   {i+1}/6", "Scanning")
        if i or not view["trees"] and abs(start["pitch"]) > 5:
            turn_to(start["yaw"] + 60*i, 0.)
        if view["trees"]:
            # Leave the player looking at the actual view that contains
            # trees. Choosing or harvesting one requires another command.
            nearest = min(view["trees"], key=lambda t: math.hypot(_distance(view, t), t["y"] - view["y"]))
            label = (tree_species(nearest.get("id")).replace("_", " ") + " tree").strip()
            distance = math.hypot(_distance(view, nearest), nearest["y"] - view["y"])
            session.report(f"{label.capitalize()} in view   ·   {distance:.1f} blocks away")
            return
    turn_to(start["yaw"], start["pitch"])
    session.report("No trees in sight. Try a different spot.")


def perform(session, bridge, cmd, image, debug):
    if (cmd.target != "tree" or cmd.action not in {"face", "find", "approach"}
            or cmd.after and (cmd.action != "approach" or cmd.after != "up")):
        raise Fault("Unsupported tree command")
    selector = cmd.selector
    label = (cmd.species.replace("_", " ") + " tree").strip()
    session.progress(("Finding the nearest " if selector == "nearest" else "Finding the ") + label, "Scanning")
    view = bridge.read("trees")
    routed = getattr(bridge, "supports_routes", False) is True
    tree = (_plan_tree(session, view, selector=selector, species=cmd.species) if routed
            else _select(view, selector=selector, species=cmd.species))
    identity = _identity(tree)
    label = (tree_species(tree.get("id")).replace("_", " ") + " tree").strip()
    if debug or cmd.action == "find":
        target = _projection(view, tree, image.size, session.profile.fov)
        preview(image, target, "tree")
        if cmd.action == "find":
            x, y = map(round, target.aim)
            session.report(f"{label.capitalize()} at ({x}, {y})   ·   {_distance(view,tree):.1f} blocks away")
            return

    def observe():
        nonlocal view, tree
        updated = bridge.read("trees")
        if updated["world"] != view["world"] or updated["tick"] <= view["tick"]:
            raise Fault("The world changed or the tree observation expired")
        view = updated
        for candidate in view["trees"]:
            if _identity(candidate) == identity:
                tree = candidate
                return
        raise Fault("I lost sight of that tree")

    def align():
        if _angle(view, tree) > .4:
            session.progress("Looking at the tree", "Aiming")
            aimed = tree
            bridge.face(*_center(tree))
            observe()
            # Fabric can now see a different part of a crown that was at
            # the screen edge. Only refine a *completed* turn on this same
            # trunk. A manual turn or a moving aim point gets no further tries.
            if (routed and _angle(view, tree) > .7 and _angle(view, aimed) <= .7
                    and (aimed.get("crown") or tree.get("crown")) and _center(aimed) != _center(tree)):
                session.check()
                bridge.face(*_center(tree))
                observe()
        if _angle(view, tree) > .7:
            raise Fault("I couldn't confirm the tree at the crosshair")

    def verify_bark():
        nonlocal tree
        # A ray grazing the underside of a leaf can be clear geometrically
        # yet land on the leaf after camera rounding. Aim slightly lower
        # and verify the real crosshair before reporting alignment.
        hit = view.get("hit")
        if tree.get("crown"):
            if _angle(view, tree) > .8 or hit and not _matches_crown(tree, hit):
                raise Fault("I couldn't confirm the tree at the crosshair")
            return
        if hit and hit["id"].endswith("_leaves"):
            lower = max(tree["y"]+.10, tree["aim"]-.18)
            bridge.face(tree["x"]+.5, lower, tree["z"]+.5)
            observe()
            tree = dict(tree, aim=lower)
            hit = view.get("hit")
        if _angle(view, tree) > .8 or hit and not (
                hit["x"] == tree["x"] and hit["z"] == tree["z"]
                and tree["y"] <= hit["y"] < tree["y"]+tree["height"]
                and hit["id"].endswith(("_log", "_stem", "_wood", "_hyphae"))
                and (not tree.get("id") or hit["id"] == tree["id"])):
            raise Fault("I couldn't confirm the tree at the crosshair")

    def clearance():
        # Stop outside low foliage before it obscures the trunk.
        return 5.25 if tree.get("crown") or tree["aim"] - tree["y"] < 1.25 else 3.25

    if routed and cmd.action == "approach":
        from .travel import approach
        # travel rechecks foliage on each terrain sample. The initial crown
        # may give way to a completely clear view of the trunk as we walk.
        view = approach(session, bridge, tree, "tree", 3.25)
        tree = {"height": tree["height"], **view["focus"]}
        if _identity(tree) != identity:
            raise Fault("The selected tree changed during the approach")
        verify_bark()
        if debug:
            frame = world(session)
            preview(frame, _projection(view, tree, frame.size, session.profile.fov), "tree")
        if cmd.after == "up":
            session.progress("Looking up at the tree", "Aiming")
            bridge.rotate(view["yaw"], max(-89., view["pitch"] - session.profile.look))
            session.report(f"Stopped near the {label} and looked up")
        else:
            session.report(f"Stopped near the {label}")
        return
    align()
    if cmd.action == "face":
        if routed:
            verify_bark()
        distance = round(math.hypot(_distance(view, tree), tree["y"] - view["y"]))
        target = label + (" canopy" if tree.get("crown") else "")
        session.report(f"Facing the {target}   ·   Trunk {distance} block{'s' if distance != 1 else ''} away")
        return

    def verify():
        nonlocal displayed
        observe()
        distance = _distance(view, tree)
        left = distance - clearance()
        if left <= 0:
            return view, False
        if displayed - distance >= 1.5:
            session.progress(f"Toward the tree   ·   {distance:.1f} blocks away", "Walking")
            displayed = distance
        yaw = math.radians(view["yaw"])
        lookahead = min(1.3, max(.7, left+.15))
        try:
            # Check the player's actual heading, including any detour, well
            # beyond the compositor's release deadline and stopping distance.
            _check_lane(view, -lookahead*math.sin(yaw), lookahead*math.cos(yaw))
        except Fault:
            # Release before the planner chooses an alternate heading.
            return view, False
        return view, True

    stalls = 0
    for step in range(40):
        session.check()
        distance = _distance(view, tree)
        stop = clearance()
        if distance <= stop:
            align()
            if debug:
                frame = world(session)
                preview(frame, _projection(view, tree, frame.size, session.profile.fov), "tree")
            if cmd.after == "up":
                session.progress("Looking up at the tree", "Aiming")
                pitch = view["pitch"]
                turn(session, "up")
                observe()
                if view["pitch"] >= pitch - .5:
                    raise Fault("I couldn't confirm the upward look")
                session.report(f"Stopped near the {label} and looked up")
            else:
                session.report(("Stopped near the " if step else "Already near the ") + label)
            return
        dx, dz, offset = _stride(view, tree, stop, image.size, session.profile.fov)
        displayed = distance
        if offset:
            session.progress("Going around an obstacle", "Walking")
            print(f"Clear detour {offset:+d} degrees", flush=True)
        else:
            session.progress(f"Toward the tree   ·   {distance:.1f} blocks away", "Walking")
        if hasattr(bridge, "rotate") and math.hypot(dx,dz) > .65:
            if not offset:
                scale = (distance-stop+.15) / math.hypot(dx,dz)
                dx, dz = dx*scale, dz*scale
            glide(bridge, view["x"]+dx, view["z"]+dz, verify)
        else:
            bridge.walk_to(view["x"]+dx, view["z"]+dz)
            observe()
        progress = distance - _distance(view, tree)
        stalls = stalls + 1 if progress < .05 else 0
        if stalls >= 2 or progress < -.1:
            raise Fault("I couldn't move closer to the tree")
    raise Fault("Tree approach exceeded its movement limit")
