"""English dictation for missed commands. No audio files or network at runtime."""
import hashlib
from pathlib import Path
import re
import tempfile
import threading

from .desktop import Fault
from .speech import DATA, download

_WEIGHTS = DATA / "ggml-base.en.bin"
_SHA = "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"
_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + _WEIGHTS.name
# Context for homophones, without restricting which sentences may be spoken.
_VOCABULARY = ("Minecraft. Hearts, health, hunger, inventory, holding, hand, crafting, sapling, "
               "wooden planks, tree, timber, sheep, cow, pig, chicken, camera, crosshair, house, "
               "door, chest, block, pickaxe, water.")
_lock = threading.Lock()
_model = None


def install():
    if _WEIGHTS.is_file():
        with _WEIGHTS.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == _SHA:
                return
    print("Downloading Whisper base.en for local dictation (148 MB)", flush=True)
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        dest = Path(tmp) / _WEIGHTS.name
        download(_URL, dest, _SHA, limit=150_000_000)
        dest.replace(_WEIGHTS)


def recognize(pcm):
    """Try one complete utterance. Never mix contexts across commands."""
    global _model
    if not _WEIGHTS.is_file():
        return "", 0.
    try:
        import numpy as np
        from pywhispercpp.model import Model
    except ImportError:
        return "", 0.
    # The previous worker may still be finishing after an emergency stop.
    # Never queue commands or concurrently share a whisper.cpp context.
    if not _lock.acquire(blocking=False):
        return "", 0.
    try:
        if _model is None:
            _model = Model(str(_WEIGHTS), language="en", n_threads=5,
                           no_context=True, no_timestamps=True, single_segment=True,
                           initial_prompt=_VOCABULARY, temperature_inc=0.,
                           print_progress=False, print_realtime=False,
                           redirect_whispercpp_logs_to=None)
        audio = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768.
        segments = _model.transcribe(audio, extract_probability=True)
        if len(segments) != 1:
            return "", 0.
        segment = segments[0]
        text = segment.text.casefold().strip().rstrip("?!.")
        text = " ".join(text.replace(",", " ").split())
        if not re.fullmatch(r"[a-z0-9' -]{1,180}", text):
            return "", 0.
        return text, segment.probability
    except (ValueError, RuntimeError, OSError) as exc:
        raise Fault("Local dictation failed. Try a typed request or run ./inputx --setup-voice.") from exc
    finally:
        _lock.release()
