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

from .commands import NUMBERS, NUMBER_WORDS, STATUS_QUESTIONS, parse, request_text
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


def download(url, dest, expected):
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=40) as stream, dest.open("wb") as out:
        while block := stream.read(256 * 1024):
            out.write(block)
            digest.update(block)
            if out.tell() > 60_000_000:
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
PHRASES = [
    *STATUS_QUESTIONS,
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
    "sidestep left", "sidestep right", "strafe left", "strafe right",
    *[f"select slot {word}" for word in NUMBERS[:9]],
    *[f"{verb} {item}" for verb in ("craft", "make")
      for item in ("planks", "sticks", "a crafting table", "torches", "a torch")],
    *[f"{action} for {word} second{'s' if i else ''}"
      for action in ("walk forward", "move backwards", "strafe left", "strafe right")
      for i, word in enumerate(NUMBERS)],
]


# Include both polite forms and words that can reverse a command's meaning.
REQUESTS = ["can you", "could you", "would you", "can you please", "could you please", "please go to", "stop please"]
REJECT = ["do not", "do not jump", "do not walk forward", "don't", "don't walk", "no", "not",
          "can you not", "could you not", "please don't",
          "never", "wait", "don't jump", "please don't turn", "say the word",
          "don't go outside", "do not leave", "don't plant a tree", "do not go inside",
          "don't walk until you reach that house", "do not turn left", "do not turn right",
          "one hundred", "three hundred and sixty", "negative", "minus",
          "don't break that block", "do not place a block", "don't craft", "don't make",
          "don't open the door", "do not close inventory", "play a block", "break that clock", "break the glass",
          "select slot zero",
          "select slot ten", "break two blocks", "break all blocks", "drop", "remove",
          "turn on the light", "turn off the light", "why",
          "ignore", "you", "go away", "hello", "open chat", "or", "run", "please"]
# Vosk learns word-pair frequencies. Listing every full angle phrase here
# biases "look at" toward "look up". Train numbers separately, and enforce
# all complete combinations against ANGLES after decoding.
ANGLE_EXAMPLES = [
    *[f"{direction} {number} degrees"
      for direction in ("turn left", "turn right", "look up", "look down")
      for number in ("ten", "fifteen", "forty five", "sixty", "by thirty")],
    *[f"turn {number} degrees to the {side}" for side in ("left", "right")
      for number in ("ten", "thirty", "forty five", "sixty", "ninety")],
    "turn twenty degrees right", "one degree",
    *[f"{word} degrees" for word,n in NUMBER_WORDS.items() if 1 < n <= 90],
]
# Train word pairs across command boundaries, including words that should
# prevent a plan from running. Only the local parser can accept the result.
CONNECTORS = [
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
GRAMMAR = json.dumps(PHRASES + REQUESTS + REJECT + CONNECTORS + ["[unk]"] + ANGLE_EXAMPLES).encode("ascii")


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


def transcript(result):
    """Return a complete high-confidence candidate, never a command or a prefix."""
    if not _valid_words(result):
        return ""
    text = result["text"]
    if _veto(text) or not re.fullmatch(r"[a-z]+(?: [a-z]+){3,25}", text):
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
    if phrase.startswith("look at to "):
        phrase = phrase.replace("look at to ", "look at ", 1)
    if phrase not in PHRASES and phrase not in ANGLES:
        from .plans import accepted_sequence
        return accepted_sequence(result)
    for number, word in enumerate(NUMBERS, 1):
        phrase = phrase.replace(f"for {word} ", f"for {number} ")
    action = parse(phrase).action
    if action == "stop":
        return "stop"
    # These articles and short prepositions don't determine the action or
    # target. Keep both the verb and noun mandatory and high confidence.
    significant = [w["conf"] for w in words if w["word"] not in {"a", "the", "that", "to", "at"}]
    # Changing a block needs a clear verb and object. Sound-alikes such as
    # "play" and "place" can score well on the rest of the phrase.
    if action in {"break", "place"} and min(significant) < .90:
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
            self.veto = _veto(decoded) or bool({"then", "and"} & set(decoded.split()))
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
        lib = self.lib
        with self.model_lock:
            if not self.model:
                return ""
            rec = lib.vosk_recognizer_new(self.model, RATE)
        if not rec:
            raise Fault("Unable to initialize local transcription")
        try:
            lib.vosk_recognizer_set_words(rec, 1)
            # Submit the whole turn at once. Never promote an early endpoint
            # when a later word could change the meaning of the request.
            if lib.vosk_recognizer_accept_waveform(rec, pcm, len(pcm)) < 0:
                raise Fault("Local transcription failed")
            return transcript(json.loads(lib.vosk_recognizer_final_result(rec)))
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
