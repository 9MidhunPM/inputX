"""Local objectives. A fresh Fabric observation decides every next action."""
from dataclasses import dataclass
import hashlib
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
_CARDS = {
    "wood": ("Gather logs", "wood"), "log": ("Gather log", "wood"),
    "boards": ("Make planks", "planks"), "sticks": ("Make sticks", "supplies"),
    "table": ("Make table", "table"), "placed": ("Place table", "table"),
    "pick": ("Make pickaxe", "pickaxe"), "marker": ("Save home", "home"),
    "home": ("Go home", "home"), "": ("Done", "goal"),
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
    if phrase in {"get ready to mine", "get me ready to mine", "prepare for mining",
                  "get me a pickaxe", "i need a pickaxe", "get a pickaxe", "make me a pickaxe"}:
        return "pickaxe", "do"
    if phrase in {"what was i doing", "what am i doing", "what is my goal", "what's my goal",
                  "what is my task", "what's next", "what is next", "show my progress",
                  "what should i do next", "what do i do next", "what should i do first",
                  "what do i do first", "how do i get started", "help me get started", "get started"}:
        return "", "status"
    if re.fullmatch(r"(?:what do i need (?:for|to (?:make|craft))|how do i (?:make|craft)) "
                    r"(?:a|my first) (?:wooden )?pick ?axe", phrase):
        return "pickaxe", "preview"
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
        fields = {"version", "save", "dimension", "goal", "start", "completed", "remaining"}
        if "destination" in data:
            if data["goal"] != "home" or not re.fullmatch("[a-f0-9]{64}", data["destination"]):
                raise ValueError
            fields.add("destination")
        if (set(data) != fields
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


def _missing_logs(goal, stock):
    if goal == "wood":
        return 1
    return math.ceil((_ingredients(goal, stock)[2] - stock.boards) / 4) - stock.logs


def _loose_logs(view):
    # Match harvest.pickup's radius and vertical reach. A loose stack is
    # only a candidate until a fresh inventory confirms it was collected.
    return any(d["id"].endswith("_log") and not d["id"].startswith("stripped_")
               and abs(d["y"] - view["y"]) <= 1.1 and math.dist(_at(view), _at(d)) <= 8
               for d in view.get("drops", []))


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


def _blocked(view, step):
    if not step:
        return ""
    if step == "marker":
        return "Choose Save home or say “mark home” where you live."
    if step != "home" and view.get("survival") is False:
        return "Use a Survival world for this task."
    try:
        _safe(view)
    except Fault:
        return "Stop on dry ground, out of danger."
    if not view.get("grounded"):
        return "Wait until you are standing on the ground."
    if step in {"pick", "placed"} and view.get("offhand", "air") != "air":
        return "Empty your other hand to use the table."
    if step in {"boards", "sticks", "table", "pick"} and "air" not in view["items"]:
        return "Free an inventory slot before crafting."
    return ""


def _describe(data, stock, view, point, recovery):
    goal, todo = data["goal"], data["remaining"]
    step = todo[0] if todo else ""
    loose = step in {"wood", "log"} and _loose_logs(view)
    reason = recovery or _blocked(view, step)
    can_choose = not reason and step in {"wood", "log"} and not loose
    if can_choose and "trees" in view:
        from .tree_goal import _select
        if not view["trees"]:
            reason = "No tree in view. Choose Look around or turn toward a tree."
        else:
            try:
                _select(view, selector="nearest", harvesting=True)
            except Fault:
                reason = "Choose a tree to show me which trunk you want."
    hint = {
        "": "Goal complete",
        "log": "Collect a new log from the nearest visible tree.",
        "sticks": "Use two planks to make four sticks.",
        "table": "Make a crafting table with four planks.",
        "placed": "Place your crafting table on clear ground.",
        "pick": "Use the table to make a wooden pickaxe.",
    }
    if step in {"wood", "boards"}:
        _, _, needed = _ingredients(goal, stock)
        missing = _missing_logs(goal, stock)
        hint["wood"] = f"Collect {missing} more log{'s' if missing != 1 else ''} from the nearest tree."
        hint["boards"] = f"Turn one log into four planks. You have {stock.boards} of {needed} planks."
    if step == "home":
        x, _, z = point
        heading = math.degrees(math.atan2(view["x"] - x, z - view["z"]))
        offset = (heading - view.get("yaw", 0) + 180) % 360 - 180
        direction = "straight ahead" if abs(offset) < 4 else f"{abs(offset):.0f}° {'right' if offset > 0 else 'left'}"
        if math.hypot(view["x"] - x, z - view["z"]) <= .55:
            direction = "above you" if point[1] > view["y"] else "below you"
        hint["home"] = f"Home is {math.dist(_at(view), point):.1f} blocks away, {direction}."
    if loose:
        hint[step] = "Pick up loose logs nearby before cutting another tree."
    label, icon = _CARDS[step]
    if loose:
        label = "Pick up logs"
    done = data["completed"]
    steps = [dict(id=s, label=label if s == step else _CARDS[s][0], icon=_CARDS[s][1],
                  state="done" if s in done else "next" if s == step else "later")
             for s in _TASKS[goal] if s in done or s in todo]
    message = reason or hint[step]
    return dict(id=goal, title=GOALS[goal], done=not todo,
                completed=[_LABELS[s] for s in done], remaining=[_LABELS[s] for s in todo],
                next=message, hint=message, nextId=step, nextLabel=label, nextIcon=icon,
                completedCount=len(done), totalCount=len(steps), steps=steps, looseLogs=loose,
                chooseTree=can_choose, logsNeeded=_missing_logs(goal, stock) if can_choose else 0,
                homeSaved=point is not None, atHome=_arrived(view, point), blocked=bool(reason))


def _plan(key, goal, previous, view, stock, point):
    start = stock.logs if goal == "wood" else 0
    confirmed = []
    if previous and previous["goal"] == goal:
        # Old logs may have been spent manually since the last observation.
        # Always give credit for a new log on the explicitly resumed step.
        start = min(start, previous["start"])
        confirmed = previous["completed"]
    done, remaining = _steps(goal, view, stock, start, point, confirmed)
    plan = dict(version=1, save=key[0], dimension=key[1], goal=goal,
                start=start, completed=done, remaining=remaining)
    if point is not None:
        # Bind a pending return to the original marker without saving a
        # second set of coordinates. Movement always uses the home module.
        plan["destination"] = hashlib.sha256(json.dumps(list(map(float, point))).encode()).hexdigest()
    return plan


def _recovery(previous, plan):
    if not previous:
        return ""
    lost = set(previous["completed"]) - set(plan["completed"])
    if "marker" in lost:
        return "Choose Save home or say “mark home” where you live."
    if plan["goal"] == "home" and "marker" in previous["completed"]:
        if previous.get("destination") != plan.get("destination"):
            return "Your home changed. Choose Return home again to use it."
    if not plan["remaining"]:
        return ""
    # A reachable table and a carried one both satisfy "table". If only
    # "placed" was lost, the bag still contains a table we can place again.
    if "table" in plan["completed"]:
        lost.discard("placed")
    if lost & {"table", "placed"}:
        return "Move closer to your table or choose the goal again."
    if lost:
        return "Your supplies changed. Choose the goal again to update it."
    return ""


def _current(view, goal):
    key = home._identity(view)
    try:
        previous = _load(key)
    except Fault:
        if not goal:
            raise
        previous = None  # Explicit goal selection can replace a broken file.
    if not goal and (not previous or not previous["remaining"]):
        point = home.saved(key) if previous and previous["goal"] == "home" else None
        return previous, None, point, ""
    restoring = not goal
    goal = goal or previous["goal"]
    point = home.saved(key) if goal == "home" else None
    stock = _Stock.read(view)
    if previous and not previous["remaining"]:
        previous = None
    plan = _plan(key, goal, previous, view, stock, point)
    recovery = _recovery(previous, plan) if restoring else ""
    # Saving a different home under our feet is not arrival at the old one.
    if recovery and goal == "home" and point is not None:
        return previous, stock, point, recovery
    return plan, stock, point, recovery


@dataclass(frozen=True)
class Review:
    """Keep what the player confirmed private and discard it after this request."""
    key: tuple
    tick: int
    plan: tuple
    supplies: _Stock | None
    pickup: bool
    marker: home.MarkerReview | None

    @staticmethod
    def steps(data):
        return data["goal"], data["start"], tuple(data["completed"]), tuple(data["remaining"])

    @classmethod
    def from_preview(cls, view, data, stock, info, point):
        key = home._identity(view)
        marker = None
        if data["goal"] == "home":
            marker = home.MarkerReview(key, view["tick"], point, home._point(*_at(view)))
            stock = None
        return cls(key, view["tick"], cls.steps(data), stock, info["looseLogs"], marker)

    def check(self, view, data, stock, point, recovery):
        if self.marker:
            self.marker.check(view, point)
        gathering = data and data["remaining"] and data["remaining"][0] in {"wood", "log"}
        if (not data or recovery or home._identity(view) != self.key or view["tick"] <= self.tick
                or self.plan != self.steps(data)
                or (not self.marker and self.supplies != stock)
                or (gathering and self.pickup != _loose_logs(view))):
            raise Fault("Your task changed. Open Actions to check the next step.")


def preview(view, goal_id="", *, reviews=None):
    """Read-only picture panel summary. Never perform work on load or refresh."""
    try:
        data, stock, point, recovery = _current(view, goal_id)
        if not data:
            return {}
        info = _describe(data, stock, view, point, recovery)
        if reviews is not None:
            reviews[goal_id] = Review.from_preview(view, data, stock, info, point)
        return info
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


def _supply_view(bridge, view, key, query):
    sample = bridge.read(query)
    if (home._identity(sample) != key or sample["tick"] <= view["tick"]
            or math.dist(_at(sample), _at(view)) > .08 or sample["items"] != view["items"]
            or sample["counts"] != view["counts"] or sample.get("survival") != view.get("survival")):
        raise Fault("Your position, world or supplies changed. Check your progress again.")
    return {**view, **sample}


def _wood_view(bridge, view, key, *, advice=False):
    """Prefer dropped logs. Check for trees when giving read-only advice."""
    if getattr(bridge, "has_signals", False) is not True:
        return view
    if "drops" not in view:
        view = _supply_view(bridge, view, key, "drops")
    if advice and not _loose_logs(view) and "trees" not in view:
        view = _supply_view(bridge, view, key, "trees")
    return view


def _dispatch(session, run_step, info, stock):
    step = info["nextId"]
    if step not in {"wood", "log"}:
        return run_step(_ACTIONS[step])
    session.harvest_limit = _missing_logs(info["id"], stock)
    try:
        if info["looseLogs"]:
            run_step("pick up the wood")
        elif session.plan_target:
            run_step("mine that tree")
        else:
            run_step(_ACTIONS[step])
    finally:
        del session.harvest_limit


def run(session, goal_id, mode, run_step, *, prerequisite=False):
    """Execute only on explicit request, rechecking the same save after every step."""
    if goal_id not in ("", *GOALS) or mode not in {"guide", "help", "do", "continue", "status", "preview"}:
        raise ValueError("Choose a goal and how much help you want.")
    if not session.bridge or not session.bridge.supports_survival:
        raise ValueError("Open the InputX single-player instance to use goals.")
    if session.inventory_open or session.table_open:
        raise ValueError("Close the menu before checking your task.")
    session.check()
    view = session.bridge.read("tables")
    key = home._identity(view)
    data, stock, point, recovery = _current(view, goal_id)
    review = getattr(session, "goal_review", None)
    if isinstance(review, Review) and not data:
        raise Fault("Your task changed. Open Actions to check the next step.")
    # A question can suggest a first step without changing what "Do it" owns.
    if not data and mode == "status" and view.get("survival") is True:
        data, stock, point, recovery = _current(view, "pickaxe")
        mode = "preview"
    if not data:
        message = "Choose a goal first. Try “make my first pickaxe”."
        session.report(message)
        return message

    if not recovery and data["remaining"] and data["remaining"][0] in {"wood", "log"}:
        view = _wood_view(session.bridge, view, key, advice=prerequisite or mode in {"guide", "status", "preview"})
        if (prerequisite and not isinstance(review, Review) and view.get("trees") == []
                and not _loose_logs(view)):
            from .tree_goal import scan
            session.progress("Looking for wood for the pickaxe", "Preparing")
            scan(session, session.bridge)
            view = _supply_view(session.bridge, view, key, "trees")
    if isinstance(review, Review):
        review.check(view, data, stock, point, recovery)
    session.check()
    # Do not let a status check acknowledge a changed plan for the user.
    if not recovery and mode != "preview" and not prerequisite:
        _save(key, data)
    limit = {"guide": 0, "status": 0, "preview": 0, "continue": 1, "help": 1, "do": 10}[mode]
    harvested = False
    for index in range(limit):
        if recovery or not data["remaining"]:
            break
        step = data["remaining"][0]
        if step == "marker" or step == "wood" and harvested:
            break  # Never overwrite home or start a second tree on one request.
        if step != "home" and view.get("survival") is not True:
            raise ValueError("Use a Survival world for this task.")
        _safe(view)
        info = _describe(data, stock, view, point, recovery)
        if info["blocked"]:
            break
        if index:
            session.state = session.check("next")
        session.marker = None
        # A reviewed first harvest owns exactly the trunk shown on the board.
        if index or not isinstance(review, Review) or step not in {"wood", "log"} or info["looseLogs"]:
            session.plan_target = None
        done = len(info["completed"])
        session.step_label = f"{done + 1}/{done + len(info['remaining'])} "
        session.progress("Gather wood from your chosen tree" if session.plan_target else info["next"], "Goal")
        session.check()
        _dispatch(session, run_step, info, stock)
        session.check()
        current = session.bridge.read("tables")
        if (home._identity(current) != key or current["tick"] <= view["tick"]
                or step == "home" and home.saved(key) != point
                or step != "home" and current.get("survival") is not True):
            raise Fault("The world or destination changed. Progress was not confirmed.")
        after = _Stock.read(current)
        if not _verified(step, stock, after, current, point, session.memory):
            raise Fault("I couldn't verify that step. Check your progress before continuing.")
        updated = _plan(key, data["goal"], data, current, after, point)
        problem = _recovery(data, updated)
        if problem:
            # Gathering can take us out of sight of the original table.
            # Keep its prerequisite saved so a resume won't cut extra wood.
            if step == "wood" and stock.placed and not (after.placed or after.tables):
                raise Fault("Wood collected. Move closer to your table to keep crafting.")
            raise Fault(problem)
        session.check()
        if not prerequisite:
            _save(key, updated)
        harvested |= step == "wood" and not info["looseLogs"]
        data, view, stock = updated, current, after
        if info["looseLogs"] and data["remaining"][:1] == ["wood"]:
            view = _wood_view(session.bridge, view, key)
    info = _describe(data, stock, view, point, recovery)
    if prerequisite and not info["done"]:
        if info["chooseTree"] and view.get("trees") == []:
            raise Fault("No trees in sight. Move closer to a tree or bring a pickaxe, then ask again.")
        raise Fault(f"I still need a pickaxe. {info['next']}")
    done = len(info["completed"])
    total = done + len(info["remaining"])
    message = f"{info['title']}   ·   {done}/{total}   ·   {info['next']}"
    if mode == "preview" and data["goal"] == "pickaxe":
        if info["done"]:
            message = "You already have a pickaxe."
        elif info["chooseTree"] and info["blocked"]:
            count = info["logsNeeded"]
            message = f"First pickaxe needs {count} more log{'s' if count != 1 else ''}. {info['next']}"
        else:
            message = f"First pickaxe   ·   {info['next']}"
    session.report(message)
    return message
