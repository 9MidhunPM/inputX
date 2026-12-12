"""Guide the player toward one visible animal. Interactions require a separate command."""
import math
import time

from .commands import LIVESTOCK
from .desktop import Fault
from .terrain import Segment, plan, validate
from .travel import _move, _safe


def _key(mob):
    if not mob or mob.get("id") not in LIVESTOCK:
        raise Fault("Aim at one adult cow, pig, sheep or chicken within reach")
    if type(mob.get("entity")) is not int or type(mob.get("stamp")) is not int:
        raise Fault("Missing animal identity")
    return mob["entity"], mob["stamp"], mob["id"]


def _point(mob):
    return mob["x"], mob["y"], mob["z"]


def _error(view, mob):
    from .tree_goal import _camera
    side, up, depth = _camera(view, _point(mob))
    return math.degrees(math.atan2(math.hypot(side,up), depth))


def approach(session, bridge, species, walk):
    """Face or approach one visible animal. Never interact with it."""
    if species not in LIVESTOCK or type(walk) is not bool:
        raise Fault("Choose a cow, pig, sheep or chicken")
    session.progress(f"Looking for a {species}", "Scanning")
    deadline = time.monotonic() + 15
    first = bridge.read("livestock")
    tick = first["tick"]-1
    pin = None

    def check(view):
        nonlocal tick
        session.check()
        if (view["world"] != first["world"] or view["tick"] <= tick
                or view["tick"]-first["tick"] > 300 or time.monotonic() > deadline):
            raise Fault("Animal observation expired")
        tick = view["tick"]
        if walk:
            _safe(view)

    def select(view):
        visible = [m for m in view["livestock"] if m["id"] == species and m["dead"] is False
                   and m["health"] > 0 and math.dist(_point(m),(view["x"],view["eye"],view["z"])) <= 13]
        if pin is not None:
            visible = [m for m in visible if _key(m) == pin]
            if len(visible) != 1:
                raise Fault(f"I lost sight of that {species}")
        if not visible:
            raise Fault(f"I need to see an adult {species} nearby")
        if len(visible) > 1:
            visible.sort(key=lambda m: _error(view,m))
            best = _error(view,visible[0])
            if _error(view,visible[1])-best < max(4., best*.4):
                raise Fault(f"Aim closer to one {species}")
        return visible[0]

    def sample():
        current = bridge.read("livestock")
        check(current)
        select(current)
        return current

    check(first)
    previous = getattr(session, "plan_target", None)
    if isinstance(previous, tuple) and previous[0] == species:
        pin = previous[1]
    pin = _key(select(first))
    session.plan_target = species, pin
    view = first
    budget, stalls = 16., 0
    for _ in range(12):
        mob = select(view)
        session.waypoint(*_point(mob))
        dx, dz = mob["x"]-view["x"], mob["z"]-view["z"]
        distance = math.hypot(dx,dz)
        if not walk or distance <= 2.6:
            session.progress(f"Facing the {species}", "Aiming")
            aim = _point(mob)
            for _ in range(4):
                before, start_tick = _point(mob), tick
                bridge.face(*aim)
                view = sample()
                mob = select(view)
                if walk and math.hypot(mob["x"]-view["x"], mob["z"]-view["z"]) > 2.6:
                    # It walked out of reach during the turn. Check the new
                    # route from this observation, keeping the same identity.
                    break
                if _error(view,mob) <= 2.5:
                    break
                # A short camera correction takes several game ticks. Aim
                # slightly ahead of lateral movement, never outside the
                # bounded local area. Verify the real crosshair after turning.
                now = _point(mob)
                delta = math.dist(before,now)
                lead = min(5 / (tick-start_tick), .6 / max(delta,.001))
                aim = tuple(b+(b-a)*lead for a,b in zip(before,now))
            else:
                raise Fault(f"The {species} moved while aiming")
            if walk:
                if math.hypot(mob["x"]-view["x"], mob["z"]-view["z"]) > 2.6:
                    continue
                final = bridge.read("animal")
                check(final)
                chosen = final.get("animal")
                if (not final.get("grounded") or final.get("animalMode") is not True
                        or final.get("entityHit") is not True or not chosen or _key(chosen) != pin
                        or chosen["dead"] or chosen["health"] <= 0):
                    raise Fault(f"I couldn't confirm that {species} within reach")
            session.report(f"Stopped near the {species}" if walk else f"Facing the {species}")
            return

        # Aim for the clear floor in front of the animal. Its own occupied
        # cells are never considered a valid walking surface.
        scale = 1-1.83/distance
        route = plan(view,view["x"]+dx*scale,view["z"]+dz*scale,.73)
        if not route:
            raise Fault(f"No clear approach to the {species}")
        seg = route[0]
        sx, sz = seg.x-view["x"],seg.z-view["z"]
        length = math.hypot(sx,sz)
        if seg.kind == "walk" and length > 3.5:
            x, z = view["x"]+sx*3.5/length, view["z"]+sz*3.5/length
            y = view["heights"][math.floor(z)-view["z0"]][math.floor(x)-view["x0"]]
            seg = Segment(x,z,y,"walk")
            length = 3.5
        budget -= length
        if budget < 0 or not validate(view,view,seg):
            raise Fault(f"No clear short approach to the {species}")
        session.progress(f"{species.capitalize()}   ·   {distance:.1f} blocks away", "Walking")
        view = _move(session,bridge,sample,view,seg)
        mob = select(view)
        remaining = math.hypot(mob["x"]-view["x"],mob["z"]-view["z"])
        stalls = stalls+1 if remaining >= distance-.06 else 0
        if stalls >= 3:
            raise Fault(f"I couldn't get closer to the {species}")
    raise Fault(f"The {species} moved beyond this short route")


def perform(session, bridge):
    """Authorize each action separately. Disappearance alone never proves success."""
    if getattr(session, "step_label", ""):
        raise Fault("Select one animal and give this command separately")
    session.progress("Checking the animal under your crosshair", "Checking")
    first = bridge.read("animal")
    if first.get("animalMode") is not True:
        raise Fault("Stand still on dry ground in Survival")
    target = _key(first.get("animal") if first.get("entityHit") is True else None)
    entity, _, name = target
    slot = first["selected"]
    item = first["items"][slot]
    deadline = time.monotonic()+14
    tick = first["tick"]-1
    actions = turns = 0
    walked = 0.
    pending = None

    def check(view):
        nonlocal tick
        session.check()
        if (time.monotonic() > deadline or view["world"] != first["world"]
                or view["tick"] <= tick or view["tick"]-first["tick"] > 280):
            raise Fault("Animal interaction expired")
        tick = view["tick"]
        _safe(view)
        if view["selected"] != slot or view["items"][slot] != item:
            raise Fault("Your selected item changed")
        mob = view.get("trackedAnimal" if actions else "animal")
        if not mob or _key(mob) != target:
            raise Fault(f"I lost sight of that {name}")
        if (not mob["dead"] and view.get("entityHit")
                and (not view.get("animal") or _key(view["animal"]) != target)):
            raise Fault("Another entity moved under your crosshair")
        return mob

    def terrain():
        view = bridge.read("terrain")
        mob = check(view)
        if mob["dead"] or mob["health"] <= 0:
            raise Fault("The animal changed while following")
        return view

    check(first)
    view = bridge.read("animal")
    waiting = None
    while True:
        mob = check(view)
        if view.get("animalMode") is not True:
            raise Fault("Return to Survival on dry ground")
        if mob["dead"] or mob["health"] <= 0:
            if not actions or not mob["dead"] or mob["health"] != 0:
                raise Fault("I couldn't verify that animal")
            session.report(f"The selected {name} is down")
            return
        if pending:
            before, started = pending
            if mob["health"] < before:
                pending = None
            elif tick-started >= 10:
                raise Fault("Minecraft didn't confirm the interaction")
        if pending is None:
            if actions >= 12:
                raise Fault("Reached the interaction limit")
            if view.get("animal"):
                if view.get("entityHit") is not True or _key(view["animal"]) != target:
                    raise Fault("Different animal selected")
                if view.get("ready") is True:
                    session.check()
                    reply = bridge.interact_animal(entity)
                    if reply.get("sent") is not True:
                        raise Fault("The animal moved or the interaction was interrupted")
                    pending = mob["health"],tick
                    actions += 1
                    waiting = None
                    session.progress(f"Selected {name}   ·   Checking result", "Survival")
                elif waiting is None:
                    waiting = tick
                elif tick-waiting >= 36:
                    raise Fault("Choose a clear spot away from other creatures")
            elif actions:
                # Keep a short follow on a verified level strip. Stop before
                # terrain changes or if the selected mob runs out of sight.
                dx, dz = mob["x"]-view["x"], mob["z"]-view["z"]
                distance = math.hypot(dx,dz)
                if distance > 2.85:
                    start = terrain()
                    current = start["trackedAnimal"]
                    dx, dz = current["x"]-start["x"],current["z"]-start["z"]
                    distance = math.hypot(dx,dz)
                    if distance > 2.85:
                        length = min(2.4, distance-2.)
                        walked += length
                        seg = Segment(start["x"]+length*dx/distance, start["z"]+length*dz/distance,
                                      start["y"], "walk")
                        if walked > 7:
                            raise Fault(f"The {name} ran too far to follow within 7 blocks")
                        if not validate(start,start,seg):
                            raise Fault(f"No clear short approach to the {name}")
                        session.progress(f"Following the selected {name}", "Walking")
                        _move(session,bridge,terrain,start,seg)
                else:
                    turns += 1
                    if turns > 6:
                        raise Fault(f"The {name} moved too far")
                    bridge.face(mob["x"],mob["y"],mob["z"])
        view = bridge.read("animal")
