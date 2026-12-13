"""Follow a fixed observed destination across fresh, bounded surface maps."""
from collections import Counter
import math
import time

from .desktop import Fault
from .hud import preview
from .terrain import _Grid, RouteHistory, StartBlocked, plan, validate


class RouteExpired(Fault):
    """The game did not supply a usable terrain sample in time."""

    def __init__(self):
        super().__init__("The path check expired. Wait for Minecraft to catch up, then try again.")


def _pos(view):
    return view["x"], view["z"]


def _at(view):
    return view["x"], view["y"], view["z"]


def _angle(a, b):
    return (a-b+180) % 360 - 180


def _aim(point):
    return point.get("aimX",point["x"]+.5), point["aim"], point.get("aimZ",point["z"]+.5)


def _safe(view):
    s = view.get("signals", {})
    if (view["flying"] or any(s.get(k) for k in ("inLava", "inWater", "onFire", "sprinting", "crouching"))
            or s.get("health", 1) <= 0):
        raise Fault("Stop on dry ground, out of danger, before walking")


def _clear_start(session, start, sample):
    """Wait with the keys up for a clear view of the floor under the player."""
    session.progress("Waiting for a clear step", "Checking")
    previous = start
    for _ in range(20):
        session.check()
        current = sample()  # The caller rechecks the selected target and world.
        _safe(current)
        if (current["world"] != start["world"] or current["tick"] <= previous["tick"]
                or current["tick"] - start["tick"] > 20):
            raise RouteExpired()
        if not current["grounded"] or math.dist(_at(start), _at(current)) > .10:
            raise Fault("Your position changed. Stop moving and try again.")
        settled = math.dist(_at(previous), _at(current)) < .025
        previous = current
        if settled:
            try:
                _Grid(current).start(_pos(current), current["y"])
            except StartBlocked:
                continue
            return current
    raise Fault("No clear step here. Move onto open, level ground and try again.")


def _move(session, bridge, sample, start, seg, onward=None, *, path=None, watch=None):
    """Renew the owned key each observed tick, then let momentum settle."""
    from .terrain import ice_coast
    dx, dz = seg.x-start["x"], seg.z-start["z"]
    length = math.hypot(dx,dz)
    if not .04 <= length <= 16:
        raise Fault("The next waypoint is out of range")
    ux, uz = dx/length, dz/length
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = max(-12., min(16., start["pitch"]))
    key = session.profile.keys["forward"]
    if watch is not None and seg.kind == "walk":
        strafe = getattr(session.profile, "strafe", None)
        wx, wy, wz = watch
        distance = math.hypot(wx-start["x"], wz-start["z"])
        if isinstance(strafe, tuple) and len(strafe) == 2 and distance > .01:
            # Each camera/key pair follows the same world-space route. Pick
            # the one with least camera error across the entire straight leg.
            bearing = math.degrees(math.atan2(start["x"]-wx, wz-start["z"]))
            if math.hypot(wx-seg.x, wz-seg.z) > .01:
                end = math.degrees(math.atan2(seg.x-wx, wz-seg.z))
                bearing += .5 * _angle(end, bearing)
            choices = [(yaw, key), (yaw+90, strafe[0]), (yaw-90, strafe[1])]
            if back := session.profile.keys.get("back"):
                choices.append((yaw+180, back))
            yaw, key = min(choices, key=lambda pair: abs(_angle(pair[0], bearing)))
            yaw = _angle(yaw, 0)
            pitch = max(-12., min(16., math.degrees(math.atan2(start["eye"]-wy, distance))))
    cue = preview(bridge, start, path or [seg])
    bridge.rotate(yaw, pitch)
    view = sample()
    if not view["grounded"] or math.dist(_at(view),_at(start)) > .08:
        raise Fault("Wait until you are standing still")
    sliding = ice_coast(start, view, ux, uz) is not None
    if sliding and seg.kind != "walk":
        raise Fault("I can't change elevation on ice")
    if not validate(view, start, seg):
        return view
    if abs(_angle(yaw,view["yaw"])) > .8:
        raise Fault("I couldn't confirm the route heading")
    previous = length
    jump = seg.kind == "jump"
    descending = seg.kind in {"drop", "terrace"}
    recenter = (seg.kind == "walk" and length <= .315
                and (seg.x,seg.z) == (math.floor(start["x"])+.5,math.floor(start["z"])+.5))
    stalls = 0
    epoch = session.state.epoch
    deadline = time.monotonic() + 11
    first_tick = view["tick"]
    extend = seg.kind == "walk" and onward and length > 6
    session.check("hold", key, 115 if sliding else 165)
    try:
        if jump:
            session.check("leap", session.profile.keys["jump"])
        for _ in range(210):
            last = view
            view = sample()
            ticks = view["tick"] - last["tick"]
            if not 1 <= ticks <= 3 or time.monotonic() > deadline:
                raise RouteExpired()
            if abs(_angle(yaw, view["yaw"])) > 1.25:
                raise Fault("The camera moved during travel")
            remaining = (seg.x-view["x"])*ux + (seg.z-view["z"])*uz
            progress = previous - remaining
            if not -.06 <= progress <= .36*ticks:
                raise Fault("Unexpected change in position")
            stalls = stalls + ticks if progress < .009 else 0
            if stalls >= 6:
                raise Fault("I couldn't move toward the waypoint")
            speed = max(0., progress/ticks)
            friction = ice_coast(last, view, ux, uz, speed)
            if friction is not None:
                sliding = True
                if ticks > 2 or seg.kind != "walk":
                    raise Fault("I can't verify the ice crossing")
            if not validate(view,start,seg):
                # A mob or a changed surface may have interrupted the route.
                # Release first. Replanning is allowed only once grounded.
                break
            # Always leave enough ticks to finish and brake within this
            # hold. Longer routes resume on a fresh stationary sample.
            if (extend and remaining <= 2 and view["grounded"] and time.monotonic() < deadline-5
                    and view["tick"] - first_tick < 120):
                # One look ahead per long segment. Keep W down only when
                # the new stretch is clear on the very same bearing. Turns
                # and changes of elevation still need a confirmed stop.
                extend = False
                path = onward(view)
                if path and path[0].kind == "walk":
                    point = path[0]
                    vx, vz = point.x-view["x"], point.z-view["z"]
                    ahead = vx*ux + vz*uz
                    if (ahead > remaining+.5 and abs(vx*uz-vz*ux) < .06
                            and validate(view,view,point)):
                        seg, start, remaining = point, view, ahead
                        extend = ahead > 6
                        if cue:
                            preview(bridge, view, path, cue)
            coast = friction if friction is not None else min(.40, max(.10, speed * 1.65))
            # The first normal walking tick plus inertia covers about .21
            # blocks. Another held tick can overshoot a small correction and
            # put the player just as far off center on the opposite side.
            if recenter and not sliding and progress >= .085:
                break
            if jump and not view["grounded"]:
                coast = min(.50, max(.30, speed * 3.0))
            elif descending:
                # Clear the entire .30-block footprint before coasting to a
                # stop. A short first tick can otherwise leave a toe on top.
                # A full-speed fourth tick can already coast over the lip.
                # One more held tick requires a reverse turn on every stair.
                coast = min(.39, max(.34, speed * 2))
            if remaining <= coast:
                break
            previous = remaining
            session.check("renew", key, 115 if sliding else 165)
        else:
            raise Fault("Walking interval expired")
    finally:
        session.guard.rpc(epoch, "up")

    still = 0
    for _ in range(48 if sliding else 18):
        last = view
        view = sample()
        if abs(_angle(yaw,view["yaw"])) > 1.25:
            raise Fault("Stopped after a manual camera turn")
        if view["y"] < min(start["y"],seg.y)-.2:
            raise Fault("Lost footing")
        if sliding:
            ticks = view["tick"] - last["tick"]
            if not 1 <= ticks <= 3 or not view["grounded"]:
                raise Fault("Lost the ice landing")
            speed = math.dist(_pos(view),_pos(last))/ticks
            ice_coast(last, view, ux, uz, speed, released=True)
            still = still+1 if speed < .006 else 0
            if still < 2:
                continue
        # At a shoreline, let even the last dry stride settle before
        # sampling a new heading into ice. Rotation can span several ticks.
        settled = .009 if "slippery" in view else .025
        if view["grounded"] and math.dist(_at(last),_at(view)) < settled:
            # Minecraft can still report grounded on the lip for a tick
            # even with the player's center over the lower block.
            if descending and abs(view["y"]-seg.y) > .14:
                continue
            if jump and abs(view["y"]-seg.y) > .14:
                raise Fault("Couldn't confirm landing on the next block")
            return view
    raise Fault("I couldn't confirm a safe landing")


def approach(session, bridge, target, subject, radius):
    """Never select a replacement if the original landmark disappears."""
    identity = target.get("id")
    world = bridge.connection.world
    last_tick = bridge.connection.tick
    x,z = target["x"]+.5, target["z"]+.5
    ground = subject == "ground"
    target_y = target["y"] + (1 if ground else 0)
    # Houses can have a raised doorstep. Stop outside, before the stairs.
    if subject in {"door", "house", "block"}:
        target_y = None
    history = RouteHistory() if subject in {"tree", "trunk"} else None
    pinned_height = None

    def sample():
        nonlocal last_tick, identity, pinned_height
        v = bridge.terrain(target)
        if v["world"] != world or v["tick"] <= last_tick:
            raise Fault("The world or route changed")
        last_tick = v["tick"]
        _safe(v)
        focus = v["focus"]
        # Fabric 1.8.3 can distinguish a blocked ray from a missing tree.
        # No dead reckoning: even behind a ridge we need fresh evidence of
        # the same loaded trunk on every tick, after visible acquisition.
        height = focus.get("height")
        tracked = (pinned_height is not None and focus.get("visible") is False
                   and focus.get("tracked") is True)
        if ((focus.get("visible") is not True and not tracked) or not focus.get("id")
                or _at(focus) != _at(target) or identity is not None and focus["id"] != identity):
            raise Fault(f"I lost sight of the {subject}")
        if history and "height" in target and ("height" in focus or pinned_height is not None):
            if type(height) is not int or height < 2 or height != target["height"]:
                raise Fault("The selected tree changed. Choose it again.")
            pinned_height = height
        identity = focus["id"]
        return v

    def clearance(view):
        if (subject == "tree" and view["focus"]["visible"] and
                (view["focus"].get("crown") or view["focus"]["aim"] - target_y <= 1.25)):
            return max(5.25, radius)
        return radius

    def route_from(view):
        return plan(view,x,z,clearance(view),target_y=target_y,history=history)

    view = sample()
    seen = Counter()
    traversed = set()
    moves = 0
    # Each change of elevation needs its own landing, often with a short
    # approach and a centering step. Leave the per-key lease unchanged.
    extra = min(96, 3 * int(abs(view["y"] - target_y))) if history else 0
    if extra and isinstance(session.deadline, (int, float)):
        session.check()
        session.deadline += extra * 1.5
    for step in range(48 + extra):
        session.check()
        try:
            route = route_from(view)
        except StartBlocked:
            view = _clear_start(session, view, sample)
            route = route_from(view)
        if not route:
            if not view["focus"]["visible"]:
                raise Fault("The tree is still hidden. I stopped before turning.")
            if math.hypot(x-view["x"],z-view["z"]) > clearance(view)+.01:
                raise Fault("No further safe progress")
            stopped = _at(view)
            if not ground:
                bridge.face(*_aim(view["focus"]))
            view = sample()
            if not view["focus"]["visible"]:
                raise Fault("I couldn't see the tree after turning.")
            if math.dist(stopped, _at(view)) > .08 or not view["grounded"]:
                raise Fault("Your position changed before I could confirm arrival. Stop and try again.")
            if route_from(view):
                raise Fault("The route changed at the destination. Try again.")
            print(f"Reached {subject} • {math.hypot(x-view['x'],z-view['z']):.2f} blocks • {moves} segments",flush=True)
            return view
        seg = route[0]
        origin = math.floor(view["x"]), view["y"], math.floor(view["z"])
        destination = math.floor(seg.x), seg.y, math.floor(seg.z)
        edge = origin, destination
        if edge in traversed:
            raise Fault("Stopped before repeating the same path. Try a different view of the tree.")
        key = (tuple(round(n*4) for n in _at(view)), seg)
        seen[key] += 1
        if seen[key] >= 3:
            raise Fault("Stopped. The route isn't making progress")
        stage = {"walk":"Walking", "jump":"Jumping up", "drop":"Going down",
                 "terrace":"Going down", "step":"Stepping"}[seg.kind]
        distance = math.hypot(x-view["x"],z-view["z"])
        label = "Selected spot" if ground else subject.capitalize()
        if not view["focus"]["visible"]:
            label = "Tracking tree behind cover"
        session.waypoint(*_aim(view["focus"]))
        session.progress(f"{label}   ·   {distance:.1f} blocks away", stage)
        print(f"{stage} • {math.hypot(seg.x-view['x'], seg.z-view['z']):.2f} blocks • {distance:.1f} to goal", flush=True)
        view = _move(session,bridge,sample,view,seg,route_from,path=route)
        if (history and origin != destination and
                (math.floor(view["x"]), view["y"], math.floor(view["z"])) == destination):
            traversed.add(edge)
        moves += 1
    raise Fault("I couldn't finish within the route limit")


def walk_there(session, bridge):
    ground = bridge.read("ground").get("ground")
    if not ground:
        raise Fault("Aim at the top of a clear solid block in render distance")
    approach(session, bridge, dict(ground, kind="ground"), "ground", .62)
    session.report("Reached the selected spot")


def pointed(session, bridge, cmd):
    """Pin a visible block face without requiring a known landmark type."""
    view = bridge.read("pointed")
    obj = view.get("pointed")
    if not obj or obj.get("kind") != "pointed":
        raise Fault("Point the crosshair at a visible solid block")
    pin = ("pointed", _at(obj), obj["id"])
    if session.plan_target and session.plan_target != pin:
        raise Fault("The block changed between steps")
    session.plan_target = pin
    name = obj["id"].replace("_", " ")
    if cmd.action == "face":
        bridge.face(*_aim(obj))
        current = bridge.read("pointed").get("pointed")
        if not current or _at(current) != _at(obj) or current["id"] != obj["id"]:
            raise Fault("I lost the selected block")
        session.report(f"Facing {name}")
    elif cmd.action == "approach":
        final = approach(session, bridge, obj, "block", 2.65)
        if abs(final["y"] - obj["y"]) > 3:
            raise Fault(f"Stopped below or above the {name}. No safe approach in reach")
        session.report(f"Stopped near {name}")
    else:
        raise Fault("Unsupported block command")


def landmark(session, cmd, image, box=None):
    """A house must match a visible entrance in Luna's selected facade."""
    from .landmarks import choose
    bridge = session.bridge
    if not bridge or getattr(bridge,"supports_routes",False) is not True:
        return False
    view = bridge.read("landmarks")
    obj = choose(view,cmd.target,image.size,session.profile.fov,box)
    if not obj:
        return False
    previous = getattr(session, "plan_target", None)
    related = {"house", "door"} if cmd.target in {"house", "door"} else {cmd.target}
    if previous and previous[0] in related and previous[1] != _at(obj):
        raise Fault("That target changed between steps")
    session.plan_target = (cmd.target, _at(obj))
    if cmd.action == "face":
        bridge.face(*_aim(obj))
        current = bridge.terrain(obj)["focus"]
        if not current["visible"] or current["id"] != obj["id"] or _at(current) != _at(obj):
            raise Fault("I lost the selected target")
        session.report(f"Facing the {cmd.target}")
    elif cmd.action == "approach":
        approach(session, bridge, obj, cmd.target, 3.8 if cmd.target=="house" else 2.65)
        if cmd.after == "open":
            from .blocks import perform
            from .commands import Command
            perform(session,bridge,Command("use",target="door"))
        else:
            session.report(f"Stopped near the {cmd.target}")
    else:
        return False
    return True
