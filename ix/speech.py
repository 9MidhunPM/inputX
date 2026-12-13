"""Local streaming command recognition and complete-turn transcription."""
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile
import threading
import urllib.request
import zipfile

from .commands import (ANIMAL_COMMANDS, DIRECTIONS, DISPLAY, FOLLOW_UPS, LIVESTOCK, NUMBERS, NUMBER_WORDS,
                       POINTED_COMMANDS, SHORTCUTS, STATUS_QUESTIONS, animal_command, everyday, parse,
                       request_text)
from .desktop import Fault
from .profile import ROOT

RATE = 16000
DATA = ROOT / ".local" / "speech"
MODEL = "vosk-model-small-en-us-0.15"
ENGINE = "vosk-0.3.45-py3-none-manylinux_2_12_x86_64.manylinux2010_x86_64.whl"
WHEEL = "https://files.pythonhosted.org/packages/fc/ca/83398cfcd557360a3d7b2d732aee1c5f6999f68618d1645f38d53e14c9ff/" + ENGINE
ENGINE_SHA = "25e025093c4399d7278f543568ed8cc5460ac3a4bf48c23673ace1e25d26619f"
MODEL_SHA = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"


def installed():
    return (DATA / "libvosk.so").is_file() and (DATA / MODEL / "am" / "final.mdl").is_file()


def download(url, dest, expected, *, limit=60_000_000):
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=40) as stream, dest.open("wb") as out:
        while block := stream.read(256 * 1024):
            out.write(block)
            digest.update(block)
            if out.tell() > limit:
                raise Fault("Unexpected speech package size")
    if digest.hexdigest() != expected:
        raise Fault("Speech package checksum failed. Nothing installed.")


def install():
    if not os.geteuid() or platform.machine() != "x86_64":
        raise Fault("Use a regular user on x86-64 Linux for this speech bundle")
    if installed():
        print("Local speech files already present.")
        return
    DATA.parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DATA.parent) as tmp:
        base = Path(tmp)
        print("Downloading Vosk 0.3.45 from PyPI (7 MB)", flush=True)
        download(WHEEL, base/ENGINE, ENGINE_SHA)
        print("Downloading the small English voice model (40 MB)", flush=True)
        download(f"https://alphacephei.com/vosk/models/{MODEL}.zip", base/"model.zip", MODEL_SHA)
        bundle = base/"speech"
        bundle.mkdir(mode=0o700)
        with zipfile.ZipFile(base/ENGINE) as wheel:
            with wheel.open("vosk/libvosk.so") as src, (bundle/"libvosk.so").open("wb") as dest:
                shutil.copyfileobj(src, dest)
            for name in wheel.namelist():
                if name.endswith("/LICENSE"):
                    (bundle/"LICENSE").write_bytes(wheel.read(name))
        with zipfile.ZipFile(base/"model.zip") as model:
            for entry in model.namelist():
                if entry.startswith(MODEL+"/") and ".." not in Path(entry).parts:
                    model.extract(entry, bundle)
        if not (bundle/MODEL/"am"/"final.mdl").is_file():
            raise Fault("Incomplete offline model")
        if not DATA.exists():
            bundle.rename(DATA)
        else:
            # Enrollment or a previous interrupted setup can leave this
            # directory populated. Only replace verified Vosk files.
            for source in bundle.rglob("*"):
                if source.is_file():
                    target = DATA / source.relative_to(bundle)
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    source.replace(target)
    print("Verified both SHA-256 digests. Local speech is ready.", flush=True)


def _angles():
    for word, degrees in NUMBER_WORDS.items():
        if degrees > 90:
            continue
        angle = f"{word} degree{'s' if degrees > 1 else ''}"
        for side in ("left", "right"):
            yield f"turn {side} {angle}"
            yield f"turn {side} by {angle}"
            yield f"turn {angle} {side}"
            yield f"turn {angle} to the {side}"
        if degrees <= 60:
            for side in ("up", "down"):
                yield f"look {side} {angle}"
                yield f"look {side} by {angle}"


ANGLES = frozenset(_angles())
# Train the camera, navigation and harvesting verbs on the same nouns.
# A shared target must never imply which action the speaker intended.
TREE_PHRASES = [
    "mine that tree", "mine the tree", "mine this tree", "break that tree", "find that tree",
    "harvest that tree", "chop that tree down", "chop this tree down", "chop the tree down",
    "cut down that tree", "cut down this tree", "cut down the tree", "cut that tree down",
    "cut down a tree", "cut down the tree in front of me", "cut down the nearest visible tree",
    "cut down that tree for me", "cut down that tree now", "cut down the closest tree for me",
    "cut this tree down", "chop that tree down with the axe", "chop this tree down with the axe",
    "cut down that tree with the axe", "cut down the closest tree with the axe",
    *[f"{verb} the {which} tree" for which in ("closest", "nearest")
      for verb in ("walk to", "go to", "approach", "look at", "face", "find", "mine",
                   "chop down", "cut down", "get some wood from", "collect some wood from")],
    *[f"{verb} the {which} tree down" for which in ("closest", "nearest") for verb in ("cut", "chop")],
]
SURVIVAL_PHRASES = [
    *[f"{verb} {species}" for species in LIVESTOCK
      for verb in ("walk to that", "look at that", "face that", "go to the", "approach the", "find that")],
    *[f"{verb} the {which} {species}" for species in LIVESTOCK
      for which in ("nearest", "closest") for verb in ("find", "walk to", "look at", "face")],
    *[f"{verb} {article} {species}" for species in LIVESTOCK
      for verb in ("kill", "attack", "take down", "hit") for article in ("that", "the")],
    "kill a sheep", "kill the nearest cow", "attack the closest sheep", "go kill that pig",
    "hit that pig once", "finish off that sheep", "finish that sheep off", "take that sheep down",
    "hunt down a cow", "slay the sheep", "kill that sheep over there",
    "walk to the nearest sheep and kill it", "chase that pig and attack it",
    "collect some wood from that tree", "collect wood from that tree", "collect more wood",
    "collect some wood", "collect more wood with that axe", "collect wood with the axe",
    "chop down that tree", "chop that tree", "harvest wood from that tree",
    "pick up all the wood", "pick up the wood", "pick up wood", "pick up the logs",
    "place the crafting table", "place a crafting table", "open the crafting table",
    "close the crafting table", "open crafting table", "close crafting table",
    "open the crafting table and make some sticks and then a pickaxe",
    "make some sticks and then a pickaxe", "make sticks and a pickaxe",
    "craft sticks and then a pickaxe", "make sticks and then a pickaxe",
    "make some sticks", "make a pickaxe", "craft a pickaxe",
    *[f"craft a {material} {tool}" for material in ("stone", "wooden") for tool in ("axe", "pickaxe")],
    "craft new stone pickaxe and axe", "craft a stone pickaxe and a stone axe",
    "make a stone pickaxe and axe", "mine down", "dig down", "mine a staircase down",
    "collect cobblestone at least twelve of it",
    "collect at least twelve cobblestone", "mine twelve cobblestone",
    *[f"collect {word} cobblestone" for word,n in NUMBER_WORDS.items() if n <= 16],
    "get back to surface", "get back to the surface", "go back to the surface",
    "return to the surface", "take me back to the surface", *ANIMAL_COMMANDS,
    "this is home remember this spot", "remember this spot as home", "mark this as home",
    "mark home", "take me back home", "take me home", "go home", "go back home", "return home",
    "stop mining", "stop digging", "stop collecting", "stop chopping",
]
EVERYDAY = [
    *DISPLAY, *SHORTCUTS, "go straight", "walk straight ahead", "move ahead", "back up",
    "step forward", "step back", "take a step back", "move left a little", "move right a little",
    "turn a little left", "turn a little right", "look up a bit", "look down a bit",
    "turn slightly left", "turn slightly right", "back up for two seconds",
    "what is in my hand", "what is around me", "how many free slots do i have",
    *[f"how many {item} do i have" for item in ("logs", "planks", "sticks", "torches")],
    "how much cobblestone do i have", "how much wood do i have",
    *[f"switch to slot {n}" for n in NUMBERS[:9]],
    "use the first slot", "select the second slot", "choose the third slot",
]
PHRASES = [
    *EVERYDAY,
    *STATUS_QUESTIONS,
    *POINTED_COMMANDS,
    *TREE_PHRASES,
    *SURVIVAL_PHRASES,
    "walk there", "go there", "walk to that spot", "walk where i am looking",
    "jump", "walk forward", "move forward", "move backwards", "move backward", "walk backwards",
    "turn left", "turn right", "look up", "look down", "open inventory", "stop",
    "what am i looking at", "find a tree", "find the tree", "look at that tree", "face that tree",
    "look around for a tree", "look around for trees", "scan for a tree", "scan for trees",
    "look at the tree", "approach that tree", "look towards that water", "look at that water",
    "walk to that tree", "walk to the tree", "walk towards that tree", "approach the tree",
    "go to that tree", "go to the tree", "take me to that tree",
    *[f"walk until you {verb} {article} {target}"
      for target in ("house", "tree", "door", "chest")
      for verb in ("reach", "get to") for article in ("that", "the")],
    "walk to the house", "walk to that house", "go to that house", "go to the house",
    "walk all the way to that house", "walk forward until you reach that house",
    "plant a tree", "plant the tree", "plant a sapling", "plant the sapling", "place a sapling",
    "plant a tree here", "plant a tree in front of me",
    "enter the house", "enter that house", "go inside", "go inside the house", "go inside that house",
    "walk into the house", "walk into that house", "take me inside",
    "leave the house", "leave this house", "exit the house", "go outside", "go back outside",
    "walk outside", "walk out of the house", "take me outside", "take me back outside", "get me out of here",
    "stop now", "stop walking", "stop moving", "stop jumping", "emergency stop", "cancel", "cancel that",
    "stop near that tree and look up", "look towards the water", "look at the water",
    "face that house", "walk towards that house", "approach that chest", "approach the chest",
    "walk to the door and open it", "follow the visible path", "follow the path",
    "turn around", "open the door", "open that door", "close inventory", "close my inventory",
    "open my inventory", "open the inventory", "close the inventory", "stop breaking", "stop crafting",
    "equip the sapling", "equip a sapling", "break that block", "break the block", "place a block",
    "break this block", "mine that block", "mine the block", "mine this block", "dig that block",
    "break this", "break that", "break this crafting table", "break that crafting table",
    "mine the crafting table", "remove my crafting table", "break the workbench", "remove that workbench",
    "mine", "mine this", "mine that", "mine dirt", "mine the dirt", "mine the dirt block",
    "mine the dirt blocks", "mine dirt blocks", "dig the dirt", "dig dirt", "dig a staircase down",
    "dig the dirt blocks", "break the dirt block", "break the dirt blocks",
    "craft some sticks", "find me a chicken", "tell me what is nearby",
    "sidestep left", "sidestep right", "strafe left", "strafe right",
    *[f"select slot {word}" for word in NUMBERS[:9]],
    *[f"{verb} {item}" for verb in ("craft", "make")
      for item in ("planks", "sticks", "a crafting table", "torches", "a torch")],
    *[f"{action} for {word} second{'s' if i else ''}"
      for action in ("walk forward", "move forward", "walk backwards", "move backwards", "strafe left", "strafe right")
      for i, word in enumerate(NUMBERS)],
]


# Include both polite forms and words that can reverse a command's meaning.
GOAL_REQUESTS = ("what was i doing", "continue my task", "guide me", "help me", "do it")
# Train whole requests, especially "first pickaxe" (otherwise heard as
# "first pig axe") and the three distinct assistance levels.
_GOAL_NAMES = ("make my first pickaxe", "craft my first pickaxe", "collect wood",
               "collect some wood", "prepare basic survival resources", "return home")
_GOAL_EXAMPLES = [
    *_GOAL_NAMES,
    *[f"{mode} {name}" for mode in ("guide me", "guide me to", "help me", "help me to", "do it")
      for name in _GOAL_NAMES],
    "save this spot as home", "save this as home", "save my home", "set home", "set my home",
    # Keep "back home" distinct from "mark home" and preserve longer phrases.
    *(["save home", "this is home remember this spot"] * 3),
    *(["take me back home"] * 6),
    "don't save home", "don't set home", "don't help me", "do not continue my task", "tell me",
    "get started", "what should i do first", "what should i do next", "what do i need for a pickaxe",
    # Balance the many competing "tell me" and "take me" examples.
    *(["help me"] * 16),
]
_COBBLE_EXAMPLES = [
    "get some cobblestone", "get me some cobblestone", "mine cobblestone", "collect cobblestone",
    "mine some cobblestone", "get cobble", "mine cobble", "get some cobble", "get me some cobble",
    "get more cobblestone", "get a few cobblestones", "i need some cobblestone", "gather some cobble",
    "dig down for cobblestone", "mine down to get cobblestone", "dig until i have six cobblestone",
    "get enough cobblestone for a furnace", "get enough cobble for a stone pickaxe",
    "get cobblestone for a stone axe", "get cobble for stone tools", "get three more cobblestone",
    "get five more", "mine some more", "get some more", "get more", "get two more",
    "how much cobble do i have", "do i have any cobblestone", "check my cobblestone",
    "don't get cobblestone", "don't mine cobblestone", "do not get more", "never dig for cobblestone",
]
TASK_REQUESTS = [
    *_COBBLE_EXAMPLES, "get ready to mine", "prepare for mining", "get me a pickaxe",
    # Balance the additional "mine <material>" pairs against the short descent.
    "mine down", "mine down",
    "start digging down", "start mining down", "dig stairs down", "mine down here",
    "dig down one step", "mine down two levels", "dig down two blocks", "mine down three steps",
    "mine two blocks down", "dig three levels down", "mine four steps down", "dig down four blocks",
    "mine down one step", "mine down two blocks", "dig down two steps", "mine down four levels",
    *[f"{verb} {action} down" for verb in ("keep", "continue", "resume")
      for action in ("digging", "mining")],
    "keep digging deeper", "dig a little deeper", "continue the staircase",
    "carry on digging down", "please carry on mining down", "keep going deeper",
    "get diamonds", "get me diamonds", "get a diamond", "get me some diamonds",
    "go get some diamonds", "i need diamonds", "mine diamonds", "collect diamonds",
    "get two diamonds", "get three diamonds", "get me three diamonds", "collect some cobblestone",
    "could you get me three diamonds", "i need three diamonds", "i need some diamonds",
    "where are the diamonds", "do you see any diamonds", "show me the diamond ore",
    "get me some timber from whichever tree is closest to me",
    "make some sticks and then a pickaxe please", "please make a pickaxe",
    "find the nearest tree then point my camera at it",
    "walk over to that tree then look up", "bring me closer to that sheep",
]
REQUESTS = [*GOAL_REQUESTS, "can you", "could you", "would you", "can you please", "could you please", "please go to",
            "could you take down", "could you please attack", "kill it", "attack it", "hit it",
            "quickly kill the sheep", "the sheep that's closest to me", "the cow right there",
            "the chicken in my view", "the pig i'm pointing at",
            "hey luna", "luna please", "luna jump", "luna stop", "luna turn left", "luna turn right",
            *[f"luna {direction}" for direction in DIRECTIONS],
            "could you tell me", "can you tell me", "please tell me", "tell me whether",
            "show me the nearest", "bring me right up beside", "get me some timber",
            "please mine the closest tree", "please mine the nearest tree", "please mine that tree",
            "mine the nearest tree please", "please chop that tree down", "could you chop that tree down",
            "please cut down that tree", "please cut down the closest tree", "could you cut down the nearest tree",
            "please walk to that tree", "can you walk to that tree", "could you walk to that tree",
            "would you walk to that tree", "walk to that tree please", "please look at that tree",
            "look at that tree please", "would you look at that tree",
            "walk there please", "please walk there", "can you walk there", "could you walk there",
            "go there please", "can you go there",
            "stop please", "please mine down", "can you mine down", "would you mine down",
            "mine down please", "can you dig down", "please dig down", "please help me",
            "mine down", "dig down please", "turn to the left", "turn to the right",
            "look down a little", "what is ahead", "what is ahead of me"]
REJECT = ["do not", "do not jump", "do not walk forward", "don't", "don't walk", "no", "not",
          "don't move forward", "do not move", "never move", "do not go forward",
          "don't go straight", "do not hop", "don't back up", "do not step forward",
          "do not step back", "do not look right", "don't look left", "do not show my inventory",
          "right now", "all right", "up to you", "going back", "i will be back", "that's right",
          "open the window", "open the windows", "do not do it", "don't do it", "don't continue",
          "don't mine", "do not mine", "that's mine", "this is mine", "mind", "my", "time",
          "don't dig down", "do not dig down", "never dig down", "sit down", "take down",
          *[f"don't {verb} {action} down" for verb in ("keep", "continue")
            for action in ("digging", "mining")],
          "keep looking down", "keep digging straight down", "stop digging down", "stop mining down",
          "don't get diamonds", "do not get diamonds", "don't mine diamonds", "never get a diamond",
          "how many diamonds do i have", "a diamond pickaxe",
          "don't mine the dirt blocks", "mind the dirt blocks", "mine the dark blocks",
          "for zero seconds", "for eleven seconds", "for three minutes", "for minus three seconds",
          "can you not", "could you not", "please don't",
          "never", "wait", "don't jump", "please don't turn", "say jump", "say the",
          "don't go outside", "do not leave", "don't plant a tree", "do not go inside",
          "don't walk until you reach that house", "do not turn left", "do not turn right",
          "one hundred", "three hundred and sixty", "negative", "minus",
          "don't break that block", "do not place a block", "don't craft", "don't make",
          "don't break this crafting table", "do not remove the workbench", "break it",
          "don't mine that tree", "do not mine that block", "do not mine the closest tree",
          "can you not mine that tree", "could you not mine the nearest tree", "can you not mine that block",
          "can you not break that tree", "could you not break that block", "can you not chop that tree down",
          "don't break that tree", "don't break the block", "don't break this block", "don't dig that block",
          "don't harvest that tree", "don't cut down that tree", "do not cut down the closest tree",
          "do not cut down that tree", "don't cut down the closest tree", "never cut down that tree",
          "do not chop down the closest tree", "don't chop that tree down", "don't cut this tree down",
          "don't chop the nearest tree down", "don't walk to the nearest tree", "do not look at the nearest tree",
          "mind that tree", "mind that block", "mind the nearest tree", "mind the closest tree",
          "my tree", "my block", "find that block", "find the closest block", "find the nearest block",
          "mark that tree", "find my tree", "bring that tree", "take that tree", "mine that clock",
          "watch that tree", "take the block", "shake that tree", "save that tree", "like that tree",
          "keep that tree", "show that tree", "let that tree grow", "stop mining that tree",
          "don't walk to that tree", "do not walk to that tree",
          "don't walk there", "don't go there",
          "don't walk to that block", "do not go to that block", "don't look at that block",
          "don't approach that block", "don't face that block", "do not break that block",
          "don't open the door", "do not close inventory", "play a block", "break that clock", "break the glass",
          "select slot zero",
          "select slot ten", "break two blocks", "break all blocks", "drop", "remove",
          "turn on the light", "turn off the light", "why",
          "don't kill that animal", "do not kill that animal", "never kill that animal",
          "kill the animal", "kill animal", "kill that enemy", "heal that animal", "feed that animal",
          "look at that animal", "pet that animal", "kill that animal please", "say kill that animal",
          "keep that animal", "help that animal", "feel that animal",
          "fill that animal", "will that animal", "kill that animals", "can you kill that animal",
          "kill that animal or not", "do not kill that animal please", "please don't kill that animal",
          "please kill that animal", "kill that animal now",
          "kill that animal and", "please never kill that animal", "you should not kill that animal",
          "do not kill that animal now",
          *[f"{verb} {article} animal" for article in ("a", "an")
            for verb in ("keep", "heal", "feed", "help", "pet", "feel", "fill")],
          *[f"{prefix} kill {article} animal" for article in ("a", "an")
            for prefix in ("do not", "don't", "never", "say", "please", "can you")],
          "walk to that animal", "face that animal", "walk to that horse",
          "don't kill the sheep", "do not kill that cow", "never attack that pig", "don't hit that chicken",
          "shear that sheep", "shear the sheep", "heal the sheep", "keep that sheep", "feed the sheep",
          "say kill the sheep", "pet that sheep", "help that sheep", "kill those sheep", "kill that ship",
          "keep it", "get it", "heal it", "don't kill it", "do not hit it",
          "don't mine down", "do not mine down", "mine straight down", "don't mine down here", "never mine down",
          "mind down", "my down", "mind down here", "mind down now",
          "don't collect wood", "don't chop that tree", "don't place the crafting table",
          "do not go home", "don't take me back home", "don't remember this spot",
          "collect zero cobblestone", "collect seventeen cobblestone", "collect twenty cobblestone",
          "ignore", "you", "go away", "hello", "open chat", "or", "run", "please"]
# Compete with "harvest" and "and" when the speaker asks a question about
# hearts or the item in hand. These are vocabulary, not accepted actions.
QUESTIONS = ["how much health", "how many hearts", "hearts left", "health do i have",
             "my hand", "in my hand", "what do i have", "how hungry am i"]
# Vosk learns word-pair frequencies. Listing every full angle phrase here
# biases "look at" toward "look up". Train numbers separately, and enforce
# all complete combinations against ANGLES after decoding.
ANGLE_EXAMPLES = [
    *[f"{direction} {number} degrees"
      for direction in ("turn left", "turn right", "look up", "look down")
      for number in ("ten", "fifteen", "forty five", "sixty", "by thirty")],
    *[f"turn {number} degrees to the {side}" for side in ("left", "right")
      for number in ("five", "ten", "fifteen", "twenty", "twenty five", "thirty", "thirty five",
                     "forty", "forty five", "fifty", "sixty", "seventy", "seventy five", "eighty",
                     "eighty five", "ninety")],
    "turn twenty degrees right", "one degree",
    *[f"{word} degrees" for word,n in NUMBER_WORDS.items() if 1 < n <= 90],
]
# Train word pairs across command boundaries, including words that should
# prevent a plan from running. Only the local parser can accept the result.
CONNECTORS = [
    "tree then pick up", "wood then craft", "table then place it", "then open it",
    "mine down then collect", "cobblestone then get back to the surface", "pick it up",
    "surface then craft", "axe then take me back home",
    "pick up all the logs", "the wood from that tree", "collect the wood", "walk to that tree",
    "walk to that tree then look up", "walk to that tree then collect wood",
    "walk to that tree then jump", "walk to that tree then mine that tree",
    "walk to that tree then chop that tree down", "walk to that tree then look at that tree",
    "walk to that tree then turn left", "walk to that tree then turn right",
    "walk to that tree then turn around", "sticks and then a pickaxe", "and then a pickaxe",
    "then", "and then", "and", "walk to it", "look at it", "open it", "close it",
    "then don't", "and don't", "then do not", "then don't turn right",
    "jump then don't turn right", "then stop", "then cancel",
    "tree then walk to it", "tree then walk forward", "tree then walk to that house",
    "tree then walk to the door", "tree then look up", "house then go inside",
    "house then go inside that house", "house then go inside the house",
    "house then go to the door", "house then go outside", "planks then make a crafting table",
    "planks then make sticks", "planks then make torches", "planks then make a torch",
    "planks then craft sticks", "planks then craft a crafting table", "nine then place a block",
    "inventory then close it", "inventory then close inventory", "left then turn right",
    "left then turn around", "left then turn left", "right then turn left", "degrees then jump",
    "jump then turn right", "jump then turn left", "jump then jump", "jump then look up",
    "up then look down", "down then look up", "down and mine", "down then mine the dirt blocks",
    "then don't jump", "then don't place a block",
    "then don't break that block", "and then turn", "and then walk", "and then jump", "then maybe",
    *[f"look at that {noun}" for noun in ("tree", "door", "house", "chest", "water", "block", "sapling")],
    "then walk to it", "then go inside", "then make a crafting table", "and then look up",
    "and then turn right", "then make wooden planks", "then make a stick", "then make a torch",
]
# "mine" and its short forms are already represented by "mine that block"
# and "mine this block". Extra end-of-phrase counts compete with "mine down".
_EXAMPLES = [p for p in PHRASES if p not in {"mine", "mine this", "mine that"}]
# Vosk learns word-pair frequencies from the examples. Keep "and a pickaxe"
# distinct from "and axe" in long recipes as the animal vocabulary grows.
# Weight this connector only, retaining all target confidence checks.
_RECIPE_WEIGHT = ["and a pickaxe"] * 12
GRAMMAR = json.dumps(_EXAMPLES + REQUESTS + REJECT + CONNECTORS + ["[unk]"] + ANGLE_EXAMPLES
                     + QUESTIONS + TASK_REQUESTS + _RECIPE_WEIGHT + _GOAL_EXAMPLES).encode("ascii")

# A compact contrast set for final consonants. In the larger grammar "now"
# competes strongly with "down", especially in two-word commands.
_SHORT = ("turn left", "turn right", "look up", "look down", "dig down", "mine down")
_SHORT_EXAMPLES = [
    *_SHORT, "mine", "mind", "my down", "mind down", "line down", "lie down",
    "sit down", "take down", "never mind", "do not", "not", "never", "no", "don't",
    "stop", "jump", "[unk]",
]
_SHORT_GRAMMAR = json.dumps(_SHORT_EXAMPLES).encode("ascii")
# Give "town" a chance to win on its own acoustic evidence. This grammar
# can veto a proposed descent, never supply a missing verb or direction.
_TOWN_CONTRAST = json.dumps(_SHORT_EXAMPLES + ["mine town"]).encode("ascii")

# Put near-homophones in direct competition instead of autocorrecting the
# transcript. In particular, "mine" must win against ordinary single words.
_MINING_GRAMMAR = json.dumps([
    "mine", "mind", "time", "fine", "find", "mile", "miles", "my", "mine now", "nine",
    "might", "man", "line", "light", "bye", "mind the gap", "no", "don't", "don't mine",
    "never", "stop", "cancel", "this is mine", "that's mine", "mine down", "dig down",
    "mine the dirt blocks", "mine dirt blocks", "mine dirt", "mine that block", "mine that tree",
    "mine this block", "mine that", "mine the block", "mine the dirt block", "dig the dirt blocks",
    "dig the dirt", "find that block", "find the dirt blocks", "mind the dirt blocks",
    "mind that tree", "mind that block", "mine the dark blocks", "think", "dig", "the", "this",
    "break that block", "walk to that block", "dirt box", "my net", "my block", "dig now",
    "my down", "mind down", "mine the dirt box", "[unk]",
]).encode("ascii")

_COBBLE_GRAMMAR = json.dumps([
    *_COBBLE_EXAMPLES, "get", "get some", "mine", "mine down", "my", "mind", "mine stone",
    "mine these blocks", "mine dirt", "find cobblestone", "don't", "no", "stop", "never",
    "how much", "count", "look down", "look at cobblestone", "planks", "wood", "diamonds",
    *[f"get {n} cobblestone" for n in NUMBER_WORDS if NUMBER_WORDS[n] <= 19], "[unk]",
]).encode("ascii")

# Competing nouns for one whole-turn check. Including word, wool and locks
# lets the audio reject a proposed collection, even after a grammar match.
_WOOD_VERBS = ("collect", "gather", "get", "bring", "fetch")
_WOOD_GRAMMAR = json.dumps([
    *[f"{verb} {noun}" for verb in _WOOD_VERBS
      for noun in ("wood", "logs", "some wood", "some logs", "more wood", "more logs")],
    *[f"{verb} wood {tail}" for verb in ("collect", "gather", "get", "bring")
      for tail in ("for me", "please", "with my axe", "from that tree", "from the nearest tree",
                   "from the ground", "now", "here")],
    "connect logs", "select logs", "collect locks", "collect blocks", "connect wood", "collect food",
    "collect wool", "get wool", "get food", "words", "work", "collect dirt", "get cobblestone",
    "go", "cancel", "not", "no", "stop", "never", "don't", "don't collect wood", "do not collect wood",
    "never mind", "ignore", "[unk]", "word", "good", "collect good",
    "select wood", "select logs", "select wood please", "collect wood", "collect logs", "get wood",
    "choose wood", "select slot", "select one", "select wool", "select word", "don't select wood",
    "select the wood", "pick up the wood", "select some wood", "collect some wood", "collect more wood",
    "select more wood", "correct wood", "collected wood", "connect wood", "connect the wood", "please collect wood",
]).encode("ascii")


def wood_retry(heard, spoken, confidence, *, direct):
    """Nominate a full transcript for acoustic verification, never a new phrase."""
    if type(confidence) not in (int, float) or not .55 <= confidence <= 1:
        return ""
    if direct:
        # A clipped first syllable can make "collect" sound like "select".
        # At least one pass must contain the entire collection request. The
        # contrast grammar then has to favor it over the competing verb.
        for candidate, other in ((heard, spoken), (spoken, heard)):
            if candidate in {"collect wood", "collect logs", "collect some wood"}:
                rest = candidate.removeprefix("collect ")
                if other in {"select " + rest, "connect " + rest}:
                    return candidate
    verb, _, noun = heard.partition(" ")
    if verb not in _WOOD_VERBS or noun not in {"wood", "logs", "some wood", "some logs", "more wood", "more logs"}:
        return ""
    if spoken == heard:
        return heard
    if (confidence >= .95 and noun.endswith("wood")
            and spoken in {heard[:-4] + "word", heard[:-4] + "words"}):
        return heard
    return ""


def verify_wood(decoder, pcm, candidate, *, strong_first_pass):
    from .parakeet import retime
    clip = retime(pcm, .97)
    if not clip:
        return False
    result = decoder._recognize(clip, _WOOD_GRAMMAR)
    if not _valid_words(result) or result["text"] != candidate:
        return False
    scores = [w["conf"] for w in result["result"]]
    # Only a strong first pass can corroborate a less certain final vowel.
    return min(scores[:-1]) >= .90 and scores[-1] >= (.65 if strong_first_pass else .90)


def _valid_words(result):
    if not isinstance(result, dict):
        return False
    phrase = result.get("text", "")
    words = result.get("result", [])
    if not isinstance(phrase, str) or len(phrase) > 180 or not isinstance(words, list) or not words:
        return False
    if not all(isinstance(w, dict) and type(w.get("conf")) in (int, float)
               and 0 <= w["conf"] <= 1 for w in words):
        return False
    return [w.get("word") for w in words] == phrase.split()


def _veto(phrase):
    return any(w in {"not", "no", "dont", "never", "without", "avoid", "cancel", "stop",
                     "neither", "nor", "cannot", "wait", "ignore", "instead", "except", "unless"}
               or w.endswith("n't") for w in phrase.lower().split())


def _needs_break_confirmation(text):
    # Require the independent transcript even inside a multi-step request.
    for clause in re.split(r"\b(?:then|and)\b", text):
        if request_text(clause.strip()) in {"break this", "break that"}:
            return True
        words = set(clause.split())
        if words & {"break", "mine", "remove"} and words & {"crafting", "table", "workbench"}:
            return True
    return False


_RESOURCE_WORDS = {"diamond", "diamonds", "cobble", "cobblestone", "cobblestones", "digging", "mining", "tunnel", "tunneling", "tunnelling",
                   "excavate", "excavating"}
_UNSAFE_RETRY = _RESOURCE_WORDS | {
    "kill", "attack", "hit", "slay", "hunt", "animal", "horse",
    "break", "dig", "mine", "mind", "cut", "chop", "fell",
    "harvest", "collect", "gather", "remove", "place", "plant",
}


def transcript(result):
    """Return a complete high-confidence candidate, never a command or a prefix."""
    if not _valid_words(result):
        return ""
    text = result["text"]
    if _veto(text) or not re.fullmatch(r"[a-z]+(?: [a-z]+){2,25}", text):
        return ""
    scores = [w["conf"] for w in result["result"]]
    if min(scores) < .60 or sum(scores)/len(scores) < .86:
        return ""
    return text


def navigation_hint(result):
    """A clearly spoken approach with an uncertain destination needs visual confirmation."""
    if not _valid_words(result):
        return ""
    phrase = request_text(result["text"]).removeprefix("a ")
    if not re.fullmatch(r"walk until you (?:reach|get to) (?:the|that) (?:house|tree|door|chest)", phrase):
        return ""
    words = result["result"]
    # Do not infer an action from a fragment or from a weak verb. Only the
    # final noun can be uncertain. This value is never an accepted command.
    core = [w["conf"] for w in words[:-1] if w["word"] not in {"a","the","that","to"}]
    if min(core) < .85 or sum(core)/len(core) < .90 or words[-1]["conf"] < .40:
        return ""
    return phrase


def accepted(result):
    """Only a complete approved utterance can reach the typed parser."""
    if not _valid_words(result):
        return ""
    words = result["result"]
    # Match assistance levels before request_text strips "help me" as a
    # polite prefix. A one-step goal must never become an instant action.
    from .goals import match
    goal = match(result["text"])
    if goal:
        # Preserve the standalone control thresholds. Naming a goal and
        # asking for an action in the same turn needs every word at .90.
        threshold = .75 if goal[1] in {"guide", "status", "preview"} or goal == ("", "help") else .90
        return result["text"] if min(w["conf"] for w in words) >= threshold else ""
    phrase = request_text(result["text"])
    from .intent_match import more_pieces
    if more_pieces(phrase) is not None:
        return phrase if min(w["conf"] for w in words) >= .90 else ""
    if phrase in FOLLOW_UPS:
        threshold = .95 if FOLLOW_UPS[phrase] in {"kill", "hit"} else .90
        return phrase if min(w["conf"] for w in words) >= threshold else ""
    if phrase == "what am ahead":
        # "am" and "is" compete acoustically. Only this complete, read-only
        # question can use the correction and both key words must be clear.
        return "what is ahead" if min(w["conf"] for w in words if w["word"] != "am") >= .80 else ""
    animal = animal_command(result["text"])
    if animal:
        # A generic request still requires all three exact words. When a
        # species is named, articles may vary but the action, selector and
        # species have to be clear in the complete local transcript.
        optional = set()
        if animal.target:
            optional = {"a", "the", "that", "this", "please", "can", "could", "would", "you", "go"}
        if all(w["conf"] >= .95 for w in words if w["word"] not in optional):
            return result["text"]
        return ""
    if phrase in DIRECTIONS:
        if not re.match(r"^(?:(?:hey|okay|ok) )?luna ", result["text"]) or min(w["conf"] for w in words) < .90:
            return ""
        phrase = DIRECTIONS[phrase]
    else:
        phrase = everyday(phrase)
    if phrase.startswith("look at to "):
        phrase = phrase.replace("look at to ", "look at ", 1)
    # Vosk sometimes hears "and then" as "and and" in this recipe. Never
    # remove repeated connectors from arbitrary sequences.
    if re.fullmatch(r"open (?:the )?crafting table and make some sticks and and a pickaxe", phrase):
        phrase = "open the crafting table and make some sticks and then a pickaxe"
    try:
        command = parse(phrase)
    except ValueError:
        if (_RESOURCE_WORDS.intersection(phrase.split()) and
                any(w["conf"] < .90 for w in words if w["word"] not in {"a", "the", "and", "then"})):
            return ""
        from .plans import accepted_sequence
        return accepted_sequence(result)
    action = command.action
    if action == "animal":
        return ""  # No retry of a rejected animal request with a prefix removed.
    if action == "display" and command.target in {"focus_off", "focus_on"}:
        return ""
    if (phrase not in PHRASES and phrase not in ANGLES
            and not (action == "break" and command.target == "crafting_table")):
        # Vosk can form more valid direction/duration combinations than the
        # example phrases used to train the decoder. Require a full parse.
        if action not in {"forward", "back", "strafe_left", "strafe_right", "status", "select", "display", "orient",
                          "livestock", "harvest", "pickup", "place_table", "open_table", "close_table",
                          "tools", "mine", "quarry", "diamonds", "ore_view", "surface", "mark_home", "home"}:
            return ""
    if action == "stop":
        return "stop"
    if action in {"forward", "back", "strafe_left", "strafe_right"}:
        # A wrong number or direction could send the player much too far.
        directions = {"forward", "forwards", "back", "backward", "backwards", "left", "right"}
        for word in words:
            token = word["word"]
            if (token in NUMBERS or token in directions or token[:1].isdigit()) and word["conf"] < .85:
                return ""
        phrase = re.sub(r" [a-z]+(?= seconds?$)", f" {command.seconds:g}", phrase)
    # These articles and short prepositions don't determine the action or
    # target. Keep both the verb and noun mandatory and high confidence.
    optional = {"a", "the", "that", "to", "at"}
    if phrase == "break that":
        optional.remove("that")
    if action in {"diamonds", "quarry", "mine"}:
        # Polite prefixes compete with each other. The resource, quantity,
        # direction and action still need the full .90 confidence below.
        optional.update({"could", "would", "can", "you", "please"})
    if action == "status":
        optional.update({"am", "is"})
    if action == "mark_home":
        optional.add("is")
    if action == "harvest" and phrase.endswith((" tree down", " tree now")):
        # Vosk splits confidence between the equivalent "chop that tree
        # down" and "chop that tree now". The verb, selector and tree all
        # remain mandatory. "Mine down" and negated forms stay strict.
        optional.add(phrase.rsplit(" ", 1)[1])
    significant = [w["conf"] for w in words if w["word"] not in optional]
    # Changing a block needs a clear verb and object. Sound-alikes such as
    # "play" and "place" can score well on the rest of the phrase.
    if (command.target == "pointed" or action in {"select", "break", "place", "place_table", "mine", "quarry",
                                                  "diamonds", "harvest", "livestock", "scan_trees"}) and min(significant) < .90:
        return ""
    if min(significant) < .60 or sum(significant)/len(significant) < .83:
        return ""
    return phrase


class Decoder:
    """Use the Vosk C API directly to avoid a second audio/network stack."""
    def __init__(self):
        if not installed():
            raise Fault("Run ./inputx --setup-voice once to install local speech")
        lib = self.lib = ct.CDLL(str(DATA/"libvosk.so"))
        ptr, string, num = ct.c_void_p, ct.c_char_p, ct.c_int
        for name, restype, args in [
            ("set_log_level", None, [num]), ("model_new", ptr, [string]),
            ("recognizer_new", ptr, [ptr, ct.c_float]),
            ("model_free", None, [ptr]), ("recognizer_new_grm", ptr, [ptr, ct.c_float, string]),
            ("recognizer_set_words", None, [ptr,num]), ("recognizer_free", None, [ptr]),
            ("recognizer_accept_waveform", num, [ptr,string,num]),
            ("recognizer_partial_result", string, [ptr]), ("recognizer_final_result", string, [ptr]),
        ]:
            fn = getattr(lib, "vosk_"+name)
            fn.restype, fn.argtypes = restype, args
        lib.vosk_set_log_level(-1)
        self.model_lock = threading.Lock()
        self.veto = False
        self.enhanced = False
        self.heard = ""
        self._clip = None
        self.model = lib.vosk_model_new(os.fsencode(DATA/MODEL))
        self.rec = None
        if not self.model:
            raise Fault("Unable to load the local speech model")

    def prepare(self):
        from . import speaker
        from .parakeet import prepare, prepare_biased
        self.enhanced = prepare() is not None
        prepare_biased()
        speaker.prepare()

    def start(self, *, stop_only=False):
        self.reset()
        self.rec = self.lib.vosk_recognizer_new_grm(self.model, RATE, GRAMMAR)
        if not self.rec:
            raise Fault("Unable to initialize voice commands")
        self.lib.vosk_recognizer_set_words(self.rec, 1)
        self._clip = None if stop_only else bytearray()

    def feed(self, pcm):
        if self._clip is not None:
            if len(self._clip) + len(pcm) <= RATE * 6:
                self._clip.extend(pcm)
            else:
                self._clip.clear()
                self._clip = None
        rc = self.lib.vosk_recognizer_accept_waveform(self.rec, pcm, len(pcm))
        if rc < 0:
            raise Fault("Audio decoder error")
        return rc == 1

    def partial(self):
        return json.loads(self.lib.vosk_recognizer_partial_result(self.rec)).get("partial", "")

    def finish(self):
        try:
            result = json.loads(self.lib.vosk_recognizer_final_result(self.rec))
            decoded = result.get("text", "")
            self.heard = decoded if _valid_words(result) else ""
            self.weakest = min((w["conf"] for w in result["result"] if w["word"] not in {"a", "the"}),
                               default=0.) if self.heard else 0.
            # A rejected destructive verb must not be reinterpreted as a
            # different action on the unrestricted navigation pass.
            self.veto = _veto(decoded) or bool(_UNSAFE_RETRY.intersection(decoded.split()))
            self.compound = bool({"and", "then"}.intersection(decoded.split()))
            exact = accepted(result)
            if exact and not self.enhanced and _needs_break_confirmation(exact):
                exact = ""
            self.mining_match = False
            short_check = None
            if not exact and self.heard in _SHORT and getattr(self, "_clip", None):
                # Never supply a new verb or change a direction. The complete
                # phrase must agree and the first verb must already be clear.
                verb, direction = result["result"]
                if verb["conf"] >= .90 and direction["conf"] >= .40:
                    short_check = self._recognize(bytes(self._clip), _SHORT_GRAMMAR)
                    if (_valid_words(short_check) and short_check["text"] == self.heard
                            and short_check["result"][0]["conf"] >= .60
                            and short_check["result"][1]["conf"] >= (.75 if direction["conf"] >= .65 else .90)):
                        exact = self.heard
            if exact and ("cobble" in exact or exact.startswith(("mine", "dig "))) and getattr(self, "_clip", None):
                grammar = (_COBBLE_GRAMMAR if "cobble" in exact else
                           _SHORT_GRAMMAR if exact == "mine down" else _MINING_GRAMMAR)
                check = short_check if short_check is not None else self._recognize(bytes(self._clip), grammar)
                if _valid_words(check) and check["text"] == self.heard:
                    scores = [w["conf"] for w in check["result"]]
                    self.mining_match = min(scores) >= .90
                    # Only permit a softer corroborating vote if the primary
                    # model independently recognized the entire short command.
                    if self.weakest >= .98 and self.heard == exact:
                        if exact == "mine":
                            self.mining_match = scores[0] >= .75
                        elif exact == "mine down":
                            self.mining_match = scores[0] >= .60 and scores[1] >= .95
                    # Without open-vocabulary dictation, require the smaller
                    # grammar to distinguish the verb from "mind". Preserve
                    # the direction check from the short-command pass above.
                    if exact == "mine down" and not self.enhanced:
                        self.mining_match = (scores[0] >= .68 and
                                             scores[1] >= (.75 if result["result"][1]["conf"] >= .65 else .90))
            if exact == "mine down" and not self.enhanced and not self.mining_match:
                exact = ""
            if exact == "mine down" and getattr(self, "_clip", None):
                contrast = self._recognize(bytes(self._clip), _TOWN_CONTRAST)
                if (not _valid_words(contrast) or _veto(contrast["text"])
                        or (contrast["text"].endswith(" town") and contrast["result"][-1]["conf"] >= .85)):
                    self.mining_match = False
                    exact = ""
            self.hint = "" if exact else navigation_hint(result)
            return exact
        finally:
            self.reset()

    def transcribe(self, pcm):
        """Second local pass on one completed 16 kHz mono PCM16 utterance.

        A separate recognizer keeps stop detection available on the main thread.
        Only model acquisition needs a lock. Vosk keeps a reference until free.
        """
        if not isinstance(pcm, (bytes, bytearray)) or len(pcm) % 2 or not RATE <= len(pcm) <= RATE*15:
            return ""
        pcm = bytes(pcm)
        if getattr(self, "enhanced", False):
            from .parakeet import recognize
            return recognize(pcm)
        raw = self._recognize(pcm)
        if not _valid_words(raw) or _veto(raw["text"]):
            return ""
        from .language import eligible
        from .dictation import recognize
        free = transcript(raw)
        words = set(raw["text"].split())
        if len(words) < 2 or words & _UNSAFE_RETRY:
            return ""
        if free and eligible(free, speech=True) and "cheap" not in words:
            return free
        # Recover missed phrases without forcing a small command grammar.
        # A second recognizer never overrides a veto, supplies a new verb
        # for a block change, or erases the end of a compound instruction.
        context, score = recognize(pcm)
        heard = set(context.split())
        if (not .80 <= score <= 1 or not eligible(context, speech=True)
                or _veto(context) or _UNSAFE_RETRY & heard
                or bool(heard & {"and", "then"}) != bool(words & {"and", "then"})
                or len(heard & words) < 2 or len(words ^ heard) > 7):
            return ""
        if {"wood", "timber", "logs"} & heard:
            anchors = {"bring", "get", "fetch", "tree", "wood", "timber", "logs", "from"}
            if (score < .90 or anchors & words != anchors & heard
                    or not eligible(raw["text"], speech=True)):
                return ""
        return context

    def _recognize(self, pcm, grammar=None):
        lib = self.lib
        with self.model_lock:
            if not self.model:
                return {}
            rec = (lib.vosk_recognizer_new_grm(self.model, RATE, grammar) if grammar
                   else lib.vosk_recognizer_new(self.model, RATE))
        if not rec:
            raise Fault("Unable to initialize local transcription")
        try:
            lib.vosk_recognizer_set_words(rec, 1)
            # Preserve streaming feature windows on the short-word recheck.
            # Always include the tail even if Vosk signals an early endpoint.
            size = RATE // 25 if grammar else len(pcm)
            for start in range(0, len(pcm), size):
                block = pcm[start:start+size]
                if lib.vosk_recognizer_accept_waveform(rec, block, len(block)) < 0:
                    raise Fault("Local transcription failed")
            return json.loads(lib.vosk_recognizer_final_result(rec))
        finally:
            lib.vosk_recognizer_free(rec)

    def reset(self):
        if getattr(self, "_clip", None) is not None:
            self._clip.clear()
            self._clip = None
        if self.rec:
            self.lib.vosk_recognizer_free(self.rec)
            self.rec = None

    def close(self):
        self.reset()
        with self.model_lock:
            if self.model:
                self.lib.vosk_model_free(self.model)
                self.model = None
