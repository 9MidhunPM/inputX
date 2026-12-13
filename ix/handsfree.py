"""A guarded PipeWire stream, one locally segmented utterance per command."""
from array import array
from collections import deque
from contextlib import ExitStack, closing
import ctypes as ct
import fcntl
import os
import select
import termios
import time

from . import voice
from .commands import parse
from .desktop import Fault
from .screen import capture, world
from .speech import RATE


FRAME = RATE // 50 * 2  # 20 ms mono signed PCM16
QUIET = bytes(FRAME)
END_FRAMES = 14
NOISY_END_FRAMES = 20


class SpeechGate:
    """WebRTC VAD. Never start a session on a single click or hangover."""
    def __init__(self):
        try:
            lib = self.lib = ct.CDLL("libwebrtc-audio-processing-1.so")
            ptr, num = ct.c_void_p, ct.c_int
            for name, result, args in [
                ("Create", ptr, []), ("Free", None, [ptr]), ("Init", num, [ptr]),
                ("set_mode", num, [ptr, num]),
                ("Process", num, [ptr, num, ct.c_char_p, ct.c_size_t]),
            ]:
                fn = getattr(lib, "WebRtcVad_" + name)
                fn.argtypes, fn.restype = args, result
        except (OSError, AttributeError) as e:
            raise Fault("Hands-free voice requires Arch package webrtc-audio-processing-1") from e
        self.cleaner = voice.Denoiser()
        self.lead = deque(maxlen=15)
        self.votes = deque(maxlen=5)
        self.room = deque(maxlen=100)
        self.raw_room = deque(maxlen=100)
        self.recent = deque(maxlen=25)
        self.filtering = False
        self.handle = lib.WebRtcVad_Create()
        if not self.handle or lib.WebRtcVad_Init(self.handle) or lib.WebRtcVad_set_mode(self.handle, 2):
            self.close()
            raise Fault("Could not initialize local speech detection")
        self.frames = self.quiet = 0
        self.background = 0.
        self.discard = False

    def close(self):
        self.cleaner.close()
        self.lead.clear()
        self.votes.clear()
        self.room.clear()
        self.raw_room.clear()
        self.recent.clear()
        if self.handle:
            self.lib.WebRtcVad_Free(self.handle)
            self.handle = None

    def finish_turn(self, *, discard=False):
        self.frames = self.quiet = 0
        self.lead.clear()
        self.votes.clear()
        self.recent.clear()
        self.discard = discard

    def feed(self, frame):
        """Return an event and PCM, or None while waiting for speech."""
        if len(frame) != FRAME or not self.handle:
            raise Fault("Invalid local audio frame")
        # Keep Speex trained, but preserve the original consonants when the
        # room is already quiet. Never change streams in the middle of a word.
        cleaned = self.cleaner.feed(frame)
        raw = voice._level(frame)
        self.raw_room.append(raw)
        raw_levels = sorted(self.raw_room)
        floor = raw_levels[len(raw_levels)//4]
        if not self.frames and not self.discard:
            filtering = floor > (.012 if self.filtering else .024)
            if filtering != self.filtering:
                self.room.clear()
                self.filtering = filtering
        if self.filtering:
            frame = cleaned
        result = self.lib.WebRtcVad_Process(self.handle, RATE, frame, FRAME // 2)
        if result not in (0, 1):
            raise Fault("Local speech detection failed")
        energy = voice._level(frame)
        if not self.frames and not self.discard:
            # A noisy mic can keep WebRTC positive even between words.
            # Estimate the floor independently, then freeze it during speech.
            self.room.append(energy)
            self.background = sorted(self.room)[len(self.room)//4]
        busy = self.frames or self.discard
        minimum = max(.012, self.background * (1.6 if busy else 2.1))
        active = result and energy >= minimum
        # Some devices send digital zeros at startup. Keep measuring even
        # when WebRTC labels the *entire* stream as speech. A high sustained
        # floor needs a pronounced rise, without penalizing quiet voices.
        noisy = raw_levels[len(raw_levels)//10] > .035 and len(raw_levels) >= 10
        if noisy:
            ambient = min(floor * 1.5, raw_levels[len(raw_levels)//2])
            active = active and raw >= min(.7, ambient * (1.35 if busy else 1.85))
        self.recent.append(active)
        self.quiet = 0 if active else min(self.quiet + 1, NOISY_END_FRAMES)
        # In a noisy room a stray transient should not hold a turn open.
        # Require a longer overall pause and a quiet tail in that case.
        ended = self.quiet >= (NOISY_END_FRAMES if noisy else END_FRAMES)
        if noisy and len(self.recent) == self.recent.maxlen:
            ended = ended or (self.quiet >= 5 and sum(self.recent) <= 2)
        if self.discard:
            # A long phrase is never split into independently actionable pieces.
            if ended:
                self.discard = False
            return None
        if not self.frames:
            self.votes.append(energy if active else 0.)
            # Retain quiet initial consonants and short words such as "don't".
            # The rolling lead-in and complete turn stay in local memory.
            self.lead.append(frame)
            # A newly opened mic can pass several VAD frames of fan noise
            # before WebRTC has learned its background. Require some dynamics.
            levels = [level for level in self.votes if level]
            if len(self.room) < 10 or len(levels) < 4 or max(levels) < min(.35, min(levels)*1.3):
                return None
            # Broadband hiss flips signs almost every other sample. Wait
            # for a voiced sound, keeping preceding fricatives in the lead.
            samples = array("h", frame)
            if sum((a < 0) != (b < 0) for a, b in zip(samples, samples[1:])) > .38 * len(samples):
                return None
            self.frames = len(self.lead)
            data = b"".join(self.lead)
            self.lead.clear()
            self.votes.clear()
            return "start", data
        self.frames += 1
        if self.frames - self.quiet > 50 * voice.MAX_SECONDS:
            self.finish_turn(discard=True)
            return "long", b""
        if ended:
            self.finish_turn()
            return "end", frame
        return "audio", frame


class Listener:
    """Run on the guard thread. During work, only local stop can interrupt."""
    def __init__(self, session, decoder, overlay, live=False):
        if live:
            raise Fault("Speech is local. Start InputX without --live.")
        self.session, self.decoder, self.overlay = session, decoder, overlay
        self.live = live
        self.resources = ExitStack()
        self.pending = bytearray()
        self.stop_only = False
        self.was_busy = False
        self.skip_fragment = False
        self.inventory_hint = False
        self.silent_frames = 0

    def __enter__(self):
        with ExitStack() as stack:
            self.overlay.place(self.session.state)
            self.overlay.show("busy", "Preparing hands-free voice", "Super + Shift + ] to mute", stage="Voice")
            from .endpoint import detector
            from .speaker import load
            self.decoder.prepare()
            self.player = None if self.overlay.focus_paused is True else load()
            self.overlay.focus_voice = self.player is not None
            stack.callback(setattr, self.overlay, "filtering", False)
            self.gate = stack.enter_context(closing(detector()))
            self.session.wait(.10, phase="voice")
            self.session.check("listen", ms=self.overlay.proc.pid, phase="voice")
            stack.callback(self.decoder.reset)
            stack.callback(setattr, self.overlay, "mic", False)
            self.overlay.mic = True
            self.overlay.show("ready", "Listening for your voice" if self.player else "Listening on this device",
                              "Super + Shift + ] to mute", stage="Hands-free")
            self._check()
            self.fd = stack.enter_context(voice.microphone(continuous=True))
            self.last_audio = time.monotonic()
            self.resources = stack.pop_all()
        return self

    def __exit__(self, *_):
        self.session.poll_stop = None
        self.resources.close()
        self.pending.clear()

    def _check(self):
        return self.session.check(phase="voice")

    def _events(self, timeout, limit=FRAME*20):
        if limit and select.select([self.fd], [], [], timeout)[0]:
            if timeout and self.gate.frames:
                # A mute or focus change may have occurred during the wait.
                self._check()
            data = os.read(self.fd, limit)
            if not data:
                raise Fault("Microphone disconnected. Check the PipeWire source.")
            self.last_audio = time.monotonic()
            self.pending.extend(data)
        elif time.monotonic() - self.last_audio > 1.5:
            raise Fault("Microphone stalled. Check the PipeWire source.")
        while len(self.pending) >= FRAME:
            frame = bytes(self.pending[:FRAME])
            del self.pending[:FRAME]
            if self.skip_fragment:
                self.skip_fragment = False
                continue
            self.silent_frames = self.silent_frames + 1 if frame == QUIET else 0
            if timeout and not self.stop_only and self.silent_frames == 500:
                self.overlay.show("ready", "No microphone signal yet",
                                  "If you're speaking, check mute and your input device", stage="Listening")
            event = self.gate.feed(frame)
            if event:
                yield event

    def _stop(self, kind, audio):
        if kind == "start":
            self.stop_only = True
            self.decoder.start(stop_only=True)
        if kind == "long":
            self.stop_only = False
            self.decoder.reset()
            return False
        kind = self._decode(kind, audio)
        if kind == "noise":
            self.stop_only = False
            return False
        if kind == "end":
            self.stop_only = False
            stopped = self.decoder.finish() == "stop"
            if stopped and not self.player:
                voice.report_heard(self.overlay, self.decoder.heard)
            return stopped
        # A partial may interrupt movement, never start it.
        phrase = self.decoder.partial()
        if not phrase:
            return False
        try:
            stopped = parse(phrase).action == "stop"
        except ValueError:
            return False
        if stopped and not self.player:
            voice.report_heard(self.overlay, phrase)
        return stopped

    def poll_stop(self):
        """Nonblocking callback for Session.check. No cloud calls or action queue."""
        self.was_busy = True
        return any(self._stop(kind, audio) for kind, audio in self._events(0))

    def _decode(self, kind, audio):
        # Vosk can detect a pause independently when the neural detector
        # hears background speech. Never turn partial text into an action.
        endpoint = self.decoder.feed(audio)
        if kind == "audio" and endpoint is True and self.gate.quiet >= 5:
            self.gate.finish_turn()
            return "end"
        # Sustained unrelated sound can keep both detectors active. Once
        # there's been 2.5 s with no recognizable words, refuse the entire
        # segment. Never parse a suffix or send this audio to a second pass.
        if kind == "audio" and self.gate.frames >= 125 and self.gate.frames % 25 == 0:
            if not self.decoder.partial().replace("[unk]", "").strip():
                self.decoder.reset()
                self.gate.finish_turn(discard=True)
                return "noise"
        return kind

    def _resume(self):
        # Only process audio already in the pipe as stop-only. A fixed
        # snapshot avoids chasing new microphone data indefinitely.
        self.was_busy = False
        waiting = array("i", [0])
        fcntl.ioctl(self.fd, termios.FIONREAD, waiting)
        remaining = waiting[0]
        while remaining or len(self.pending) >= FRAME:
            self._check()
            size = min(remaining, FRAME*20)
            if any(self._stop(kind, audio) for kind, audio in self._events(0, size)):
                return True
            remaining -= size
        if not self.stop_only:
            # Don't replay the busy period's lead-in, even if the first
            # syllable had not yet triggered the speech detector.
            self.skip_fragment = bool(self.pending)
            self.gate.finish_turn(discard=self.gate.discard or any(self.gate.recent))
        return False

    def listen(self):
        """Return normalized text and a frame taken at speech onset."""
        self.session.poll_stop = None
        self.session.natural_request = False
        self.session.verify_destination = False
        if self.was_busy and self._resume():
            return "stop", None
        image = None
        pcm = bytearray()
        partial = ""
        last_update = 0.
        label = "On device"
        detail = "Super + Shift + ] to mute"
        inventory = getattr(self.session, "inventory_open", False) is True
        table = getattr(self.session, "table_open", False) is True
        if table:
            detail = "Say “close the crafting table” or request a tool"
        if inventory:
            detail = "Say “close inventory”   ·   Super + Shift + ] to mute"
            if not self.inventory_hint:
                self.overlay.show("ready", "Inventory open", detail, stage="Voice")
        self.inventory_hint = inventory
        try:
            while True:
                # Only idle waiting is unlimited. A spoken command and every
                # movement it triggers have their own expiry.
                if image is None:
                    self.session.deadline = time.monotonic() + 90
                state = self._check()
                if time.monotonic() >= self.overlay.next_layout:
                    self.overlay.sync(state, False)
                for kind, audio in self._events(.04):
                    if self.stop_only:
                        if self._stop(kind, audio):
                            return "stop", None
                        continue
                    if kind == "long":
                        self.decoder.reset()
                        if not self.player:
                            voice.report_heard(self.overlay, partial, unattended=True)
                        self.overlay.show("error", "That request was too long",
                                          "Pause, then try one command under seven seconds", stage=label)
                        return "", None
                    if kind == "start":
                        self.overlay.filtering = bool(getattr(self.gate, "noisy", False) or
                                                      getattr(self.gate, "filtering", False))
                        self.session.deadline = time.monotonic() + voice.MAX_SECONDS + 6
                        self._check()
                        self.decoder.start()
                        self.overlay.show("listen", "Listening…", detail, stage=label)
                        # Only an inventory explicitly opened by this session
                        # may bypass the ordinary first-person HUD check.
                        image = (capture if inventory or table else world)(self.session, "voice")
                        from .animal import voice_snapshot
                        voice_snapshot(self.session)
                        self._check()
                    pcm.extend(audio)
                    kind = self._decode(kind, audio)
                    if kind == "noise":
                        self.overlay.show("ready", "Waiting for a clear command",
                                          "Pause briefly, then speak again", stage=label)
                        return "", None
                    if kind == "end":
                        self._check()
                        text = self.decoder.finish()
                        if text == "stop":
                            if not self.player:
                                voice.report_heard(self.overlay, self.decoder.heard)
                            return "stop", None
                        if self.player and not voice.matches_player(self.player, pcm, self._check):
                            reason = {"quiet": "Your mic signal was too quiet",
                                      "mixed": "I heard overlapping voices"}.get(
                                          self.player.reason, "I couldn't match your voice")
                            self.overlay.show("ready", reason, "Hold [ and ] to speak once, or use Standard mic",
                                              stage="Voice focus")
                            return "", None
                        self.session.poll_stop = self.poll_stop
                        try:
                            result = voice.resolve_turn(self.decoder, pcm, text, self._check, self.overlay,
                                                        direct=self.player is not None, menu=inventory or table,
                                                        partial=partial, luna=getattr(self.session, "luna", False) is True)
                            text = result.text
                            self.session.natural_request = result.natural
                            self.session.verify_destination = result.verify
                        finally:
                            self.session.poll_stop = None
                        self._check()
                        if (inventory and getattr(self.session, "luna", False) is not True
                                and text not in {"close inventory", "close my inventory", "close the inventory"}):
                            self.overlay.show("error", "Inventory is still open", detail, stage=label)
                            return "", None
                        if not text:
                            self.overlay.show("error", result.reason or "I didn’t catch a clear command",
                                              "Try “jump” or “walk to that tree”   ·   Still listening", stage=label)
                            return "", None
                        self.session.deadline = time.monotonic() + 90
                        return text, image
                    if time.monotonic() - last_update > .07:
                        # Wait for the complete turn and speaker check before displaying words.
                        current = self.decoder.partial()
                        if current and current.replace("[unk]", "").strip():
                            partial = current
                        self.overlay.show("listen", "Listening…", detail, voice._level(audio), stage=label)
                        last_update = time.monotonic()
        finally:
            pcm.clear()
