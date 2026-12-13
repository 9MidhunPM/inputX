"""In-memory reference relay and phone. No TCP listener, API key or actual game."""
from hashlib import sha256
import secrets
from threading import Lock
import time
from urllib.parse import unquote

from ix.phone_api import RelayError

ORIGIN = "https://companion.invalid"
ACTIONS = {"AHEAD", "IDENTIFY", "TREE", "SPOT", "HOME", "STOP"}


def _digest(value):
    if not isinstance(value, str):
        raise RelayError("Missing role")
    return sha256(value.encode()).digest()


class Backend:
    """Model Release 2 transactions and server time independently from desktop polling."""
    def __init__(self, clock=time.monotonic, *, phone_timeout=None):
        self.clock = clock
        self.phone_timeout = phone_timeout
        self.lock = Lock()
        self.sessions = []
        self.requests = []
        self.results = []

    def post(self, path, body, token=None, timeout=1):
        return self.request("POST", path, body, token)

    def request(self, method, path, body=None, token=None):
        with self.lock:
            now = self.clock()
            self.sessions[:] = [s for s in self.sessions if s["expires"] > now]
            if (method != ("GET" if path == "/api/ix/status" else "POST")
                    or method == "GET" and body is not None
                    or method == "POST" and not isinstance(body, dict)):
                raise RelayError("Bad method or request")
            # Audit only route, auth presence and field names. Pairing is never logged.
            self.requests.append((method, path, token is not None, frozenset(body or {})))
            if path == "/api/ix/session":
                if token or body:
                    raise RelayError("Malformed session")
                host, pair = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                self.sessions.append(dict(host=_digest(host), pair=_digest(pair), phone=None, armed=False,
                                          busy=False, claim=None, seen=None, last=None,
                                          created=now, expires=now+900))
                return dict(hostToken=host,pairToken=pair,expiresIn=900)
            if path == "/api/ix/pair":
                if token or set(body) != {"pairToken"}:
                    raise RelayError("Bad pairing request")
                pair = _digest(body["pairToken"])
                for s in self.sessions:
                    if s["pair"] == pair and now-s["created"] < 60 and s["phone"] is None:
                        phone = secrets.token_urlsafe(32)
                        s.update(phone=_digest(phone), pair=None, phone_seen=now)
                        return dict(phoneToken=phone)
                raise RelayError("Invalid, expired or redeemed pairing")
            role = "phone" if path in {"/api/ix/command", "/api/ix/status"} else "host"
            key = _digest(token)
            s = next((r for r in self.sessions if r[role] == key), None)
            if s is None:
                raise RelayError("Invalid role")
            if path == "/api/ix/end":
                if body:
                    raise RelayError("Unexpected fields")
                self.sessions.remove(s)
                return {"ok": True}

            # Optional closed-tab rule for the Manus integration test. The
            # desktop can only observe the server's paired flag.
            if (self.phone_timeout and s["phone"] is not None
                    and now - s["phone_seen"] >= self.phone_timeout):
                s.update(phone=None, armed=False, busy=False, claim=None, last=None)
                if role == "phone":
                    raise RelayError("Controller disconnected")
            if role == "phone":
                s["phone_seen"] = now
            online = s["seen"] is not None and now-s["seen"] < 3
            last = s["last"]
            pending = last and last["state"] == "pending" and not s["claim"]
            if pending and (not online or now >= s["deadline"]):
                last.update(state="expired",message="Request expired")
                pending = False
            if path == "/api/ix/status":
                return dict(online=online, armed=bool(online and s["armed"]),
                            busy=bool(online and (s["busy"] or s["claim"])),
                            last=last.copy() if last else None)
            if path == "/api/ix/command":
                if (set(body) != {"action"} or not isinstance(body["action"],str)
                        or body["action"] not in ACTIONS):
                    raise RelayError("Invalid action")
                action = body["action"]
                if not online or not s["armed"]:
                    raise RelayError("Not ready")
                if pending or s["busy"] or s["claim"]:
                    if action != "STOP" or last and last["action"] == "STOP" and (pending or s["claim"]):
                        raise RelayError("Busy")
                identity = secrets.token_urlsafe(16)
                s.update(last=dict(id=identity,action=action,state="pending",message=""),
                         deadline=now+3,claim=None)
                return dict(id=identity,state="pending")
            if path == "/api/ix/poll":
                if set(body) != {"armed","busy"} or not all(type(v) is bool for v in body.values()):
                    raise RelayError("Malformed poll")
                s.update(seen=now,armed=body["armed"] and s["phone"] is not None,busy=body["busy"])
                command = None
                if pending:
                    if not s["armed"]:
                        last.update(state="stopped",message="Disarmed")
                    elif not s["busy"] or last["action"] == "STOP":
                        s["claim"] = last["id"]
                        command = dict(id=last["id"],action=last["action"],
                                       remainingMs=int((s["deadline"]-now)*1000))
                    else:
                        last.update(state="failed",message="Busy")
                return dict(paired=s["phone"] is not None,command=command)
            if path == "/api/ix/result":
                if (set(body) != {"id","state","message"} or not s["claim"] or s["claim"] != body["id"]
                        or not last or last["id"] != body["id"]
                        or body["state"] not in {"running","done","stopped","failed"}
                        or not isinstance(body["message"],str) or len(body["message"]) > 96
                        or not body["message"].isprintable()):
                    raise RelayError("Invalid or superseded result")
                last.update(body)
                self.results.append(last.copy())
                if body["state"] != "running":
                    s.update(claim=None, busy=False)
                return dict(ok=True)
            raise RelayError("Unknown route")


class Phone:
    def __init__(self, backend):
        self.backend, self.token = backend, None

    def pair(self, url):
        prefix = ORIGIN + "/#pair="
        if not url.startswith(prefix):
            raise ValueError("Unexpected pairing route")
        self.token = self.backend.post("/api/ix/pair", dict(pairToken=unquote(url[len(prefix):])))["phoneToken"]

    def press(self, action):
        return self.backend.post("/api/ix/command", dict(action=action), self.token)["id"]

    def status(self):
        return self.backend.request("GET","/api/ix/status",token=self.token)
