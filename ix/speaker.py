"""Local player voice matching. Enrollment is explicit and stores no microphone audio."""
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import select
import stat
import tempfile
import threading
import time

from .desktop import Fault
from .speech import DATA, RATE, download

_MODEL = "nemo_en_titanet_small.onnx"
_SHA = "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e"
_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + _MODEL
PROFILE = DATA / "player.json"
_DIM = 192
_MIN_LEVEL = .002
_inference = threading.Lock()
_PROMPTS = (
    "Luna, turn left, turn right, and look down.",
    "Walk forward for three seconds and find a tree.",
    "Mine the dirt blocks and dig down one step.",
    "What am I holding, and how much food do I have?",
)


def _verified(path):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == _SHA


def install():
    """Fetch only during setup or explicit enrollment, never while playing."""
    if _verified(DATA / _MODEL):
        return
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("Downloading TitaNet Small for local voice focus (40 MB)", flush=True)
    with tempfile.TemporaryDirectory(dir=DATA) as folder:
        dest = Path(folder) / _MODEL
        download(_URL, dest, _SHA)
        dest.replace(DATA / _MODEL)


@lru_cache(maxsize=1)
def _model():
    if not _verified(DATA / _MODEL):
        raise Fault("Voice focus model missing or damaged. Run ./inputx --setup-voice.")
    try:
        import sherpa_onnx as sr
        config = sr.SpeakerEmbeddingExtractorConfig(model=str(DATA / _MODEL), num_threads=2,
                                                     debug=False, provider="cpu")
        if not config.validate():
            raise ValueError
        return sr.SpeakerEmbeddingExtractor(config)
    except (ImportError, RuntimeError, ValueError, OSError) as error:
        raise Fault("Local voice focus failed to load. Run ./inputx --setup-voice.") from error


def prepare():
    """Warm the extractor before arming. Reload the actual profile on every mic toggle."""
    if PROFILE.is_file():
        _model()


def _unit(vector):
    import numpy as np
    vector = np.asarray(vector, dtype=np.float32)
    size = np.linalg.norm(vector)
    if vector.shape != (_DIM,) or not np.isfinite(size) or size < 1e-6:
        raise ValueError("Invalid voice vector")
    return vector / size


def _embed(model, audio):
    stream = model.create_stream()
    stream.accept_waveform(sample_rate=RATE, waveform=audio)
    stream.input_finished()
    if not model.is_ready(stream):
        raise ValueError("Too little speech")
    return _unit(model.compute(stream))


def _speech(pcm):
    """Trim device startup/pause frames and measure the foreground in 20 ms windows."""
    import numpy as np
    frame = RATE // 50
    if len(pcm) % 2 or not RATE//2 <= len(pcm) <= RATE*16:
        raise ValueError("Expected one complete utterance")
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.
    samples -= samples.mean()
    blocks = samples[:len(samples)//frame*frame].reshape(-1, frame)
    rms = np.sqrt(np.mean(blocks*blocks, axis=1))
    level = float(np.percentile(rms, 90))
    # The always-on detector carries room sound on both sides of a short
    # word. Trim those frames before comparing it with a prompted sample.
    floor = float(np.percentile(rms, 15))
    active = np.flatnonzero(rms > max(.0007, level * .10, min(level * .35, floor * 1.8)))
    if len(active) < 6 or level < _MIN_LEVEL:
        raise ValueError("Too little clear speech")
    return samples[max(0, active[0]-3)*frame:(active[-1]+4)*frame], level


class VoiceProfile:
    """A similarity filter for ordinary room noise and other speakers, not authentication."""
    def __init__(self, model, center, level, short=None):
        self.model, self.center, self.level = model, center, level
        self.short = center if short is None else short
        self.reason = ""

    def matches(self, pcm):
        # A cancelled utterance can still be finishing in its worker thread.
        if not _inference.acquire(blocking=False):
            return False
        try:
            self.reason = "quiet"
            audio, level = _speech(pcm)
            # Reject very distant room speech before spending time on inference.
            if level < self.level * .08:
                return False
            self.reason = "speaker"
            whole = _embed(self.model, audio)
            # Use both references across the short/long boundary. A quiet
            # ending or a fan must not turn a word into a long phrase.
            full_score, short_score = float(self.center @ whole), float(self.short @ whole)
            score = .75 * max(full_score, short_score) + .25 * min(full_score, short_score)
            usual = .35 <= level / self.level <= 2.
            # Short words have less speaker information. Increase confidence
            # requirements gradually as more speech becomes available.
            seconds = len(audio) / RATE
            threshold = .37 + .15 * min(1., max(0., (seconds - 1.15) / 1.25))
            if score < threshold or (not usual and score < .44):
                return False
            # Verify every part of a long turn. A familiar prefix and ending
            # must not conceal another speaker in the middle of a request.
            if seconds >= 2.25:
                import numpy as np
                self.reason = "mixed"
                parts = np.array_split(audio, int(np.ceil(seconds/1.7)))
                previous = None
                for part in parts:
                    if np.sqrt(np.mean(part*part)) < .12 * level:
                        continue
                    vector = _embed(self.model, part)
                    if max(float(self.center @ vector), float(self.short @ vector)) < .32 or (
                            previous is not None and float(previous @ vector) < .20):
                        return False
                    previous = vector
                if previous is None:
                    return False
            self.reason = ""
            return True
        except ValueError:
            return False
        except RuntimeError as error:
            raise Fault("Voice focus failed. Mute the mic and check your profile.") from error
        finally:
            _inference.release()


def load():
    """An unreadable configured profile must never silently allow all speakers."""
    try:
        fd = os.open(PROFILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise Fault("Cannot open the local player voice profile.") from error
    try:
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > 16384):
                raise ValueError
            data = json.loads(stream.read(16385))
        if (data["model"] != _SHA or type(data["level"]) not in (int, float)
                or not _MIN_LEVEL <= data["level"] <= 1):
            raise ValueError
        center = _unit(data["center"])
        short = _unit(data.get("short", data["center"]))
    except (OSError, TypeError, ValueError, KeyError, OverflowError, ImportError) as exc:
        raise Fault("Invalid or exposed voice profile. Run ./inputx --enroll-voice again.") from exc
    return VoiceProfile(_model(), center, data["level"], short)


def _save(center, level, short):
    fd, name = tempfile.mkstemp(dir=DATA, prefix=".player-")
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(dict(model=_SHA, center=center.tolist(), short=short.tolist(), level=level),
                      stream, allow_nan=False)
        os.replace(name, PROFILE)
    finally:
        Path(name).unlink(missing_ok=True)


def record():
    """A single short phrase, discarded on a timeout, overload or interruption."""
    from .endpoint import detector
    from .voice import microphone
    pcm = bytearray()
    try:
        with closing(detector()) as gate, microphone() as fd:
            pending = bytearray()
            end = time.monotonic()+8
            while time.monotonic() < end:
                if not select.select([fd], [], [], .2)[0]:
                    continue
                chunk = os.read(fd, 3200)
                if not chunk:
                    break
                pending.extend(chunk)
                while len(pending) >= 640:
                    part = bytes(pending[:640])
                    del pending[:640]
                    event = gate.feed(part)
                    if not event:
                        continue
                    kind, audio = event
                    pcm.extend(audio)
                    if kind == "end":
                        return bytes(pcm)
                    if kind == "long":
                        raise ValueError("Please finish the phrase a little sooner")
        raise ValueError("No complete phrase heard. Check the microphone and pause after speaking")
    finally:
        pcm.clear()


def enroll():
    """Run interactively in a terminal, away from any game input or online service."""
    import numpy as np
    install()
    model = _model()
    print("Voice focus  •  4 samples  •  Local only")
    print("Mute InputX and use your usual gaming microphone. Speak alone at your usual distance.")
    print("Each Enter opens the mic for one phrase. Only a numeric voice profile and level are saved.")
    print("Ctrl+C cancels without replacing a previous profile.")
    vectors, levels, snippets = [], [], []
    for index, prompt in enumerate(_PROMPTS, 1):
        for _ in range(4):
            print(f"\n{index}/{len(_PROMPTS)}   {prompt}")
            input("Press Enter when ready, then read the line aloud. ")
            print("Listening…", flush=True)
            try:
                audio, level = _speech(record())
                if len(audio) < 1.25*RATE or np.mean(abs(audio) > .995) > .01:
                    raise ValueError("Speak the whole line at a steady, comfortable volume")
                embedding = _embed(model, audio)
                if vectors and float(embedding @ _unit(np.mean(vectors, axis=0))) < .46:
                    raise ValueError("Voice changed. Please try again with just one speaker")
            except ValueError as error:
                print(error)
                continue
            vectors.append(embedding)
            levels.append(level)
            # Learn how this voice sounds on one-word commands without
            # recording any extra prompts or storing individual samples.
            for part in np.array_split(audio, max(2, round(len(audio)/RATE))):
                if np.sqrt(np.mean(part*part)) > .15 * level:
                    snippets.append(_embed(model, part))
            print("Captured", flush=True)
            break
        else:
            raise Fault("Unable to get consistent samples. Check your input and try in a quieter room.")
    center = _unit(np.mean(vectors, axis=0))
    short = _unit(np.mean(snippets, axis=0)) if snippets else center
    _save(center, float(np.median(levels)), short)
    print("Voice focus enabled. Turn listening off and back on to use it. Anyone can still say stop.")
