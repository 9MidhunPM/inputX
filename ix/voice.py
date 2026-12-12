"""Local microphone capture for the visible game overlay and prompted terminal tools."""
from array import array
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
import ctypes as ct
import math
import os
import select
import subprocess
import time

from .desktop import Fault
from .speech import RATE

MAX_SECONDS = 7


class Denoiser:
    """One SpeexDSP state per mic stream. No gain control or noise gate."""
    def __init__(self):
        # 4th-order Butterworth high-pass. Keep the filter state between
        # packets so that fan rumble below speech does not hold the VAD open.
        k = math.tan(math.pi * 140 / RATE)
        self.sections = []
        for damping in (.765366865, 1.847759065):
            gain = 1 / (1 + damping*k + k*k)
            self.sections.append((gain, 2*(k*k - 1)*gain, (1 - damping*k + k*k)*gain, 0., 0.))
        self.handle = None
        try:
            lib = self.lib = ct.CDLL("libspeexdsp.so.1")
            ptr, num = ct.c_void_p, ct.c_int
            for name, result, args in [
                ("state_init", ptr, [num, num]), ("state_destroy", None, [ptr]),
                ("ctl", num, [ptr, num, ptr]), ("run", num, [ptr, ptr]),
            ]:
                fn = getattr(lib, "speex_preprocess_" + name)
                fn.argtypes, fn.restype = args, result
        except (OSError, AttributeError):
            # WebRTC plus adaptive energy detection still works on its own.
            return
        self.handle = lib.speex_preprocess_state_init(RATE // 50, RATE)
        # SPEEX_PREPROCESS_SET_NOISE_SUPPRESS, in dB. Preserve quieter speech.
        if self.handle and lib.speex_preprocess_ctl(self.handle, 18, ct.byref(num(-16))):
            self.close()

    def feed(self, frame):
        if len(frame) != RATE // 50 * 2:
            raise Fault("Invalid local audio frame")
        samples = list(array("h", frame))
        for i, (gain, a1, a2, u, v) in enumerate(self.sections):
            for j, sample in enumerate(samples):
                x = gain*sample
                y = x + u
                u, v = v - 2*x - a1*y, x - a2*y
                samples[j] = y
            self.sections[i] = gain, a1, a2, u, v
        pcm = (ct.c_short * len(samples))(*(min(32767, max(-32768, round(s))) for s in samples))
        if self.handle:
            self.lib.speex_preprocess_run(self.handle, pcm)
        return bytes(pcm)

    def close(self):
        if self.handle:
            self.lib.speex_preprocess_state_destroy(self.handle)
            self.handle = None


@contextmanager
def microphone(*, source_args=(), continuous=False):
    # One-shot requests have an independent recorder limit. Hands-free mode
    # keeps the stream only for the lifetime of the guarded listening context.
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    args = ["pw-record", "--raw", "--format", "s16", "--channels", "1", "--rate", str(RATE),
            "--latency", "40ms"]
    if not continuous:
        args.extend(["--sample-count", str(RATE * MAX_SECONDS)])
    args.extend([*source_args, "-"])
    try:
        recorder = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, env=env)
    except OSError as exc:
        raise Fault("Cannot open the microphone. Check PipeWire and pw-record.") from exc
    with recorder:
        try:
            yield recorder.stdout.fileno()
        finally:
            if recorder.poll() is None:
                recorder.terminate()
                try:
                    recorder.wait(timeout=.15)
                except subprocess.TimeoutExpired:
                    recorder.kill()


def _level(block):
    samples = array("h", block)
    return min(1, math.sqrt(sum(s*s for s in samples)/len(samples))/3700)


def _infer(worker, pcm, guard, timeout=4):
    """No callbacks. Only the guard thread can consume a complete, current result."""
    guard()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="InputX-local")
    try:
        job = pool.submit(worker, bytes(pcm))
        deadline = time.monotonic() + timeout
        while not wait([job], timeout=.04).done:
            guard()
            if time.monotonic() > deadline:
                raise Fault("Local speech took too long. Please try again.")
        guard()
        return job.result()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def matches_player(profile, pcm, guard):
    return _infer(profile.matches, pcm, guard, timeout=2) is True


def _command_speech(text):
    """Display filter for unattended listening only. Never authorizes a command."""
    from .commands import parse, request_text
    from .language import eligible
    phrase = request_text(text.replace("[unk]", "").strip())
    for denial in ("do not ", "don't ", "never ", "no ", "not "):
        phrase = phrase.removeprefix(denial)
    if eligible(phrase, speech=True):
        return True
    try:
        parse(phrase)
    except ValueError:
        return False
    return True


def report_heard(overlay, *readings, unattended=False):
    """Show recognizer words, never a parser correction, inferred target or action."""
    if overlay is None:
        return
    text = next((s.strip() for s in readings
                 if isinstance(s, str) and s.replace("[unk]", "").strip()), "")
    if unattended and (not text or not _command_speech(text)):
        return
    overlay.heard(text)


def navigation_request(decoder, pcm, guard, overlay, *, diagnostic=None):
    """Compatibility fallback for existing Vosk/Whisper installations."""
    if getattr(decoder, "veto", False) is True or not RATE * 2 <= len(pcm) <= RATE * 2 * MAX_SECONDS:
        return ""
    from .intents import candidate
    from .language import eligible
    compound = getattr(decoder, "compound", False) is True
    if overlay:
        overlay.show("busy", "Checking your request", "Recognizing speech on this device", stage="Voice")
    text = _infer(decoder.transcribe, pcm, guard)
    if diagnostic:
        diagnostic(text)
    if not text or len(text.split()) < 3:
        return ""
    if compound and not {"and", "then"}.intersection(text.split()):
        return ""  # Never act on a fragment of the primary utterance.
    return text if candidate(text) or eligible(text, speech=True) else ""


def resolve_turn(decoder, pcm, local, guard, overlay, *, direct=False, menu=False, diagnostic=None,
                 partial=""):
    """Use the same whole-turn checks in hands-free and one-shot mode."""
    from .hearing import Heard, choose
    from .speech import _veto
    # Stop-only polling may reuse the streaming decoder during inference.
    # Snapshot all of the original final result before yielding to the guard.
    heard = getattr(decoder, "heard", "")
    confidence = getattr(decoder, "weakest", 0.)
    mining_match = getattr(decoder, "mining_match", False) is True
    hint = getattr(decoder, "hint", "")

    def finish(result, spoken=""):
        report_heard(overlay, spoken, heard, partial, unattended=not direct and not result.text)
        return result

    if local == "stop":
        return finish(Heard(local))
    if decoder.enhanced is not True:
        if local or menu:
            return finish(Heard(local))
        if isinstance(hint, str) and hint:
            return finish(Heard(hint, natural=True, verify=True))
        readings = []
        text = navigation_request(decoder, pcm, guard, overlay, diagnostic=readings.append)
        return finish(Heard(text, natural=bool(text)), readings[0] if readings else "")
    if _veto(heard) and not local:
        return finish(Heard(reason="I heard a cancellation"))
    if not RATE <= len(pcm) <= RATE * 2 * (MAX_SECONDS + 1):
        return finish(Heard())
    from .parakeet import recognize
    if overlay:
        overlay.show("busy", "Checking command", "Recognizing speech on this device", stage="Voice")
    spoken = _infer(recognize if local else decoder.transcribe, pcm, guard)
    if diagnostic:
        diagnostic(spoken)
    result = choose(heard, local, spoken, direct=direct, confidence=confidence, mining_match=mining_match)
    if menu and result.natural:
        return finish(Heard(), spoken)
    if hint and result.text == hint:
        return finish(Heard(hint, natural=True, verify=True), spoken)
    return finish(result, spoken)


def listen(session, decoder, overlay, live=False):
    """Return text on an endpoint only. A timeout never promotes a partial."""
    if live:
        raise Fault("Speech is local. Start InputX without --live.")
    session.natural_request = False
    session.verify_destination = False
    def guard():
        session.check(phase="voice")

    overlay.place(session.state)
    from .speaker import load
    player = None if overlay.focus_paused is True else load()
    overlay.focus_voice = player is not None
    overlay.show("busy", "Preparing microphone",
                 "Super + Shift + ] to cancel", stage="Voice")
    decoder.prepare()
    session.wait(.12, phase="voice")
    session.check("listen", ms=overlay.proc.pid, phase="voice")
    with ExitStack() as resources:
        decoder.start()
        resources.callback(decoder.reset)
        pcm = bytearray()
        resources.callback(pcm.clear)
        label = "On device"
        detail = "Super + Shift + ] to cancel"
        overlay.show("listen", "Listening…", detail, stage=label)
        guard()
        endpoint = False
        partial = ""
        started = last_update = time.monotonic()
        with microphone() as fd:
            pending = b""
            count = 0
            while time.monotonic() - started < MAX_SECONDS:
                guard()
                if not select.select([fd], [], [], .04)[0]:
                    continue
                data = os.read(fd, RATE//10)
                if not data:
                    if count < RATE:
                        raise Fault("No microphone input. Check the PipeWire source.")
                    break
                data = pending + data
                size = len(data) & ~1
                block, pending = data[:size], data[size:]
                if not block:
                    continue
                count += size//2
                if count > RATE * MAX_SECONDS:
                    break
                guard()
                pcm.extend(block)
                if decoder.feed(block):
                    endpoint = True
                    break
                if time.monotonic() - last_update >= .055:
                    partial = decoder.partial()
                    title = partial if not player and "[unk]" not in partial else ""
                    overlay.show("listen", title or "Listening…", detail, _level(block), stage=label)
                    last_update = time.monotonic()
        guard()
        overlay.show("busy", "Checking command", "Super + Shift + ] to cancel", stage=label)
        local = decoder.finish()
        if local == "stop":
            if not player:
                report_heard(overlay, decoder.heard)
            return "stop"
        if not endpoint:
            if not player:
                report_heard(overlay, decoder.heard, partial)
            return ""
        if player and not matches_player(player, pcm, guard):
            return ""
        menu = getattr(session, "inventory_open", False) is True or getattr(session, "table_open", False) is True
        result = resolve_turn(decoder, pcm, local, guard, overlay, direct=True, menu=menu, partial=partial)
        guard()
        session.natural_request = result.natural
        session.verify_destination = result.verify
        return result.text
