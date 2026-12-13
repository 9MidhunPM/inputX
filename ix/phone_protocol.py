"""Desktop definitions for the published Manus Release 2 contract.

The release is selected locally. No version, capability or free-form text field
is negotiated on the existing endpoints.
"""
from dataclasses import dataclass
import re
from types import MappingProxyType


@dataclass(frozen=True)
class Action:
    label: str
    command: str
    running: str
    failed: str
    done: str = ""


@dataclass(frozen=True)
class Protocol:
    release: int
    actions: MappingProxyType
    host: MappingProxyType
    phone: MappingProxyType

    def accepts(self, method, path):
        if method == "POST":
            return path in self.host.values() or path in (self.phone["pair"], self.phone["command"])
        return method == "GET" and path == self.phone["status"]


RELEASE_2 = Protocol(
    release=2,
    host=MappingProxyType({key: "/api/ix/" + key for key in ("session","poll","result","end")}),
    phone=MappingProxyType({key: "/api/ix/" + key for key in ("pair","command","status")}),
    actions=MappingProxyType({
        "AHEAD": Action("What’s ahead?", "what is ahead", "Checking ahead", "Could not check ahead"),
        "IDENTIFY": Action("Identify block", "what is that block", "Checking the block",
                           "Could not identify the block"),
        "TREE": Action("Visit tree", "walk to that tree", "Walking to the tree",
                       "Could not reach that tree. Aim at a visible trunk and try again.", "Reached the tree"),
        "SPOT": Action("Walk there", "walk there", "Walking to the selected spot",
                       "Could not reach that spot. Aim at clear ground and try again.", "Reached the selected spot"),
        "HOME": Action("Go home", "take me back home", "Walking home",
                       "Could not reach home. Check the route and your local home marker.", "You are home"),
        "STOP": Action("Stop", "stop", "", "", "Stopped"),
    }),
)
LIVE = RELEASE_2
COMMANDS = MappingProxyType({key: spec.command for key,spec in LIVE.actions.items()})

_AHEAD = {"clear": "The way ahead looks clear", "blocked": "Obstacle ahead", "step": "Step ahead",
          "drop": "Drop ahead", "fire": "Fire ahead", "lava": "Lava ahead", "water": "Water ahead",
          "hazard": "Hazard ahead", "unknown": "The ground ahead is unclear"}


def failure(action, error=None, *, home_saved=True):
    """Map known local failures to fixed hints. Never forward the exception text."""
    if action == "HOME" and not home_saved:
        return "Stop phone control, use Super + F9 to mark home in this world, then pair again."
    if action in ("TREE", "HOME", "SPOT") and error is not None:
        from .travel import RouteExpired
        if isinstance(error, RouteExpired):
            return "Movement stopped. Wait for Minecraft to catch up, then try again."
        if str(error) in {"No clear step here. Move onto open, level ground and try again.",
                          "Stop on dry ground, out of danger, before walking",
                          "Stand on solid ground before walking", "Move a little farther from the edge"}:
            return "No clear first step. Stop phone control, stand on level dry ground, then pair again."
        if str(error) in {"I couldn't find a safe way through", "No further safe progress",
                          "The ground at home changed or is blocked", "The ground at home changed"}:
            return "The path is blocked. Check the way through before trying again."
        if str(error) in {"Two trees look possible. Aim closer to the one you want",
                          "Two trees share that aim point. Aim at a trunk"}:
            return "More than one tree is in view. Aim at one trunk and send Visit tree again."
    return LIVE.actions[action].failed


def feedback(action, reading):
    """Project only an approved observation. Never use a log, exception or session.result."""
    if action in LIVE.actions and LIVE.actions[action].done:
        return LIVE.actions[action].done
    if action == "AHEAD":
        return _AHEAD.get((reading or {}).get("kind"), _AHEAD["unknown"])
    if action == "IDENTIFY":
        if not reading or reading.get("kind") != "block":
            return "No block under the crosshair"
        name = reading.get("id")
        if isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name):
            return name.replace("_", " ").capitalize()
        return "Block detected"
    raise ValueError("Unsupported phone action")
