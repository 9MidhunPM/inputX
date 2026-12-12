"""Only explicitly supported player intents can reach the controller."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Command:
    action: str
    seconds: float = 0
    target: str = ""
    after: str = ""
    degrees: float = 0


_HOUSE = r"(?:the|that|this|a) house"
_APPROACH = (r"(?:(?:walk|go|move) (?:(?:up |over |all the way )?to|towards?|"
             r"(?:forward )?(?:until|till) (?:you|u) (?:reach|get to))|take me to|approach)")
_STOPS = {"stop", "stop now", "stop walking", "stop moving", "stop jumping", "emergency stop",
          "stop breaking", "stop crafting", "cancel", "cancel that", "never mind", "nevermind", "halt"}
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
    "planks": "planks", "wood planks": "planks", "wooden planks": "planks",
    "sticks": "stick", "a stick": "stick", "stick": "stick",
    "a crafting table": "crafting_table", "crafting table": "crafting_table",
    "torches": "torch", "a torch": "torch", "torch": "torch",
}


def request_text(text: str) -> str:
    # Keep the entire request after removing a few polite forms. A prefix
    # match would accidentally accept layered or negated instructions.
    text = re.sub(r"^(?:(?:hey )?input ?x[, ]+)?(?:(?:can|could|would) you )?(?:please[, ]+)?", "", text)
    return re.sub(r"[, ]+please$", "", text)


def _amount(text):
    if re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,3})?", text):
        return float(text)
    return NUMBER_WORDS.get(text.replace("-", " "), 0)


def parse(text: str) -> Command:
    if len(text) > 180:
        raise ValueError("Command too long")
    text = request_text(" ".join(text.casefold().split()).rstrip(".?!"))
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
    if text in {"walk there", "go there", "walk to that spot", "walk where i am looking"}:
        return Command("approach", target="ground")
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
    block = re.fullmatch(r"(break|place) (?:the |a |that |this )?block", text)
    if block:
        return Command(block[1], target="block")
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
    walk = re.fullmatch(r"(?:(?:walk|move) (forwards?|back(?:wards?)?)|(?:sidestep|side step|strafe) (left|right))"
                        r"(?: (?:for )?([0-9]{1,2}(?:\.[0-9]{1,3})?|[a-z]+(?= seconds?)) ?(?:s|seconds?))?", text)
    if walk:
        duration = _amount(walk[3]) if walk[3] else (.6 if walk[2] else 1)
        if not 0.1 <= duration <= 10:
            raise ValueError("Choose a duration from 0.1 to 10 seconds")
        if walk[2]:
            return Command("strafe_" + walk[2], duration)
        return Command("back" if walk[1].startswith("back") else "forward", duration)
    if re.fullmatch(rf"(?:{_APPROACH}|stop near) (?:the |that |this )?tree and look up", text):
        return Command("approach", target="tree", after="up")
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
    raise ValueError("Unknown command. Try jump, walk forward, turn left or stop.")
