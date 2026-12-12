"""Offline Vosk decoder. The optional setup downloads two pinned public files."""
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

from .commands import (ANIMAL_COMMANDS, LIVESTOCK, NUMBERS, NUMBER_WORDS, POINTED_COMMANDS,
                       STATUS_QUESTIONS, parse, request_text)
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
        bundle.rename(DATA)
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
PHRASES = [
    *STATUS_QUESTIONS,
    *POINTED_COMMANDS,
    *TREE_PHRASES,
    *SURVIVAL_PHRASES,
    "walk there", "go there", "walk to that spot", "walk where i am looking",
    "jump", "walk forward", "move forward", "move backwards", "move backward", "walk backwards",
    "turn left", "turn right", "look up", "look down", "open inventory", "stop",
    "what am i looking at", "find a tree", "find the tree", "look at that tree", "face that tree",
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
REQUESTS = [*GOAL_REQUESTS, "can you", "could you", "would you", "can you please", "could you please", "please go to",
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
            "stop please", "please mine down", "can you mine down", "would you mine down"]
REJECT = ["do not", "do not jump", "do not walk forward", "don't", "don't walk", "no", "not",
          "don't move forward", "do not move", "never move", "do not go forward",
          "for zero seconds", "for eleven seconds", "for three minutes", "for minus three seconds",
          "can you not", "could you not", "please don't",
          "never", "wait", "don't jump", "please don't turn", "say jump", "say the",
          "don't go outside", "do not leave", "don't plant a tree", "do not go inside",
          "don't walk until you reach that house", "do not turn left", "do not turn right",
          "one hundred", "three hundred and sixty", "negative", "minus",
          "don't break that block", "do not place a block", "don't craft", "don't make",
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
          *[f"kill that {species}" for species in LIVESTOCK],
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
    "up then look down", "down then look up", "then don't jump", "then don't place a block",
    "then don't break that block", "and then turn", "and then walk", "and then jump", "then maybe",
    *[f"look at that {noun}" for noun in ("tree", "door", "house", "chest", "water", "block", "sapling")],
    "then walk to it", "then go inside", "then make a crafting table", "and then look up",
    "and then turn right", "then make wooden planks", "then make a stick", "then make a torch",
]
GRAMMAR = json.dumps(PHRASES + REQUESTS + REJECT + CONNECTORS + ["[unk]"] + ANGLE_EXAMPLES + QUESTIONS).encode("ascii")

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


_UNSAFE_RETRY = {
    "kill", "animal", "horse", "break", "dig", "mine", "mind", "cut", "chop", "fell",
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
    phrase = request_text(result["text"])
    if phrase in GOAL_REQUESTS:
        threshold = .90 if phrase in {"continue my task", "do it"} else .75
        return phrase if min(w["conf"] for w in words) >= threshold else ""
    if {"animal", "kill"} & set(phrase.split()):
        # Check the unmodified transcript and require all three words, including the article.
        return phrase if result["text"] in ANIMAL_COMMANDS and min(w["conf"] for w in words) >= .95 else ""
    if phrase.startswith("look at to "):
        phrase = phrase.replace("look at to ", "look at ", 1)
    # Vosk sometimes hears "and then" as "and and" in this recipe. Never
    # remove repeated connectors from arbitrary sequences.
    if re.fullmatch(r"open (?:the )?crafting table and make some sticks and and a pickaxe", phrase):
        phrase = "open the crafting table and make some sticks and then a pickaxe"
    try:
        command = parse(phrase)
    except ValueError:
        from .plans import accepted_sequence
        return accepted_sequence(result)
    action = command.action
    if phrase not in PHRASES and phrase not in ANGLES:
        # Vosk can form more valid direction/duration combinations than the
        # example phrases used to train the decoder. Require a full parse.
        if action not in {"forward", "back", "strafe_left", "strafe_right",
                          "livestock", "harvest", "pickup", "place_table", "open_table", "close_table",
                          "tools", "mine", "quarry", "surface", "mark_home", "home"}:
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
    if (command.target == "pointed" or action in {"break", "place", "place_table", "mine", "quarry",
                                                  "harvest", "livestock"}) and min(significant) < .90:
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
        self.model = lib.vosk_model_new(os.fsencode(DATA/MODEL))
        self.rec = None
        if not self.model:
            raise Fault("Unable to load the local speech model")

    def start(self):
        self.reset()
        self.rec = self.lib.vosk_recognizer_new_grm(self.model, RATE, GRAMMAR)
        if not self.rec:
            raise Fault("Unable to initialize voice commands")
        self.lib.vosk_recognizer_set_words(self.rec, 1)

    def feed(self, pcm):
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
            # A rejected destructive verb must not be reinterpreted as a
            # different action on the unrestricted navigation pass.
            self.veto = _veto(decoded) or bool(_UNSAFE_RETRY.intersection(decoded.split()))
            self.compound = bool({"and", "then"}.intersection(decoded.split()))
            exact = accepted(result)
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
        raw = self._recognize(pcm)
        if not _valid_words(raw) or _veto(raw["text"]):
            return ""
        from .language import eligible
        from .dictation import recognize
        free = transcript(raw)
        words = set(raw["text"].split())
        if free and eligible(free, speech=True) and "cheap" not in words:
            return free
        if len(words) < 2 or words & _UNSAFE_RETRY:
            return ""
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

    def _recognize(self, pcm):
        lib = self.lib
        with self.model_lock:
            if not self.model:
                return {}
            rec = lib.vosk_recognizer_new(self.model, RATE)
        if not rec:
            raise Fault("Unable to initialize local transcription")
        try:
            lib.vosk_recognizer_set_words(rec, 1)
            # Submit the whole turn at once. Never promote an early endpoint
            # when a later word could change the meaning of the request.
            if lib.vosk_recognizer_accept_waveform(rec, pcm, len(pcm)) < 0:
                raise Fault("Local transcription failed")
            return json.loads(lib.vosk_recognizer_final_result(rec))
        finally:
            lib.vosk_recognizer_free(rec)

    def reset(self):
        if self.rec:
            self.lib.vosk_recognizer_free(self.rec)
            self.rec = None

    def close(self):
        self.reset()
        with self.model_lock:
            if self.model:
                self.lib.vosk_model_free(self.model)
                self.model = None
