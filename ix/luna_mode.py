"""One launch of model-first interpretation. Only local code can send game input."""
from dataclasses import replace
import re

from . import game_tools, goals, language, plans
from .commands import Command, FOLLOW_UPS, LIVESTOCK, Unrecognized, parse, request_text
from .desktop import Cancelled
from .intent_match import more_pieces
from .luna import Perception


_RULES = """
Classify even a single word as a Minecraft control when clear. Left/right/up/down
alone mean camera turns. Use player_control for relative turns at any angle.
InputX binds the angle and tree species locally. A step or fractional duration
uses move with seconds 0. Use the exact whole seconds if specified.
Bare 'mine' means break_block under the crosshair. 'Mine down' means dig down,
not a numbered descent. 'Mine the dirt blocks' means mine_dirt_blocks.
'Collect wood', 'get some wood' and 'gather logs' mean start_goal wood do.
The controller checks for dropped logs and then a tree. For a specific tree use
gather_wood. For explicitly picking up drops use gather_wood loose_logs.
'Get ready to mine' is start_goal pickaxe do. 'Go home' is approach saved_home.
For 'guide me' use guide, 'help me' help, 'do it' do. Use task_progress for
progress or 'continue my task'. If there is no way to express the complete
request, clarify. Do not generate instructions or commands in free text."""
_WOOD = re.compile(r"(?:go (?:and )?)?(?:get|bring|gather|collect|fetch|grab|obtain)(?: me)? "
                   r"(?:(?:some|more|the) )?(?:wood|logs|timber)(?: for me)?")
_WOOD_GOAL = game_tools.Goal("wood", "do")


def _describe(selected):
    if isinstance(selected, game_tools.Goal):
        action = {"preview": "explain", "guide": "guide me through", "help": "help with",
                  "do": "do", "status": "check", "continue": "continue"}[selected.mode]
        objective = goals.GOALS.get(selected.objective, "current goal")
        return objective if selected.mode == "do" and selected.objective else f"{action} {objective.lower()}"
    if isinstance(selected, game_tools.Reference):
        return f"{selected.operation} previous target"
    if isinstance(selected, game_tools.Recipe):
        return "check recipe for " + selected.item.replace("_", " ")
    return " then ".join(selected)


def _mismatch(text, selected):
    # Both values are shown only in the local HUD. Tool labels are constructed
    # from checked choices, never the model's free text.
    return ValueError(f"“{text[:80]}” and Luna’s “{_describe(selected)[:90]}” differ. Nothing ran.")


def _bound(command):
    """Bind details outside the tool schema only to the exact control named."""
    if command.species:
        command = replace(command, species="")
    if 0 < command.degrees <= 90:
        command = replace(command, degrees=0)
    if command.seconds % 1:
        command = replace(command, seconds=.6 if command.action.startswith("strafe_") else 1)
    return command


def _expanded(commands):
    """Compare the same actions whether Luna grouped them or listed them."""
    for command in commands:
        if command.action == "approach" and command.after in {"open", "up"}:
            yield replace(command, after="")
            yield Command("up") if command.after == "up" else Command("use", target="door")
        elif command.action == "tools" and "," in command.target:
            for item in command.target.split(","):
                yield Command("craft" if item == "stick" else "tools", target=item)
        else:
            yield command


def _check_steps(text, selected):
    parts = plans.split_plan(text)
    expected = list(_expanded(_bound(parse(part)) for part in parts))
    if not isinstance(selected, list) or expected != list(_expanded(map(parse, selected))):
        raise _mismatch(text, selected)
    return parts


def _request(text, phrase, previous, goal, command):
    request = language.payload(text, previous=isinstance(previous, plans.LastTarget))
    request["instructions"] += _RULES
    if isinstance(previous, plans.LastCobble) and more_pieces(phrase):
        request["instructions"] += "\nA request for more of the previous resource refers to cobblestone."
    if (FOLLOW_UPS.get(phrase) in {"hit", "kill"} and isinstance(previous, plans.LastTarget)
            and previous.pin[0] in LIVESTOCK):
        request["instructions"] += "\nThe previous animal was a " + previous.pin[0] + "."
    if goal and goal[0] == "" and goal[1] in {"guide", "help", "do"}:
        request["tools"].append(game_tools.current_goal())
    if (command and command.action == "display") or (not language.read_only_question(text) and not goal):
        request["tools"] = list(game_tools.explicit_controls(request["tools"]))
    return request


def decide(session, image, text):
    """A familiar command is a constraint on Luna's choice, never a fallback."""
    previous = plans.take_reference(session)
    try:
        direct = parse(text)
    except ValueError:
        direct = None
    if direct and direct.action == "stop":
        session.guard.rpc(session.state.epoch, "stop")
        raise Cancelled("Stopped")
    goal = goals.match(text)
    # A complete, exact command can include a normally filtered word such as
    # 'say' in 'what can I say?'. Never forward arbitrary private text.
    if not text.isprintable() or not language.eligible(text) and not (direct or goal):
        raise ValueError("Please give a single clear Minecraft request.")
    phrase = request_text(" ".join(text.casefold().split()).rstrip(".?!"))
    request = _request(text, phrase, previous, goal, direct)
    selected = language.select_tool(session, image, request)
    if session.inventory_open or session.table_open:
        if not isinstance(selected, list):
            raise ValueError("Close the open menu before starting a task.")
        first = parse(selected[0]).action
        if session.inventory_open and first not in {"close", "display"}:
            raise ValueError("Close the inventory first.")
        if session.table_open and first not in {"close_table", "craft", "tools", "display"}:
            raise ValueError("Close the crafting table first.")
    if goal:
        if selected != game_tools.Goal(*goal) or session.verify_destination is True:
            raise _mismatch(text, selected)
        return selected
    # A resource request leaves its source open. Use the existing goal's
    # live drop and tree checks, even if the model used the harvesting tool.
    # Never broaden an explicitly named tree, species, axe or pickup.
    if session.verify_destination is not True:
        if (_WOOD.fullmatch(phrase) and language.goal_authority(text) == _WOOD_GOAL
                and (selected == _WOOD_GOAL or selected in (
                    ["mine that tree"], ["mine the nearest tree"], ["pick up the wood"]))):
            return _WOOD_GOAL
        if direct == Command("home") and selected == game_tools.Goal("home", "do"):
            return [text]
    # A request to make a pickaxe without naming its material can mean
    # obtaining the tool from scratch. Keep named recipes exact.
    if (phrase in {"make a pickaxe", "craft a pickaxe", "make a pick axe", "craft a pick axe"}
            and selected == game_tools.Goal("pickaxe", "do") and session.verify_destination is not True):
        return language.validate_tool(session, text, previous, selected)
    verb = FOLLOW_UPS.get(phrase)
    if verb in {"look at", "walk to", "find"}:
        operation = {"look at": "face", "walk to": "approach", "find": "find"}[verb]
        if selected != game_tools.Reference(operation):
            raise _mismatch(text, selected)
        return [plans.resolve_reference(session, text, previous)]
    if verb:
        if (not isinstance(previous, plans.LastTarget) or previous.pin[0] not in LIVESTOCK
                or selected != [f"{verb} that {previous.pin[0]}"]):
            raise _mismatch(text, selected)
    resolved = plans.resolve_reference(session, text, previous)
    try:
        parts = _check_steps(resolved, selected)
    except Unrecognized:
        if isinstance(selected, list) and any(step not in game_tools.COMMANDS for step in selected):
            raise _mismatch(text, selected) from None
        parts = language.validate_tool(session, text, previous, selected)
    if session.verify_destination is True:
        if not isinstance(parts, list) or len(parts) != 1:
            raise ValueError("Please repeat the destination")
        cmd = parse(parts[0])
        if cmd.action != "approach" or cmd.after:
            raise ValueError("Please repeat the destination")
        session.progress("Checking the " + cmd.target + " ahead", "Luna")
        Perception(session).confirm_centered(image, cmd.target)
    return parts
