"""Capture one complete, explicitly held request. No audio is saved or uploaded."""
from array import array
from contextlib import closing
import fcntl
import os
import select
import termios
import time

from . import voice
from .commands import parse
from .desktop import Cancelled, Fault
from .screen import capture, world
from .speech import RATE


HELD = "ptt-held"
RELEASED = "ptt-released"
_LIMIT = RATE * 2 * voice.MAX_SECONDS
_FRAME = RATE // 50 * 2  # 20 ms, 16-bit mono
_SHORT = "Hold [ and ] together while you speak"
_LONG = f"Keep the request under {voice.MAX_SECONDS} seconds"


def _record(fd, guard, overlay, pcm):
    """End on the first release, regardless of pauses or noise between words."""
    started = received = time.monotonic()
    updated = 0.
    poll = select.poll()
    poll.register(fd, select.POLLIN)
    while True:
        state = guard()
        now = time.monotonic()
        if now - started >= voice.MAX_SECONDS or len(pcm) >= _LIMIT:
            return _LONG
        if now - received > .8:
            return "No microphone input. Check the PipeWire source."
        released = state.reason == RELEASED
        events = poll.poll(0 if released else 20)
        if events and events[0][1] & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
            return "Microphone stopped before the request finished"
        if events:
            # Freeze the queue size on key-up. Read every buffered sample,
            # including a possible final negation, without chasing new audio.
            waiting = array("i", [0])
            fcntl.ioctl(fd, termios.FIONREAD, waiting)
            size = waiting[0]
            if len(pcm) + size >= _LIMIT:
                return _LONG
            chunk = os.read(fd, size)
            if not chunk or len(chunk) != size:
                return "Microphone stopped before the request finished"
            received = now
            pcm.extend(chunk)
            if not released and now - updated >= .06 and len(pcm) >= _FRAME:
                end = len(pcm) & ~1
                level = voice._level(pcm[max(0, end - 3*_FRAME):end])
                overlay.show("listen", "Push to talk", "Release either key to send", level, stage="Recording")
                updated = now
        if released:
            if len(pcm) % 2 or len(pcm) < RATE // 2:
                return _SHORT
            return ""


def _prepare(pcm, guard, audio):
    # Estimate the room level from the quietest quarter of the recording.
    # On clean speech filtering can blur short words such as "mine".
    levels = [voice._level(pcm[i:i+_FRAME]) for i in range(0, len(pcm), _FRAME)]
    noisy = sorted(levels)[len(levels)//4] >= .025
    # A held key often already supplies both margins. Doubling the quiet
    # context changes short-word recognition (especially "mine down").
    # Keep the entire recording, including any cancellation after a pause.
    if (not noisy and len(pcm) >= 25*_FRAME and max(levels[:10]) < .002
            and max(levels[-15:]) < .002):
        audio.extend(pcm)
        return False
    # Give both recognizers context at the edges, without ever clipping
    # speech to make room for the 200 ms lead-in or the 300 ms tail.
    audio.extend(bytes(min(10*_FRAME, _LIMIT - len(pcm))))
    if noisy:
        with closing(voice.Denoiser()) as noise:
            for at in range(0, len(pcm), _FRAME):
                if at % (_FRAME * 25) == 0:
                    guard()
                audio.extend(noise.feed(bytes(pcm[at:at+_FRAME]).ljust(_FRAME, b"\0")))
            audio.extend(noise.feed(bytes(_FRAME)))
        # Filter latency and the last partial frame may use up the lead-in.
        del audio[:max(0, len(audio) - _LIMIT)]
    else:
        audio.extend(pcm)
    if len(audio) < _LIMIT:
        audio.extend(bytes(min(15*_FRAME, _LIMIT - len(audio))))
    return noisy


def _foreground(pcm, *, short=False):
    """Find the span of nearby speech amid sustained room sound.

    Keep all pauses between strong speech frames. Short holds already supply
    useful boundaries, including the beginning of softer words.
    """
    if len(pcm) <= 2 * RATE * (1.25 if short else 2.25):
        return pcm
    try:
        import numpy as np
    except ImportError:
        return pcm
    x = np.frombuffer(pcm, dtype="<i2").astype(float)
    width = _FRAME // 2
    frames = np.pad(x, (0, -len(x) % width)).reshape(-1, width)
    # Compare each 50 Hz band with its own background. This prevents a
    # strong fan tone from determining the bounds of a short command.
    mag = np.abs(np.fft.rfft(frames * np.hanning(width)))[:, 5:100]
    floor = np.maximum(np.percentile(mag, 30, axis=0), 50.)
    power = np.sqrt(np.mean(np.minimum(mag / floor, 25.)**2, axis=1))
    active = np.flatnonzero(power > max(2.6*np.median(power), .46*power.max()))
    if len(active) < 2:
        return pcm
    start = max(0, int(active[0]) - 12) * _FRAME
    end = (int(active[-1]) + 16) * _FRAME
    return pcm[start:end] if min(end, len(pcm)) - start >= RATE else pcm


def _word_context(pcm):
    """Keep 200/300 ms at the edges of a single word from a gated mic.

    Excess digital silence can turn a short word into a sentence in the
    dictation decoder. Remove only complete all-zero samples at the ends.
    Even a single quiet sample, or any pause inside the turn, is retained.
    """
    leading = (len(pcm) - len(pcm.lstrip(b"\0"))) // 2 * 2
    trailing = (len(pcm) - len(pcm.rstrip(b"\0"))) // 2 * 2
    start = max(0, leading - 10*_FRAME)
    end = len(pcm) - max(0, trailing - 15*_FRAME)
    if end - start >= RATE:
        del pcm[end:]
        del pcm[:start]


def _grammar(decoder, audio, guard):
    decoder.start()
    try:
        for at in range(0, len(audio), _FRAME):
            if at % (_FRAME * 20) == 0:
                guard()
            decoder.feed(bytes(audio[at:at+_FRAME]))
        # finish() discards the streaming state. A partial is useful for
        # display if both final recognizers return no words, never for input.
        partial = decoder.partial()
        return decoder.finish(), partial
    finally:
        decoder.reset()


def _feedback(decoder, reason):
    heard = getattr(decoder, "heard", "")
    if isinstance(heard, str) and heard and reason in ("", "I heard two different commands"):
        return f'Heard “{heard[:70]}” but could not confirm it'
    return reason or "No clear words. Speak closer to the mic"


def _simple(text):
    """Only a single complete, non-destructive action is eligible for a shorter pass."""
    try:
        command = parse(text)
    except ValueError:
        return None
    if not command.after and command.action in {
        "jump", "left", "right", "up", "down", "approach", "find", "face", "inventory", "status"
    }:
        return command
    return None


def _compatible(first, raw):
    if first == raw:
        return True
    # A generic block reading may hide a specific noun. Require an
    # independent full-length reading before trying the foreground.
    return (first.action in {"approach", "find", "face"} and first.target == "pointed"
            and raw is not None and raw.action == first.action and raw.target != "pointed"
            and not first.species and not first.selector)


def _weak_target(decoder):
    if decoder.weakest >= .65 or decoder.compound:
        return ""
    words = decoder.heard.split()
    if not 3 <= len(words) <= 4:
        return ""
    for prefix, action in (("walk to ", "approach"), ("go to ", "approach"),
                           ("look at ", "face"), ("face ", "face"), ("find ", "find")):
        if decoder.heard.startswith(prefix):
            return action
    return ""


def _decode(decoder, pcm, guard, overlay, menu, *, luna=False):
    """A speech endpoint inside a held clip is never a submission."""
    audio = bytearray()
    try:
        noisy = _prepare(pcm, guard, audio)
        if voice._level(audio) < .002:
            voice.report_heard(overlay)
            return "", False, False, "I couldn't hear speech"
        local, partial = _grammar(decoder, audio, guard)
        guard()
        if local == "stop":
            voice.report_heard(overlay, decoder.heard)
            return "stop", False, False, ""
        # Only hands-free mode requires speaker matching. Both modes still
        # check the complete transcript for negation and conflicting words.
        if hasattr(voice, "resolve_turn"):
            if local and " " not in local and not noisy:
                _word_context(audio)
            utterance = audio
            original = retry = None
            if noisy and decoder.enhanced is True:
                from .speech import _veto
                if _veto(decoder.heard):
                    voice.report_heard(overlay, decoder.heard)
                    return "", False, False, "I heard a cancellation"
                # Feed unfiltered speech to the independent dictation model.
                # Speex and extra edge padding can introduce spurious words.
                utterance = pcm if len(pcm) >= RATE else audio
                candidate = _simple(decoder.heard)
                if candidate and not decoder.veto and not menu:
                    short = candidate.action in {"jump", "left", "right", "up", "down"}
                    foreground = _foreground(pcm, short=short)
                    if len(foreground) < len(pcm):
                        local, partial = _grammar(decoder, pcm, guard)
                        guard()
                        if local == "stop":
                            voice.report_heard(overlay, decoder.heard)
                            return "stop", False, False, ""
                        if _veto(decoder.heard):
                            voice.report_heard(overlay, decoder.heard)
                            return "", False, False, "I heard a cancellation"
                        raw = _simple(decoder.heard)
                        if raw and not _compatible(candidate, raw):
                            voice.report_heard(overlay, decoder.heard)
                            return "", False, False, _feedback(decoder, "I heard two different commands")
                        if not decoder.veto and _compatible(candidate, raw):
                            original = raw
                            utterance = foreground
                            local, partial = _grammar(decoder, utterance, guard)
                            guard()
                elif not local and not menu and (retry := _weak_target(decoder)):
                    # Retry the entire signal. The action must stay the same.
                    local, partial = _grammar(decoder, pcm, guard)
                    guard()
            display = {"partial": partial} if isinstance(partial, str) and partial else {}
            if luna:
                display.update(luna=True, held=True)
            result = voice.resolve_turn(decoder, utterance, local, guard, overlay,
                                        direct=True, menu=menu, **display)
            if result.text and result.text != "stop" and (original or retry):
                confirmed = _simple(result.text)
                if not confirmed or (original and confirmed != original) or (retry and confirmed.action != retry):
                    return "", False, False, _feedback(decoder, "I heard two different commands")
            reason = result.reason if result.text else _feedback(decoder, result.reason)
            return result.text, result.natural, result.verify, reason
        # Vosk-only installations use the existing offline second pass.
        text = local
        if not text and not menu:
            text = voice.navigation_request(decoder, audio, guard, overlay)
        voice.report_heard(overlay, text if not local else "", decoder.heard, partial)
        return text, bool(text and not local), False, ""
    finally:
        audio.clear()


def listen(session, decoder, overlay):
    """Return a complete request, the release-time frame, and a retry hint."""
    session.natural_request = session.verify_destination = False
    overlay.focus_voice = overlay.filtering = False
    overlay.show("busy", "Starting push to talk", "Hold both brackets", stage="Voice")
    state = session.check("listen", ms=overlay.proc.pid, phase="voice")
    if state.reason == HELD:
        from .animal import voice_snapshot
        voice_snapshot(session)

    def guard():
        # Never keep the microphone open waiting for a Fabric observation.
        # Resume observations as soon as the recorder closes.
        current = session.check(phase="voice", observe=not overlay.mic)
        if current.reason not in (HELD, RELEASED):
            raise Cancelled("The push-to-talk request changed")
        return current

    if state.reason != HELD or guard().reason != HELD:
        voice.report_heard(overlay)
        return "", None, _SHORT
    pcm = bytearray()
    try:
        try:
            overlay.mic = True
            overlay.show("busy", "Starting microphone", "Wait for Push to talk", stage="Voice")
            with voice.microphone() as fd:
                error = _record(fd, guard, overlay, pcm)
        finally:
            overlay.mic = False
        if error:
            voice.report_heard(overlay)
            overlay.show("error", error, "Release both keys, then try again")
            # A held or broken device must not submit a truncated prefix.
            end = time.monotonic() + 8
            while guard().reason == HELD:
                if time.monotonic() >= end:
                    raise Fault(error)
                time.sleep(.03)
            return "", None, error
        if guard().reason != RELEASED:
            raise Cancelled("No push-to-talk release")
        overlay.show("busy", "Checking your command", "Mic off   ·   On this device", stage="Voice")
        menu = session.inventory_open or session.table_open
        before = (capture if menu else world)(session, "voice")
        text, natural, verify, reason = _decode(decoder, pcm, guard, overlay, menu,
                                                luna=getattr(session, "luna", False) is True)
        guard()
        session.natural_request, session.verify_destination = natural, verify
        return text, before, reason
    finally:
        pcm.clear()
