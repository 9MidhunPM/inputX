"""Only explicitly supported player intents can reach the controller."""
from dataclasses import dataclass
import re


class Unrecognized(ValueError):
    """A complete request without a local match, eligible for Luna."""


@dataclass(frozen=True)
class Command:
    action: str
    seconds: float = 0
    target: str = ""
    after: str = ""
    degrees: float = 0
    selector: str = ""
    species: str = ""


_HOUSE = r"(?:the|that|this|a) house"
LIVESTOCK = ("cow", "pig", "sheep", "chicken")
ANIMAL_COMMANDS = ("kill that animal", "kill a animal", "kill an animal")
POINTED_COMMANDS = {
    "walk to that block": "approach", "go to that block": "approach", "approach that block": "approach",
    "look at that block": "face", "face that block": "face",
}
_APPROACH = (r"(?:(?:walk|go|move) (?:(?:up |over |all the way )?to|towards?|"
             r"(?:forward )?(?:until|till) (?:you|u) (?:reach|get to))|take me to|approach)")
_STOPS = {"stop", "stop now", "stop walking", "stop moving", "stop jumping", "emergency stop",
          "stop breaking", "stop crafting", "stop mining", "stop digging", "stop collecting",
          "stop chopping", "cancel", "cancel that", "never mind", "nevermind", "halt"}
STATUS_QUESTIONS = {
    "check my status": "player", "what am i holding": "held",
    "what is ahead": "ahead", "what is nearby": "nearby",
    "what is that block": "focus", "what is my status": "player",
    "what time is it": "world", "what is the weather": "world",
    "which way am i facing": "direction", "check my supplies": "supplies",
}
_MATERIALS = {"logs": "logs", "wood": "logs", "planks": "planks", "sticks": "sticks",
              "cobblestone": "cobblestone", "torches": "torches", "free slots": "freeSlots"}
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth".split()

# Short direction words are useful at the command bar. In speech they need
# an address ("Luna, left") to avoid moving on conversational interjections.
DIRECTIONS = {"left": "turn left", "right": "turn right", "up": "look up", "down": "look down",
              "forward": "walk forward", "back": "move backwards", "backward": "move backwards"}
SHORTCUTS = {
    "hop": "jump", "jump once": "jump", "turn me around": "turn around",
    "jump up": "jump", "do a jump": "jump", "spin around": "turn around",
    "face backwards": "turn around", "look back": "turn around",
    "go ahead": "walk forward", "move straight": "walk forward", "move front": "walk forward",
    "go to the front": "walk forward", "move to the front": "walk forward",
    "take a step forward": "move forward for 0.35 seconds", "take a step back": "move back for 0.35 seconds",
    "look behind me": "turn around", "look left": "turn left", "look right": "turn right",
    "look to the left": "turn left", "look to the right": "turn right",
    "inventory": "open inventory", "show my inventory": "open inventory",
    "show me my inventory": "open inventory", "show inventory": "open inventory",
    "close the bag": "close inventory", "open the bag": "open inventory",
    "open my backpack": "open inventory", "close my backpack": "close inventory",
    "open my bag": "open inventory", "close my bag": "close inventory",
    "take me home": "go home", "bring me home": "go home", "head home": "go home",
    "how much health do i have": "check my status", "how many hearts do i have": "check my status",
    "am i hungry": "check my status", "check my health": "check my status",
    "how is my health": "check my status", "status": "check my status",
    "how hungry am i": "check my status", "how many hearts are left": "check my status",
    "what is my health": "check my status", "show my health": "check my status",
    "how much health do i have left": "check my status", "check my hunger": "check my status",
    "what is my food level": "check my status", "how much food do i have": "check my status",
    "what is in my inventory": "check my supplies", "show my supplies": "check my supplies",
    "which direction am i facing": "which way am i facing", "which way am i looking": "which way am i facing",
    "what is in my hand": "what am i holding", "what am i carrying": "check my supplies",
    "what is in front of me": "what is ahead", "what is around me": "what is nearby",
    "what can you see": "what am i looking at", "what do you see": "what am i looking at",
    "describe the scene": "what am i looking at", "where am i": "which way am i facing",
    "is it raining": "what is the weather", "is it night": "what time is it",
    "what is the time": "what time is it", "what is the time in minecraft": "what time is it",
    "show stats": "show details", "show more details": "show details",
    "show less": "hide details", "hide stats": "hide details",
    "help": "show commands", "what can i say": "show commands",
}
DISPLAY = {"show details": "expanded", "hide details": "compact", "show commands": "help",
           "full bright on": "bright_on", "turn on full brightness": "bright_on",
           "full bright off": "bright_off", "normal brightness": "bright_off"}
FOLLOW_UPS = {
    "look at it": "look at", "face it": "look at", "turn towards it": "look at",
    "go to it": "walk to", "walk to it": "walk to", "move to it": "walk to",
    "approach it": "walk to", "take me to it": "walk to",
    "find it": "find", "where is it": "find", "where's it": "find",
    "kill it": "kill", "hit it": "hit", "attack it": "hit",
}
NUMBERS = "one two three four five six seven eight nine ten".split()
_WORDS = NUMBERS + "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
NUMBER_WORDS = {word: i for i,word in enumerate(_WORDS,1)}
for tens, prefix in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2):
    NUMBER_WORDS[prefix] = 10*tens
    for digit, word in enumerate(NUMBERS[:9], 1):
        NUMBER_WORDS[f"{prefix} {word}"] = 10*tens + digit
_RECIPES = {
    "planks": "planks", "some planks": "planks", "wood planks": "planks", "wooden planks": "planks",
    "sticks": "stick", "some sticks": "stick", "a stick": "stick", "stick": "stick",
    "a crafting table": "crafting_table", "crafting table": "crafting_table",
    "torches": "torch", "a torch": "torch", "torch": "torch",
}

_TABLE = r"(?:(?:the|that|this|my) )?crafting table"
_PICK = r"(?:a )?(?:wooden )?pick ?axe"
_THEN = r"(?:and then|and|then)"

# Match the natural log IDs observed by the 26.4 companion. In particular
# oak, dark oak and pale oak must never match each other by suffix.
TREE_SPECIES = ("oak", "birch", "spruce", "jungle", "acacia", "dark_oak",
                "mangrove", "cherry", "pale_oak", "poplar")
_TREE_NAMES = "|".join(name.replace("_", " ") for name in TREE_SPECIES)


def tree_species(log_id):
    if not isinstance(log_id, str) or not log_id.endswith("_log"):
        return ""
    species = log_id.removeprefix("minecraft:").removesuffix("_log")
    return species if species in TREE_SPECIES else ""


def requested_species(phrase):
    """Keep explicit species constraints through free-form interpretation."""
    names = set(re.findall(rf"\b(?:{_TREE_NAMES})\b", phrase.casefold().replace("-", " ")))
    if len(names) > 1:
        raise ValueError("Choose one kind of tree at a time.")
    return next(iter(names), "").replace(" ", "_")


# A target reference is independent of the action. Keep the selector
# through a plan instead of treating "nearest" as another filler word.
_TREE = (r"(?:(?:an?|that|this|the) )?(?:(?P<near>closest|nearest) )?(?:visible )?"
         rf"(?:(?P<species>{_TREE_NAMES})(?: tree)?|tree)"
         r"(?: (?:(?P<relative>(?:(?:that|which) is )?(?:closest|nearest)(?: to (?:me|us))?)"
         r"|(?:right )?(?:in front of me|over there|ahead|here)|(?:that )?i(?: am|'m) (?:looking|pointing) at))?")
_WOOD = r"(?:get|bring|gather|collect|harvest|mine|chop)(?: me)? (?:(?:some|more|the) )?(?:wood|logs)"
_AXE = r"(?: (?:with|using) (?:that|this|the|my|an?) axe)?"
_SPECIFIC_WOOD = re.compile(
    rf"(?:get|bring|gather|collect|harvest|mine|chop)(?: me)? (?:(?:some|more|the) )?"
    rf"(?P<species>{_TREE_NAMES}) (?:wood|logs)(?P<axe>{_AXE})")
_HARVEST = re.compile(
    rf"(?P<verb>mine|harvest|break|fell|(?:cut|chop)(?: down)?|{_WOOD} from) {_TREE}"
    rf"(?P<down> down)?(?P<axe>{_AXE})(?: now| for me)?")
_TREE_GOAL = re.compile(rf"(?P<verb>{_APPROACH}|bring me to|head (?:over )?to|walk me to|"
                        rf"(?P<find>find(?: me)?|locate|show me|where is|where's)|"
                        rf"(?P<face>look at|look towards?|turn towards?|face|aim at)) {_TREE}")


def _tree_command(text):
    text = re.sub(r"\b(dark|pale)-oak\b", r"\1 oak", text)
    wood = _SPECIFIC_WOOD.fullmatch(text)
    if wood:
        return Command("harvest", target="tree", after="axe" if wood["axe"] else "",
                       species=wood["species"].replace(" ", "_"))
    match = _HARVEST.fullmatch(text)
    if match:
        if match["down"] and match["verb"] not in {"cut", "chop", "break"}:
            return None
        action = "harvest"
    else:
        match = _TREE_GOAL.fullmatch(text)
        if not match:
            return None
        action = "face" if match["face"] else "find" if match["find"] else "approach"
    return Command(action, target="tree", after="axe" if action == "harvest" and match["axe"] else "",
                   selector="nearest" if match["near"] or match["relative"] else "",
                   species=(match["species"] or "").replace(" ", "_"))


def _survival(text: str) -> Command | None:
    animal = re.fullmatch(rf"(?:(?P<walk>{_APPROACH})|look at|look towards?|turn towards?|face|"
                          r"(?P<find>find(?: me)?|show me|locate|where is|where's|do you see|see|can you see|is there)) "
                          r"(?:(?:a|this|that|the) )?(?P<near>nearest |closest )?(?P<species>[a-z]+)", text)
    if animal and animal["species"] in LIVESTOCK:
        return Command("livestock", target=animal["species"],
                       after="walk" if animal["walk"] else "find" if animal["find"] else "look",
                       selector="nearest" if animal["near"] else "")
    tree = _tree_command(text)
    if tree:
        return tree
    harvest = re.fullmatch(rf"{_WOOD}({_AXE})", text)
    if harvest:
        return Command("harvest", target="tree", after="axe" if harvest[1] else "")
    if re.fullmatch(r"pick ?up (?:all )?(?:the |that |this )?(?:wood|logs)", text):
        return Command("pickup", target="wood")
    table = re.fullmatch(rf"(open|close|place) {_TABLE}", text)
    if table:
        return Command(f"{table[1]}_table")
    if text == "place a crafting table":
        return Command("place_table")
    if re.fullmatch(rf"(?:open {_TABLE} {_THEN} )?(?:make|craft) (?:some )?sticks "
                    rf"{_THEN} (?:(?:make|craft) )?{_PICK}", text):
        return Command("tools", target="stick,wooden_pickaxe")
    if re.fullmatch(rf"(?:open {_TABLE} {_THEN} )?(?:make|craft) {_PICK}", text):
        return Command("tools", target="wooden_pickaxe")
    if re.fullmatch(rf"(?:make|craft) (?:a )?(?:new )?stone pick ?axe {_THEN} "
                    r"(?:(?:make|craft) )?(?:a |an )?(?:new )?(?:stone )?axe", text):
        return Command("tools", target="stone_pickaxe,stone_axe")
    tool = re.fullmatch(r"(?:make|craft) (?:a )?(?:new )?(stone|wooden) (pick ?axe|axe)", text)
    if tool:
        return Command("tools", target=tool[1] + "_" + tool[2].replace(" ", ""))
    if re.fullmatch(r"(?:make|craft) (?:an? )?iron pick ?axe", text):
        return Command("tools", target="iron_pickaxe")
    if re.fullmatch(r"(?:get|go|take me|return) (?:back )?to (?:the )?surface", text):
        return Command("surface")
    if re.fullmatch(r"this is home,? remember this spot|(?:mark|remember|set|save) "
                    r"(?:this spot|here|this) as (?:my )?home|(?:mark|save|set) (?:my )?home(?: here)?", text):
        return Command("mark_home")
    if re.fullmatch(r"(?:take me|go|walk) (?:back )?home|return (?:to )?home", text):
        return Command("home")
    return None


def request_text(text: str) -> str:
    # Keep the entire request after removing a few polite forms. A prefix
    # match would accidentally accept layered or negated instructions.
    text = re.sub(r"^(?:hey |okay |ok )?(?:input ?x|luna)[, ]+", "", text)
    text = re.sub(r"^(?:would|do) you mind (turn|look|walk|jump|open|switch)ing\b", r"\1", text)
    text = re.sub(r"^(?:(?:can|could|would|will) (?:you|u) |i (?:want|need) you to |"
                  r"(?:help me|please help me) )?(?:please[, ]+)?(?:just )?", "", text)
    return re.sub(r"[, ]+please$", "", text)


# Treat a walk followed by an interaction with the same animal as one
# pursuit. Never extract it from an unrelated instruction, list or negation.
_ANIMAL_VERB = r"(?P<verb>kill|slay|take down|take out|finish off|hunt down|attack|hit)"
_ANIMAL_NOUN = (r"(?:(?:the|that|this|a|one|that one) )?(?:(?P<near>nearest|closest|nearby) )?"
                rf"(?P<kind>{'|'.join(LIVESTOCK)})"
                r"(?: (?:right )?(?:over there|there|in front of (?:me|us|you)|ahead|"
                r"(?:that )?i(?:'m| am) (?:looking|pointing|aiming) at|"
                r"(?P<relative>closest to me|nearest to me|near me|nearby)))?")
_HUNT = re.compile(rf"(?:(?:go|go ahead|go over|come over|run over|walk over)(?: and)? )?"
                   rf"{_ANIMAL_VERB} {_ANIMAL_NOUN}(?: for me)?")
_APPROACH_ANIMAL = re.compile(rf"(?:{_APPROACH}|(?:run|get) (?:(?:over|up) )?to|go after|find|chase) {_ANIMAL_NOUN}"
                              rf",? (?:and(?: then)?|then|to) {_ANIMAL_VERB} it(?: for me)?")


def _animal_request(text):
    text = re.sub(r"^(?:would|do) you mind (killing|attacking|hitting)\b",
                  lambda m: {"killing": "kill", "attacking": "attack", "hitting": "hit"}[m[1]], text)
    text = request_text(text.rstrip(".!?").replace("’", "'"))
    return re.sub(r"^i(?:'d| would) like you to (?:please )?", "", text)


def animal_command(text: str) -> Command | None:
    """Parse an explicit request about one farm animal, keeping the species."""
    text = " ".join(text.casefold().split())
    if text.rstrip(".!") in ANIMAL_COMMANDS:
        return Command("animal")
    if text.endswith("?") and not re.match(r"^(?:can|could|would|will) (?:you|u) ", text):
        return None
    phrase = _animal_request(text)
    phrase = re.sub(r"^(take|finish) (.+) (down|off|out)$",
                    lambda m: f"{m[1]} {m[3]} {m[2]}", phrase)
    phrase = re.sub(r"\b(take|finish) it (out|down|off)$", r"\1 \2 it", phrase)
    if phrase.startswith(("hit ", "attack ")):
        phrase = phrase.removesuffix(" once")
    match = _HUNT.fullmatch(phrase) or _APPROACH_ANIMAL.fullmatch(phrase)
    if not match:
        return None
    return Command("animal", target=match["kind"],
                   selector="nearest" if match["near"] or match["relative"] else "",
                   after="hit" if match["verb"] in {"hit", "attack"} else "")


def animal_intent(text: str) -> Command | None:
    """Independent evidence for an unfamiliar request translated by Luna.

    Allow conversational wording around the verb and subject. Reject
    quantities, alternate actions, qualifiers we can't verify and negation.
    """
    phrase = " ".join(text.casefold().replace("’", "'").split())
    if phrase.endswith("?") and not re.match(r"(?:can|could|will|would) you ", phrase):
        return None
    phrase = _animal_request(phrase).replace(",", " ")
    phrase = re.sub(r"\b(?:take (?:out|down)|finish off|hunt down|slay)\b", "kill", phrase)
    words = phrase.split()
    verbs = [w for w in words if w in {"hit", "attack", "kill"}]
    kinds = [w for w in words if w in LIVESTOCK]
    if len(verbs) != 1 or len(kinds) != 1 or words.index(verbs[0]) >= words.index(kinds[0]):
        return None
    index = words.index(verbs[0])
    # Require an imperative after stripping a polite request. In particular,
    # "can I kill the sheep" and "I see you hit that pig" are not orders.
    lead = {"please", "just", "quickly", "go", "ahead", "over", "and", "then", "there",
            "walk", "run", "head", "up", "move", "get", "now", "right"}
    if set(words[:index]) - lead:
        return None
    target = {"a", "this", "that", "the", "please", "you", "over", "there", "here", "right",
              "now", "for", "me", "my", "in", "of", "front", "us", "one", "closest", "nearest",
              "nearby", "near", "to", "that's", "is", "which", "can", "see", "we", "i", "am",
              "i'm", "looking", "at", "pointing", "aiming", "screen", "view", "crosshair", "quickly"}
    if set(words[index+1:]) - target - set(kinds):
        return None
    nearest = {"closest", "nearest", "nearby", "near"}.intersection(words)
    return Command("animal", target=kinds[0], selector="nearest" if nearest else "",
                   after="hit" if verbs[0] in {"attack", "hit"} else "")


def everyday(text):
    """Normalize whole phrases only. The normal parser still owns all numeric limits."""
    text = text.replace("’", "'").replace("what's ", "what is ").replace("how's ", "how is ")
    if text.startswith("tell me "):
        question = text.removeprefix("tell me ")
        if SHORTCUTS.get(question, question) in STATUS_QUESTIONS:
            text = question
    if text in SHORTCUTS:
        return SHORTCUTS[text]
    if text in DIRECTIONS:
        return DIRECTIONS[text]
    turn = re.fullmatch(r"(?:turn|look|rotate|pan|face)(?: me| the camera| my camera)? (?:to (?:the )?|to my |my )?"
                        r"(left|right|up|down)(?: (?:by )?([a-z\d -]+) degrees?)?", text)
    if turn:
        verb = "turn" if turn[1] in {"left", "right"} else "look"
        return f"{verb} {turn[1]}" + (f" {turn[2]} degrees" if turn[2] else "")
    walk = re.fullmatch(r"(?:walk|move|go) (?:for )?([\d.]+|[a-z]+) (?:seconds?|secs?)", text)
    if walk:
        return f"walk forward for {walk[1]} seconds"
    slot = re.fullmatch(r"(?:(?:switch to|use|select|choose) (?:the )?)?(?:hotbar )?slot (\w+)", text)
    if slot:
        return "select slot " + slot[1]
    ordinal = re.fullmatch(r"(?:switch to|use|select|choose) (?:my |the )?(\w+) (?:hotbar )?slot", text)
    if ordinal and ordinal[1] in _ORDINALS:
        return f"select slot {_ORDINALS.index(ordinal[1])+1}"
    small = re.fullmatch(r"(?:turn|look) (?:a little |a bit |slightly )?(?:to the )?"
                         r"(left|right|up|down)(?: a (?:little|bit)| slightly)?", text)
    if small:
        verb = "turn" if small[1] in {"left","right"} else "look"
        amount = " ten degrees" if re.search(r"\b(little|bit|slightly)\b", text) else ""
        return f"{verb} {small[1]}{amount}"
    travel = re.fullmatch(r"(?:(?:go|walk|move|head) (?:straight(?: ahead)?|ahead)|back up|"
                          r"forward|backwards?)( (?:for )?(?:[\d.]+|[a-z]+) ?(?:s|secs?|seconds?))?", text)
    if travel:
        return ("move backwards" if text.startswith("back") else "walk forward") + (travel[1] or "")
    nudge = re.fullmatch(r"(?:(?:take |move )?(?:a |one )?step (forward|back|backward)|"
                         r"(?:move|walk|go) (forward|back|backward|backwards|left|right) (?:a bit|a little))", text)
    if nudge:
        return f"move {nudge[1] or nudge[2]} for 0.35 seconds"
    # Keep the requested action distinct from locating a target or just looking.
    goal = re.fullmatch(r"(?:head (?:over )?to|bring me to|take me (?:over |up )?to|"
                        r"get me (?:close to|next to|beside)|walk me to) "
                        r"((?:(?:a|the|this|that) )?(?:(?:nearest|closest) )?"
                        r"(?:tree|cow|pig|sheep|chicken|house|door|chest|block))(?: over there)?", text)
    if goal:
        return "walk to " + goal[1]
    return text


def _amount(text):
    if re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,3})?", text):
        return float(text)
    return NUMBER_WORDS.get(text.replace("-", " "), 0)


def parse(text: str) -> Command:
    if len(text) > 180:
        raise ValueError("Command too long")
    text = " ".join(text.casefold().split())
    animal = animal_command(text)
    if animal:
        return animal
    text = everyday(request_text(text.rstrip(".?!")))
    # Correct only target words, never guess a verb, a quantity or a negation.
    text = re.sub(r"\b(?:cloest|closeest|closet|closeset|clostest) tree\b", "closest tree", text)
    text = re.sub(r"\b(?:neerest|neareast|neareset) tree\b", "nearest tree", text)
    if text in _STOPS:
        return Command("stop")
    if text in DISPLAY:
        return Command("display", target=DISPLAY[text])
    if re.fullmatch(r"(?:turn (?:on )?)?full ?bright(?:ness)?(?: on)?", text):
        return Command("display", target="bright_on")
    if re.fullmatch(r"(?:turn off full ?bright(?:ness)?|(?:turn )?full ?bright(?:ness)? off)", text):
        return Command("display", target="bright_off")
    if text in {"voice focus off", "standard mic", "voice focus on", "use my voice"}:
        return Command("display", target="focus_off" if text in {"voice focus off", "standard mic"} else "focus_on")
    if text in STATUS_QUESTIONS:
        return Command("status", target=STATUS_QUESTIONS[text])
    if re.fullmatch(r"(?:how (?:much|many) (?:cobble(?: ?stones?)?)(?: (?:do i have|have i got|are left))?"
                    r"|(?:check|count|show)(?: me)? (?:my |the )?cobble(?: ?stones?)?"
                    r"|do i have (?:any )?cobble(?: ?stones?)?)", text):
        return Command("status", target="cobblestone")
    if text in {"look straight ahead", "look forward", "level the camera", "center the camera",
                "reset my view", "look straight"}:
        return Command("orient", target="level")
    vertical = re.fullmatch(r"look (?:straight |all the way )(up|down)", text)
    if vertical:
        return Command("orient", target=vertical[1])
    if text in {"mine", "mine this", "mine that", "break this", "break that"}:
        return Command("break", target="block")
    if re.fullmatch(r"(?:break|mine|remove) (?:(?:the|a|this|that|my) )?(?:crafting table|workbench)"
                    r"(?: (?:right )?in front of me| for me)?", text):
        return Command("break", target="crafting_table")
    dirt = re.fullmatch(r"(?:mine|dig|break|remove) (?:the |a |this |that |these |those |some )?"
                        r"dirt(?: (blocks?))?(?: (?:right )?in front of me| for me)?", text)
    if dirt:
        return Command("break", target="dirt_blocks" if dirt[1] == "blocks" else "dirt")
    stock = re.fullmatch(r"how (?:many|much) (.+?) (?:do i have|have i got|are left)", text)
    if stock and stock[1] in _MATERIALS:
        return Command("status", target=_MATERIALS[stock[1]])
    simple = {"jump": "jump",
              "turn left": "left", "turn right": "right",
              "look up": "up", "look down": "down",
              "what am i looking at": "describe"}
    if text in simple:
        return Command(simple[text])
    if text in {"look around for a tree", "look around for trees", "scan for trees", "scan for a tree"}:
        return Command("scan_trees")
    from .intent_match import offline
    resource = offline(text)
    if resource:
        return resource
    survival = _survival(text)
    if survival:
        return survival
    if text in {"walk there", "go there", "walk to that spot", "walk where i am looking"}:
        return Command("approach", target="ground")
    if text in POINTED_COMMANDS:
        return Command(POINTED_COMMANDS[text], target="pointed")
    if text == "turn around":
        return Command("right", degrees=180)
    if re.fullmatch(r"open (?:the |my )?inventory", text):
        return Command("inventory")
    if re.fullmatch(r"close (?:the |my )?inventory", text):
        return Command("close", target="inventory")
    if re.fullmatch(r"open (?:the |this |that )?door", text):
        return Command("use", target="door")
    if re.fullmatch(r"equip (?:the |a |my )?sapling", text):
        return Command("equip", target="sapling")
    slot = re.fullmatch(r"select (?:hotbar )?slot ([1-9]|[a-z]+)", text)
    if slot:
        if slot[1] in NUMBERS[:9]:
            return Command("select", target=str(1 + NUMBERS.index(slot[1])))
        if slot[1].isdigit():
            return Command("select", target=slot[1])
        raise ValueError("Choose a hotbar slot from one to nine")
    block = re.fullmatch(r"(break|mine|dig|remove|place) (?:the |a |that |this )?block"
                         r"(?: (?:right )?(?:in front of me|(?:that )?i(?: am|'m) (?:looking|pointing|aiming) at|"
                         r"under (?:my |the )?crosshair|for me))?", text)
    if block:
        return Command("place" if block[1] == "place" else "break", target="block")
    craft = re.fullmatch(r"(?:make|craft) (.+)", text)
    if craft and craft[1] in _RECIPES:
        return Command("craft", target=_RECIPES[craft[1]])
    if re.fullmatch(r"(?:plant (?:(?:a|the|this|that|my) )?(?:tree|sapling)|"
                    r"place (?:(?:a|the|this|that|my) )?sapling)(?: here| in front of me)?", text):
        return Command("plant", target="tree")
    if re.fullmatch(rf"(?:leave|exit) {_HOUSE}|"
                    rf"(?:walk|go|get|take me|get me) (?:back )?(?:outside|out(?: of (?:{_HOUSE}|here))?)", text):
        return Command("exit", target="house")
    if re.fullmatch(rf"enter {_HOUSE}|(?:go|walk|get|take me) (?:inside(?: {_HOUSE})?|into {_HOUSE})", text):
        return Command("enter", target="house")
    degrees_text = r"(?:[1-9][0-9]?|[a-z]+(?:[ -][a-z]+)?)"
    reverse = re.fullmatch(rf"turn ({degrees_text}) degrees? (?:to the )?(left|right)", text)
    if reverse:
        text = f"turn {reverse[2]} {reverse[1]} degrees"
    direction = re.fullmatch(rf"(turn (?:left|right)|look (?:up|down)) (?:by )?({degrees_text}) degrees?", text)
    if direction:
        degrees = int(_amount(direction[2]))
        if not 1 <= degrees <= (90 if direction[1].startswith("turn") else 60):
            raise ValueError("Choose 1 to 90 degrees horizontally or 1 to 60 vertically")
        return Command(simple[direction[1]], degrees=degrees)
    walk = re.fullmatch(
        r"(?:(?:walk|move|go) (forwards?|back(?:wards?)?)|"
        r"(?:walk|move|go|sidestep|side step|step|strafe) (?:to the )?(left|right))"
        r"(?: (?:for )?([0-9]{1,2}(?:\.[0-9]{1,3})?|[a-z]+(?= seconds?)) ?(?:s|secs?|seconds?))?", text)
    if walk:
        duration = .6 if walk[2] else 1
        if walk[3]:
            duration = 1 if walk[3] == "a" and text.endswith("a second") else _amount(walk[3])
        if not 0.1 <= duration <= 10:
            raise ValueError("Choose a duration from 0.1 to 10 seconds")
        if walk[2]:
            return Command("strafe_" + walk[2], duration)
        return Command("back" if walk[1].startswith("back") else "forward", duration)
    if text.endswith(" and look up"):
        toward = text.removesuffix(" and look up")
        if toward.startswith("stop near "):
            toward = "walk to " + toward.removeprefix("stop near ")
        tree = _tree_command(toward)
        if tree and tree.action == "approach":
            return Command("approach", target="tree", after="up",
                           selector=tree.selector, species=tree.species)
    if re.fullmatch(rf"{_APPROACH} (?:the |that |this )?door and open it", text):
        return Command("approach", target="door", after="open")
    if re.fullmatch(r"follow (?:the |this |that )?(?:visible )?path", text):
        return Command("follow", target="path")
    target = re.fullmatch(rf"(?:(?P<find>find)|look at|look towards?|turn towards?|face|(?P<walk>{_APPROACH})) "
                          r"(?:(?:a|the|that|this) )?(?P<name>tree|house|water|chest|door)", text)
    if target:
        action = "find" if target["find"] else "approach" if target["walk"] else "face"
        if action == "approach" and target["name"] == "water":
            raise ValueError("I can look at water. Walking requires a dry route.")
        return Command(action, target=target["name"])
    raise Unrecognized("I couldn't match that locally. Use ./play for Luna or rephrase the request.")
