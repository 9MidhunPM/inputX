"""Small, outbound-only client for the InputX Companion Release 2 contract."""
from dataclasses import dataclass
from http.client import HTTPSConnection
from ipaddress import IPv4Address, IPv6Address
import json
import os
import re
import ssl
import stat
from threading import local
import time

from .phone_protocol import COMMANDS, LIVE

_ROUTES = LIVE.host
_STATES = {"running", "done", "stopped", "failed"}
_MAX_RESPONSE = 8192
# Published relay responses can take more than one second. Local heartbeat
# expiry and remainingMs are independent, stricter deadlines for game input.
REQUEST_TIMEOUT = 2.2
# An idle published backend sometimes needs several seconds to start. There
# is no arm, phone, command or host heartbeat until creation succeeds.
CREATE_TIMEOUT = 5.0
_TOKEN = re.compile(r"[A-Za-z0-9._~+/\-]+=*")
_ID = re.compile(r"[!-~]{1,192}")


class RelayError(Exception):
    """Only fixed route names and error categories may be shown to the operator."""


class HTTPFailure(RelayError):
    def __init__(self, method, path, status):
        self.status = status
        message = f"{method} {path} returned HTTP {status}"
        if path == _ROUTES["session"]:
            if status in {401,403} or 300 <= status < 400:
                message += ". Check the public Manus URL. Session creation must work without a login or redirect."
            elif status == 404:
                message += ". Publish the backend with the seven /api/ix routes at this origin."
            elif status == 429:
                message += ". The relay is rate limiting new pairings. Try again later."
        super().__init__(message)


def elapsed():
    """A Linux laptop's pairing window and delivery budget also run during suspend."""
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


def origin(value):
    """Parse a bare HTTPS origin without interpreting URL credentials or paths."""
    invalid = ValueError("Use an HTTPS origin with no credentials, path, query or fragment.")
    if not isinstance(value, str) or len(value) > 300 or not value.isascii():
        raise invalid
    match = re.fullmatch(r"https://(\[[a-fA-F0-9:.]+\]|[a-zA-Z0-9.-]+)(?::([0-9]{1,5}))?/?", value)
    if not match:
        raise invalid
    host, port = match.groups()
    if port and not 1 <= int(port) <= 65535:
        raise invalid
    try:
        if host.startswith("["):
            host = f"[{IPv6Address(host[1:-1])}]"
        elif re.fullmatch(r"[.0-9]+", host):
            host = str(IPv4Address(host))
        elif len(host) > 253 or not all(re.fullmatch(
                r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label) for label in host.split(".")):
            raise invalid
    except ValueError:
        raise invalid from None
    suffix = f":{int(port)}" if port and int(port) != 443 else ""
    return f"https://{host.lower()}{suffix}"


def launch_origin(value, root):
    """An explicit origin wins. Bare --companion uses the operator's local site."""
    if value is not True:
        return origin(value)
    try:
        fd = os.open(root/".local"/"companion-origin", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="ascii") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ValueError("Use an owner-controlled .local/companion-origin file.")
            configured = stream.read(302).removesuffix("\n")
    except (OSError, UnicodeError):
        raise ValueError("Supply your published HTTPS origin after the Companion option.") from None
    return origin(configured)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return result


def _fields(value, *names):
    if not isinstance(value, dict) or value.keys() != set(names):
        raise ValueError("Unexpected JSON fields")


def _secret(value):
    return isinstance(value, str) and 32 <= len(value) <= 512 and bool(_TOKEN.fullmatch(value))


@dataclass(frozen=True, repr=False)
class SessionKeys:
    host: str
    pair: str
    seconds: int


@dataclass(frozen=True, repr=False)
class Command:
    id: str
    action: str
    remaining_ms: int


def _parse(op, obj):
    if op == "session":
        _fields(obj, "hostToken", "pairToken", "expiresIn")
        host, pair, seconds = obj["hostToken"], obj["pairToken"], obj["expiresIn"]
        if (not _secret(host) or not _secret(pair) or host == pair
                or type(seconds) is not int or not 1 <= seconds <= 900):
            raise ValueError
        return SessionKeys(host, pair, seconds)
    if op == "poll":
        _fields(obj, "paired", "command")
        paired, cmd = obj["paired"], obj["command"]
        if type(paired) is not bool:
            raise ValueError
        if cmd is None:
            return paired, None
        _fields(cmd, "id", "action", "remainingMs")
        identity, action, remaining = cmd["id"], cmd["action"], cmd["remainingMs"]
        if (not paired or not isinstance(identity, str) or not _ID.fullmatch(identity)
                or not isinstance(action, str) or action not in COMMANDS
                or type(remaining) is not int or not 0 <= remaining <= 3000):
            raise ValueError
        return True, Command(identity, action, remaining)
    _fields(obj, "ok")
    if obj["ok"] is not True:
        raise ValueError


class HTTPS:
    """No ambient auth, cookies, redirects, proxy or network retries."""
    def __init__(self, url):
        self.host = origin(url).removeprefix("https://")
        self.worker = local()
        # Use the platform trust store and hostname verification. Do not
        # configure key logging from the environment, even in debug sessions.
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_default_certs()

    def close(self):
        conn = getattr(self.worker, "connection", None)
        if conn is not None:
            self.worker.connection = None
            conn.close()

    def post(self, path, body, token, timeout):
        return self.request("POST", path, body, token, timeout)

    def request(self, method, path, body, token, timeout=REQUEST_TIMEOUT):
        # Only the separate, game-free contract checker uses the phone routes.
        # The running desktop's Relay has only the four host operations below.
        if not LIVE.accepts(method, path):
            raise RelayError("Unsupported Companion route")
        if method == "POST":
            data = json.dumps(body, separators=(",", ":")).encode("ascii")
        elif body is None:
            data = None
        else:
            raise RelayError("Unsupported Companion route")
        headers = {"Accept": "application/json", "Cache-Control": "no-store"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        # The host polls immediately after creation. Reuse that verified
        # connection so the first heartbeat needs no second TLS handshake.
        # The separate result worker can be idle for minutes between calls.
        reusable = path in (_ROUTES["session"], _ROUTES["poll"])
        if not reusable:
            headers["Connection"] = "close"
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        # Reuse the poller's verified TLS connection without serializing it
        # behind status updates. A broken connection is never retried.
        conn = getattr(self.worker, "connection", None)
        if conn is None:
            conn = self.worker.connection = HTTPSConnection(self.host, timeout=timeout, context=self.context)
            conn.set_debuglevel(0)
        try:
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
            conn.request(method, path, data, headers)
            with conn.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise HTTPFailure(method, path, response.status)
                if response.getheader("Content-Type", "").partition(";")[0].strip().lower() != "application/json":
                    raise RelayError(f"{method} {path} must return JSON")
                cache = response.getheader("Cache-Control", "")
                if "no-store" not in {item.strip().lower() for item in cache.split(",")}:
                    raise RelayError(f"{method} {path} must send Cache-Control no-store")
                expected = response.length
                raw = response.read(_MAX_RESPONSE+1)
                if len(raw) > _MAX_RESPONSE or (expected is not None and len(raw) != expected):
                    raise RelayError(f"Invalid response length for {method} {path}")
                return json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
        except BaseException:
            self.close()
            raise
        finally:
            if not reusable:
                self.close()


class Relay:
    """The desktop can only create, poll, acknowledge and revoke a host session."""
    def __init__(self, url, transport=None):
        self.origin = origin(url)
        self.transport = HTTPS(self.origin) if transport is None else transport

    def _post(self, op, body, token=None):
        path = _ROUTES[op]
        timeout = CREATE_TIMEOUT if op == "session" else REQUEST_TIMEOUT
        start = elapsed()
        try:
            if op != "session" and not _secret(token):
                raise ValueError
            obj = self.transport.post(path, body, token, timeout)
            if op != "session" and elapsed()-start > timeout:
                raise RelayError(f"POST {path} timed out")
            return _parse(op, obj)
        except RelayError:
            raise
        except ssl.SSLError:
            raise RelayError(f"TLS verification failed for POST {path}") from None
        except TimeoutError:
            raise RelayError(f"POST {path} timed out") from None
        except (TypeError, ValueError, RecursionError):
            raise RelayError(f"Invalid JSON contract for POST {path}") from None
        except Exception:
            # Never interpolate a remote body, network exception or header.
            raise RelayError(f"Connection failed for POST {path}") from None

    def session(self):
        return self._post("session", {})

    def poll(self, host, armed, busy):
        if type(armed) is not bool or type(busy) is not bool:
            raise RelayError("Invalid local heartbeat")
        return self._post("poll", dict(armed=armed, busy=busy), host)

    def result(self, host, identity, state, message):
        if (not isinstance(identity,str) or not _ID.fullmatch(identity) or state not in _STATES
                or not isinstance(message,str) or len(message) > 96
                or not message.isprintable()):
            raise RelayError("Invalid local result")
        self._post("result", dict(id=identity, state=state, message=message), host)

    def end(self, host):
        self._post("end", {}, host)

    def close_connection(self):
        if isinstance(self.transport, HTTPS):
            self.transport.close()
