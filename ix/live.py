"""A short GPT-Live turn. Only the player's input transcript is actionable."""
import base64
import json
import math
import queue
import re
import threading
import time

from .commands import parse
from .desktop import Fault
from .luna import api_key
from .speech import RATE, NUMBERS

URL = "wss://api.openai.com/v1/live/sessions"
MODEL = "gpt-live-1.1"
ACTIVE_PER_MINUTE = .05
CONFIG = {
    "model": MODEL,
    "store": False,
    "audio": {"format": {"type": "audio/pcm", "rate": RATE}},
    "delegation": {"type": "client"},
    "instructions": ("Listen to one short English Minecraft accessibility command. Do not greet, "
                     "speak, call tools or delegate. The client displays the player's own transcript."),
}


def normalize(text):
    """Accept a single full utterance, never a prefix of an unknown request."""
    if not isinstance(text, str) or len(text) > 180:
        return ""
    text = " ".join(text.lower().split()).strip(" .?!,")
    text = re.sub(r"^(?:(?:hey )?input ?x[, ]+)?(?:(?:can|could|would) you )?(?:please[, ]+)?", "", text)
    text = re.sub(r"[, ]+please$", "", text).strip()
    text = re.sub(r"^(?:go|walk over|move) (to|towards?) ", r"walk \1 ", text)
    text = re.sub(r"^look (left|right)$", r"turn \1", text)
    text = re.sub(r"^open (?:the |my )inventory$", "open inventory", text)
    text = re.sub(r"^(walk|move) (forwards?|backwards?) (\w+) (seconds?)$", r"\1 \2 for \3 \4", text)
    for num, word in enumerate(NUMBERS, 1):
        text = text.replace(f"for {word} ", f"for {num} ")
    try:
        command = parse(text)
    except ValueError:
        return ""
    return "stop" if command.action == "stop" else text


def check_setup():
    try:
        from websockets.sync.client import connect
    except ImportError as exc:
        raise Fault("Run ./inputx --setup-live once to install the WebSocket client") from exc
    if not api_key():
        raise Fault("GPT-Live needs OPENAI_API_KEY in the private .env file")
    return connect


class Live:
    """Network operations cannot block the microphone watchdog or issue input."""
    def __init__(self):
        self.ready = threading.Event()
        self.cancel = threading.Event()
        self.finished = threading.Event()
        # At most one short utterance can be buffered while TLS connects.
        self.audio = queue.Queue(maxsize=400)
        self.text = ""
        self.last_delta = 0.
        self.seconds = None
        self.error = None
        self.started = False
        # On process shutdown let a bounded in-flight close finish in the
        # background. The game guard never waits for the network to stop.
        self.thread = threading.Thread(target=self._stream, daemon=False, name="InputX-live")

    def _stream(self):
        from websockets.exceptions import InvalidStatus
        try:
            connect = check_setup()
            with connect(URL, additional_headers={"Authorization": "Bearer " + api_key()},
                         open_timeout=4, close_timeout=.4, compression=None, proxy=None,
                         max_size=256*1024) as sock:
                if not self.cancel.is_set():
                    self._exchange(sock)
        except InvalidStatus as exc:
            self.error = Fault(f"GPT-Live connection refused (HTTP {exc.response.status_code})")
        except Fault as exc:
            self.error = exc
        except Exception as exc:
            # Never log headers, credentials, model content or microphone bytes.
            self.error = Fault(f"GPT-Live connection failed ({type(exc).__name__})")
        finally:
            if self.started and self.seconds is None:
                print("GPT-Live final usage unconfirmed", flush=True)
            self.finished.set()

    def _receive(self, sock, timeout):
        try:
            message = sock.recv(timeout=timeout)
        except TimeoutError:
            return None
        event = json.loads(message)
        kind = event["type"]
        if kind == "error":
            code = str(event.get("error", {}).get("code", "unknown"))
            raise Fault("GPT-Live error " + (code if re.fullmatch("[a-zA-Z0-9_.-]{1,60}", code) else "unknown"))
        if kind == "session.input_transcript.delta":
            delta = event["delta"]
            if not isinstance(delta, str) or len(self.text) + len(delta) > 180:
                raise Fault("Voice command too long")
            self.last_delta = time.monotonic()
            self.text += delta
        if kind == "session.closed":
            seconds = event.get("usage", {}).get("seconds")
            if type(seconds) not in (float, int) or not math.isfinite(seconds) or not 0 <= seconds < 3600:
                raise Fault("Missing GPT-Live usage confirmation")
            self.seconds = seconds
            print(f"GPT-Live closed • {seconds:g} s • estimated ${seconds*ACTIVE_PER_MINUTE/60:.5f} voice", flush=True)
            if event.get("reason") != "close_requested":
                raise Fault("GPT-Live ended the session early")
        return kind

    def _exchange(self, sock):
        send = lambda obj: sock.send(json.dumps(obj))
        send({"type":"session.start", "session":CONFIG})
        deadline = time.monotonic() + 5
        while not self.started and not self.cancel.is_set():
            if time.monotonic() > deadline:
                raise Fault("GPT-Live did not start in time")
            self.started = self._receive(sock, .05) == "session.started"
        if self.started:
            self.ready.set()
        deadline = time.monotonic() + 10
        while not self.cancel.is_set():
            if time.monotonic() > deadline:
                self.error = Fault("GPT-Live voice timeout")
                break
            try:
                chunk = self.audio.get(timeout=.018)
            except queue.Empty:
                chunk = b""
            if chunk is None or self.cancel.is_set():
                break
            if chunk:
                send({"type":"session.input_audio.append","audio":base64.b64encode(chunk).decode("ascii")})
            while not self.cancel.is_set() and self._receive(sock, 0) is not None:
                if self.seconds is not None:
                    raise Fault("Unexpected early end of GPT-Live session")
                if time.monotonic() > deadline:
                    raise Fault("GPT-Live voice timeout")
        send({"type":"session.close"})
        deadline = time.monotonic() + 2.5
        while self.seconds is None:
            if time.monotonic() > deadline:
                raise Fault("GPT-Live final usage unconfirmed")
            self._receive(sock, .05)

    def _wait(self, event, check, timeout):
        end = time.monotonic() + timeout
        while not event.wait(.04):
            check()
            if self.error:
                raise self.error
            # An event can arrive while the foreground guard is polling.
            if event.is_set():
                break
            if time.monotonic() > end or self.finished.is_set():
                raise Fault("GPT-Live timeout. No command sent")
        check()
        if self.error:
            raise self.error

    def begin(self, check):
        check_setup()
        check()
        self.thread.start()

    def start(self, check):
        self.begin(check)
        self._wait(self.ready, check, 7)

    def feed(self, chunk):
        if self.error:
            raise self.error
        if self.finished.is_set():
            raise Fault("GPT-Live session ended")
        try:
            self.audio.put_nowait(chunk)
        except queue.Full:
            raise Fault("Audio upload stalled") from None

    def finish(self, check, *, endpoint=True):
        # GPT-Live emits incremental captions with no "final transcript"
        # event. Send synthetic zeros after the detected speech boundary
        # while waiting for stable text, then require server closure.
        if self.thread.ident is not None:
            self._wait(self.ready, check, 5)
        start = time.monotonic()
        stable = ""
        while endpoint and time.monotonic() - start < 2.1:
            check()
            now = time.monotonic()
            text = self.text.strip()
            punctuated = text.endswith((".", "?", "!"))
            if (text and self.audio.empty() and now - start >= (.24 if punctuated else .65)
                    and now - self.last_delta >= (.32 if punctuated else .62)):
                stable = text
                break
            self.feed(bytes(RATE // 10))  # 50 ms mono PCM16
            time.sleep(.05)
        self.feed(None)
        self._wait(self.finished, check, 3.25)
        if self.seconds is None:
            raise Fault("Unconfirmed GPT-Live result")
        # Never promote a late fragment or an expired partial to a command.
        return normalize(stable) if stable and stable == self.text.strip() else ""

    def close(self):
        self.cancel.set()
