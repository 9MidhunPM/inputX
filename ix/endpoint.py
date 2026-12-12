"""Streaming, on-device speech detection for noisy laptop microphones."""
from collections import deque
from functools import lru_cache
from importlib.metadata import distribution, PackageNotFoundError

from . import voice
from .desktop import Fault
from .speech import RATE


@lru_cache(maxsize=1)
def _model():
    import onnxruntime as ort
    ort.disable_telemetry_events()
    model = distribution("silero-vad").locate_file("silero_vad/data/silero_vad.onnx")
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])


def detector():
    try:
        return LocalDetector()
    except (FileNotFoundError, ImportError, PackageNotFoundError):
        from .handsfree import SpeechGate
        print("WebRTC speech detection • ./inputx --setup-voice adds Silero", flush=True)
        return SpeechGate()


class LocalDetector:
    """Feed 20 ms PipeWire packets, process 32 ms model windows without gaps."""
    def __init__(self):
        import numpy as np
        self.model = _model()
        self.np = np
        self.rate = np.array(RATE, dtype=np.int64)
        self.context = np.zeros((1,64), dtype=np.float32)
        self.state = np.zeros((2,1,128), dtype=np.float32)
        self.pending = bytearray()
        self.lead = deque(maxlen=16)
        self.frames = self.quiet = self.voiced = 0
        self.score = 0.
        self.discard = False
        self.filter = voice.Denoiser()
        self.floor = deque(maxlen=75)
        self.noisy = False

    def close(self):
        self.filter.close()
        self.pending.clear()
        self.lead.clear()
        self.context.fill(0)
        self.state.fill(0)

    def feed(self, frame):
        if len(frame) != RATE // 50 * 2:
            raise Fault("Invalid local audio frame")
        self.pending.extend(frame)
        if len(self.pending) >= 1024:
            np = self.np
            audio = np.frombuffer(self.pending[:1024], dtype="<i2").astype(np.float32) / 32768
            del self.pending[:1024]
            values = np.concatenate((self.context, audio[None,:]), axis=1)
            scores, self.state = self.model.run(None, {"input":values, "state":self.state, "sr":self.rate})
            self.context = values[:, -64:].copy()
            self.score = float(scores[0,0])
            self.voiced = self.voiced + 1 if self.score >= .46 else 0
        clean = self.filter.feed(frame)
        self.quiet = 0 if self.score > .24 else self.quiet + 1
        if self.discard:
            if self.quiet >= 17:
                self.discard = False
            return None
        if not self.frames:
            self.lead.append((frame, clean))
            if self.score < .15:
                self.floor.append(voice._level(frame))
            if self.voiced < 2:
                return None
            self.noisy = len(self.floor) >= 8 and sorted(self.floor)[len(self.floor)//3] > .025
            self.frames = len(self.lead)
            audio = b"".join(pair[int(self.noisy)] for pair in self.lead)
            self.lead.clear()
            return "start", audio
        self.frames += 1
        if self.frames - self.quiet > 50 * voice.MAX_SECONDS:
            self.frames = 0
            self.discard = True
            return "long", b""
        if self.quiet >= 19:
            self.frames = self.voiced = 0
            return "end", clean if self.noisy else frame
        return "audio", clean if self.noisy else frame
