"""Combine whole spoken requests, never words spliced from separate decoders."""
from dataclasses import dataclass
import re

from .commands import (DIRECTIONS, FOLLOW_UPS, LIVESTOCK, NUMBER_WORDS, animal_intent,
                       everyday, parse, request_text)
from .intent_match import more_pieces, task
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
              "torches", "iron", "gold", "grass", "sand", "cobble", "timber", "workbench"}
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


def for_luna(result, heard, spoken, *, held):
    """Keep complete dictation when it agrees, including polite wording.

    A deliberately held clip can contain a new phrase outside the hands-free
    vocabulary. Never reinterpret a refusal, conflicting control or background
    conversation as a request. Block changes still need the ordinary checks.
    """
    from .language import eligible, goal_authority
    from .goals import match
    from .speech import REJECT

    if not spoken or result.verify or result.reason or result.text == "stop":
        return result
    if result.text:
        if (spoken != result.text and eligible(spoken) and _same_plan(spoken, result.text)
                and match(spoken) == match(result.text)):
            return Heard(spoken, natural=result.natural)
        return result
    if (not held or not eligible(spoken) or _veto(heard) or _conflict(heard, spoken)
            or re.fullmatch(r"(?:get|gather|collect|bring|fetch) (?:words?|world|wool)|go (?:oh|foam|phone)", spoken)
            or spoken in REJECT or heard in REJECT or spoken in {"mile", "miles"}):
        return result
    words = set((heard + " " + spoken).split())
    if (words & (_CHANGES | _QUOTES | _JOIN | {"attack", "slay", "hit", "kill", "or"})
            or _SETTINGS.search(spoken) or _command(heard) or _command(spoken)
            or goal_authority(spoken) or match(spoken)):
        return result
    return Heard(spoken, natural=True)


def cobble_spelling(text):
    """Normalize only the resource noun in a full local recognition result."""
    return re.sub(r"\b(?:carblestone|carbelstone|cobbleston|cobble stone)\b", "cobblestone", text)


def resource_recheck(heard, local, spoken, confidence, mining_match):
    """Allow one more full local reading only for a specific acoustic disagreement."""
    if (not local or type(confidence) not in (int, float) or not .95 <= confidence <= 1
            or _veto(heard) or _veto(spoken)
            or request_text(heard) != local or _numbers(heard) != _numbers(spoken)):
        return None
    second = request_text(spoken)
    # "Word" can trigger a fresh acoustic check. Never reinterpret wool.
    if local == "collect wood" and second == "collect word":
        return .97
    if local == "get ready to mine" and second == "get ready to mile":
        return 1.08
    if local == "mine" and second in {"my", "miles"} and mining_match:
        return 1.08
    if local == "mine the dirt blocks" and second == "mind the dirt locks" and mining_match:
        return 1.08
    if local == "mine down" and second == "mine town" and mining_match:
        return .97
    if local == "mine down here" and second == "mine town care":
        return .97
    # A counted descent must keep the exact direction, number and unit.
    # A sound-alike authorizes a second full decode, never a command.
    if (local.startswith(("mine ", "dig ")) and (step := _command(local))
            and step.action == "mine" and step.target in {"1", "2", "3", "4"}):
        if local.startswith("dig ") and second == "big " + local[4:]:
            return 1.08
        if local.startswith("mine ") and second == "mind " + local[5:]:
            return .97
    if "cobble" in local and (command := _command(local)) and command.action == "quarry":
        if local != second and (local == cobble_spelling(second)
                                or local == re.sub(r"\bcobblestoned\b", "cobblestone", second)):
            return .97
    return None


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
    from .language import eligible, goal_authority, read_only_question
    if not (candidate(spoken) or eligible(spoken, speech=True)):
        return _UNCLEAR
    # "Can we make..." asks about supplies. A low score on a filler word
    # shouldn't suppress it. The same predicate restricts the offered tools.
    if (read_only_question(spoken) and not _command(heard) and not _command(spoken)
            and not task(spoken) and not candidate(spoken)
            and heard.split()[:1] == spoken.split()[:1] and not _CLAUSE.search(heard + " " + spoken)
            and set(heard.split()) & set(spoken.split()) & _MATERIALS):
        return Heard(spoken, natural=True)
    # A goal can include several block changes. Both local readings must
    # agree on the outcome and assistance level before Luna can select it.
    goal = goal_authority(spoken)
    if goal and goal.mode != "guide" and (
            confidence < .90 or "[unk]" in heard or goal_authority(heard) != goal):
        return _CONFIRM
    if goal and goal.mode != "guide" and heard == spoken:
        return Heard(spoken, natural=True)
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


def retry_natural(heard, spoken):
    """Permit an independent full reading of a missed goal or target reference."""
    from .language import eligible, goal_authority
    if (not heard or not spoken or _veto(heard) or _veto(spoken) or _command(heard) or _command(spoken)
            or not eligible(spoken, speech=True) or _conflict(heard, spoken)):
        return False
    a, b = set(heard.split()), set(spoken.split())
    # The short grammar lacks "same". Only retry that one internal word,
    # never an introductory "say", a negation, or an interaction.
    if (spoken.endswith(" that same one") and heard.endswith(" that say one")
            and heard.split()[:-2] == spoken.split()[:-2] and b & (_WALK | _LOOK | {"get", "take", "bring"})
            and not b & (_QUOTES | _JOIN | _CHANGES)):
        return True
    if (len(a & b) < 4 or (a | b) & (_QUOTES | _JOIN | {"[unk]", "mind", "kill", "hit", "attack"})
            or _numbers(heard) != _numbers(spoken) or a & _CHANGES != b & _CHANGES
            or a & {"help", "guide", "assist"} != b & {"help", "guide", "assist"}):
        return False
    goal = goal_authority(spoken)
    return bool(goal and goal.objective in {"pickaxe", "survival"} and
                goal_authority(heard) in (None, goal) and not task(heard))


def _steps(text):
    # "sticks and and a pickaxe" is one connector heard twice, not an empty step.
    return sum(1 for part in _CLAUSE.split(text) if part.strip())


def _agreed(heard, local, spoken, direct, confidence, *, alone=False):
    """Accept sound-alike words when both recognizers point to the same request.

    Parakeet often writes an ordinary word that sounds like a game word
    ("collect word", "mind that lock"). Every word must be accounted for and
    action words must sound the same. A world change needs both readings.
    With alone=True, Parakeet's reading may correct a camera, movement or
    status request that nothing else could use.
    """
    from .speech import REJECT
    from .understand import AGREE, SPOKEN, changes_world, closest, compare, heard_clearly, meaning
    # The grammar recognized one of its known non-commands ("this is mine"),
    # or the readings differ in the number of steps or in any quantity.
    grammar = heard.replace("[unk]", "").strip()
    if (_bare(heard) or _bare(spoken) or heard.strip() in REJECT or grammar and (
            _steps(heard) != _steps(spoken) or _numbers(heard) != _numbers(spoken))):
        return None
    said = closest(spoken, spoken=True)
    if alone:
        if (direct and said and not changes_world(said.sense) and said.score >= SPOKEN
                and said.margin >= .1 and heard_clearly(said, said.sense)):
            return Heard(said.phrase)
        return None
    if local:
        target = meaning(local)
        if target is None:
            return None
        match = said if said and said.sense == target and said.score >= AGREE else None
        if not match and (not said or said.sense == target or said.score < SPOKEN):
            match = compare(spoken, local)
            if match and match.score < .6:
                match = None
        if not heard_clearly(match, target):
            return None
        return Heard(local)
    if not said or said.score < AGREE:
        return None
    vote = closest(heard, spoken=True) if heard.replace("[unk]", "").strip() else None
    if vote and vote.score >= AGREE:
        # Both readings may contain a sound-alike, never a different action word.
        if (vote.sense != said.sense or not heard_clearly(said, said.sense)
                or not heard_clearly(vote, said.sense) or (changes_world(said.sense) and confidence < .5)):
            return None
        return Heard(said.phrase)
    return None


def choose(heard, local, spoken, *, direct=False, confidence=0., mining_match=False, fuzzy=True):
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
    # Follow-ups refer to a previous selection. Preserve the full reading
    # and check the requested action below before reusing that target.
    references = [FOLLOW_UPS.get(request_text(t)) for t in (heard, spoken, local)]
    fuzzy = fuzzy and not any(references)
    # Sound-alike words ("collect word", "mind that lock") count as agreement
    # when both readings point to the same request. See _agreed for the limits.
    agreed = _agreed(heard, local, spoken, direct, confidence) if fuzzy else None
    if agreed:
        return agreed
    # A weak last syllable of a count question can sound like "my".
    # Both transcripts must still be questions about the same material.
    if (not local and request_text(heard) in {"how much cobblestone do my", "how much cobblestone do i have"}
            and cobble_spelling(request_text(spoken)) == "how much cobblestone do i have"):
        return Heard("how much cobblestone do i have")
    if (any(cmd and cmd.action in {"quarry", "mine"} for cmd in (first, final))
            and _numbers(heard) != _numbers(spoken)):
        return _CONFIRM
    quantities = [more_pieces(request_text(t)) for t in (heard, local, spoken)]
    if any(quantities):
        if quantities[0] == quantities[1] == quantities[2] and _numbers(heard) == _numbers(spoken):
            return Heard(local)
        return _CONFIRM
    # A pursuit, single hit or camera sweep needs both complete readings.
    # Never turn a passive query into a scan or a weak hit into a pursuit.
    if any(command and command.action in {"animal", "scan_trees"} for command in (first, final)):
        if local and first == final == _command(local):
            return Heard(local)
        return _CONFIRM
    if any(ref in {"kill", "hit"} for ref in references):
        if references[0] == references[1] == references[2]:
            return Heard(local)
        return _CONFIRM
    if (a | b).intersection(LIVESTOCK):
        # Only unfamiliar phrasing can reach the translator. Both full
        # turns must independently specify the same interaction and target.
        start, end = animal_intent(heard), animal_intent(spoken)
        if start or end:
            if not (local or first or final) and start == end and .95 <= confidence <= 1:
                return Heard(spoken, natural=True)
            return _CONFIRM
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
    if (direct and heard == local == "guide me" and .95 <= confidence <= 1
            and spoken in {"guy is me", "guy it's me"}):
        # Guide only reads out the current step. Never infer Help or Do it.
        return Heard(local)
    if heard == local == "collect wood" and spoken in {"collect word", "collect wool", "collect world"}:
        return Heard(reason="I couldn't confirm wood. Try “collect some wood”")
    if heard == local and first and first.action == "mark_home" and spoken in {"safe home", "markham", "set foam"}:
        return Heard(reason="I couldn't confirm saving this spot. Try “set home”")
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
            if (control and control.action == "quarry" and .95 <= confidence <= 1
                    and heard == local == cobble_spelling(spoken)):
                return Heard(local)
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
    request = _natural(heard, spoken, confidence, direct)
    if fuzzy and not request.text and request.reason != _NEGATIVE.reason:
        return _agreed(heard, local, spoken, direct, confidence, alone=True) or request
    return request
