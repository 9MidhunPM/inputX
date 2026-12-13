"""Closed Responses tools. Only locally constructed actions can leave this module."""
from dataclasses import dataclass
import json
import math

from .commands import LIVESTOCK, parse


@dataclass(frozen=True)
class Goal:
    objective: str
    mode: str


@dataclass(frozen=True)
class Recipe:
    item: str


@dataclass(frozen=True)
class Reference:
    operation: str


# Each option has a stable API identifier and a local parser spelling. Never
# feed the player's text or a generated string back into the command parser.
_READ = {
    "health_food_armor": "check my status", "held_item": "what am i holding",
    "ahead": "what is ahead", "nearby_creatures": "what is nearby",
    "crosshair": "what is that block", "scene": "what am i looking at",
    "time_weather": "what time is it", "direction": "which way am i facing",
    "supplies": "check my supplies", "exposed_diamonds": "find diamonds",
    **{item.replace(" ", "_"): f"how many {item} do i have"
       for item in ("logs", "planks", "sticks", "torches", "free slots", "cobblestone")},
}
_TARGETS = {
    **{name: f"that {name}" for name in ("tree", "house", "door", "chest", *LIVESTOCK)},
    **{f"nearest_{name}": f"the nearest {name}" for name in ("tree", *LIVESTOCK)},
}
_RECIPES = {
    "planks": "craft planks", "stick": "craft sticks", "torch": "craft torches",
    "crafting_table": "craft a crafting table", "wooden_pickaxe": "craft a wooden pickaxe",
    "stone_pickaxe": "craft a stone pickaxe", "iron_pickaxe": "craft an iron pickaxe",
    "wooden_axe": "craft a wooden axe", "stone_axe": "craft a stone axe",
}
_MOVES = {"forward": "walk forward", "back": "move backwards",
          "left": "strafe left", "right": "strafe right"}
_CHOICES = {
    "inspect": ("Read a live status or count. Food means health_food_armor. No movement.", _READ),
    "find": ("Report a location without turning or walking.",
             {k: f"find {v}" for k, v in dict(_TARGETS, water="the water").items()}),
    "face": ("Turn toward a target without walking.",
             {k: f"look at {v}" for k, v in dict(_TARGETS, water="the water", block="that block").items()}),
    "approach": ("Walk near a destination and stop. ground means the spot under the crosshair.",
                 {**{k: f"walk to {v}" for k, v in dict(_TARGETS, block="that block").items()},
                  "ground": "walk there", "saved_home": "go home", "surface": "get back to the surface"}),
    "travel": ("Traverse a doorway, building or path only when requested.",
               {"open_door_after_walking": "walk to the door and open it", "enter_house": "enter the house",
                "leave_house": "leave the house", "follow_path": "follow the path"}),
    "player_control": ("Jump or adjust the camera. Use move for walking and sidesteps.",
                       {"jump": "jump", "turn_around": "turn around", "left": "turn left",
                        "right": "turn right", "up": "look up", "down": "look down",
                        "level": "look straight ahead"}),
    "inventory": ("Open or close inventory, select a hotbar slot, or equip a sapling.",
                  {"open": "open inventory", "close": "close inventory", "sapling": "equip a sapling",
                   **{f"slot_{i}": f"select slot {i}" for i in range(1, 10)}}),
    "craft": ("Make a recipe using existing supplies. For a pickaxe from scratch use start_goal.", _RECIPES),
    "interact": ("Interact with one named block, plant a sapling or save home explicitly.",
                 {"break_block": "break that block", "break_table": "break the crafting table",
                  "mine_dirt": "mine the dirt", "mine_dirt_blocks": "mine the dirt blocks",
                  "place_block": "place a block", "place_table": "place the crafting table",
                  "open_table": "open the crafting table", "close_table": "close the crafting table",
                  "open_door": "open the door", "plant": "plant a tree", "save_home": "mark home"}),
    "gather_wood": ("Harvest one tree or pick up loose logs. Axe only if explicitly requested.",
                    {"tree": "mine that tree", "nearest_tree": "mine the nearest tree",
                     "tree_with_axe": "mine that tree with my axe",
                     "nearest_tree_with_axe": "mine the nearest tree with my axe",
                     "loose_logs": "pick up the wood"}),
    "dig": ("Descend by staircase. Use down_1 to down_4 for an exact number of levels. "
            "Resume only a known excavation.",
            {"down": "mine a staircase down", "deeper": "keep digging down", "resume": "continue digging",
             **{f"down_{n}": f"mine down {n} steps" for n in range(1, 5)}}),
    "animal_interaction": ("Explicit hit once or kill for one named farm animal only.",
                           {f"{op}_{k}": f"{op} {v}" for k, v in _TARGETS.items()
                            if k.removeprefix("nearest_") in LIVESTOCK for op in ("hit", "kill")}),
}


def _move(direction, seconds):
    return _MOVES[direction] + (f" for {seconds} seconds" if seconds else "")


def _gather(resource, count, scope):
    if resource == "diamonds":
        if count > 8:
            raise ValueError
        return ("get " if scope == "additional" else "dig until i have ") + f"{count} diamonds"
    return f"collect {count} " + ("more " if scope == "additional" else "") + "cobblestone"


_ACTIONS = (
    *(s for _, options in _CHOICES.values() for s in options.values()),
    *(_move(d, n) for d in _MOVES for n in range(11)),
    *(_gather(item, n, scope) for item, limit in (("diamonds", 8), ("cobblestone", 16))
      for n in range(1, limit + 1) for scope in ("additional", "total")),
)
COMMANDS = {s: parse(s) for s in _ACTIONS}
_SEQUENCE = [s for s, cmd in COMMANDS.items()
             if cmd.action not in {"animal", "diamonds", "ore_view", "status", "describe"}]


def _enum(values):
    return {"type": "string", "enum": list(values)}


def _tool(name, description, **fields):
    fields["confidence"] = {"type": "number", "minimum": 0, "maximum": 1}
    return {"type": "function", "name": name, "strict": True, "description": description,
            "parameters": {"type": "object", "properties": fields, "required": list(fields),
                           "additionalProperties": False}}


_OBJECTIVES = _enum(["pickaxe", "survival", "wood", "home"])
TOOLS = [
    *(_tool(name, desc, choice=_enum(options)) for name, (desc, options) in _CHOICES.items()),
    _tool("move", "Walk in one direction. seconds 0 means default, otherwise use the exact duration.",
          direction=_enum(_MOVES), seconds={"type": "integer", "minimum": 0, "maximum": 10}),
    _tool("collect_resource", "Acquire diamonds (1-8) or cobblestone (1-16) with pickup verification.",
          resource=_enum(["diamonds", "cobblestone"]), count={"type": "integer", "minimum": 1, "maximum": 16},
          scope=_enum(["additional", "total"])),
    _tool("check_recipe", "Read whether inventory and workbench allow crafting now. Never crafts.",
          item=_enum(_RECIPES)),
    _tool("preview_goal", "Give directions or advice for a supported goal using the current inventory and "
          "world. Show the next step without moving or changing the player's saved task.", objective=_OBJECTIVES),
    _tool("start_goal", "Use live inventory to plan prerequisites. Pickaxe means obtaining the first "
          "wooden pickaxe, survival means preparing planks, sticks and a table. "
          "Guide saves a goal without moving, help does one step, do runs the goal.",
          objective=_OBJECTIVES, mode=_enum(["guide", "help", "do"])),
    _tool("task_progress", "Read current objective and next step or explicitly resume the saved task.",
          mode=_enum(["status", "continue"])),
    _tool("previous_target", "Refer to 'it' or 'that same one' from the previous request. "
          "The game checks the exact tree or creature.", operation=_enum(["find", "face", "approach"])),
    _tool("sequence", "Only for 2-5 distinct explicit actions in order, never for prerequisites.",
          steps={"type": "array", "items": _enum(_SEQUENCE), "minItems": 2, "maxItems": 5}),
    _tool("clarify", "Ask a short question or explain a limitation. Does nothing.",
          reason=_enum(["clarify", "unrelated", "unsupported"]), message={"type": "string"}),
]
_FIELDS = {t["name"]: t["parameters"]["properties"] for t in TOOLS}
_READ_ONLY = {"inspect", "find", "clarify", "check_recipe", "previous_target", "task_progress", "preview_goal"}


def available(*, previous, question, guide):
    """Keep the read-only menu small and never modify a shared schema."""
    allowed = {"previous_target": ("operation", ["find"]), "task_progress": ("mode", ["status"])}
    if guide and not question:
        allowed["start_goal"] = ("mode", ["guide"])
    for tool in TOOLS:
        name = tool["name"]
        if name == "previous_target" and not previous:
            continue
        if question or guide:
            if name not in _READ_ONLY and name not in allowed:
                continue
            if name in allowed:
                key, values = allowed[name]
                fields = dict(_FIELDS[name], **{key: _enum(values)})
                yield dict(tool, parameters=dict(tool["parameters"], properties=fields))
                continue
        yield tool


# Additional controls in the explicit Luna test. These static choices are only
# available for exact requests. The normal translation menu stays unchanged.
EXPLICIT = (
    "look straight up", "look straight down", "scan for trees", "walk to that tree and look up",
    "walk to the nearest tree and look up", "make sticks and a pickaxe", "make a stone pickaxe and axe",
    "kill that animal", "show details", "hide details", "show commands", "full bright on",
    "full bright off", "voice focus on", "voice focus off",
)


def explicit_controls(tools):
    for tool in tools:
        if tool["name"] == "sequence":
            extra = [step for step in EXPLICIT if parse(step).action not in {"display", "animal"}]
            tool = _tool("sequence", tool["description"], steps={
                **_FIELDS["sequence"]["steps"], "items": _enum([*_SEQUENCE, *extra])})
        yield tool
    yield _tool("explicit_control", "Use these specific controls only when explicitly requested.",
                choice=_enum(EXPLICIT))


def current_goal():
    return _tool("current_goal", "Apply an assistance level to the already saved goal with no named objective.",
                 mode=_enum(["guide", "help", "do"]))


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError
    return result


def _check(value, spec):
    kind = spec["type"]
    if kind == "string":
        if not isinstance(value, str) or "enum" in spec and value not in spec["enum"]:
            raise ValueError
    elif kind == "array":
        if not isinstance(value, list) or not spec["minItems"] <= len(value) <= spec["maxItems"]:
            raise ValueError
        for item in value:
            _check(item, spec["items"])
    elif (type(value) not in (int, float) or kind == "integer" and type(value) is not int
          or not math.isfinite(value) or not spec["minimum"] <= value <= spec["maximum"]):
        raise ValueError


def decode(data, tools=TOOLS):
    """Require exactly one completed tool call, including on malformed server responses."""
    try:
        if data["status"] != "completed":
            raise ValueError
        call, = [part for part in data["output"] if part["type"] != "reasoning"]
        if call["type"] != "function_call" or call["status"] != "completed":
            raise ValueError
        name = call["name"]
        fields = next(tool["parameters"]["properties"] for tool in tools if tool["name"] == name)
        args = json.loads(call["arguments"], object_pairs_hook=_unique)
        if not isinstance(args, dict) or args.keys() != fields.keys():
            raise ValueError
        for field, schema in fields.items():
            _check(args[field], schema)
        score = args.pop("confidence")
        if name in _CHOICES:
            result = [_CHOICES[name][1][args["choice"]]]
        elif name == "explicit_control":
            result = [args["choice"]]
        elif name == "current_goal":
            result = Goal("", args["mode"])
        elif name == "move":
            result = [_move(**args)]
        elif name == "collect_resource":
            result = [_gather(**args)]
        elif name == "check_recipe":
            result = Recipe(**args)
        elif name == "start_goal":
            result = Goal(**args)
        elif name == "preview_goal":
            result = Goal(args["objective"], "preview")
        elif name == "task_progress":
            result = Goal("", args["mode"])
        elif name == "previous_target":
            result = Reference(**args)
        elif name == "sequence":
            result = args["steps"]
        elif name != "clarify":
            raise ValueError
    except (TypeError, KeyError, ValueError, OverflowError, RecursionError, StopIteration) as exc:
        raise ValueError("Luna returned an incomplete tool call. Please try again.") from exc
    print(f"Luna • {name} • confidence {score:.2f}", flush=True)
    if name == "clarify":
        message = " ".join(args["message"].split())[:150]
        if not message or args["reason"] == "unrelated":
            message = "I didn't hear a Minecraft request. Please try again."
        raise ValueError(message)
    if score < .86:
        raise ValueError("I'm unsure what you meant. Please name the action and target.")
    return result
