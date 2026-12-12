"""Attach one optional, short-lived display update to the next game request."""
import re


def _field(value, limit):
    # One printable ASCII token. Keep protocol separators, line breaks and
    # formatting codes out of both the socket command and Minecraft text.
    value = re.sub(r"[^a-zA-Z0-9.,/+()!?'%#-]+", " ", value.replace("·", "-"))
    return value.strip()[:limit].strip().replace(" ", "_")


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
