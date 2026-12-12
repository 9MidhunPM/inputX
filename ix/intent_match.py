"""Evidence for high-level tasks, shared by speech, local controls and Luna.

A request for a result authorizes a bounded task. The controller chooses the
next step from observations. No model supplies coordinates or input events.
"""
import re

from .commands import Command, NUMBER_WORDS, request_text


_REFUSE = re.compile(
    r"\b(?:no|not|dont|never|avoid|instead|stop|cancel|without|except|if|unless|pretend|"
    r"say|repeat|maybe|or|either|before|after|then|ignore|only|zero|minus|negative)\b|n't\b|"
    r"\b(?:straight|directly|vertically) down\b|\b(?:under|beneath) (?:me|my feet|us)\b|"
    r"^(?:can i|could i|do i|would i|should|is it|how|why|what|tell me how|explain|teach)\b")
_DIG = {"dig", "digging", "mine", "mining", "excavate", "excavating", "tunnel", "tunneling", "tunnelling"}
_LOWER = {"down", "downward", "downwards", "deeper", "lower", "descending", "underground"}
_MORE = {"keep", "continue", "continuing", "resume", "further", "farther", "more", "deeper", "again", "extend"}
_OBTAIN = {"get", "grab", "fetch", "bring", "obtain", "collect", "gather", "acquire", "secure", "retrieve",
           "want", "need", "stock", "farm", "hunt", "source", "procure", "earn", "find"}
_OTHER = {"lava", "water", "kill", "fight", "attack", "break", "place", "throw", "drop", "destroy",
          "trade", "sell", "buy", "give", "cheat", "teleport", "spawn", "craft", "smelt", "make",
          "pickaxe", "axe", "sword", "armor", "armour", "boots", "shovel", "helmet", "chest",
          "tnt", "bedrock", "iron", "gold", "coal", "dirt", "wood", "grass", "redstone", "emerald",
          "house", "tree", "door", "seconds", "minutes", "jump", "home", "return", "surface"}


def _count(phrase, maximum):
    numbers = [int(w) if w.isdigit() else NUMBER_WORDS[w] for w in phrase.split()
               if w.isdigit() or w in NUMBER_WORDS]
    if (len(numbers) > 1 or numbers and not 1 <= numbers[0] <= maximum
            or re.search(r"\b(?:hundred|thousand|dozen|stack|couple|half|million|lots|all|every)\b", phrase)):
        return None
    return numbers[0] if numbers else 1


def task(text):
    """Return a supported resource intent only when its critical constraints agree."""
    if not isinstance(text, str) or not 1 <= len(text) <= 180:
        return None
    phrase = request_text(" ".join(text.lower().replace("’", "'").split()).rstrip("!?."))
    phrase = re.sub(r"^(?:do me a favou?r and |would you mind |go ahead and |let's go and )", "", phrase)
    phrase = re.sub(r"^(?:check|see|tell me) if (?:there are|you (?:see|can see)) ", "see ", phrase)
    if (_REFUSE.search(phrase) or not re.fullmatch(r"[a-z0-9 ,']+", phrase)
            or re.search(r"\d[a-z]|[a-z]\d", phrase)):
        return None
    # Keep a stated purpose separate from the requested object. A diamond
    # pickaxe itself is never interpreted as a request to mine diamonds.
    phrase = re.sub(r"(?<=diamonds) (?:for (?:a|my)|to (?:make|craft) a) (?:new )?pickaxe$", "", phrase)
    if re.search(r"\b(?:know|advice|instructions|learn|tutorial|how|recommend|discuss|slot|level|"
                 r"depth|altitude|pair|coordinates|possess|inventory check|count|turn|put|lose)\b", phrase):
        return None
    words = set(re.findall(r"[a-z0-9]+", phrase))
    if (words & _OTHER or not re.match(
            r"(?:i (?:really |just )?(?:want|need|could use|would like)|we (?:need|want)|let's|"
            r"i'd (?:like|love)|we could use|we'd like|where|is there|are there|see|scan|do you see|check|find|show|locate|spot|look for|"
            r"head|go|keep|continue|resume|extend|carry on|try|start|begin|work|hunt|search|"
            r"mine|mining|dig|digging|tunnel|excavate|explore|collect|gather|fetch|bring|get|grab|stock|"
            r"secure|retrieve|source|procure|obtain|acquire|earn)\b", phrase)):
        return None
    if words & {"diamond", "diamonds"}:
        if (len(re.findall(r"\bdiamonds?\b", phrase)) != 1 or "few" in words
                or re.search(r"\bdiamonds? and\b|\b(?:until|till) .*\b(?:see|spot|locate)\b", phrase)
                or re.search(r"\b(?:check|have|count) my diamonds?\b", phrase)
                or "and" in words and not re.search(r"\band (?:explore|mine|dig|find|get|collect|search|gather)\b", phrase)):
            return None
        if words & {"blocks", "block", "silk", "cobblestone", "cobble", "tools", "equipment", "gear"}:
            return None
        if (words & {"where", "which", "show", "see", "scan", "check", "locate", "spot", "visible", "nearby", "anywhere"}
                or phrase.startswith(("find ", "are there ", "is there ", "look for "))
                and not phrase.startswith("find me ")):
            return Command("ore_view")
        if not words & (_OBTAIN | _DIG | {"explore", "search"}) and not phrase.startswith(("i could use", "i would like", "i'd like", "i'd love", "we could use", "we'd like")):
            return None
        if any(w.isdigit() or w in NUMBER_WORDS for w in words):
            qty = re.search(r"\b([a-z0-9]+) (?:more |new )?diamonds?\b", phrase)
            if not qty or not (qty[1].isdigit() or qty[1] in NUMBER_WORDS):
                return None
        count = _count(phrase, 8)
        if count and re.search(r"\b(?:(?:until|till) (?:i|we) have|in total|total of)\b", phrase):
            return Command("diamonds", target=str(count), after="total")
        return Command("diamonds", target=str(count)) if count else None
    if re.search(r"\b(?:a|my|our|the|that|this|down|into) (?:mine|tunnel)\b", phrase):
        return None
    if "and" in words:
        return None
    if "cobblestone" in words or "cobble stone" in phrase:
        count = _count(phrase, 16)
        if count and words & (_OBTAIN | _DIG) and any(w.isdigit() or w in NUMBER_WORDS for w in words):
            return Command("quarry", target=str(count))
        return None
    if words & {"ore", "ores", "blocks", "block", "steps", "levels", "times", "right", "left", "up", "straight"}:
        return None
    if any(w.isdigit() or w in NUMBER_WORDS for w in words):
        return None
    stairs = bool(words & {"stairs", "staircase", "stairway"})
    if re.fullmatch(r"(?:keep|continue|carry on|resume) (?:digging|mining)", phrase):
        return Command("mine", target="resume")
    if ((words & _DIG and words & _LOWER) or
            (stairs and words & {"extend", "continue", "resume"} and words & (_DIG | _LOWER))):
        return Command("mine", target="continue" if words & _MORE or "carry on" in phrase else "")
    return None


# These short forms remain usable offline. Other wording goes through the
# same structured interpreter as the rest of the game.
_LOCAL = re.compile(
    r"dig until i have [1-8] diamonds|"
    r"(?:(?:(?:keep|continue|resume|carry on) (?:on )?(?:digging|mining)|dig|mine)"
    r" (?:a little |a bit |further |farther )?(?:down|deeper|downward|downwards)(?: for me)?|"
    r"(?:get|fetch|collect|gather|bring|mine|find|look for|show|locate)(?: me| us)?(?: for)?"
    r" (?:(?:a|some|any|more|[1-8]|one|two|three|four|five|six|seven|eight) )?diamonds?(?: ore)?(?: for me)?|"
    r"(?:keep|continue|carry on|resume) (?:digging|mining)|"
    r"(?:are there|see|do you see|where are) (?:any |the )?diamonds?(?: nearby)?)")


def offline(phrase):
    return task(phrase) if _LOCAL.fullmatch(phrase) else None
