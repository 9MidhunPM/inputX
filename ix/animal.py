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


def _aim(mob):
    return tuple(mob.get("aim"+axis.upper(),mob[axis]) for axis in "xyz")


def _error(view, mob):
    from .tree_goal import _camera
    side, up, depth = _camera(view, _aim(mob))
    return math.degrees(math.atan2(math.hypot(side,up), depth))


def _distance(view, mob):
    return math.dist(_point(mob),(view["x"],view["eye"],view["z"]))


def _select(view, species, selector="", pin=None):
    if species not in LIVESTOCK or selector not in {"","nearest"}:
        raise Fault("Choose a cow, pig, sheep or chicken")
    # The larger list is strictly for passive guidance. An empty result
    # must stay empty even if the old nearby list contains an animal.
    candidates = view.get("visibleLivestock",view.get("livestock",()))
    visible = [m for m in candidates if m["id"] == species and m["dead"] is False
               and m["health"] > 0 and all(math.isfinite(x) for x in _aim(m))
               and _distance(view,m) <= view.get("renderDistance",512)+1]
    if pin is not None:
        matches = [m for m in visible if _key(m) == pin]
        if len(matches) != 1:
            raise Fault(f"I lost sight of that {species}")
        return matches[0]
    if not visible:
        raise Fault(f"I can't see a {species} in the loaded view")
    if selector == "nearest":
        visible.sort(key=lambda m: _distance(view,m))
        best = _distance(view,visible[0])
        visible = [m for m in visible if _distance(view,m)-best < .05]
    for flag in ("hit","pointed"):
        direct = [m for m in visible if m.get(flag) is True]
        if len(direct) == 1:
            return direct[0]
    if len(visible) > 1:
        visible.sort(key=lambda m: _error(view,m))
        best = _error(view,visible[0])
        # Distant animals can be very close together in screen space.
        size = math.degrees(math.atan2(.5,_distance(view,visible[0])))
        if _error(view,visible[1])-best < max(min(4.,size),best*.4):
            raise Fault(f"Aim closer to one {species}")
    return visible[0]


def _choose(session, view, species, selector):
    previous = getattr(session, "plan_target", None)
    pin = previous[1] if isinstance(previous,tuple) and previous[0] == species else None
    mob = _select(view,species,selector,pin)
    session.plan_target = species, _key(mob)
    return mob


def find(session, bridge, species, selector=""):
    """Report where the animal is without turning or moving."""
    view = bridge.read("livestock")
    session.check()
    mob = _choose(session,view,species,selector)
    x,y,z = _aim(mob)
    yaw = math.degrees(math.atan2(view["x"]-x,z-view["z"]))
    offset = (yaw-view["yaw"]+180)%360-180
    side = "right" if offset > 0 else "left"
    heading = "straight ahead" if abs(offset) < 2 else f"{abs(offset):.0f}° {side}"
    session.waypoint(x,y,z)
    session.report(f"{species.capitalize()}   ·   {_distance(view,mob):.1f} blocks   ·   {heading}")


def approach(session, bridge, species, walk, selector=""):
    """Face or approach one visible animal. Never interact with it."""
    if species not in LIVESTOCK or type(walk) is not bool:
        raise Fault("Choose a cow, pig, sheep or chicken")
    session.progress(f"Looking for a {species}", "Scanning")
    first = bridge.read("livestock")
    tick = first["tick"]-1
    selected = _choose(session,first,species,selector)
    pin = _key(selected)
    initial = _distance(first,selected)
    rendered = "visibleLivestock" in first
    seconds = 15 + initial*.85
    deadline = time.monotonic() + seconds

    def check(view):
        nonlocal tick
        session.check()
        if (view["world"] != first["world"] or view["tick"] <= tick
                or view["tick"]-first["tick"] > seconds*20 or time.monotonic() > deadline):
            raise Fault("Animal observation expired")
        tick = view["tick"]
        if walk:
            _safe(view)

    def select(view):
        if rendered and "visibleLivestock" not in view:
            raise Fault("Lost the rendered animal observation")
        return _select(view,species,pin=pin)

    def sample():
        current = bridge.read("livestock")
        check(current)
        select(current)
        return current

    check(first)
    view = first
    budget, stalls = 16+initial*1.5, 0
    for _ in range(12+math.ceil(initial)):
        mob = select(view)
        session.waypoint(*_aim(mob))
        dx, dz = mob["x"]-view["x"], mob["z"]-view["z"]
        distance = math.hypot(dx,dz)
        if not walk or distance <= 2.6:
            session.progress(f"Facing the {species}", "Aiming")
            aim = _aim(mob)
            for _ in range(4):
                before, start_tick = _aim(mob), tick
                bridge.face(*aim)
                view = sample()
                mob = select(view)
                if walk and math.hypot(mob["x"]-view["x"], mob["z"]-view["z"]) > 2.6:
                    # It walked out of reach during the turn. Check the new
                    # route from this observation, keeping the same identity.
                    break
                tolerance = min(2.5,max(.5,math.degrees(math.atan2(.25,_distance(view,mob)))))
                aligned = _error(view,mob) <= tolerance
                if mob.get("hit") is True or (aligned and not (walk and rendered)):
                    break
                # A short camera correction takes several game ticks. Aim
                # slightly ahead of lateral movement, never outside the
                # bounded local area. Verify the real crosshair after turning.
                now = _aim(mob)
                delta = math.dist(before,now)
                lead = min(5 / (tick-start_tick), .6 / max(delta,.001))
                aim = tuple(b+(b-a)*lead for a,b in zip(before,now))
            else:
                if walk and rendered and aligned:
                    raise Fault(f"I couldn't confirm that {species} within reach")
                raise Fault(f"The {species} moved while aiming")
            if walk:
                if math.hypot(mob["x"]-view["x"], mob["z"]-view["z"]) > 2.6:
                    continue
                if rendered:
                    confirmed = view["grounded"] and mob.get("hit") is True
                else:
                    # Older companions only expose crosshair identity here.
                    final = bridge.read("animal")
                    check(final)
                    chosen = final.get("animal")
                    confirmed = (final.get("grounded") and final.get("animalMode") is True
                                 and final.get("entityHit") is True and chosen and _key(chosen) == pin
                                 and not chosen["dead"] and chosen["health"] > 0)
                if not confirmed:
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
        limit = 8. if distance > 13 else 3.5
        if seg.kind == "walk" and length > limit:
            x, z = view["x"]+sx*limit/length,view["z"]+sz*limit/length
            y = view["heights"][math.floor(z)-view["z0"]][math.floor(x)-view["x0"]]
            seg = Segment(x,z,y,"walk")
            length = limit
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


class _Lost(Exception):
    """Unwind the movement lease before trying to locate the same animal."""

    def __init__(self, view):
        self.view = view


class _Close(Exception):
    """Release forward when the animal runs back into reach."""


class _Finished(Exception):
    """Minecraft reported a terminal state for the pinned animal."""


def _next_step(view, mob, *, can_route):
    """Follow in short sections so a running animal can change direction."""
    dx, dz = mob["x"] - view["x"], mob["z"] - view["z"]
    distance = math.hypot(dx, dz)
    if distance <= 2.5:
        return None
    scale = min(2.4, distance - 1.85) / distance
    straight = Segment(view["x"] + dx*scale, view["z"] + dz*scale, view["y"], "walk")
    if validate(view, view, straight):
        return straight
    # The livestock observation covers stairs and a jump in flight. Older
    # terrain-only tracking needs both feet on the ground at every sample.
    if can_route:
        # Let the planner choose a reachable side of the mob. The tile
        # directly between us may be blocked even when a flank is clear.
        route = plan(view, mob["x"], mob["z"], 2.4)
        if route:
            step = route[0]
            sx, sz = step.x - view["x"], step.z - view["z"]
            length = math.hypot(sx, sz)
            if step.kind == "walk" and length > 2.4:
                x, z = view["x"] + sx*2.4/length, view["z"] + sz*2.4/length
                y = view["heights"][math.floor(z)-view["z0"]][math.floor(x)-view["x0"]]
                step = Segment(x, z, y, "walk")
            if validate(view, view, step):
                return step
    raise Fault(f"No clear short approach to the {mob['id']}")


class _Pursuit:
    """One command, one entity. Only an in-reach crosshair observation permits a hit."""

    def __init__(self, session, bridge, first):
        self.session, self.bridge = session, bridge
        self.extended = getattr(bridge, "supports_livestock", False) is True
        self.world, self.tick = first["world"], first["tick"] - 1
        self.slot = first["selected"]
        self.item = first["items"][self.slot]
        self.pending = None
        self.acted = False
        self.last = None
        self.velocity = (0., 0.)
        self.search = None
        self.previous_aim = None
        self.last_tick = self.tick
        self._progress(first["tick"])
        self.check(first)
        if first.get("animalMode") is not True:
            raise Fault("Stand still on dry ground in Survival")
        if first.get("entityHit") is True:
            chosen = first.get("animal")
        elif self.extended and first.get("entityHit") is False and not first.get("animal"):
            nearby = self.read("livestock")
            candidates = [m for m in nearby["livestock"]
                          if m["id"] in LIVESTOCK and m["dead"] is False and m["health"] > 0]
            if len(candidates) != 1:
                raise Fault("Aim at one visible adult cow, pig, sheep or chicken")
            chosen = candidates[0]
            first = nearby
        else:
            chosen = None
        self.target = _key(chosen)
        self.name = self.target[2]
        self.remember(first, chosen)

    def _progress(self, tick):
        # Don't expire a productive pursuit based on total travel or turns.
        self.progress_time, self.progress_tick = time.monotonic(), tick

    def check(self, view):
        self.session.check()
        if (view["world"] != self.world or type(view["tick"]) is not int
                or view["tick"] <= self.tick):
            raise Fault("Animal observation expired")
        self.tick = view["tick"]
        _safe(view)
        if (self.tick - self.progress_tick > 240
                or time.monotonic() - self.progress_time > 12):
            raise Fault("Stopped following. I couldn't make progress toward the animal")

    def read(self, kind):
        view = self.bridge.read(kind)
        self.check(view)
        return view

    def remember(self, view, mob):
        if _key(mob) != self.target:
            raise Fault("The selected animal changed")
        health = mob["health"]
        if (type(health) not in (int, float) or not math.isfinite(health)
                or type(mob["dead"]) is not bool):
            raise Fault("I couldn't verify the animal's health")
        if mob["dead"] or health <= 0:
            if self.acted and mob["dead"] and health == 0:
                raise _Finished
            raise Fault("I couldn't verify that animal")
        if view["selected"] != self.slot or view["items"][self.slot] != self.item:
            raise Fault("Your selected item changed")
        if not all(type(n) in (int, float) and math.isfinite(n) for n in _point(mob)):
            raise Fault("I couldn't verify the animal's position")
        if self.pending:
            before, started = self.pending
            if health < before:
                self.pending = None
                self._progress(self.tick)
                # Keep the overall command alive only on confirmed damage.
                if type(self.session.deadline) in (int, float):
                    self.session.deadline = max(self.session.deadline, self.progress_time + 90)
            elif self.tick - started >= 10:
                raise Fault("Minecraft didn't confirm the interaction")
        if self.last:
            ticks = self.tick - self.last_tick
            self.velocity = tuple((mob[k] - self.last[k]) / ticks for k in ("x", "z"))
        self.search = None
        self.last, self.last_tick = mob, self.tick

    def scan(self):
        view = self.read("livestock" if self.extended else "terrain")
        if self.extended:
            mob = next((m for m in view["livestock"] if m.get("entity") == self.target[0]), None)
        else:
            mob = view.get("trackedAnimal")
        if not mob:
            raise _Lost(view)
        self.remember(view, mob)
        return view

    def look_for_target(self, view):
        """One stationary sweep, starting where recent motion predicts the mob will be."""
        missing = self.tick - self.last_tick
        if not self.extended or missing > 80:
            raise Fault(f"I lost sight of that {self.name}")
        if self.search is None:
            self.previous_aim = None
            self.session.marker = None
            self.session.progress(f"Looking for the same {self.name}", "Scanning")
            dx, dz = self.last["x"] - view["x"], self.last["z"] - view["z"]
            vx, vz = self.velocity
            lead = min(missing + 8, 14, 3 / max(.001, math.hypot(vx, vz)))
            yaw = math.degrees(math.atan2(-dx - lead*vx, dz + lead*vz))
            # Continue the sweep in the direction of the last lateral motion.
            turn = dx*vz - dz*vx
            if abs(turn) < .01:
                turn = (yaw - view["yaw"] + 180) % 360 - 180
            stride = math.copysign(60, turn)
            self.search = iter(yaw + i*stride for i in range(6))
        angle = next(self.search, None)
        if angle is None:
            raise Fault(f"I lost sight of that {self.name}")
        self.bridge.rotate(angle, 12.)

    def follow(self, view):
        mob = self.last
        step = _next_step(view, mob, can_route=self.extended)
        self.session.waypoint(*_point(mob))
        if step is None:
            point = _point(mob)
            aim = point
            if self.previous_aim:
                previous, tick = self.previous_aim
                # Compensate for a moving target during an eased camera turn.
                # This is only a look direction, never permission to interact.
                lead = min(4 / (self.tick-tick), .5 / max(math.dist(previous, point), .001))
                aim = tuple(b + (b-a)*lead for a,b in zip(previous, point))
            self.previous_aim = point, self.tick
            self.session.progress(f"Tracking the {self.name}   ·   {mob['health']:g} health", "Aiming")
            self.bridge.face(*aim)
            return
        self.previous_aim = None
        self.session.progress(f"Following the {self.name}   ·   {mob['health']:g} health", "Walking")
        remaining = math.hypot(step.x-view["x"], step.z-view["z"])
        def sample():
            current = self.scan()
            if step.kind == "walk" and math.hypot(self.last["x"]-current["x"],
                                                  self.last["z"]-current["z"]) <= 2.3:
                raise _Close
            return current
        try:
            end = _move(self.session, self.bridge, sample, view, step)
        except _Close:
            # _move has released the key. Recheck the crosshair before use.
            return
        if math.hypot(step.x-end["x"], step.z-end["z"]) < remaining - .1:
            self._progress(self.tick)

    def run(self):
        while True:
            view = self.read("animal")
            if view.get("animalMode") is not True:
                raise Fault("Return to Survival on dry ground")
            hit = view.get("animal")
            tracked = view.get("trackedAnimal") if self.acted else None
            if tracked:
                self.remember(view, tracked)
            # Minecraft may still report an entity ray for a mob that just
            # left interaction range. Only an eligible, exact hit can be used.
            if hit:
                if view.get("entityHit") is not True or _key(hit) != self.target:
                    raise Fault("Another entity moved under your crosshair")
                if not tracked:
                    if self.acted and not self.extended:
                        raise Fault(f"I lost sight of that {self.name}")
                    self.remember(view, hit)
                if self.pending or view.get("ready") is not True:
                    continue
                self.session.check()
                reply = self.bridge.interact_animal(self.target[0])
                if self.extended and reply.get("sent") is False:
                    # No action was issued. Reacquire a new observation and
                    # require fresh crosshair, identity and readiness checks.
                    continue
                if reply.get("sent") is not True:
                    raise Fault("The animal moved or the interaction was interrupted")
                self.acted = True
                self.pending = self.last["health"], self.tick
                self.session.waypoint(*_point(self.last))
                self.session.progress(f"Selected {self.name}   ·   Checking result", "Survival")
                continue

            if not self.extended and (not tracked or view.get("entityHit")):
                raise Fault(f"I lost sight of that {self.name}")
            try:
                if tracked and self.pending:
                    continue
                if tracked and math.hypot(tracked["x"]-view["x"], tracked["z"]-view["z"]) <= 2.5:
                    self.follow(view)
                else:
                    terrain = self.scan()
                    if not self.pending:
                        self.follow(terrain)
            except _Lost as missing:
                # Never walk or interact based on the predicted position.
                self.look_for_target(missing.view)


def perform(session, bridge):
    """Pursue one selected animal until confirmed death, interruption or lost progress."""
    if getattr(session, "step_label", ""):
        raise Fault("Select one animal and give this command separately")
    session.progress("Checking the animal under your crosshair", "Checking")
    pursuit = _Pursuit(session, bridge, bridge.read("animal"))
    try:
        pursuit.run()
    except _Finished:
        session.report(f"The selected {pursuit.name} is down")
