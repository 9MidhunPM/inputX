"""Capture one complete, explicitly held request. No audio is saved or uploaded."""
from array import array
from contextlib import closing
import fcntl
import os
import select
import termios
import time

from . import voice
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
    levels = sorted(voice._level(pcm[i:i+_FRAME]) for i in range(0, len(pcm), _FRAME))
    noisy = levels[len(levels)//4] >= .025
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


def _decode(decoder, pcm, guard, overlay, menu):
    """A speech endpoint inside a held clip is never a submission."""
    audio = bytearray()
    try:
        _prepare(pcm, guard, audio)
        if voice._level(audio) < .002:
            return "", False, False, "I couldn't hear speech"
        decoder.start()
        try:
            for at in range(0, len(audio), _FRAME):
                if at % (_FRAME * 20) == 0:
                    guard()
                decoder.feed(bytes(audio[at:at+_FRAME]))
            local = decoder.finish()
        finally:
            decoder.reset()
        guard()
        if local == "stop":
            return "stop", False, False, ""
        # Only hands-free mode requires speaker matching. Both modes still
        # check the complete transcript for negation and conflicting words.
        if hasattr(voice, "resolve_turn"):
            result = voice.resolve_turn(decoder, audio, local, guard, overlay, direct=True, menu=menu)
            return result.text, result.natural, result.verify, result.reason
        # Vosk-only installations use the existing offline second pass.
        text = local
        if not text and not menu:
            text = voice.navigation_request(decoder, audio, guard, overlay)
        return text, bool(text and not local), False, ""
    finally:
        audio.clear()


def listen(session, decoder, overlay):
    """Return a complete request, the release-time frame, and a retry hint."""
    session.natural_request = session.verify_destination = False
    overlay.focus_voice = overlay.filtering = False
    overlay.show("busy", "Starting push to talk", "Hold both brackets", stage="Voice")
    state = session.check("listen", ms=overlay.proc.pid, phase="voice")

    def guard():
        # Never keep the microphone open waiting for a Fabric observation.
        # Resume observations as soon as the recorder closes.
        current = session.check(phase="voice", observe=not overlay.mic)
        if current.reason not in (HELD, RELEASED):
            raise Cancelled("The push-to-talk request changed")
        return current

    if state.reason != HELD or guard().reason != HELD:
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
        text, natural, verify, reason = _decode(decoder, pcm, guard, overlay, menu)
        guard()
        session.natural_request, session.verify_destination = natural, verify
        return text, before, reason
    finally:
        pcm.clear()
