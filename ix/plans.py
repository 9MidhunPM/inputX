"""Validate a whole instruction before any of its steps can run."""
import re

from .commands import Command, parse, request_text


_JOIN = re.compile(r"\b(?:and then|then|and)\b")
_REFERENCE = re.compile(r"(?:walk to|go to|move to|approach|look at|face|open|enter) it")
_MAX_STEPS = 5


def _resolve(phrase: str, previous: Command | None) -> str:
    # A pronoun refers only to the immediately preceding step of this request.
    if previous is None:
        return phrase
    if phrase == "close it" and previous.action == "inventory":
        return "close inventory"
    if (previous.action in {"find", "face", "approach"} and not previous.after
            and _REFERENCE.fullmatch(phrase)):
        return phrase.removesuffix("it") + "that " + previous.target
    return phrase


def _canonical(phrase: str, command: Command) -> str:
    if command.action == "select":
        return f"select slot {command.target}"
    if 0 < command.degrees <= 90:
        verb = "turn" if command.action in {"left", "right"} else "look"
        return f"{verb} {command.action} {command.degrees} degrees"
    if command.seconds:
        phrase = re.sub(r" [a-z]+(?= seconds?$)", f" {command.seconds:g}", phrase)
    return phrase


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
    if len(links) >= _MAX_STEPS:
        raise ValueError("Give up to five steps at a time")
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
        if previous and links[index - 1] == "and" and reference in {"open it", "look up"}:
            # The built-in door approach checks reach before opening. Keep
            # that check when the request also contains other steps.
            combined = f"{steps[-1]} and {reference}"
            try:
                joined = parse(combined)
            except ValueError:
                pass
            else:
                steps[-1] = combined
                previous = joined
                continue
        if reference.endswith(" it"):
            part = _resolve(reference, previous)
        command = parse(part)
        if command.action == "stop":
            raise ValueError("Stop cancels the entire sequence")
        if command.action in {"status", "describe"}:
            raise ValueError("Ask questions separately from player actions")
        if previous and (previous.action == "inventory") != (command.action == "close"):
            raise ValueError("Close inventory before continuing")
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
    for word in result["result"]:
        token, score = word["word"], word["conf"]
        if token in {"a", "the", "that", "to", "at"}:
            if score < .50:
                return ""
            continue
        # Vosk often divides confidence between "then" and "and", which
        # have the same meaning here. Keep action and target scores strict.
        minimum = .70 if token in {"then", "and"} else .85
        if token in {"break", "place", "block"}:
            minimum = .90
        if score < minimum:
            return ""
        scores.append(score)
    if not scores or sum(scores) / len(scores) < .90:
        return ""
    # Same extra preposition as the single-command Vosk decoder.
    if text.startswith("look at to "):
        text = text.replace("look at to ", "look at ", 1)
    try:
        steps = split_plan(text)
    except ValueError:
        return ""
    if len(steps) < 2:
        return ""
    plan = " then ".join(steps)
    return plan if len(plan) <= 180 else ""
