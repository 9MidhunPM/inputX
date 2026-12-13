"""Local, read-only adapters for a future Companion contract.

These values are display suggestions. They cannot bind a target, authorize
an action, or be submitted through the Release 2 relay. There is no network
client here and the live command handler never accepts text or picture indices.
"""
from dataclasses import dataclass

from . import goals, pictures
from .commands import parse
from .phone_protocol import LIVE, feedback


@dataclass(frozen=True)
class GoalPreview:
    goal: str
    title: str
    steps: tuple[tuple[str, str], ...]
    blocked: bool
    done: bool


@dataclass(frozen=True)
class Context:
    goals: tuple[GoalPreview, ...]
    current_goal: str | None
    suggestions: tuple[str, ...]
    ahead: str
    block: str


def context(view, *, trees=None, drops=None):
    """Use the same goal progress and same-world picture filters as the laptop."""
    pages, _ = pictures.catalog(view, trees, goals=goals, drops=drops)
    previews = []
    for key, title in goals.GOALS.items():
        progress = pages.get("goal-" + key, {}).get("progress")
        if progress:
            # Exclude hints with inventory counts or home distances, positions,
            # world/save identifiers, review objects and every executable choice.
            steps = tuple((step["label"], step["state"]) for step in progress["steps"])
            previews.append(GoalPreview(key, title, steps, progress["blocked"], progress["done"]))
    saved = pages["actions"].get("saved", {}).get("id")
    signals = view.get("signals", {})
    crosshair = signals.get("crosshair")
    home = pages.get("goal-home", {}).get("progress", {})
    suggestions = ["AHEAD"]
    if (crosshair or {}).get("kind") == "block":
        suggestions.append("IDENTIFY")
    if "pointed-tree" in pages or ("tree-" in pages and len(trees["trees"]) == 1):
        suggestions.append("TREE")
    if view.get("ground"):
        suggestions.append("SPOT")
    if home.get("homeSaved") and not home.get("blocked") and not home.get("atHome"):
        suggestions.append("HOME")
    suggestions.append("STOP")
    return Context(tuple(previews), saved if saved in goals.GOALS else None, tuple(suggestions),
                   feedback("AHEAD", signals.get("ahead")), feedback("IDENTIFY", crosshair))


def suggest_action(utterance):
    """Locally typed phrases can suggest a button, never issue an instruction."""
    if not isinstance(utterance, str) or not utterance.isprintable() or len(utterance) > 180:
        return None
    try:
        intent = parse(utterance)
    except ValueError:
        return None
    # Match the entire intent, including species, follow-up and selector. A
    # request for the nearest tree must not be rewritten as the aimed tree.
    return next((key for key, spec in LIVE.actions.items() if parse(spec.command) == intent), None)
