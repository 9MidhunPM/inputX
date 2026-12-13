"""An isolated Release 2 relay check. No desktop, Fabric or input dependencies."""
import sys

from .phone_api import HTTPS, Relay, RelayError, _ID, _secret, elapsed
from .phone_protocol import LIVE


def _require(condition, message):
    if not condition:
        raise RelayError(message)


def check(host, phone, report=print):
    """Create both roles here. No real player's session or invitation can be supplied."""
    def request(method, path, body=None, token=None):
        try:
            reply = phone.request(method, path, body, token)
        except RelayError:
            raise
        except Exception:
            raise RelayError(f"Invalid response or connection failure on {method} {path}") from None
        _require(isinstance(reply, dict), f"{method} {path} must return a JSON object")
        return reply

    def status(armed, busy, last=None):
        response = request("GET", LIVE.phone["status"], token=phone_token)
        _require(set(response) == {"armed","online","busy","last"} and response["online"] is True
                 and response["armed"] is armed and response["busy"] is busy and response["last"] == last,
                 "GET /api/ix/status did not confirm the host state and latest result")

    def heartbeat(armed, busy=False):
        _require(host.poll(keys.host, armed, busy) == (True, None),
                 "POST /api/ix/poll expected a paired session with no queued command")

    keys = host.session()
    try:
        report("Session created")
        _require(host.poll(keys.host, False, False) == (False, None),
                 "POST /api/ix/poll expected a new unpaired session")
        pair = request("POST", LIVE.phone["pair"], {"pairToken": keys.pair})
        phone_token = pair.get("phoneToken")
        _require(set(pair) == {"phoneToken"} and _secret(phone_token)
                 and phone_token not in (keys.host, keys.pair),
                 "POST /api/ix/pair must return a separate phoneToken")
        heartbeat(False)
        status(False, False)
        report("Test phone paired and disarmed")
        # The advertised arm belongs solely to this temporary relay fixture.
        # This module has no means of selecting a window or enabling gameplay.
        heartbeat(True)
        status(True, False)
        seen = set()
        for action in ("AHEAD","TREE","HOME","IDENTIFY","SPOT","STOP"):
            # The checker plays *both* roles. Refresh just before submission
            # so a slow phone status request cannot consume the host lease.
            heartbeat(True, action == "STOP")
            result = request("POST", LIVE.phone["command"], {"action": action}, phone_token)
            identity = result.get("id")
            _require(isinstance(identity, str) and _ID.fullmatch(identity) and identity not in seen
                     and result == {"id":identity, "state":"pending"},
                     "POST /api/ix/command must return a new pending command ID")
            seen.add(identity)
            sent = elapsed()
            paired, cmd = host.poll(keys.host, True, action == "STOP")
            _require(paired and cmd and cmd.id == identity and cmd.action == action,
                     f"POST /api/ix/poll did not deliver the matching {action} claim")
            _require(elapsed()-sent < cmd.remaining_ms/1000,
                     f"The {action} claim expired during POST /api/ix/poll")
            def acknowledge(state):
                message = "Relay check only"
                host.result(keys.host, identity, state, message)
                heartbeat(True, state == "running")
                status(True, state == "running",
                       dict(id=identity, action=action, state=state, message=message))
            if action != "STOP":
                acknowledge("running")
            if action == "SPOT":
                report("SPOT running, checking Stop preemption")
                continue
            state = "stopped" if action == "STOP" else "done"
            acknowledge(state)
            report(f"{action} {state} confirmed by status")
        heartbeat(False)
    finally:
        host.end(keys.host)
        report("Test session revoked")


def run(url):
    print("Companion server check • isolated test roles • Minecraft controls stay off", flush=True)
    try:
        relay = Relay(url)
        try:
            check(relay, HTTPS(url), lambda line: print(line, flush=True))
        finally:
            relay.close_connection()
    except RelayError as error:
        print("Companion check failed •", error, file=sys.stderr)
        return 1
    except (OSError, ValueError):
        print("Could not initialize the Companion HTTPS client", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print("All seven relay routes passed • game controls were not exercised")
    return 0
