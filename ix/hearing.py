"""Combine whole spoken requests, never words spliced from separate decoders."""
from dataclasses import dataclass
import re

from .commands import DIRECTIONS, FOLLOW_UPS, LIVESTOCK, NUMBER_WORDS, everyday, parse, request_text
from .intent_match import task
from .speech import _UNSAFE_RETRY, _needs_break_confirmation, _veto


@dataclass(frozen=True)
class Heard:
    text: str = ""
    natural: bool = False
    verify: bool = False
    reason: str = ""


_UNCLEAR = Heard()
_CONFLICT = Heard(reason="I heard two different commands")
_NEGATIVE = Heard(reason="I heard a cancellation")
_CONFIRM = Heard(reason="Please repeat the action and target")
# Restrict independent recovery to complete commands with a local, bounded parser.
# A new transcription cannot authorize a block change, a recipe or a pursuit.
_RECOVERABLE = {
    "left", "right", "up", "down", "forward", "back", "strafe_left", "strafe_right",
    "jump", "inventory", "close", "status", "display", "select", "describe", "orient",
    "approach", "face", "find", "livestock", "home", "follow", "enter", "exit",
}
_SIDES = {"left", "right", "up", "down"}
_TARGETS = {"tree", "chest", "house", "door", "window", "block", "water", "table", "inventory",
            "home", "animal", "path", "diamond", "diamonds", "cobblestone", *LIVESTOCK}
_BAD_UNITS = {"negative", "minus", "zero", "hundred", "thousand", "minute", "minutes", "hours"}
_JOIN = {"and", "then"}
_QUOTES = {"say", "said", "saying", "maybe", "perhaps", "pretend", "quote", "repeat", "unless"}
_NUMERIC = re.compile(r"\b(?:\d+(?:\.\d+)?|[a-z]+)\b")
_CLAUSE = re.compile(r"\b(?:and then|and|then)\b")
_SETTINGS = re.compile(r"\b(?:voice focus|microphone|mic|my voice|hands free|assistant settings)\b")
_CHANGES = _UNSAFE_RETRY | {"bust", "smash", "destroy", "put", "grow", "mark", "save", "remember",
                            "build", "craft", "make", "timber", "wood", "logs", "cobblestone"}
_MATERIALS = {"tree", "wood", "logs", "timber", "block", "blocks", "dirt", "stone", "cobblestone",
              "diamond", "diamonds", "table", "sapling", "home", "pickaxe", "axe", "planks", "sticks",
              "torches", "iron", "gold", "grass", "sand"}
_INTENT = {"get", "bring", "fetch", "find", "look", "walk", "down", "deeper", "nearest", "closest"}
_WALK = {"walk", "move", "approach", "go", "travel", "navigate"}
_LOOK = {"look", "face", "aim", "point", "turn", "pan"}


def _command(text):
    try:
        return parse(text)
    except ValueError:
        return None


def _numbers(text):
    result = []
    for token in _NUMERIC.findall(text):
        if token in NUMBER_WORDS:
            value = NUMBER_WORDS[token]
            if result and value < 10 and result[-1] >= 20 and result[-1] % 10 == 0:
                result[-1] += value
            else:
                result.append(value)
        elif token[:1].isdigit():
            result.append(float(token))
    return result


def _conflict(first, second):
    # The constrained recognizer may use a different verb or miss filler.
    # Never choose between competing targets, directions, units or quantities.
    a, b = set(first.split()), set(second.split())
    if a & _BAD_UNITS or b & _BAD_UNITS:
        return True
    for group in (_SIDES, _TARGETS, {"open", "close"}, {"forward", "back"}):
        if a & group and b & group and not a & b & group:
            return True
    for units in ({"degree", "degrees"}, {"s", "secs", "seconds", "second"}):
        if a & units and not b & units:
            return True
    x, y = _numbers(first), _numbers(second)
    return bool(x and y and x != y)


def _bare(text):
    core = request_text(text)
    return core in DIRECTIONS and not re.match(r"^(?:(?:hey|okay|ok) )?luna ", text)


def _same_plan(first, second):
    from .plans import split_plan
    try:
        return [parse(p) for p in split_plan(first)] == [parse(p) for p in split_plan(second)]
    except ValueError:
        return False


def _corroborated(first, second, confidence):
    """Compare each clause before handing the complete request to Luna."""
    a, b = set(first.split()), set(second.split())
    words = a | b
    if not first or not second or _conflict(first, second):
        return False
    if words & {"animal", "kill", "attack", "mind", "or"}:
        return False
    if ((a & _WALK and not a & _LOOK and b & _LOOK and not b & _WALK)
            or (b & _WALK and not b & _LOOK and a & _LOOK and not a & _WALK)):
        return False
    initial, final = _command(first), _command(second)
    if initial and final and initial != final:
        return False
    x, y = task(first), task(second)
    if not words & _CHANGES and not (x or y):
        return True
    # A new verb or material from dictation alone must never change the world.
    # A directive about supplies, for example, is distinct from mining them.
    if confidence < .90 or "[unk]" in a or _numbers(first) != _numbers(second):
        return False
    if x or y:
        return x == y
    return (a & _CHANGES == b & _CHANGES and bool(b & _MATERIALS)
            and a & _MATERIALS == b & _MATERIALS
            and a & _INTENT == b & _INTENT)


def _natural(heard, spoken, confidence, direct):
    from .intents import candidate
    from .language import eligible
    if not (candidate(spoken) or eligible(spoken, speech=True)):
        return _UNCLEAR
    # "Mine and explore until I find diamonds" has a single end condition.
    # Both transcripts must agree on that complete goal and quantity.
    if task(spoken):
        return Heard(spoken, natural=True) if _corroborated(heard, spoken, confidence) else _CONFIRM
    first, final = _CLAUSE.split(heard), _CLAUSE.split(spoken)
    # A deliberate turn can still be useful when the small vocabulary
    # recognized no words. Never extend a known command into a longer one.
    if direct and not heard.replace("[unk]", "").strip():
        first = ["[unk]"] * len(final)
    if (len(first) != len(final) or len(final) > 5
            or not all(_corroborated(a.strip(), b.strip(), confidence) for a, b in zip(first, final))):
        return _CONFIRM
    return Heard(spoken, natural=True)


def choose(heard, local, spoken, *, direct=False, confidence=0., mining_match=False):
    """Choose an existing command, an eligible natural request or an explicit refusal.

    'heard' is the uncorrected streaming transcript. 'local' already passed the
    constrained word-confidence checks. 'spoken' is the independent full turn.
    """
    if local == "stop":
        return Heard("stop")
    if not spoken:
        return _UNCLEAR
    first, final = _command(heard), _command(spoken)
    if any(_SETTINGS.search(t) for t in (heard, spoken)):
        return Heard(reason="Change voice focus in Game details or with Super + F9")
    if final and final.action == "stop":
        return Heard("stop")
    if _veto(heard) or _veto(spoken):
        return _NEGATIVE
    a, b = set(heard.split()), set(spoken.split())
    if (a | b) & _QUOTES or _conflict(heard, spoken):
        return _CONFLICT
    # A missing table name must never turn into permission to break any block.
    if _needs_break_confirmation(heard) or _needs_break_confirmation(spoken):
        if local and _same_plan(heard, local) and _same_plan(local, spoken):
            return Heard(local)
        return _CONFIRM
    if not direct and _bare(spoken) and not local:
        return _UNCLEAR
    reference = request_text(spoken)
    if reference in FOLLOW_UPS:
        if first or (a | b) & (_UNSAFE_RETRY | _JOIN | _TARGETS):
            return _CONFLICT
        if local and FOLLOW_UPS.get(local) != FOLLOW_UPS[reference]:
            return _CONFLICT
        return Heard(reference)
    from .goals import match
    pending, requested = match(heard), match(spoken)
    if requested:
        if pending and pending != requested:
            return _CONFLICT
        if requested[1] in {"help", "continue", "do"} and (pending != requested or not local and confidence < .90):
            return _CONFIRM
        return Heard(spoken)
    if pending:
        return _CONFLICT
    if first and final and first != final:
        return _CONFLICT
    if local and _same_plan(local, spoken):
        return Heard(local)
    if (a | b) & _JOIN:
        return _natural(heard, spoken, confidence, direct)
    # A paraphrase can have a precise meaning without being one of the
    # short offline controls. Keep every word for the validated translator.
    if (not first or not final) and task(spoken):
        return _natural(heard, spoken, confidence, direct)
    if local and not final:
        # The unconstrained model sometimes emits an ordinary sound-alike
        # for game vocabulary. A clear, complete streaming command already
        # passed its own strict confidence checks. A new action word, extra
        # clause or different material is a veto, never a spelling fix.
        control = _command(local)
        extra = b - a
        if control and control.action in {"status", "display"} and b & a and not b & {
                "mine", "dig", "break", "walk", "jump", "turn", "open", "close"}:
            return Heard(local)
        if mining_match:
            # A second, narrower acoustic comparison must also have recognized
            # the same complete request. Never infer mining from dictation alone.
            if local == "mine" and spoken == "mile":
                return Heard(local)
            if direct and confidence >= .98 and local == "mine down" and spoken == "mine town":
                return Heard(local)
            if control and control.action == "break" and control.target == "block":
                if re.fullmatch(r"m(?:ine|ind) (?:that|the|this) (?:luck|lock)", spoken):
                    return Heard(local)
            if local.startswith("dig ") and re.fullmatch(r"(?:big|tick) (?:the )?dirt blocks?", spoken):
                return Heard(local)
        contrast = _UNSAFE_RETRY | {
            "find", "walk", "turn", "look", "jump", "sit", "take", "lay", "lie", "stand",
            "open", "close", "time", "my", "might", "why", "when", "where", "or", "dark",
            "stone", "iron", "sand", "wood", "grass", "bed", "lamp", "light", "lights",
        }
        if (not control or len(spoken.split()) > len(heard.split()) or extra & contrast
                or extra & _TARGETS or extra & _SIDES):
            return _CONFLICT
        if control.action == "mine" and "dig" in a and request_text(spoken) in {
                "big down", "tick down", "gig down", "big town"}:
            return Heard(local)
        if control.action == "plant" and ("tree" in b or spoken.startswith("plant")):
            return Heard(local)
        if control.action == "break" and control.target in {"dirt", "dirt_blocks"}:
            if "dirt" in b and a & b & {"mine", "dig", "break"} and "box" not in b:
                return Heard(local)
        if control.action in {"status", "display", "jump", "left", "right", "up", "down",
                               "forward", "back", "strafe_left", "strafe_right"}:
            return Heard(local)
        if control.action == "mine":
            return Heard(reason="Say “dig down” for a staircase")
        return _CONFIRM
    if (a | b) & _UNSAFE_RETRY:
        if not final and not first:
            request = _natural(heard, spoken, confidence, direct)
            if request.text:
                return request
        if (a | b) & {"down", "town"} and (a | b) & {"mine", "dig", "mind"}:
            return Heard(reason="Say “dig down” for a staircase")
        if "dirt" in a | b:
            return Heard(reason="Try “dig the dirt blocks” while facing dirt")
        if "mine" in a | b:
            return Heard(reason="Aim at a block and say “mine that block”")
        return _CONFIRM
    if final:
        if local or final.action not in _RECOVERABLE:
            return _CONFIRM
        if final.action == "select" and not _numbers(heard) and "slot" not in a:
            return _CONFIRM
        return Heard(everyday(request_text(spoken)))
    return _natural(heard, spoken, confidence, direct)
