"""A fixed local menu for touch, mouse and keyboard. Only indices cross the UI boundary."""
from collections import Counter
from dataclasses import dataclass
import json
import math
import queue
import secrets
import socket
import threading
import time
from typing import TYPE_CHECKING

from .commands import STATUS_QUESTIONS, parse, tree_species
from .desktop import Cancelled, Fault, game_geometry

if TYPE_CHECKING:
    from .goals import Review


@dataclass(frozen=True)
class Choice:
    text: str = ""
    pin: tuple | None = None
    signature: tuple | None = None
    goal: tuple | None = None
    voice: bool = False
    review: "Review | None" = None
    showcase: tuple | None = None

    def bind(self, session):
        """Only the desktop owns targets and confirmations. The board sends an index."""
        session.plan_target, session.tree_signature = self.pin, self.signature
        session.goal_review = self.review if self.goal else None
        session.home_review = self.review.marker if self.review else None


def _bearing(view, tree):
    angle = math.degrees(math.atan2(view["x"]-tree["x"]-.5, tree["z"]+.5-view["z"]))
    return (angle - view.get("yaw", 0) + 180) % 360 - 180


def _direction(angle):
    if abs(angle) < 3:
        return "Ahead"
    return f"{'Left' if angle < 0 else 'Right'} {abs(angle):.0f}°"


def _bag_actions(view, tile):
    """Review supplies locally. Performing the choice still requires a fresh game check."""
    from .blocks import _inventory, craft_plan
    from .plant import SAPLINGS, _slot

    if not isinstance(view.get("items"), list) or not isinstance(view.get("counts"), list):
        return {}
    try:
        inventory = _inventory(view)
    except Fault:
        return {}
    if any((name == "air") != (n == 0) or n > 64 for name, n in zip(view["items"], view["counts"])):
        return {}

    actions = {}
    for product, icon, label, command, cost, result in (
        ("planks", "planks", "Make planks", "craft planks", "1 log", "4 planks"),
        ("crafting_table", "table", "Make table", "craft a crafting table", "4 planks", "a crafting table"),
        ("stick", "supplies", "Make sticks", "craft sticks", "2 planks", "4 sticks"),
    ):
        try:
            batches = craft_plan(view, [product])
        except Fault:
            # For a multi-batch recipe the result needs space after making the planks too.
            caption = "Need " + cost
            if "air" not in view["items"] or any(tree_species(name) for name in inventory):
                caption = "Free a slot"
            actions[product] = tile(icon, label, caption=caption, disabled=True)
        else:
            # The same planner may craft planks first. Show that cost before confirmation.
            make_planks = len(batches) > 1
            actions[product] = tile(icon, label, command, caption="1 log" if make_planks else cost, confirm=True,
                                    detail=("Turn 1 log into planks first. " if make_planks else "")
                                    + f"Use {cost} to make {result}.")
    reason = ""
    if not SAPLINGS.intersection(inventory):
        reason = "Need a sapling"
    elif view.get("offhand", "air") != "air":
        reason = "Empty other hand"
    elif view.get("flying") or view.get("grounded") is False:
        reason = "Stand on ground"
    else:
        try:
            _slot(view)
        except (KeyError, TypeError):
            reason = "Check hotbar"
        except Fault:
            reason = "Free hotbar slot"
    actions["plant"] = tile("plant", "Plant a tree", "plant a tree", caption=reason or "1 sapling",
                            disabled=bool(reason), confirm=True, detail="Plant one sapling on clear ground ahead.")
    return actions


def catalog(view, trees=None, animals=None, *, close="", goals=None, drops=None):
    """Build the display and private action list from one selected world."""
    choices = []
    pages = {}
    reviews = {}
    nearest = {}

    def tile(icon, label, text="", *, page="", caption="", confirm=False, goal=None, pin=None, signature=None,
             disabled=False, detail=""):
        result = dict(icon=icon, label=label, caption=caption, page=page, confirm=confirm)
        if detail:
            result["detail"] = detail
        if disabled:
            result["disabled"] = True  # No private action exists for a blocked step.
        elif not page:
            review = None
            if not goal:
                parse(text)  # Never offer an unrecognized or online-only action.
                if text in ("go home", "mark home"):
                    review = reviews.get("home")
            elif goal[1] != "status":
                review = reviews.get(goal[0])
            result["index"] = len(choices)
            choices.append(Choice(text, pin, signature, goal, review=review))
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

    world = view.get("world")
    dimension = view.get("signals", {}).get("dimension")

    def same_world(snapshot):
        return (type(world) is int and isinstance(snapshot, dict)
                and type(snapshot.get("world")) is int and snapshot["world"] == world
                and snapshot.get("signals", {}).get("dimension", dimension) == dimension
                and snapshot.get("save", view.get("save")) == view.get("save"))

    current, previews = {}, {}
    if goals and view.get("save"):
        # A missing or rejected scan must not offer an unpinned harvest.
        context = dict(view, trees=[], drops=[])
        for source, key in ((trees, "trees"), (drops, "drops")):
            if same_world(source) and key in source:
                context[key] = source[key]
        current = goals.preview(context, reviews=reviews)
        previews = {key: goals.preview(context, key, reviews=reviews) for key in goals.GOALS}
    home = previews.get("home", {})
    primary = [tile("jump", "Jump", "jump"), tile("walk", "Move", page="move"),
               tile("look", "Look", page="look"), tile("bag", "My bag", page="bag")]
    if home.get("homeSaved") is False or home.get("atHome"):
        go_home = tile("home", "Go home", page="goal-home",
                       caption="Already home" if home.get("atHome") else "Save home first")
    else:
        go_home = tile("home", "Go home", "go home", caption="To my saved spot", confirm=True)
    save_home = tile("home", "Save home", "mark home", confirm=True,
                     caption="Replace my saved spot" if home.get("homeSaved") else "Where I stand")
    section("move", "Move", [tile("walk", "Walk ahead", "walk forward", caption="1 second"),
                             tile("map", "Go there", "walk there", caption="Where I point"),
                             tile("back", "Step back", "move backwards for 0.4 seconds"),
                             go_home],
            [tile("tree", "Trees", page="trees"), save_home,
             tile("door", "Open door", "open the door")], "Places")
    section("look", "Look around", [
        tile("left", "Turn left", "turn left"), tile("right", "Turn right", "turn right"),
        tile("up", "Look up", "look up"), tile("down", "Look down", "look down")],
        [tile("tree", "Trees", page="trees"), tile("block", "What is this?", "what is that block"),
         tile("around", "Turn around", "turn around")], "Explore")
    supplies = (tile("supplies", "My supplies", "check my supplies") if "check my supplies" in STATUS_QUESTIONS
                else tile("map", "Nearby", "what is nearby"))
    bag = [
        tile("bag", "Open bag", "open inventory"), supplies,
        tile("status", "My health", "check my status"), tile("block", "In my hand", "what am i holding")]
    recipes = _bag_actions(view, tile)

    suggested = []
    heading = "Suggestions for you"
    tree_cards = []
    by_position = []

    def harvest_choice(progress, target):
        if not progress.get("chooseTree") or not target:
            return {}
        identity = target["signature"][1]
        amount = min(identity[3], progress["logsNeeded"])
        species = tree_species(identity[4]).replace("_", " ")
        description = f"Take one {species} log." if amount == 1 else f"Take up to {amount} {species} logs."
        return dict(**target, detail=description)

    if same_world(trees):
        from .tree_goal import _distance, _hit, _identity, _select

        visible = [t for t in trees.get("trees", ()) if tree_species(t.get("id"))]
        counts = Counter(tree_species(t["id"]) for t in visible)
        snapshot = dict(trees, trees=visible)

        def distance_to(tree):
            return math.hypot(_distance(trees, tree), tree["y"] - trees["y"])

        def tree_card(tree, key, label, noun, *, position=""):
            kind = tree_species(tree["id"])
            name = kind.replace("_", " ").title()
            distance = round(distance_to(tree))
            detail = f"{distance} block" + ("s" if distance != 1 else "")
            caption = f"{name} · {detail}" if label != name else f"{counts[kind]} seen · {detail}"
            identity = _identity(tree)
            pin = dict(pin=("tree", identity[:3]), signature=(trees["world"], identity))
            if key == "tree-":
                nearest.update(pin)
            extra = []
            task = harvest_choice(current, pin)
            if task:
                extra.append(tile("goal", "For my task", caption=current["nextLabel"], confirm=True,
                                  goal=("", "continue"), **task))
            if position:
                caption = f"{position} · {detail}"
                detail = caption
            section(key, f"{name} tree · {detail}", [
                tile("look", "Look at it", "look at " + noun, **pin),
                tile("walk", "Walk to it", "walk to " + noun, **pin),
                tile("wood", "Collect wood", "mine " + noun, caption=f"Cut this {name.lower()}",
                     detail=f"Take up to {min(6, tree['height'])} logs from this {name.lower()}.", confirm=True, **pin),
                tile("map", "Find it", "find " + noun, **pin)], extra, current.get("title", ""))
            return tile(kind if kind != "oak" else "tree", label, page=key, caption=caption)

        # Never substitute a nearer trunk for the one under the crosshair.
        hit = trees.get("hit")
        pointed = [t for t in visible if hit and _hit(t, hit)]
        if (not hit and len(visible) > 1 and all(k in trees for k in ("eye", "yaw", "pitch"))
                and all("aim" in t for t in visible)):
            # Beyond interaction reach, reuse the planner's aim and ambiguity checks.
            try:
                pointed = [_select(snapshot, harvesting=True)]
            except Fault:
                pass
        if len(pointed) == 1:
            kind = tree_species(pointed[0]["id"]).replace("_", " ")
            tree_cards.append(tree_card(pointed[0], "pointed-tree", "This tree" if hit else "Near my aim",
                                        f"that {kind} tree"))
        for kind in ("", *sorted(counts)):
            try:
                tree = _select(snapshot, selector="nearest", species=kind)
            except Fault:
                continue
            name = kind.replace("_", " ")
            noun = "the nearest " + (name + " " if kind else "") + "tree"
            tree_cards.append(tree_card(tree, "tree-" + kind, name.title() or "Closest tree", noun))
        if len(visible) > 1:
            # A species and a distance are insufficient to choose between two
            # equally close oaks. Order the eight nearest trunks as seen in-game.
            nearby = sorted(visible, key=lambda t: (distance_to(t), _identity(t)))[:8]
            for i, tree in enumerate(sorted(nearby, key=lambda t: _bearing(trees, t))):
                name = tree_species(tree["id"]).replace("_", " ")
                by_position.append(tree_card(tree, f"trunk-{i}", name.title(), f"that {name} tree",
                                             position=_direction(_bearing(trees, tree))))
    if not tree_cards and by_position:
        tree_cards, by_position = by_position, []
    choose_tree = tile("tree", "Choose a tree" if tree_cards else "Find a tree", page="trees")
    scan = None
    if tree_cards:
        suggested.append(choose_tree)
        options = []
        if by_position:
            section("positions", "Trees from left to right", by_position)
            options.append(tile("look", "Pick by position", page="positions", caption="Left to right"))
        section("trees", "Choose a tree", tree_cards, options, "Individual trees")
    else:
        # Only a confirmed empty scan is evidence that no tree is in view.
        if same_world(trees) and trees.get("trees") == []:
            scan = tile("around", "Look around", "look around for a tree", caption="Turn in place",
                        confirm=True, detail="Turn in place to find a tree")
        section("trees", "Find a tree", [scan] if scan else [], pages["look"]["cards"][:2],
                "Choose a direction" if scan else "Turn to find a tree")
    ready = {name: card for name, card in recipes.items() if not card.get("disabled")}
    options = list(ready.values())[:2] or [choose_tree]
    if recipes:
        section("recipes", "All recipes", list(recipes.values()))
        options.append(tile("grid", "All recipes", page="recipes"))
    section("bag", "My bag", bag, options, "Make something" if ready else "Find materials")
    if same_world(animals):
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
    if "plant" in ready:
        suggested.append(ready["plant"])
    if current.get("nextId") != "boards" and "planks" in ready:
        suggested.append(ready["planks"])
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
    if previews:
        icons = {"pickaxe":"pickaxe", "wood":"wood", "home":"home", "survival":"supplies"}
        names = {"pickaxe":"First pickaxe", "wood":"Collect wood", "home":"Return home", "survival":"Survival kit"}
        cards = []
        for goal_id, title in goals.GOALS.items():
            progress = previews[goal_id]
            blocked = not progress or progress.get("blocked", False)
            key = "goal-" + goal_id
            cards.append(tile(icons[goal_id], names[goal_id], page=key,
                              caption=progress.get("nextLabel", "")))
            extra = []
            if goal_id == "home":
                if home.get("nextId") == "home" and not blocked:
                    extra.append(go_home)
                extra.append(save_home)
            elif progress.get("nextId") in ("wood", "log"):
                if scan and progress.get("chooseTree"):
                    extra.append(scan)
                extra.append(choose_tree)
            section(key, title, [
                tile("map", "Guide me", goal=(goal_id, "guide"), caption="Show the next step"),
                tile("help", "Help me", goal=(goal_id, "help"), caption="Do one step",
                     confirm=True, disabled=blocked, **harvest_choice(progress, nearest)),
                tile("play", "Do it", goal=(goal_id, "do"), caption="Work through the goal",
                     confirm=True, disabled=blocked, **harvest_choice(progress, nearest))],
                    extra, "Places" if goal_id == "home" else "Trees")
            pages[key]["progress"] = progress
        more = []
        if current:
            more.append(tile("goal", "My progress", goal=("", "status")))
            if not current["done"]:
                step = current.get("nextId")
                if step == "marker":
                    action = save_home
                elif current.get("blocked"):
                    if current.get("chooseTree"):
                        action = choose_tree
                    else:
                        action = tile("help", "See my task", page="goal-" + current["id"])
                else:
                    action = tile(current.get("nextIcon", "play"), "Continue task", goal=("", "continue"),
                                  caption=current.get("nextLabel", "Do one step"), confirm=True,
                                  **harvest_choice(current, nearest))
                action = dict(action, goalAction=True)
                more.append(action)
                if step in ("wood", "log") and tree_cards:
                    suggested.remove(choose_tree)
                    if action.get("page") != "trees":
                        suggested.insert(0, choose_tree)
                elif step in ("boards", "sticks", "table", "placed", "pick"):
                    suggested.remove(supplies)
                    suggested.insert(0, supplies)
                suggested.insert(0, action)
        section("goals", "My goals", cards, more, "Current goal")
        if current:
            pages["goals"]["saved"] = current
        elif items == {"air"} and view.get("offhand", "air") == "air" and view.get("survival") is True:
            # The goal preview has already checked inventory, footing and nearby drops.
            # Open its existing help choices without selecting a goal or starting work.
            starter = previews["pickaxe"]
            if starter.get("chooseTree") or (starter.get("looseLogs") and not starter["blocked"]):
                heading = "Getting started"
                caption = choose_tree["label"] if starter["blocked"] else starter["nextLabel"]
                if home.get("homeSaved") is False:
                    suggested.insert(0, save_home)
                suggested.insert(0, tile("pickaxe", names["pickaxe"], page="goal-pickaxe", caption=caption))
    if len(suggested) > 3:
        section("nearby", "More suggestions", suggested[2:])
        suggested = [*suggested[:2], tile("grid", "More", page="nearby")]
    section("actions", "Actions", primary, suggested, heading)
    if current:
        pages["actions"]["saved"] = current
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
        phone = getattr(state, "reason", None) == "phone"
        self.dock = None if phone else (secrets.token_hex(8), *refresh)
        monitor, x, y, w, h = geometry
        self.overlay._send(dict(mode="dock", token=self.dock[0] if self.dock else "", phone=phone,
                                monitor=monitor, left=x, top=y, width=w, height=h, phase=state.phase,
                                voice=not phone and self.guard.voice is True))

    def choose(self, session):
        from . import goals
        session.check(phase="requested")
        bridge = session.bridge
        close = ("close inventory" if session.inventory_open else
                 "close the crafting table" if session.table_open else "")
        view, trees, animals, drops = {}, None, None, None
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
            if view.get("save") and bridge.supports_survival:
                drops = observe("drops")
        pages, choices = catalog(view, trees, animals, close=close, goals=goals, drops=drops)
        if getattr(self.overlay, "showcase", False) is True and not close:
            from .showcase import add_cards
            add_cards(pages, choices, view)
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
