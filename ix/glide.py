"""Walk one straight segment with feedback from every client observation."""
import math
import time

from .desktop import Fault


def glide(bridge, x, z, verify):
    """Hold forward while verify() returns a fresh (view, clear) pair.

    A changed route returns control to the planner with the key released.
    A lost target, stale view or interruption aborts the command entirely.
    """
    session = bridge.session
    key = session.profile.keys["forward"]
    start = bridge.read()
    dx, dz = x - start["x"], z - start["z"]
    length = math.hypot(dx, dz)
    if not .3 <= length <= 32 or start["flying"] or not start["grounded"]:
        raise Fault("I need a clear stretch of solid ground")
    ux, uz = dx/length, dz/length
    yaw = math.degrees(math.atan2(-dx, dz))
    bridge.rotate(yaw, start["pitch"])

    def fresh(previous):
        view, clear = verify()
        if view["world"] != previous["world"] or view["tick"] <= previous["tick"]:
            raise Fault("I lost the live view of the route")
        if view["flying"] or not view["grounded"]:
            raise Fault("I lost solid footing")
        if abs((view["yaw"]-yaw+180) % 360 - 180) > 1.2:
            raise Fault("The camera turned away from the route")
        mx, mz = view["x"] - start["x"], view["z"] - start["z"]
        drift = abs(mx*uz - mz*ux)
        if drift > .18:
            raise Fault("I moved off the intended route")
        # Even a sub-degree aiming error accumulates over a long straight
        # walk. Return to the planner to recenter before leaving the lane.
        return view, clear and drift < .12, length - mx*ux - mz*uz

    current, clear, remaining = fresh(start)
    if abs(remaining-length) > .06:
        raise Fault("Wait until you are standing still")
    if not clear:
        return
    stalls = 0
    deadline = time.monotonic() + 10
    epoch = session.state.epoch
    # The compositor releases even if Python or the game hangs. The longest
    # lease covers less than one block of normal walking before coasting.
    def lease():
        return max(90, min(175, round((remaining-.17)*200)))

    session.check("hold", key, lease())
    try:
        for _ in range(200):
            previous, before = current, remaining
            current, clear, remaining = fresh(previous)
            ticks = current["tick"] - previous["tick"]
            progress = before - remaining
            if ticks > 4 or time.monotonic() > deadline:
                raise Fault("Movement observations expired")
            stalls = stalls + ticks if progress < .012 else 0
            if stalls >= 5 or not -.05 <= progress <= .34*ticks:
                raise Fault("I couldn't move closer to the destination")
            # Estimate coast from the actual distance per game tick. Check the
            # settled location after key-up before choosing another heading.
            coast = min(.42, max(.13, progress/ticks * 1.7))
            if not clear or remaining <= coast:
                break
            session.check("renew", key, lease())
        else:
            raise Fault("Movement budget reached")
    finally:
        # Key-up must still run when Session.check has expired or cancelled.
        session.guard.rpc(epoch, "up")

    for i in range(8):
        previous = current
        current, _, remaining = fresh(previous)
        speed = math.hypot(current["x"]-previous["x"], current["z"]-previous["z"])
        if i and speed < .022:
            return
    raise Fault("I couldn't verify that movement stopped")
