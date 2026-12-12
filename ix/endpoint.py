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
        self.levels = deque(maxlen=100)
        self.peaks = deque(maxlen=6)
        self.recent = deque(maxlen=27)
        self.noisy = False
        self.ambient = 0.

    def close(self):
        self.filter.close()
        self.pending.clear()
        self.lead.clear()
        self.context.fill(0)
        self.state.fill(0)

    def finish_turn(self, *, discard=False):
        self.frames = self.quiet = self.voiced = 0
        self.peaks.clear()
        self.recent.clear()
        self.lead.clear()
        self.discard = discard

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
        # Silero can hear distant voices continuously. Estimate ambient
        # volume even while its score stays high. The lower quartile limits
        # how much the speaker's own voice can raise this estimate.
        raw = voice._level(frame)
        self.levels.append(raw)
        levels = sorted(self.levels)
        floor = levels[len(levels)//4]
        ambient = min(floor * 1.5, levels[len(levels)//2])
        noisy = floor > .025
        if self.frames:
            # A long utterance fills the rolling window. Don't mistake the
            # speaker for room noise and split a softer word off its prefix.
            if self.noisy:
                ambient = min(ambient, self.ambient*1.15)
            else:
                noisy = levels[len(levels)//10] > .04 and levels[9*len(levels)//10] < 4*floor
        active = self.score > .24 and raw > .004
        weak_background = self.frames >= 100 and self.ambient < .10
        if weak_background:
            # In a quiet room a continuous, distant conversation can still
            # score as speech. A sustained 14 dB drop after several loud
            # frames is also a pause, even without a low neural score.
            active = active and raw > .20*levels[-5]
        if noisy:
            # Demand a clear rise above the room, then hold onto quieter
            # syllables. Verify it survives the rumble filter too.
            rise = 1.25 if self.frames or self.discard else 1.45
            active = (active and raw >= min(.7, rise*ambient)
                      and voice._level(clean) >= min(.4, ambient*.8))
        self.peaks.append(active)
        self.recent.append(active)
        self.quiet = 0 if active else self.quiet + 1
        # Tolerate isolated background spikes during an otherwise clear
        # pause. Keep the full pause for quiet rooms and short word gaps.
        # Allow longer pauses in multi-step requests, especially when
        # separating foreground speech from a quieter background.
        pause = 24 if weak_background else 22 if noisy else 19
        ended = self.quiet >= pause or (len(self.recent) == self.recent.maxlen
                                        and self.quiet >= 5 and sum(self.recent) <= 2)
        if self.discard:
            if ended:
                self.finish_turn()
            return None
        if not self.frames:
            self.lead.append((frame, clean))
            if len(levels) < 10 or self.voiced < 2 or sum(self.peaks) < 2:
                return None
            self.noisy = noisy
            self.ambient = ambient
            self.frames = len(self.lead)
            audio = b"".join(pair[int(self.noisy)] for pair in self.lead)
            self.lead.clear()
            return "start", audio
        self.frames += 1
        if self.frames - self.quiet > 50 * voice.MAX_SECONDS:
            self.finish_turn(discard=True)
            return "long", b""
        if ended:
            self.finish_turn()
            return "end", clean if self.noisy else frame
        return "audio", clean if self.noisy else frame
