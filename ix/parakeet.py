"""A local open-vocabulary second opinion on complete English utterances."""
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import threading

from .desktop import Fault
from .speech import DATA, RATE, download

NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
_SHA = "6fc4426b54aa549a0019b8a75b8dea59164e71790a37ac56a045ad57f915f714"
_FILES = {
    "encoder.int8.onnx": (652282309, "92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b"),
    "decoder.int8.onnx": (7257753, "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41"),
    "joiner.int8.onnx": (1739080, "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428"),
    "tokens.txt": (9384, "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
}
_lock = threading.Lock()
# Game words Parakeet tends to replace with ordinary sound-alikes ("collect word",
# "what am I folding"). Only a second reading of the same audio favors them.
_HOTWORDS = "/".join((
    "wood", "logs", "planks", "sticks", "pickaxe", "axe", "crafting table", "workbench", "cobblestone",
    "diamonds", "sapling", "dirt blocks", "mine that block", "mine down", "dig down", "collect wood",
    "save home", "set home", "mark home", "go home", "guide me", "inventory", "slot", "holding", "nearby",
    "show details", "hide details", "sheep", "cow", "pig", "chicken", "tree", "birch", "spruce", "oak",
    "acacia", "torches", "craft", "turn left", "turn right", "look up", "look down",
))


def _verified(folder):
    for name, (size, checksum) in _FILES.items():
        path = folder / name
        if not path.is_file() or path.stat().st_size != size:
            return False
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                return False
    return True


def install():
    """Download only during setup. Never extract paths, links or unrelated files."""
    target = DATA / NAME
    if _verified(target):
        return
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("Downloading Parakeet TDT for on-device English commands (482 MB)", flush=True)
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        root = Path(tmp)
        archive = root / "asr.tar.bz2"
        download(_URL, archive, _SHA, limit=483_000_000)
        with tarfile.open(archive, "r|bz2") as model:
            for info in model:
                filename = info.name.removeprefix("./").removeprefix(NAME + "/")
                if filename not in _FILES:
                    continue
                if not info.isfile() or info.size != _FILES[filename][0]:
                    raise Fault("Unexpected Parakeet speech model contents.")
                with model.extractfile(info) as src, (root / filename).open("xb") as dest:
                    shutil.copyfileobj(src, dest)
        if not _verified(root):
            raise Fault("Incomplete local Parakeet speech model.")
        target.mkdir(mode=0o700, exist_ok=True)
        for name in _FILES:
            (root / name).replace(target / name)
    prepare.cache_clear()


@lru_cache(maxsize=1)
def prepare():
    """Warm up once, before opening the mic. Older installations stay usable."""
    folder = DATA / NAME
    if not folder.exists():
        return None
    if not _verified(folder):
        raise Fault("Parakeet speech files are damaged. Run ./inputx --setup-voice.")
    try:
        import sherpa_onnx
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"), tokens=str(folder / "tokens.txt"),
            model_type="nemo_transducer", num_threads=4, provider="cpu")
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise Fault("Cannot load local Parakeet. Run ./inputx --setup-voice.") from error


def _vocabulary(folder):
    """Hotwords must split into the model's own pieces. BPE scores follow token order."""
    path = folder / "hotwords.vocab"
    pieces = (line.rsplit(" ", 1) for line in (folder / "tokens.txt").read_text(encoding="utf-8").splitlines())
    text = "".join(f"{piece}\t{-int(index)}\n" for piece, index in pieces)
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
    return path


@lru_cache(maxsize=1)
def prepare_biased():
    """Load the second reader before the mic opens. Optional: None if unsupported."""
    folder = DATA / NAME
    if prepare() is None:
        return None
    try:
        import sherpa_onnx
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"), tokens=str(folder / "tokens.txt"),
            model_type="nemo_transducer", num_threads=4, provider="cpu",
            decoding_method="modified_beam_search", max_active_paths=4, modeling_unit="bpe",
            bpe_vocab=str(_vocabulary(folder)), hotwords_score=2.)
    except (ImportError, OSError, RuntimeError, ValueError, TypeError):
        return None


def normalize(raw):
    """Keep the entire turn, including negation and any extra sentences."""
    if not isinstance(raw, str) or len(raw) > 200:
        return ""
    text = raw.casefold().strip().replace("’", "'").replace("°", " degrees")
    text = re.sub(r"\b([1-9])(st|nd|rd|th)\b", lambda m:
                  "first second third fourth fifth sixth seventh eighth ninth".split()[int(m[1])-1], text)
    text = re.sub(r"\b([a-z]+)-([a-z]+)\b", r"\1 \2", text)
    text = " ".join(text.rstrip(".!?").replace(",", " ").split())
    # Internal sentence boundaries must never be stripped to make an instruction fit.
    if not re.fullmatch(r"[a-z0-9' .]{1,180}", text) or re.search(r"(?<!\d)\.|\.(?!\d)", text):
        return ""
    return text


def retime(pcm, speed):
    """Keep the full utterance, including any veto words at either edge."""
    import numpy as np
    if speed not in (.97, 1.08) or len(pcm) % 2 or not RATE <= len(pcm) <= RATE*8:
        return b""
    samples = np.frombuffer(pcm, dtype="<i2")
    adjusted = np.interp(np.arange(0, len(samples), speed), np.arange(len(samples)), samples)
    return adjusted.astype("<i2").tobytes()


def recheck(pcm, speed):
    adjusted = retime(pcm, speed)
    return recognize(adjusted) if adjusted else ""


def recognize(pcm):
    """Each command has its own stream. Cancelled turns never queue another job."""
    return _decode(pcm, prepare, None)


def biased(pcm):
    """A second reading that favors game words. Never the first or only reading."""
    return _decode(pcm, prepare_biased, _HOTWORDS)


def _decode(pcm, load, hotwords):
    import numpy as np
    if len(pcm) % 2 or not RATE // 2 <= len(pcm) <= 16 * RATE:
        return ""
    if not _lock.acquire(blocking=False):
        return ""
    try:
        recognizer = load()
        if recognizer is None:
            return ""
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.
        audio -= audio.mean()
        if np.max(np.abs(audio)) < .003:
            return ""
        stream = recognizer.create_stream(hotwords) if hotwords else recognizer.create_stream()
        stream.accept_waveform(RATE, audio)
        recognizer.decode_stream(stream)
        return normalize(stream.result.text)
    except (RuntimeError, ValueError) as error:
        raise Fault("Local speech recognition failed. Try speaking again.") from error
    finally:
        _lock.release()
