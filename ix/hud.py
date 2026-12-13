"""Attach one optional, short-lived display update to the next game request."""
import base64
import re
import struct


def _shorten(token, limit):
    """Mark clipped captions and keep complete words when the packet allows."""
    if len(token) <= limit or limit < 5:
        return token[:limit]
    boundary = token.rfind("_", 1, limit - 2)
    return token[:boundary if boundary > 0 else limit - 3] + "..."


def _field(value, limit):
    # One printable ASCII token. Keep protocol separators, line breaks and
    # formatting codes out of both the socket command and Minecraft text.
    value = re.sub(r"[^a-zA-Z0-9.,/+()!?'%#-]+", " ", value.replace("·", "-"))
    return _shorten(value.strip().replace(" ", "_"), limit)


def publish(bridge, title, stage, waypoint=None):
    """Queue the latest cue without consuming a client tick or renewing input."""
    if not title and not stage:
        bridge.connection.hud = "-"
        return
    if (isinstance(waypoint, (tuple, list)) and len(waypoint) == 3
            and all(type(v) in (float, int) and abs(v) <= 30_000_000 for v in waypoint)):
        # The renderer measures the remaining distance on every frame.
        title = re.sub(r"\s*·\s*[\d.]+ blocks away$", "", title)
        point = " " + " ".join(f"{v:.3f}" for v in waypoint)
    else:
        point = ""
    action = _field(stage, 26) or "InputX"
    detail = _field(title, 64) or "Working"
    bridge.connection.hud = f"{action} {detail}{point}"


def preview(bridge, view, path, cue=None):
    """Attach the validated local path to a pending cue, without extra ticks.

    The marker stays at the destination. Only the observed part of the path
    is drawn. Older companions continue receiving the original five fields.
    """
    if view.get("hudRouteVersion") != 1 or not path:
        return
    if cue is None:
        cue = bridge.connection.hud
    if not cue or len(cue.split()) != 5:
        return
    # Anchor to this observation, not the player's position at render time.
    # A 21x21 terrain window fits signed 1/8-block offsets. Elevation is
    # encoded in sixteenths so that thin snow and slabs keep their height.
    origin = tuple(round(view[axis]*16) for axis in "xyz")
    data = bytearray(struct.pack(">iii", *origin))
    for seg in path[:8]:
        offset = (round((seg.x*16-origin[0])/2), round(seg.y*16-origin[1]),
                  round((seg.z*16-origin[2])/2))
        if any(v < -128 or v > 127 for v in offset):
            break
        data.extend(struct.pack("bbb", *offset))
    if len(data) == 12:
        return
    route = base64.urlsafe_b64encode(data).decode("ascii")
    stage, title, goal = cue.split(" ", 2)
    # Keep the single-line protocol below its existing 150-byte HUD budget.
    room = 150 - len(stage) - len(goal) - len(route) - 3
    if room > 0:
        bridge.connection.hud = f"{stage} {_shorten(title, room)} {goal} {route}"
        return cue
