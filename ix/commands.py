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
_COUNT = r"(?:[1-9]|1[0-6]|[a-z]+)"
_QUARRY = re.compile(
    rf"(?:collect|mine|gather) (?:"
    rf"(?:at ?least )?({_COUNT}) (?:(?:pieces|blocks) of )?cobble ?stone|"
    rf"cobble ?stone,? (?:at ?least )?({_COUNT})(?: of it)?)")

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
                          r"(?P<find>find|locate|where is|where's|do you see|can you see|is there)) "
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
    if text in {"mine down", "dig down", "mine a staircase down"}:
        return Command("mine")
    quarry = _QUARRY.fullmatch(text)
    if quarry:
        word = quarry[1] or quarry[2]
        count = int(word) if word.isdigit() else NUMBER_WORDS.get(word, 0)
        if not 1 <= count <= 16:
            raise ValueError("Choose one to sixteen cobblestone")
        return Command("quarry", target=str(count))
    if re.fullmatch(r"(?:get|go|take me|return) (?:back )?to (?:the )?surface", text):
        return Command("surface")
    if re.fullmatch(r"this is home,? remember this spot|(?:mark|remember|set) "
                    r"(?:this spot|here|this) as (?:my )?home|mark home", text):
        return Command("mark_home")
    if re.fullmatch(r"(?:take me|go|walk) (?:back )?home|return (?:to )?home", text):
        return Command("home")
    return None


def request_text(text: str) -> str:
    # Keep the entire request after removing a few polite forms. A prefix
    # match would accidentally accept layered or negated instructions.
    text = re.sub(r"^(?:(?:hey )?input ?x[, ]+)?(?:(?:can|could|would|will) (?:you|u) |"
                  r"i (?:want|need) you to |(?:help me|please help me) )?(?:please[, ]+)?", "", text)
    return re.sub(r"[, ]+please$", "", text)


def _amount(text):
    if re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,3})?", text):
        return float(text)
    return NUMBER_WORDS.get(text.replace("-", " "), 0)


def parse(text: str) -> Command:
    if len(text) > 180:
        raise ValueError("Command too long")
    text = " ".join(text.casefold().split())
    # Only a standalone instruction, before removing polite prefixes or question marks.
    if text.rstrip(".!") in ANIMAL_COMMANDS:
        return Command("animal")
    text = request_text(text.rstrip(".?!"))
    # Correct only target words, never guess a verb, a quantity or a negation.
    text = re.sub(r"\b(?:cloest|closeest|closet|closeset|clostest) tree\b", "closest tree", text)
    text = re.sub(r"\b(?:neerest|neareast|neareset) tree\b", "nearest tree", text)
    if text in _STOPS:
        return Command("stop")
    question = text.replace("what's ", "what is ")
    if question in STATUS_QUESTIONS:
        return Command("status", target=STATUS_QUESTIONS[question])
    simple = {"jump": "jump",
              "turn left": "left", "turn right": "right",
              "look up": "up", "look down": "down",
              "what am i looking at": "describe"}
    if text in simple:
        return Command(simple[text])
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
