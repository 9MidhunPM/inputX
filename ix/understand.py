"""Find the supported request closest to a typo or a misheard transcript.

Speech recognizers often return an ordinary word that sounds like a game word
("collect word", "mind that lock") and typed requests contain typos. Score a
request against every known command by spelling and by sound. A match never
adds or drops a negation, never changes a number and never swaps a direction,
animal, block or item that was named exactly.
"""
from dataclasses import dataclass
from functools import lru_cache
import re

from .commands import FOLLOW_UPS, NUMBER_WORDS, request_text

TYPED = .75   # a deliberate typed request
SPOKEN = .80  # a single recognizer, never for a world change
AGREE = .55   # both recognizers point to the same request
VERB = .74    # the action word of a world change must sound alike ("mind" for "mine")
_MARGIN = .06

_FILLER = frozenset("""
a an the that this these those to at of for on in into some any my me i you u we us it its
please can could would will just now and then so um uh er ah hmm hey ok okay oh luna inputx kindly over
there here quickly really actually also
""".split())
_NEGATION = frozenset("""not no dont never nor neither without avoid cannot cant wont isnt arent shouldnt
wouldnt couldnt didnt doesnt nothing nobody""".split())
_HOLD = frozenset("""wait ignore pretend imagine suppose maybe perhaps unless except instead say said if or
zero negative minus hundred thousand minute minutes hour hours stop cancel halt quit abort""".split())
_SIDES = {"left": "left", "right": "right", "up": "up", "upward": "up", "upwards": "up", "down": "down",
          "downward": "down", "downwards": "down", "forward": "forward", "forwards": "forward",
          "back": "back", "backward": "back", "backwards": "back"}
_NEAREST = frozenset({"closest", "nearest"})
# Real words near "closest" that mean something else ("go closer to that tree").
_NOT_NEAREST = frozenset({"closer", "nearer", "close", "near", "nearby", "next", "clothes", "closed"})
_OPPOSITE = {"left": "right", "right": "left", "up": "down", "down": "up", "forward": "back", "back": "forward"}
_KEYS = {**{w: w for w in """tree house door chest water block table inventory home wood planks stick torch
pickaxe axe cobblestone stone diamond dirt sapling cow pig sheep chicken oak birch spruce jungle acacia
mangrove cherry pale dark poplar path surface slot straight vertically directly""".split()},
         # Other things in the game. Naming one exactly must never select a different target.
         **{w: w for w in """horse donkey mule llama wolf dog cat rabbit fox goat frog bee villager zombie skeleton
creeper spider enderman slime witch boat minecart bed furnace sword shovel hoe armor iron gold coal emerald
redstone lava sand gravel glass wool leaves grass flower bucket bread apple seeds wheat window windows light
lights lamp enemy enemies monster monsters mob mobs""".split()},
         "trees": "tree", "blocks": "block", "workbench": "table", "logs": "wood", "log": "wood",
         "timber": "wood", "plank": "planks", "sticks": "stick", "torches": "torch", "cobble": "cobblestone",
         "cobblestones": "cobblestone", "diamonds": "diamond", "cows": "cow", "pigs": "pig",
         "chickens": "chicken", "saplings": "sapling", "houses": "house", "doors": "door", "chests": "chest"}
_SYNONYMS = {frozenset(pair) for pair in (
    ("rotate", "turn"), ("spin", "turn"), ("pan", "turn"), ("glance", "look"), ("peek", "look"),
    ("run", "walk"), ("head", "go"), ("proceed", "go"), ("grab", "get"), ("fetch", "get"),
    ("gather", "collect"), ("build", "make"), ("create", "make"), ("craft", "make"), ("cut", "chop"),
    ("hop", "jump"), ("leap", "jump"), ("closest", "nearest"), ("bag", "inventory"),
    ("backpack", "inventory"), ("display", "show"), ("halt", "stop"),
)}
_CONTRACTIONS = {"what's": "what is", "whats": "what is", "where's": "where is", "it's": "it is",
                 "that's": "that is", "there's": "there is", "i'm": "i am", "let's": "let us",
                 "how's": "how is", "who's": "who is"}
_EMPHASIS = {"now", "there", "here", "in", "away", "over", "beside", "next", "behind", "at"}
_QUESTION = re.compile(r"(?:what|where|which|who|why|when|how|is|are|am|was|were|do|does|did|have|has|"
                       r"should|shall|can (?:i|we)|could (?:i|we)|will (?:i|we))\b")
# Words that choose what happens. A world change needs each of them heard clearly.
_ACTIONS = frozenset("""mine mining dig digging break breaking chop chopping cut harvest collect collecting gather
get grab fetch bring kill attack hit slay hunt take finish place put plant craft make build remove mark save set
remember pick keep continue resume start carry open close equip select switch use look turn walk go move find
face approach jump show hide""".split())
_CHANGES = frozenset({"break", "place", "place_table", "mine", "quarry", "diamonds", "harvest", "animal",
                      "plant", "craft", "tools", "mark_home"})
_READ = frozenset({"status", "describe", "find", "ore_view", "display"})
# Common phrasings that aren't in the speech grammar. Each must parse locally.
_EXTRA = (
    "go forward", "go backward", "go back", "walk back", "walk left", "walk right", "move left", "move right",
    "chop the tree", "cut the tree", "chop down the tree", "get wood", "get some wood", "collect logs",
    "make a crafting table", "craft a crafting table", "make a wooden pickaxe", "craft a wooden pickaxe",
    "make a stone pickaxe", "craft a stone pickaxe", "make an iron pickaxe", "look straight ahead",
    "look forward", "look straight up", "look straight down", "what is that block", "set my home",
)

# Approximate pronunciation. Irregular words that matter for game commands.
_WORDS = {
    "the": "dh ah", "a": "ah", "to": "t uw", "two": "t uw", "too": "t uw", "do": "d uw", "you": "y uw",
    "your": "y ao r", "i": "ay", "my": "m ay", "by": "b ay", "one": "w ah n", "of": "ah v", "is": "ih z",
    "was": "w ah z", "are": "aa r", "what": "w ah t", "where": "w eh r", "there": "dh eh r",
    "their": "dh eh r", "they": "dh ey", "have": "h ae v", "give": "g ih v", "live": "l ih v",
    "move": "m uw v", "some": "s ah m", "come": "k ah m", "done": "d ah n", "none": "n ah n",
    "gone": "g ao n", "eye": "ay", "said": "s eh d", "could": "k uh d", "would": "w uh d",
    "should": "sh uh d", "four": "f ao r", "for": "f ao r", "door": "d ao r", "floor": "f l ao r",
    "wood": "w uh d", "good": "g uh d", "food": "f uw d", "axe": "ae k s", "pickaxe": "p ih k ae k s",
    "guide": "g ay d", "guy": "g ay", "table": "t ey b ah l", "comb": "k ow m", "eight": "ey t", "people": "p iy p ah l",
}
_VOWELS = {"iy", "ih", "ey", "eh", "ae", "aa", "ao", "ow", "uh", "uw", "ah", "er", "ay", "aw", "oy"}
_LONG = {"a": "ey", "e": "iy", "i": "ay", "o": "ow", "u": "uw", "y": "ay"}
_SHORT = {"a": "ae", "e": "eh", "i": "ih", "o": "aa", "u": "ah", "y": "ih"}
_TEAMS = (("eigh", "ey"), ("augh", "ao"), ("ough", "ao"), ("igh", "ay"), ("eer", "iy r"), ("air", "eh r"),
          ("ee", "iy"), ("ea", "iy"), ("ei", "ey"), ("ai", "ey"), ("ay", "ey"), ("oa", "ow"), ("ou", "aw"),
          ("ew", "uw"), ("au", "ao"), ("aw", "ao"), ("oy", "oy"), ("oi", "oy"), ("ue", "uw"), ("ui", "uw"))
_PAIRS = {frozenset(pair): cost for *pair, cost in (
    ("p", "b", .3), ("t", "d", .3), ("k", "g", .3), ("f", "v", .3), ("s", "z", .2), ("ch", "j", .3),
    ("sh", "ch", .4), ("s", "sh", .4), ("z", "j", .5), ("th", "f", .5), ("th", "t", .5), ("th", "d", .5),
    ("th", "s", .5), ("p", "t", .5), ("t", "k", .5), ("p", "k", .5), ("b", "d", .5), ("d", "g", .5),
    ("b", "g", .5), ("m", "n", .4), ("n", "ng", .3), ("m", "ng", .5), ("l", "r", .5), ("w", "v", .6),
    ("f", "h", .6), ("h", "k", .8), ("w", "r", .6), ("iy", "ih", .2), ("ih", "eh", .25), ("eh", "ae", .25),
    ("ae", "aa", .3), ("aa", "ao", .2), ("ao", "ow", .3), ("ow", "uw", .35), ("uw", "uh", .2),
    ("uh", "ah", .25), ("ah", "aa", .25), ("ah", "ao", .35), ("ah", "er", .3), ("ey", "eh", .3),
    ("ey", "iy", .35), ("ay", "aa", .4), ("aw", "ao", .35), ("aw", "ow", .35), ("ay", "ey", .4),
    ("ah", "eh", .3), ("ah", "ih", .3), ("er", "eh", .4),
)}


def sounds(word):
    """A rough phoneme sequence for an English word."""
    w = "".join(c for c in word.casefold() if "a" <= c <= "z")
    if w in _WORDS:
        return tuple(_WORDS[w].split())
    n, out, i = len(w), [], 0
    at = lambda k: w[k] if 0 <= k < n else ""
    vowel = lambda k: at(k) != "" and at(k) in "aeiouy"
    stem = w[:-1] if n > 3 and w[-1] in "sd" and w[-2] == "e" else w
    magic = (len(stem) >= 3 and stem[-1] == "e" and stem[-2] not in "aeiouy" and stem[-3] in "aeiouy"
             and (len(stem) == 3 or stem[-4] not in "aeiou"))
    long_at = len(stem) - 3 if magic else -1
    others = lambda k: any(c in "aeiouy" for j, c in enumerate(w) if j != k)
    while i < n:
        c, rest = w[i], w[i:]
        consonant_y = c == "y" and (i == 0 or (vowel(i + 1) and at(i + 1) != "y"))
        if c in "aeiouy" and not consonant_y:
            team = next(((p, s) for p, s in _TEAMS if rest.startswith(p)), None)
            if rest.startswith("ear"):
                team = ("ear", "er" if at(i + 3) in ("n", "l") or rest.startswith("earth") else "iy r")
            elif rest[:2] in ("ar", "or", "er", "ir", "ur", "yr") and not vowel(i + 2):
                team = (rest[:2], "er" if c in "eiuy" or (c == "o" and at(i - 1) == "w")
                        else "aa r" if c == "a" else "ao r")
            elif rest.startswith("oo"):
                team = ("oo", "uh" if at(i + 2) in ("k", "d") else "uw")
            elif rest.startswith("ow"):
                team = ("ow", "aw" if at(i + 2) in ("n", "l") or w in {"how", "now", "cow", "wow", "allow"}
                        else "ow")
            elif rest.startswith("ie"):
                team = ("ie", "ay" if i + 2 == n else "iy")
            elif rest.startswith("ey") and i + 2 == n:
                team = ("ey", "iy")
            elif rest.startswith("al") and at(i + 2) in ("k", "l"):
                team = ("al" if at(i + 2) == "k" else "a", "ao")
            if team:
                out.extend(team[1].split())
                i += len(team[0])
                continue
            if c == "e" and (i == n - 1 or (magic and i == len(stem) - 1)):
                if not others(i):
                    out.append("iy")
            elif c == "e" and i == n - 2 and at(i + 1) in "sd" and n > 3:
                if (at(i + 1) == "d" and at(i - 1) in "td") or (at(i + 1) == "s" and at(i - 1) in "szxh"):
                    out.append("ih")
            elif i == long_at:
                out.append(_LONG[c])
            elif c == "i" and (rest[1:3] in ("nd", "ld") or (vowel(i + 1) and at(i + 1) != "y")):
                out.append("ay")
            elif c == "o" and rest[1:3] in ("ld", "lt"):
                out.append("ow")
            elif c == "y" and i == n - 1:
                out.append("iy" if others(i) else "ay")
            elif c == "a" and i == n - 1:
                out.append("ah")
            elif c == "o" and i == n - 1:
                out.append("ow")
            elif c == "a" and at(i - 1) == "w":
                out.append("ao")
            else:
                out.append(_SHORT[c])
            i += 1
            continue
        if at(i - 1) == c and c not in "aeiou":
            i += 1
            continue
        for pattern, phones, start in (("tion", "sh ah n", False), ("sion", "sh ah n", False),
                                       ("ture", "ch er", False), ("tch", "ch", False), ("dge", "j", False),
                                       ("kn", "n", True), ("gn", "n", True), ("wr", "r", True),
                                       ("ch", "ch", False), ("sh", "sh", False), ("th", "th", False),
                                       ("ph", "f", False), ("wh", "w", False), ("ck", "k", False),
                                       ("nk", "ng k", False), ("ng", "ng", False), ("qu", "k w", False)):
            if rest.startswith(pattern) and (not start or i == 0):
                out.extend(phones.split())
                i += len(pattern)
                break
        else:
            if rest.startswith("gh"):
                if i == 0:
                    out.append("g")
                i += 2
            elif rest.startswith("mb") and i + 2 == n:
                out.append("m")
                i += 2
            elif rest.startswith("gu") and at(i + 2) in "aeiouy" and at(i + 2):
                out.append("g")
                i += 2
            else:
                nxt = at(i + 1)
                if c == "x":
                    out.extend(("z",) if i == 0 else ("k", "s"))
                elif c == "c":
                    out.append("s" if nxt and nxt in "eiy" else "k")
                elif c == "g":
                    out.append("j" if i and nxt and nxt in "eiy" else "g")
                elif c == "s":
                    out.append("z" if i == n - 1 and out and (out[-1] in _VOWELS or out[-1] in
                                                                "b d g v m n ng l r".split()) else "s")
                elif c == "h":
                    if i == 0 or (at(i - 1) in "aeiou" and nxt in "aeiou" and nxt):
                        out.append("h")
                elif c == "w":
                    if nxt and nxt in "aeiouy":
                        out.append("w")
                elif c == "y":
                    out.append("y")
                else:
                    out.append(c)
                i += 1
    return tuple(out)


def _osa(a, b):
    """Optimal string alignment distance: edits plus adjacent transpositions."""
    previous, current = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, previous, current = previous, current, [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                current[j] = min(current[j], before[j - 2] + 1)
    return current[-1]


def _gap(phone):
    return .6 if phone in _VOWELS else .7 if phone in ("h", "w", "y") else 1.


def _replace(x, y):
    if x == y:
        return 0.
    cost = _PAIRS.get(frozenset((x, y)))
    if cost is not None:
        return cost
    return .75 if x in _VOWELS and y in _VOWELS else 1.


def _phone_distance(a, b):
    row = [0.]
    for y in b:
        row.append(row[-1] + _gap(y))
    for x in a:
        nxt = [row[0] + _gap(x)]
        for j, y in enumerate(b, 1):
            nxt.append(min(row[j] + _gap(x), nxt[j - 1] + _gap(y), row[j - 1] + _replace(x, y)))
        row = nxt
    return row[-1]


def _compare(a, b, pa, pb, typed):
    edits = _osa(a, b)
    spelled = 1 - edits / max(len(a), len(b))
    heard = 1 - _phone_distance(pa, pb) / max(len(pa), len(pb), 1)
    if typed:
        # A typo is a small edit of the intended word. A phonetic spelling such
        # as "luk" sounds the same. A different real word ("heal") is neither.
        limit = 1 if len(b) <= 4 else 2 if len(b) <= 8 else 3
        return max(0., spelled if edits <= limit else 0., heard if heard >= .8 else 0.)
    return max(0., spelled, heard)


@lru_cache(maxsize=1)
def _protected():
    """Real words that the speech grammar keeps apart from commands ("heal", "mind", "play")."""
    from .speech import REJECT
    return frozenset(w for p in REJECT for w in p.split()) - _vocabulary() - _FILLER


@lru_cache(maxsize=1 << 16)
def similarity(a, b, typed=False):
    """1.0 for the same word, about .75 for a typo or sound-alike, near 0 for unrelated words."""
    if a == b:
        return 1.
    if frozenset((a, b)) in _SYNONYMS:
        return .85
    if not (a.isalpha() and b.isalpha()) or (typed and a in _protected()):
        return 0.
    return _compare(a, b, sounds(a), sounds(b), typed)


@lru_cache(maxsize=1 << 15)
def _joined(a, b, target, typed=False):
    """Two recognized words heard for one word, as in "planta" for "plant a"."""
    if not (a.isalpha() and b.isalpha() and target.isalpha()):
        return 0.
    return _compare(a + b, target, sounds(a) + sounds(b), sounds(target), typed)


@lru_cache(maxsize=1 << 15)
def _split(word, a, b, typed=False):
    """One recognized word heard for two words, as in "markham" for "mark home"."""
    if not (word.isalpha() and a.isalpha() and b.isalpha()) or (typed and word in _protected()):
        return 0.
    return _compare(word, a + b, sounds(word), sounds(a) + sounds(b), typed)


def _weight(word):
    return .35 if word in _FILLER else 1.


def _numeral(text):
    if text.isdigit() and 1 <= int(text) <= 99:
        return next(word for word, value in NUMBER_WORDS.items() if value == int(text))
    return text


def _tokens(text):
    """Normalized words with numbers replaced by "#". None if a word could reverse or hold the request."""
    if not isinstance(text, str) or not 1 <= len(text) <= 180:
        return None, []
    text = text.casefold().replace("’", "'").replace("-", " ")
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    words = []
    for raw in re.findall(r"[a-z0-9.']+", text):
        raw = raw.strip(".'")
        if raw and raw != "[unk]":
            words.extend(_CONTRACTIONS.get(raw, raw).split())
    if any(w.endswith("n't") or w.replace("'", "") in _NEGATION or w in _HOLD for w in words):
        return None, []
    words = [w.replace("'", "") for w in words if w.replace("'", "") not in {"unk"}]
    words = [w for i, w in enumerate(words)
             if not (w == "right" and i + 1 < len(words) and words[i + 1] in _EMPHASIS)]
    tokens, numbers, i = [], [], 0
    while i < len(words):
        pair = " ".join(words[i:i + 2])
        if " " in pair and pair in NUMBER_WORDS:
            tokens.append("#")
            numbers.append(pair)
            i += 2
            continue
        if words[i] in NUMBER_WORDS or re.fullmatch(r"\d+(?:\.\d+)?", words[i]):
            tokens.append("#")
            numbers.append(_numeral(words[i]))
        else:
            tokens.append(words[i])
        i += 1
    # Recognizers sometimes repeat a word or the whole request ("jump jump").
    tokens = [t for i, t in enumerate(tokens) if not i or t != tokens[i - 1] or t == "#"]
    half = len(tokens) // 2
    if len(tokens) % 2 == 0 and half and tokens[:half] == tokens[half:]:
        tokens, numbers = tokens[:half], numbers[:len(numbers) // 2]
    return tokens, numbers


def _fill(tokens, numbers):
    numbers = iter(numbers)
    return " ".join(next(numbers) if t == "#" else t for t in tokens)


def meaning(text):
    """What a request would do locally: a goal, a follow-up or the parsed steps. None if unsupported."""
    from .commands import parse
    from .goals import match
    from .plans import split_plan
    if not isinstance(text, str) or not text.strip() or len(text) > 180:
        return None
    goal = match(text)
    if goal:
        return ("goal", *goal)
    follow = FOLLOW_UPS.get(request_text(" ".join(text.casefold().split())))
    if follow:
        return ("follow", follow)
    try:
        return tuple(parse(part) for part in split_plan(text))
    except ValueError:
        return None


def heard_clearly(found, sense):
    """Every word was used, every action word sounds alike and no important word is missing."""
    return bool(found and found.complete and found.verb >= VERB and found.cover >= .5)


def changes_world(sense):
    """Breaking, placing, crafting, harming and saving need agreement between recognizers."""
    if not sense:
        return False
    if sense[0] == "goal":
        return sense[2] not in {"guide", "status", "preview"}
    if sense[0] == "follow":
        return sense[1] in {"kill", "hit"}
    return any(command.action in _CHANGES for command in sense)


def read_only(sense):
    if not sense:
        return False
    if sense[0] == "goal":
        return sense[2] in {"guide", "status", "preview"}
    if sense[0] == "follow":
        return sense[1] == "find"
    return all(c.action in _READ or (c.action == "livestock" and c.after == "find") for c in sense)


@dataclass(frozen=True)
class _Entry:
    tokens: tuple
    sense: tuple
    sides: frozenset
    keys: frozenset
    weight: float
    actions: tuple
    content: frozenset
    size: int
    looks: bool


@dataclass(frozen=True)
class Match:
    phrase: str
    score: float
    sense: tuple
    other: float = 0.  # best score of a request that would do something else
    verb: float = 1.   # how closely the weakest action word sounded
    cover: float = 1.  # how closely the weakest important word was heard, 0 if missing
    complete: bool = True  # every important word of the request was used

    @property
    def margin(self):
        return self.score - self.other


def _sides(tokens):
    return frozenset(_SIDES[t] for t in tokens if t in _SIDES)


def _keys(tokens):
    return frozenset(_KEYS[t] for t in tokens if t in _KEYS)


@lru_cache(maxsize=1)
def _catalog():
    from . import speech
    from .commands import DISPLAY, SHORTCUTS, STATUS_QUESTIONS, TREE_SPECIES, _STOPS
    phrases = [*speech.PHRASES, *speech.TASK_REQUESTS, *speech._GOAL_EXAMPLES, *speech.GOAL_REQUESTS,
               *SHORTCUTS, *DISPLAY, *FOLLOW_UPS, *STATUS_QUESTIONS, *sorted(_STOPS), *sorted(speech.ANGLES),
               *_EXTRA]
    for species in TREE_SPECIES:
        name = species.replace("_", " ")
        for verb in ("walk to", "look at", "find", "mine", "chop down"):
            phrases += [f"{verb} the {name} tree", f"{verb} the nearest {name} tree"]
    entries = {}
    for phrase in phrases:
        tokens, _ = _tokens(phrase)
        key = " ".join(tokens or ())
        if not tokens or key in entries:
            continue
        sense = meaning(_fill(tokens, ["three"] * tokens.count("#")))
        if sense is None:
            continue
        content = [t for t in tokens if t not in _FILLER]
        entries[key] = _Entry(tuple(tokens), sense, _sides(tokens), _keys(tokens), sum(map(_weight, tokens)),
                              _action_words(tokens), frozenset(content), len(content), read_only(sense))
    return tuple(entries.values())


@lru_cache(maxsize=1)
def _vocabulary():
    return frozenset(t for entry in _catalog() for t in entry.content)


def _action_words(tokens):
    found = tuple(i for i, t in enumerate(tokens) if t in _ACTIONS)
    return found or tuple(i for i, t in enumerate(tokens) if t not in _FILLER)[:1]


def _align(said, phrase, actions, typed=False):
    """Weighted word alignment cost and how well the weakest action word was matched."""
    n, m, inf = len(said), len(phrase), float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.
    for i in range(n + 1):
        for j in range(m + 1):
            here = cost[i][j]
            if here == inf:
                continue
            moves = []
            if i < n:
                moves.append((i + 1, j, .2 if said[i] in _FILLER else 1., None))
            if j < m:
                moves.append((i, j + 1, .2 if phrase[j] in _FILLER else 1., 0.))
            if i < n and j < m:
                s = similarity(said[i], phrase[j], typed)
                if s >= .45:
                    moves.append((i + 1, j + 1, max(_weight(said[i]), _weight(phrase[j])) * (1 - s), s))
            if i + 1 < n and j < m:
                s = _joined(said[i], said[i + 1], phrase[j], typed)
                if s >= .7:
                    moves.append((i + 2, j + 1, _weight(phrase[j]) * (1 - s) + .1, s))
            if i < n and j + 1 < m:
                s = _split(said[i], phrase[j], phrase[j + 1], typed)
                if s >= .7:
                    moves.append((i + 1, j + 2, (_weight(phrase[j]) + _weight(phrase[j + 1])) * (1 - s) + .1, s))
            for a, b, step, s in moves:
                if here + step < cost[a][b]:
                    cost[a][b], back[a][b] = here + step, (i, j, s)
    i, j, matched, complete = n, m, {}, True
    while (i, j) != (0, 0):
        pi, pj, s = back[i][j]
        if pj == j and said[pi] not in _FILLER:
            complete = False
        for k in range(pj, j):
            matched[k] = (s or 0.) if typed or not s or k not in actions else _sound(said[pi:i], phrase[pj:j])
        i, j = pi, pj
    content = [k for k, t in enumerate(phrase) if t not in _FILLER]
    return (cost[n][m], min((matched.get(k, 0.) for k in actions), default=1.),
            min((matched.get(k, 0.) for k in content), default=1.), complete)


def _sound(heard, words):
    """Similarity by sound alone. "fill" is spelled like "kill" but doesn't sound like it."""
    if heard == words:
        return 1.
    if len(heard) == len(words) == 1 and frozenset((heard[0], words[0])) in _SYNONYMS:
        return .85
    a = tuple(p for w in heard for p in sounds(w))
    b = tuple(p for w in words for p in sounds(w))
    return max(0., 1 - _phone_distance(a, b) / max(len(a), len(b), 1))


def _prepared(text):
    tokens, numbers = _tokens(text)
    if not tokens:
        return None
    question = bool(_QUESTION.match(" ".join(t for t in tokens if t not in {"hey", "luna", "inputx", "ok", "okay"})))
    return tokens, numbers, question


def closest(text, *, spoken=False):
    """The known request nearest to the text, or None when nothing plausible is close.

    Speech never matches a different single word: "mind" must not become "mine".
    """
    plain = " ".join(text.casefold().split()).rstrip(".?!") if isinstance(text, str) else ""
    exact = meaning(plain)
    if exact is not None:
        return Match(plain, 1., exact)
    prepared = _prepared(text)
    if not prepared:
        return None
    tokens, numbers, question = prepared
    exact = meaning(_fill(tokens, numbers))
    if exact is not None:
        return Match(_fill(tokens, numbers), 1., exact)
    if spoken and len(tokens) == 1:
        return _merged(tokens[0], question)
    sides, keys, typed = _sides(tokens), _keys(tokens), not spoken
    nearest = any(t in _NEAREST for t in tokens)
    nearly = nearest or any(t not in _NOT_NEAREST and max(similarity(t, w, typed) for w in _NEAREST) >= .75
                            for t in tokens)
    content = [t for t in tokens if t not in _FILLER]
    # Only consider requests sharing at least one similar word.
    words = _vocabulary()
    near = {v for v in words for t in content if similarity(t, v, typed) >= .5}
    near.update(v for a, b in zip(content, content[1:]) for v in words if _joined(a, b, v, typed) >= .6)
    best, scores = None, {}
    for entry in _catalog():
        if (entry.tokens.count("#") != len(numbers) or not entry.content & near
                or entry.size > len(content) + 2 or not sides <= entry.sides
                or any(_OPPOSITE[s] in entry.sides for s in sides) or not keys <= entry.keys
                or (spoken and len(entry.tokens) < 2) or (question and not entry.looks)
                or (nearest and not entry.content & _NEAREST) or (entry.content & _NEAREST and not nearly)):
            continue
        cost, verb, cover, complete = _align(tuple(tokens), entry.tokens, entry.actions, typed)
        score = max(0., 1 - cost / entry.weight)
        if score > scores.get(entry.sense, -1):
            scores[entry.sense] = score
        if best is None or score > best[0]:
            best = score, entry, verb, cover, complete
    if best is None or best[0] <= 0:
        return None
    score, entry, verb, cover, complete = best
    phrase = _fill(entry.tokens, numbers)
    sense = meaning(phrase)
    if sense is None:
        return None
    other = max((s for key, s in scores.items() if key != entry.sense), default=0.)
    return Match(phrase, round(score, 3), sense, round(other, 3), round(verb, 3), round(cover, 3), complete)


def _merged(word, question):
    """A single recognized word only matches two words run together, as in "markham"."""
    best = None
    for entry in _catalog():
        if len(entry.tokens) == 2 and "#" not in entry.tokens and (entry.looks or not question):
            score = _split(word, *entry.tokens)
            if score >= .75 and (best is None or score > best[0]):
                best = score, entry
    if not best:
        return None
    phrase = " ".join(best[1].tokens)
    return Match(phrase, round(best[0], 3), best[1].sense, verb=round(best[0], 3), cover=round(best[0], 3))


def compare(text, phrase):
    """How closely a transcript matches one specific spoken request, such as the grammar's reading."""
    first, second = _prepared(text), _prepared(phrase)
    if not first or not second or len(first[1]) != len(second[1]):
        return None
    tokens, target = first[0], second[0]
    # A single-word command ("mine") must be heard exactly, never "mind".
    if (len(target) < 2 or _sides(tokens) != _sides(target) and _sides(tokens)
            or not _keys(tokens) <= _keys(target)):
        return None
    cost, verb, cover, complete = _align(tuple(tokens), tuple(target), _action_words(target))
    sense = meaning(phrase)
    if sense is None:
        return None
    return Match(phrase, round(max(0., 1 - cost / sum(map(_weight, target))), 3), sense,
                 verb=round(verb, 3), cover=round(cover, 3), complete=complete)


def resemble(first, second):
    """How much two transcripts of the same audio sound alike, from 0 to 1.

    Zero if the second drops something the first named, such as "wool".
    """
    a, b = _prepared(first), _prepared(second)
    if not a or not b or len(a[1]) != len(b[1]) or not _keys(b[0]) <= _keys(a[0]):
        return 0.
    target = tuple(b[0])
    cost, _, _, _ = _align(tuple(a[0]), target, _action_words(target))
    return max(0., 1 - cost / sum(map(_weight, target)))


def correct(text):
    """A corrected request for typed text. Empty if it already works or nothing is close enough."""
    if not isinstance(text, str) or len(text) > 180 or meaning(text) is not None:
        return ""
    found = closest(text)
    if _confident(found):
        return found.phrase
    # Fix each step of a sequence on its own, keeping the order.
    parts = [p.strip() for p in re.split(r",?\s*\b(?:and then|then|after that|and)\b\s*,?", text) if p.strip()]
    if not 2 <= len(parts) <= 5:
        return ""
    fixed = []
    for part in parts:
        if meaning(part) is not None:
            fixed.append(part)
            continue
        found = closest(part)
        if not _confident(found):
            return ""
        fixed.append(found.phrase)
    plan = " then ".join(fixed)
    return plan if meaning(plan) is not None else ""


def _confident(found):
    # A typed world change, such as mining, needs a closer match than a camera turn.
    return bool(found and found.complete and found.cover >= .5 and found.margin >= _MARGIN
                and found.score >= (.8 if changes_world(found.sense) else TYPED))


def suggest(text, *, spoken=False):
    """A likely request to offer when nothing matched well enough to run."""
    found = closest(text, spoken=spoken) if isinstance(text, str) else None
    return found.phrase if found and .5 <= found.score < 1 else ""
