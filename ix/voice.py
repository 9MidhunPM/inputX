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
    from .commands import FOLLOW_UPS, parse, request_text
    from .language import eligible
    phrase = request_text(text.replace("[unk]", "").strip())
    for denial in ("do not ", "don't ", "never ", "no ", "not "):
        phrase = phrase.removeprefix(denial)
    if phrase in FOLLOW_UPS or eligible(phrase, speech=True):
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
    from .language import eligible, goal_authority
    from .commands import animal_command, animal_intent
    compound = getattr(decoder, "compound", False) is True
    if overlay:
        overlay.show("busy", "Checking your request", "Recognizing speech on this device", stage="Voice")
    text = _infer(decoder.transcribe, pcm, guard)
    if diagnostic:
        diagnostic(text)
    if not text or len(text.split()) < 3 or animal_command(text) or animal_intent(text):
        return ""
    if compound and not {"and", "then"}.intersection(text.split()):
        return ""  # Never act on a fragment of the primary utterance.
    goal = goal_authority(text)
    if goal and goal.mode != "guide":
        return ""  # No independent full-turn confirmation in the legacy fallback.
    return text if candidate(text) or eligible(text, speech=True) else ""


def _natural_reading(decoder, pcm):
    """Recheck with a fixed wider vocabulary, independent of the proposed transcript."""
    import json
    from .speech import GRAMMAR
    context = ["that same one", "to that same", "the same one", "towards the same",
               "need something", "something to mine", "something to dig", "mine rock", "mine stone",
               "stone with", "can we", "are we", "we have", "my first night", "the first night",
               "first night", "prepare for my", "survive the night", "get ready for", "get me closer", "a tool",
               "tool to mine", "we need", "something to mind", "which tool", "a tool for mining",
               "show how", "help me get", "to survive", "survival basics"]
    grammar = json.dumps(json.loads(GRAMMAR) + context).encode("ascii")
    return decoder._recognize(pcm, grammar)


def resolve_turn(decoder, pcm, local, guard, overlay, *, direct=False, menu=False, diagnostic=None,
                 partial="", luna=False, held=False):
    """Use the same whole-turn checks in hands-free and one-shot mode."""
    from .hearing import Heard, choose, cobble_spelling, resource_recheck, retry_natural
    from .speech import _valid_words, _veto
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
        from .commands import FOLLOW_UPS, animal_command
        from .speech import accepted
        interaction = animal_command(local) if local else None
        if (interaction and interaction.target) or FOLLOW_UPS.get(local) in {"kill", "hit"}:
            # Older installations lack Parakeet. Check the whole recording
            # again without the command grammar, preserving the stop guard.
            other = accepted(_infer(decoder._recognize, pcm, guard))
            if not other:
                return finish(Heard(reason="I couldn't confirm the animal command. Try Super + F9."))
            return finish(choose(heard, local, other, direct=direct, fuzzy=not luna), other)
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
    # Noise filtering can reduce the initial verb score. When the full
    # dictation agrees word for word, check the original held audio against
    # competing verbs and materials. Keep the normal block-change threshold.
    if (direct and not menu and not local and heard == spoken and confidence >= .60
            and heard in {"mine the dirt blocks", "mine dirt blocks", "dig the dirt blocks"}):
        from .speech import _MINING_GRAMMAR, accepted
        check = _infer(lambda clip: decoder._recognize(clip, _MINING_GRAMMAR), pcm, guard)
        if accepted(check) == heard:
            local = heard
    retry_agrees = True
    if not menu and (speed := resource_recheck(heard, local, spoken, confidence, mining_match)):
        from .parakeet import recheck
        again = _infer(lambda clip: recheck(clip, speed), pcm, guard)
        from .commands import request_text
        if _veto(again) or request_text(again) == local:
            spoken = again
        elif again != spoken:
            retry_agrees = False
        if "cobble" in local and cobble_spelling(again) != local and request_text(again) != local:
            # A conflicting second reading cannot corroborate a spelling.
            mining_match = False
    if luna and not menu and retry_agrees and (not local or local != spoken):
        from .speech import verify_wood, wood_retry
        candidate = wood_retry(heard, spoken, confidence, direct=direct)
        if candidate:
            strong = confidence >= .98 and heard.partition(" ")[0] == spoken.partition(" ")[0]
            if _infer(lambda clip: verify_wood(decoder, clip, candidate, strong_first_pass=strong), pcm, guard):
                local = spoken = candidate
    if diagnostic:
        diagnostic(spoken)
    result = choose(heard, local, spoken, direct=direct, confidence=confidence,
                    mining_match=mining_match, fuzzy=not luna)
    if (luna and not menu and not result.text and not _veto(heard)
            and spoken in {"select wood", "select logs", "connect wood", "connect logs", "select some wood"}):
        return finish(Heard(reason="To gather logs, say “get some wood”. To equip one, name its slot."), spoken)
    if not (result.text or menu or luna or _veto(heard) or _veto(spoken)):
        # A second reading that favors game words, as in "collect word" for
        # "collect wood". It must sound like the first and pass the same checks.
        from .parakeet import biased
        from .understand import resemble
        other = _infer(biased, pcm, guard)
        if other and other != spoken and not _veto(other) and resemble(other, spoken) >= .6:
            second = choose(heard, local, other, direct=direct, confidence=confidence, mining_match=mining_match)
            if second.text:
                result, spoken = second, other
    if direct and not (local or menu or result.text or hint) and retry_natural(heard, spoken):
        other = _infer(lambda clip: _natural_reading(decoder, clip), pcm, guard)
        if _valid_words(other) and other["text"] == spoken:
            score = min(w["conf"] for w in other["result"])
            if score >= .90:
                result = choose(other["text"], "", spoken, direct=True, confidence=score, fuzzy=not luna)
    if menu and result.natural and not luna:
        return finish(Heard(), spoken)
    if hint and result.text == hint:
        return finish(Heard(hint, natural=True, verify=True), spoken)
    if luna:
        from .hearing import for_luna
        result = for_luna(result, heard, spoken, held=held)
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
    from .animal import voice_snapshot
    voice_snapshot(session)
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
        result = resolve_turn(decoder, pcm, local, guard, overlay, direct=True, menu=menu, partial=partial,
                              luna=getattr(session, "luna", False) is True)
        guard()
        session.natural_request = result.natural
        session.verify_destination = result.verify
        return result.text
