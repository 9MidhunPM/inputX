"""A fixed local menu for touch, mouse and keyboard. Only indices cross the UI boundary."""
from dataclasses import dataclass
import json
import queue
import secrets
import socket
import threading
import time

from .commands import STATUS_QUESTIONS, parse, tree_species
from .desktop import Cancelled, Fault, game_geometry


@dataclass(frozen=True)
class Choice:
    text: str = ""
    pin: tuple | None = None
    signature: tuple | None = None
    goal: tuple | None = None
    voice: bool = False


def catalog(view, trees=None, animals=None, *, close="", goals=None):
    """Build the display and private action list from one selected world."""
    choices = []
    pages = {}

    def tile(icon, label, text="", *, page="", caption="", confirm=False, goal=None, pin=None, signature=None):
        result = dict(icon=icon, label=label, caption=caption, page=page, confirm=confirm)
        if not page:
            if not goal:
                parse(text)  # Never offer an unrecognized or online-only action.
            result["index"] = len(choices)
            choices.append(Choice(text, pin, signature, goal))
        return result

    def section(key, title, cards, more=(), heading="Suggestions"):
        pages[key] = dict(title=title, cards=cards, more=more, heading=heading)

    if close:
        if close not in {"close inventory", "close the crafting table"}:
            raise Fault("Unknown game menu")
        is_table = close == "close the crafting table"
        section("actions", "Back to the game", [
            tile("table" if is_table else "bag", "Close workbench" if is_table else "Close bag", close)])
        return pages, choices

    primary = [tile("jump", "Jump", "jump"), tile("walk", "Move", page="move"),
               tile("look", "Look", page="look"), tile("bag", "My bag", page="bag")]
    section("move", "Move", [tile("walk", "Walk ahead", "walk forward", caption="1 second"),
                             tile("map", "Go there", "walk there", caption="Where I point"),
                             tile("back", "Step back", "move backwards for 0.4 seconds"),
                             tile("home", "Go home", "go home", caption="To my saved spot")],
            [tile("tree", "Trees", page="trees"), tile("home", "Save home", "mark home", confirm=True),
             tile("door", "Open door", "open the door")], "Places")
    section("look", "Look around", [
        tile("left", "Turn left", "turn left"), tile("right", "Turn right", "turn right"),
        tile("up", "Look up", "look up"), tile("down", "Look down", "look down")],
        [tile("tree", "Trees", page="trees"), tile("block", "What is this?", "what is that block"),
         tile("around", "Turn around", "turn around")], "Explore")
    supplies = (tile("supplies", "My supplies", "check my supplies") if "check my supplies" in STATUS_QUESTIONS
                else tile("map", "Nearby", "what is nearby"))
    section("bag", "My bag", [
        tile("bag", "Open bag", "open inventory"), supplies,
        tile("status", "My health", "check my status"), tile("block", "In my hand", "what am i holding")],
        [tile("planks", "Make planks", "craft planks", confirm=True),
         tile("table", "Make table", "craft a crafting table", confirm=True),
         tile("plant", "Plant a tree", "plant a tree", confirm=True)], "Make something")

    suggested = []
    species = {}
    world = view.get("world")
    if trees and type(world) is int and trees.get("world") == world:
        from .tree_goal import _identity, _select
        for obj in trees.get("trees", ()):
            kind = tree_species(obj["id"])
            if kind:
                species.setdefault(kind, 0)
                species[kind] += 1
        for kind in ("", *sorted(species)):
            name = kind.replace("_", " ")
            key = "tree-" + kind
            noun = "the nearest " + (name + " " if kind else "") + "tree"
            try:
                tree = _select(trees, selector="nearest", species=kind)
            except Fault:
                continue
            identity = _identity(tree)
            pin = dict(pin=("tree", identity[:3]), signature=(trees["world"], identity))
            title = name.title() + " tree" if kind else "Closest tree"
            section(key, title, [
                tile("look", "Look at it", "look at " + noun, **pin),
                tile("walk", "Walk to it", "walk to " + noun, **pin),
                tile("wood", "Collect wood", "mine " + noun, confirm=True, **pin),
                tile("map", "Find it", "find " + noun, **pin)])
    tree_cards = [tile(k if k != "oak" else "tree", k.replace("_", " ").title(),
                       page="tree-" + k, caption=f"{n} in view") for k,n in sorted(species.items())
                  if "tree-" + k in pages]
    if "tree-" in pages:
        tree_cards.insert(0, tile("tree", "Closest tree", page="tree-"))
    if tree_cards:
        suggested.append(tile("tree", "Choose a tree", page="trees"))
    section("trees", "Choose a tree", tree_cards)
    if animals and type(world) is int and animals.get("world") == world:
        from .animal import _key, _select
        for name in ("sheep", "cow", "pig", "chicken"):
            try:
                mob = _select(animals, name, selector="nearest")
            except Fault:
                continue
            noun = "the nearest " + name
            pin = name, _key(mob)
            icon = name
            section(name, name.capitalize(), [
                tile(icon, "Find it", "find " + noun, pin=pin),
                tile("look", "Look at it", "look at " + noun, pin=pin),
                tile("walk", "Walk to it", "walk to " + noun, pin=pin)])
            suggested.append(tile(icon, name.capitalize(), page=name))
    items = set(view.get("items", ()))
    if any(s.endswith("_sapling") for s in items):
        suggested.append(tile("plant", "Plant a tree", "plant a tree", confirm=True))
    if any(tree_species(s) for s in items):
        suggested.append(tile("planks", "Make planks", "craft planks", confirm=True))
    if (view.get("hit") or {}).get("id", "").endswith("_door"):
        suggested.insert(0, tile("door", "Open door", "open the door"))
    if view.get("hit"):
        suggested.append(tile("block", "What is this?", "what is that block"))
    if view.get("safeBreak") is True and view.get("hit") and type(world) is int:
        from .blocks import SOIL, block_pin
        hit = view["hit"]
        pin = block_pin(view)
        name = hit["id"].replace("_", " ").capitalize()
        cards = [tile("pickaxe", "Mine one block", "mine", caption=name, confirm=True, pin=pin)]
        if hit["id"] in SOIL:
            cards.append(tile("block", "Mine dirt row", "mine the dirt blocks", caption="Up to 3 blocks",
                              confirm=True, pin=pin))
        section("mining", "Under the crosshair", cards)
        suggested.insert(0, tile("pickaxe", "Mine a block", page="mining"))
    section("details", "Game details", [
        tile("status", "My health", "check my status"), supplies,
        tile("map", "Time & weather", "what time is it"), tile("look", "Nearby", "what is nearby"),
        tile("mic", "Standard mic", "voice focus off", caption="Pause voice matching"),
        tile("mic", "Voice focus", "voice focus on", caption="Use my saved voice")],
        [tile("grid", "Show details", "show details"), tile("around", "Which way?", "which way am i facing"),
         tile("grid", "Hide details", "hide details")], "On-screen display")
    suggested.extend([tile("status", "My health", "check my status"), supplies,
                      tile("map", "What's ahead?", "what is ahead"), tile("grid", "Game details", page="details")])
    if len(suggested) > 3:
        section("nearby", "More suggestions", suggested[2:])
        suggested = [*suggested[:2], tile("grid", "More", page="nearby")]
    section("actions", "Actions", primary, suggested, "Suggestions for you")

    if goals and view.get("save"):
        icons = {"pickaxe":"pickaxe", "wood":"wood", "home":"home", "survival":"supplies"}
        names = {"pickaxe":"First pickaxe", "wood":"Collect wood", "home":"Return home", "survival":"Survival kit"}
        current = goals.preview(view)
        cards = []
        for goal_id, title in goals.GOALS.items():
            cards.append(tile(icons[goal_id], names[goal_id], page="goal-" + goal_id))
            section("goal-" + goal_id, title, [
                tile("map", "Guide me", goal=(goal_id, "guide"), caption="Show the next step"),
                tile("help", "Help me", goal=(goal_id, "help"), caption="Do one step"),
                tile("play", "Do it", goal=(goal_id, "do"), caption="Work through the goal", confirm=True)])
            pages["goal-" + goal_id]["progress"] = goals.preview(view, goal_id)
        more = []
        if current:
            more.append(tile("goal", "My progress", goal=("", "status")))
            if not current["done"]:
                more.append(tile("play", "Continue task", goal=("", "continue"), caption="Do one step", confirm=True))
        section("goals", "My goals", cards, more, "Current goal")
        if current:
            pages["goals"]["saved"] = current
    return pages, choices


class Pictures:
    """Handle only fixed buttons from the private, PID-checked Quickshell peer."""
    def __init__(self, overlay, guard):
        self.overlay, self.guard = overlay, guard
        self.layout = None
        self.token = self.dock = None
        self.responses = queue.Queue(maxsize=1)
        self.closed = threading.Event()
        self.reader = threading.Thread(target=self._listen, name="InputX-touch", daemon=True)
        self.reader.start()

    def close(self):
        self.closed.set()
        self.reader.join(timeout=.25)

    def _listen(self):
        data = b""
        while not self.closed.is_set():
            try:
                chunk = self.overlay.conn.recv(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            data += chunk
            while b"\n" in data:
                line, data = data.split(b"\n", 1)
                try:
                    packet = json.loads(line)
                    if isinstance(packet, dict):
                        self._receive(packet)
                except (ValueError, Fault, queue.Full):
                    pass
            if len(data) > 1024:
                break
        self.closed.set()

    def _receive(self, packet):
        event = packet.get("event")
        if event == "stop":
            self.guard.rpc(op="stop")
        elif event == "pick" and self.token and packet.get("token") == self.token:
            if type(packet.get("index")) is int:
                self.responses.put_nowait(packet["index"])
        elif event in ("open", "voice-on", "voice-off"):
            dock = self.dock
            if not dock or packet.get("token") != dock[0]:
                return
            state = self.guard.rpc()
            # Verification can change phases without changing the epoch.
            # Never reinterpret an earlier button as a fresh idle request.
            if self.dock != dock or (state.epoch, state.foreground, state.phase) != dock[1:]:
                return
            _, epoch, window, phase = dock
            if phase == "idle":
                if event == "open":
                    self.guard.rpc(epoch, "pictures", window)
                elif event == "voice-on" and self.guard.voice is True:
                    self.guard.rpc(epoch, event, window)
            elif not state.focused:
                return
            elif phase in ("armed", "voice") and event == "open":
                self.guard.rpc(epoch, "pictures")
            elif self.guard.voice is True and (
                    (event == "voice-on" and phase == "armed")
                    or (event == "voice-off" and phase == "voice")):
                self.guard.rpc(epoch, event)

    def sync(self, state):
        if self.closed.is_set():
            raise Fault("Touch controls disconnected")
        if state.foreground == "-":
            self.dock = self.layout = None
            return
        refresh = (state.epoch, state.foreground, state.phase)
        if self.layout and self.layout[:3] == refresh and time.monotonic() < self.refresh:
            return
        self.refresh = time.monotonic()+.8
        geometry = game_geometry(state)
        if self.layout == (*refresh, geometry):
            return
        self.layout = (*refresh, geometry)
        self.dock = (secrets.token_hex(8), *refresh)
        monitor, x, y, w, h = geometry
        self.overlay._send(dict(mode="dock", token=self.dock[0], monitor=monitor, left=x, top=y,
                                width=w, height=h, phase=state.phase, voice=self.guard.voice is True))

    def choose(self, session):
        from . import goals
        session.check(phase="requested")
        bridge = session.bridge
        close = ("close inventory" if session.inventory_open else
                 "close the crafting table" if session.table_open else "")
        view, trees, animals = {}, None, None
        if bridge and not close:
            def observe(query):
                session.check(phase="requested")
                state = bridge.connection.request(query)
                session.check(phase="requested")
                return bridge._record(state)
            view = observe("tables" if bridge.supports_survival else "state")
            if view.get("hit"):
                block = observe("block")
                if block["world"] == view["world"] and block["hit"] == view["hit"]:
                    view = dict(view, safeBreak=block.get("safeBreak") is True)
            trees = observe("trees")
            if bridge.supports_livestock:
                animals = observe("livestock")
        pages, choices = catalog(view, trees, animals, close=close, goals=goals)
        if self.guard.voice is True:
            pages["actions"]["voiceIndex"] = len(choices)
            choices.append(Choice(voice=True))
        session.check("picturebar", ms=self.overlay.proc.pid, phase="bar")
        while not self.responses.empty():
            self.responses.get_nowait()
        self.token = secrets.token_hex(12)
        try:
            self.overlay._send(dict(mode="pictures", token=self.token, pages=pages))
            while True:
                # No keys held and no action pending. Give the user time to
                # read the board while still checking focus and emergency stop.
                session.deadline = time.monotonic() + 90
                session.check(phase="bar")
                if self.closed.is_set():
                    raise Cancelled("Picture controls closed")
                try:
                    index = self.responses.get(timeout=.045)
                    break
                except queue.Empty:
                    continue
        finally:
            self.token = self.layout = None
            self.overlay._send(dict(mode="dismiss"))
        # Wait for the layer to unmap and the original game to regain focus.
        for _ in range(25):
            state = self.guard.rpc(session.state.epoch, "submit")
            if state.phase == "running" and state.focused:
                session.state = state
                session.deadline = time.monotonic()+90
                return choices[index] if 0 <= index < len(choices) else None
            time.sleep(.02)
        raise Cancelled("Minecraft did not regain focus")
