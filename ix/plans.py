"""Validate a whole instruction before any of its steps can run."""
import re

from .commands import Command, LIVESTOCK, parse, request_text


_JOIN = re.compile(r"\b(?:and then|then|and)\b")
_REFERENCE = re.compile(r"(?:walk to|go to|move to|approach|look at|face|open|enter) it")
_MAX_STEPS = 5


def _resolve(phrase: str, previous: Command | None) -> str:
    # A pronoun refers only to the immediately preceding step of this request.
    if previous is None:
        return phrase
    if phrase == "close it" and previous.action == "inventory":
        return "close inventory"
    if phrase == "place it" and previous.action == "craft" and previous.target == "crafting_table":
        return "place the crafting table"
    if phrase == "open it" and previous.action == "place_table":
        return "open the crafting table"
    if phrase == "close it" and previous.action == "open_table":
        return "close the crafting table"
    if phrase == "pick it up" and previous.action == "harvest":
        return "pick up the wood"
    if previous.target == "tree" and previous.action in {"find", "face", "approach"}:
        noun = ("that " + previous.species.replace("_", " ") + " tree"
                if previous.species else "that tree")
        if re.fullmatch(r"(?:mine|chop|cut|harvest|break) it(?: down)?(?: (?:with|using) (?:my|an?|the) axe)?",
                        phrase):
            return phrase.replace(" it", " " + noun, 1)
        if _REFERENCE.fullmatch(phrase):
            return phrase.removesuffix("it") + noun
    if previous.action == "livestock" and _REFERENCE.fullmatch(phrase):
        return phrase.removesuffix("it") + "that " + previous.target
    if (previous.action in {"find", "face", "approach"} and not previous.after
            and _REFERENCE.fullmatch(phrase)):
        noun = "block" if previous.target == "pointed" else previous.target
        return phrase.removesuffix("it") + "that " + noun
    return phrase


def _canonical(phrase: str, command: Command) -> str:
    if command.action == "select":
        return f"select slot {command.target}"
    if command.action == "quarry":
        return f"collect {command.target} cobblestone"
    if 0 < command.degrees <= 90:
        verb = "turn" if command.action in {"left", "right"} else "look"
        return f"{verb} {command.action} {command.degrees} degrees"
    if command.seconds:
        phrase = re.sub(r" [a-z]+(?= seconds?$)", f" {command.seconds:g}", phrase)
    return phrase


def _group_recipes(parts, links):
    """Keep a combined workbench recipe together when surrounded by other steps."""
    i = 0
    while i < len(parts):
        for size in (3, 2):
            if i + size > len(parts) or "axe" not in parts[i + size - 1]:
                continue
            recipe = parts[i].strip() + "".join(
                " " + links[j] + " " + parts[j+1].strip() for j in range(i, i+size-1))
            try:
                if parse(recipe).action != "tools":
                    continue
            except ValueError:
                continue
            parts[i:i+size] = [recipe]
            del links[i:i+size-1]
            break
        i += 1


def split_plan(text: str) -> list[str]:
    """Return all local steps, raising ValueError if any step is unsafe or unknown.

    Unchained requests go unchanged to the regular interpreter, which also
    handles longer navigation descriptions and the built-in door/tree actions.
    """
    if not isinstance(text, str) or len(text) > 180:
        raise ValueError("Use at most 180 characters")
    phrase = " ".join(text.casefold().split()).rstrip(".?!")
    links = _JOIN.findall(phrase)
    if not links:
        return [text]
    try:
        parse(phrase)
    except ValueError:
        pass
    else:
        return [text]
    # "Turn and face" is a single navigation verb in the longer interpreter.
    if links == ["and"] and re.match(r"turn and (?:face|look) ", request_text(phrase)):
        return [text]

    parts = _JOIN.split(phrase)
    _group_recipes(parts, links)
    if len(parts) > _MAX_STEPS:
        raise ValueError("Give up to five steps at a time")
    steps = []
    previous = None
    for index, part in enumerate(parts):
        # Only remove punctuation next to a connector. Never salvage a known
        # command from an unknown clause, even if the earlier steps are valid.
        part = part.strip()
        if index:
            part = part.removeprefix(",").strip()
        if index + 1 < len(parts):
            part = part.removesuffix(",").strip()
        reference = request_text(part)
        if previous and ((links[index - 1] == "and" and reference in {"open it", "look up"})
                         or previous.action == "open_table" and "axe" in reference):
            # The built-in door approach checks reach before opening. Keep
            # that check when the request also contains other steps. After
            # resolving "open it", also group a recognized table recipe so
            # materials are checked before opening the table.
            combined = f"{steps[-1]} {links[index-1]} {reference}"
            try:
                joined = parse(combined)
            except ValueError:
                pass
            else:
                steps[-1] = combined
                previous = joined
                continue
        if "it" in reference.split():
            part = _resolve(reference, previous)
        command = parse(part)
        if (previous and command.species and previous.species
                and previous.species != command.species):
            raise ValueError("Choose one kind of tree per sequence.")
        if command.action == "animal":
            raise ValueError("Animal commands must be given separately")
        if command.action == "stop":
            raise ValueError("Stop cancels the entire sequence")
        if command.action in {"status", "describe"}:
            raise ValueError("Ask questions separately from player actions")
        if previous and (previous.action == "inventory") != (command.action == "close"):
            raise ValueError("Close inventory before continuing")
        if previous and previous.action == "open_table":
            if not (command.action in {"tools", "close_table"} or
                    command.action == "craft" and command.target in {"stick", "planks"}):
                raise ValueError("Close the crafting table before continuing")
        elif previous and command.action == "close_table":
            raise ValueError("The crafting table is not open")
        steps.append(_canonical(request_text(part), command))
        previous = command
    return steps


def accepted_sequence(result: dict) -> str:
    """Accept a complete local speech result, never a partial transcription."""
    from .speech import _valid_words, _veto

    if not _valid_words(result):
        return ""
    text = result["text"]
    if _veto(text) or not _JOIN.search(text) or not re.fullmatch(r"[a-z]+(?: [a-z]+)*", text):
        return ""
    # A quiet noun or connector must not be hidden by a long high-scoring
    # sentence. The short articles and prepositions carry less information.
    scores = []
    strict, weakest = False, 1.
    for word in result["result"]:
        token, score = word["word"], word["conf"]
        if token in {"a", "the", "that", "to", "at"}:
            if score < .50:
                return ""
            continue
        # Vosk often divides confidence between "then" and "and", which
        # have the same meaning here. Keep action and target scores strict.
        if token in {"then", "and"}:
            if score < .70:
                return ""
            strict, weakest = False, 1.
        else:
            # A species can be the last word. Check the preceding verb and
            # the entire clause against the same threshold as a single action.
            weakest = min(weakest, score)
            if token in LIVESTOCK or token in {
                    "break", "place", "block", "mine", "dig", "harvest", "chop", "collect", "gather",
                    "cut", "remove", "fell", "wood", "logs"}:
                strict = True
            if weakest < (.90 if strict else .85):
                return ""
        scores.append(score)
    if not scores or sum(scores) / len(scores) < .90:
        return ""
    # Same extra preposition as the single-command Vosk decoder.
    if text.startswith("look at to "):
        text = text.replace("look at to ", "look at ", 1)
    # The decoder can hear "and then" as "and and" inside the same
    # sticks-and-pickaxe recipe supported by the single-command decoder.
    text = text.replace("make some sticks and and a pickaxe", "make some sticks and then a pickaxe")
    try:
        steps = split_plan(text)
    except ValueError:
        return ""
    if len(steps) < 2:
        return ""
    plan = " then ".join(steps)
    return plan if len(plan) <= 180 else ""
