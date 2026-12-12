"""Local objectives. A fresh Fabric observation decides every next action."""
from dataclasses import dataclass
import json
import math
import os
import re
import tempfile

from . import home
from .blocks import _inventory
from .desktop import Fault
from .profile import ROOT
from .travel import _at, _safe


DIRECTORY = ROOT / ".local" / "goals"
GOALS = {"pickaxe": "Make my first pickaxe", "wood": "Collect wood",
         "home": "Return home", "survival": "Prepare basic survival resources"}
_TASKS = {
    "pickaxe": ("wood", "boards", "sticks", "table", "placed", "pick"),
    "survival": ("wood", "boards", "sticks", "table"),
    "home": ("marker", "home"),
    "wood": ("log",),
}
_LABELS = {
    "wood": "Enough wood", "boards": "Planks", "sticks": "Sticks",
    "table": "Crafting table", "placed": "Table within reach", "pick": "Pickaxe",
    "marker": "Saved home", "home": "Arrive home", "log": "Collect a new log",
}
# No executable text or assistance level is ever read from a saved task.
_ACTIONS = {
    "wood": "mine the nearest tree", "log": "mine the nearest tree",
    "boards": "craft planks", "sticks": "craft sticks", "table": "craft a crafting table",
    "placed": "place the crafting table", "pick": "make a wooden pickaxe", "home": "go home",
}
_GOAL_WORDS = {
    "pickaxe": ("make my first pickaxe", "make my first pick axe", "craft my first pickaxe",
                "craft my first pick axe", "make a pickaxe", "make a wooden pickaxe"),
    "wood": ("collect wood", "gather wood", "get wood", "collect some wood"),
    "home": ("return home", "go home", "get home", "get back home"),
    "survival": ("prepare basic survival resources", "prepare survival resources",
                 "get ready for survival", "prepare for survival", "make a survival kit"),
}


def match(text):
    """Match a whole request before ordinary polite prefixes are removed."""
    if not isinstance(text, str) or len(text) > 180:
        return None
    phrase = " ".join(text.casefold().replace("’", "'").split()).rstrip(".!?")
    phrase = re.sub(r"^(?:(?:hey )?(?:input ?x|luna)[, ]+)?(?:(?:can|could|would) you )?(?:please )?", "", phrase)
    phrase = phrase.removesuffix(" please")
    if phrase in {"what was i doing", "what am i doing", "what is my goal", "what's my goal",
                  "what is my task", "what's next", "what is next", "show my progress"}:
        return "", "status"
    if phrase in {"continue my task", "continue my goal", "continue the task", "resume my task"}:
        return "", "continue"
    level = re.fullmatch(r"(guide me|help me|do it|start goal|my goal is|i want to|i need to)"
                         r"(?:[:,]? (?:to )?(.+))?", phrase)
    if level:
        mode = {"do it": "do", "help me": "help"}.get(level[1], "guide")
        phrase = level[2]
        if not phrase:
            return ("", mode) if level[1] in {"guide me", "help me", "do it"} else None
    else:
        # Keep existing instant commands such as "collect wood" and "go home".
        if "first" not in phrase and "survival" not in phrase:
            return None
        mode = "guide"
    for goal, choices in _GOAL_WORDS.items():
        if phrase in choices:
            return goal, mode
    return None


def _path(key):
    return DIRECTORY / f"{key[0]}-{key[1]}.json"


def _load(key):
    try:
        with _path(key).open("rb") as stream:
            raw = stream.read(2049)
        if len(raw) > 2048:
            raise ValueError
        data = json.loads(raw)
        if (set(data) != {"version", "save", "dimension", "goal", "start", "completed", "remaining"}
                or type(data["version"]) is not int or data["version"] != 1
                or (data["save"], data["dimension"]) != key[:2]
                or type(data["start"]) is not int or not 0 <= data["start"] <= 36*64
                or data["goal"] != "wood" and data["start"] != 0):
            raise ValueError
        steps = _TASKS[data["goal"]]
        done, todo = data["completed"], data["remaining"]
        if (not isinstance(done, list) or not isinstance(todo, list)
                or done != [s for s in steps if s in done]
                or todo != ([] if "pick" in done else [s for s in steps if s not in done])):
            raise ValueError
        return data
    except FileNotFoundError:
        return None
    except (KeyError, OSError, TypeError, ValueError, RecursionError) as exc:
        raise Fault("I couldn't read the saved goal. Choose a new goal to start again.") from exc


def _save(key, data):
    try:
        DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=DIRECTORY, delete_on_close=False) as stream:
            json.dump(data, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(stream.name, _path(key))
    except OSError as exc:
        raise Fault("I couldn't save your progress locally.") from exc


@dataclass(frozen=True)
class _Stock:
    logs: int
    boards: int
    sticks: int
    tables: int
    picks: int
    wooden_picks: int
    placed: frozenset

    @classmethod
    def read(cls, view):
        try:
            inventory = _inventory(view)
            if any(not isinstance(item, str) or n > 64 or (item == "air") != (n == 0)
                   for item, n in zip(view["items"], view["counts"])):
                raise ValueError
            placed = frozenset(_at(t) for t in view.get("tables", []))
            if any(type(n) is not int for pos in placed for n in pos):
                raise ValueError
            return cls(sum(n for item, n in inventory.items()
                           if item.endswith("_log") and not item.startswith("stripped_")),
                       sum(n for item, n in inventory.items() if item.endswith("_planks")),
                       inventory["stick"], inventory["crafting_table"],
                       sum(n for item, n in inventory.items() if item.endswith("_pickaxe")),
                       inventory["wooden_pickaxe"], placed)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise Fault("I couldn't check your inventory or crafting table.") from exc


def _home(key):
    try:
        return home._load(key)
    except Fault as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            return None
        raise


def _arrived(view, point):
    if point is None or not view["grounded"]:
        return False
    try:
        _safe(view)
    except Fault:
        return False
    return math.dist(_at(view), point) <= .55


def _ingredients(goal, stock):
    tool = goal == "pickaxe"
    sticks = stock.sticks >= (2 if tool else 4)
    table = stock.tables > 0 or bool(stock.placed)
    # Reserve two planks for sticks, four for a table and three for
    # the tool. In a starter kit we keep four spare planks instead.
    boards = (3 if tool else 4) + (0 if sticks else 2) + (0 if table else 4)
    return sticks, table, boards


def _steps(goal, view, stock, start, point, confirmed):
    """Check prerequisites against current supplies, including materials already crafted."""
    if goal == "home":
        ready = {"marker": point is not None, "home": _arrived(view, point)}
    elif goal == "wood":
        ready = {"log": stock.logs > start}
    else:
        if goal == "pickaxe" and stock.picks:
            # An existing tool satisfies the goal without claiming that
            # we observed any earlier steps or still have the ingredients.
            return [*confirmed, "pick"], []
        sticks, table, boards = _ingredients(goal, stock)
        ready = {"wood": stock.logs*4 + stock.boards >= boards, "boards": stock.boards >= boards,
                 "sticks": sticks, "table": table, "placed": bool(stock.placed), "pick": False}
    return ([s for s in _TASKS[goal] if ready[s]], [s for s in _TASKS[goal] if not ready[s]])


def _describe(data, stock, view, point):
    goal, todo = data["goal"], data["remaining"]
    hint = {
        "marker": "Choose Move → Save home or say “mark home” at the place you want to return to.",
        "log": "Collect a new log from the nearest visible tree.",
        "sticks": "Use two planks to make four sticks.",
        "table": "Make a crafting table with four planks.",
        "placed": "Place your crafting table on clear ground.",
        "pick": "Use the table to make a wooden pickaxe.",
    }
    if todo and todo[0] in {"wood", "boards"}:
        _, _, needed = _ingredients(goal, stock)
        missing = math.ceil((needed-stock.boards)/4) - stock.logs
        hint["wood"] = f"Collect {missing} more log{'s' if missing != 1 else ''} from the nearest tree."
        hint["boards"] = f"Turn one log into four planks. You have {stock.boards} of {needed} planks."
    if todo and todo[0] == "home":
        x, _, z = point
        heading = math.degrees(math.atan2(view["x"] - x, z - view["z"]))
        offset = (heading - view.get("yaw", 0) + 180) % 360 - 180
        direction = "straight ahead" if abs(offset) < 4 else f"{abs(offset):.0f}° {'right' if offset > 0 else 'left'}"
        hint["home"] = f"Home is {math.dist(_at(view), point):.1f} blocks away, {direction}."
    return dict(id=goal, title=GOALS[goal], done=not todo,
                completed=[_LABELS[s] for s in data["completed"]],
                remaining=[_LABELS[s] for s in todo], next=hint[todo[0]] if todo else "Goal complete")


def _plan(key, goal, previous, view, stock, point):
    start = stock.logs if goal == "wood" else 0
    confirmed = []
    if previous and previous["goal"] == goal:
        # Old logs may have been spent manually since the last observation.
        # Always give credit for a new log on the explicitly resumed step.
        start = min(start, previous["start"])
        confirmed = previous["completed"]
    done, remaining = _steps(goal, view, stock, start, point, confirmed)
    return dict(version=1, save=key[0], dimension=key[1], goal=goal,
                start=start, completed=done, remaining=remaining)


def _current(view, goal):
    key = home._identity(view)
    try:
        previous = _load(key)
    except Fault:
        if not goal:
            raise
        previous = None  # Explicit goal selection can replace a broken file.
    if not goal and (not previous or not previous["remaining"]):
        return previous, None, None
    goal = goal or previous["goal"]
    point = _home(key) if goal == "home" else None
    stock = _Stock.read(view)
    if previous and not previous["remaining"]:
        previous = None
    return _plan(key, goal, previous, view, stock, point), stock, point


def preview(view, goal_id=""):
    """Read-only picture panel summary. Never perform work on load or refresh."""
    try:
        data, stock, point = _current(view, goal_id)
        return _describe(data, stock, view, point) if data else {}
    except (Fault, AttributeError, TypeError, KeyError, ValueError):
        return {}


def _verified(step, before, after, view, point, memory):
    if step in {"wood", "log"}:
        return after.logs > before.logs
    if step == "boards":
        return after.logs == before.logs - 1 and after.boards == before.boards + 4
    if step == "sticks":
        return after.boards == before.boards - 2 and after.sticks == before.sticks + 4
    if step == "table":
        return after.boards == before.boards - 4 and after.tables == before.tables + 1
    if step == "placed":
        return (after.tables == before.tables - 1
                and getattr(memory, "table", None) in after.placed - before.placed)
    if step == "pick":
        return (after.wooden_picks == before.wooden_picks + 1 and after.boards == before.boards - 3
                and after.sticks == before.sticks - 2)
    return step == "home" and _arrived(view, point)


def run(session, goal_id, mode, run_step):
    """Execute only on explicit request, rechecking the same save after every step."""
    if goal_id not in ("", *GOALS) or mode not in {"guide", "help", "do", "continue", "status"}:
        raise ValueError("Choose a goal and how much help you want.")
    if not session.bridge or not session.bridge.supports_survival:
        raise ValueError("Open the InputX single-player instance to use goals.")
    if session.inventory_open or session.table_open:
        raise ValueError("Close the menu before checking your task.")
    session.check()
    view = session.bridge.read("tables")
    key = home._identity(view)
    data, stock, point = _current(view, goal_id)
    if not data:
        message = "Choose a goal first. Try “make my first pickaxe”."
        session.report(message)
        return message

    session.check()
    _save(key, data)
    limit = {"guide": 0, "status": 0, "continue": 1, "help": 1, "do": 10}[mode]
    harvested = False
    for index in range(limit):
        if not data["remaining"]:
            break
        step = data["remaining"][0]
        if step == "marker" or step == "wood" and harvested:
            break  # Never overwrite home or start a second tree on one request.
        if step != "home" and view.get("survival") is not True:
            raise ValueError("Use a Survival world for this task.")
        _safe(view)
        if index:
            session.state = session.check("next")
        session.marker = None
        session.plan_target = None
        info = _describe(data, stock, view, point)
        done = len(info["completed"])
        session.step_label = f"{done + 1}/{done + len(info['remaining'])} "
        session.progress(info["next"], "Goal")
        session.check()
        run_step(_ACTIONS[step])
        session.check()
        current = session.bridge.read("tables")
        if (home._identity(current) != key or current["tick"] <= view["tick"]
                or step == "home" and _home(key) != point):
            raise Fault("The world or destination changed. Progress was not confirmed.")
        after = _Stock.read(current)
        if not _verified(step, stock, after, current, point, session.memory):
            raise Fault("I couldn't verify that step. Check your progress before continuing.")
        updated = _plan(key, data["goal"], data, current, after, point)
        if not set(data["completed"]).issubset(updated["completed"]):
            raise Fault("Your supplies or crafting table changed. Check the next step.")
        session.check()
        _save(key, updated)
        harvested |= step == "wood"
        data, view, stock = updated, current, after
    info = _describe(data, stock, view, point)
    done = len(info["completed"])
    total = done + len(info["remaining"])
    message = f"{info['title']}   ·   {done}/{total}   ·   {info['next']}"
    session.report(message)
    return message
