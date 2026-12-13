"""Locally confirmed, time-limited demonstrations in a private Minecraft world."""
import math
import time

from . import animal, goals, harvest, home, mining
from .blocks import _inventory
from .commands import LIVESTOCK, parse
from .desktop import Fault
from .pictures import Choice
from .profile import Profile
from .terrain import _Grid, plan
from .travel import _at, _move, _safe

DURATION = 300
MAX_ANIMALS = 3
_UPGRADED = ("stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe")


def _preview(view):
    """Use the board's Steps view to explain what this inventory can skip."""
    stock = goals._Stock.read(view)
    items = _inventory(view)
    upgraded = any(items[item] for item in _UPGRADED)
    steps = []
    for icon, label, ready in (
        ("wood", "Gather wood and make the first pickaxe", stock.picks),
        ("down", "Collect three cobblestone and climb out", upgraded or items["cobblestone"] >= 3),
        ("pickaxe", "Craft a stone pickaxe", upgraded),
        ("cow", "Explore and hunt up to three adult farm animals", False),
    ):
        steps.append(dict(label=label, icon=icon, state="done" if ready else "later"))
    current = next(step for step in steps if step["state"] == "later")
    current["state"] = "next"
    hint = "Steps shows the plan. Keep Minecraft focused. Ctrl + Shift + F10 stops the run."
    if not stock.picks and (need := goals._missing_logs("pickaxe", stock)) > 0:
        hint = f"Need {need} more log{'s' if need != 1 else ''}. " + hint
    return dict(id="showcase", title="Survival plan", nextLabel=current["label"],
                nextIcon=current["icon"], steps=steps, totalCount=len(steps),
                completedCount=sum(s["state"] == "done" for s in steps), hint=hint)


def add_cards(pages, choices, view):
    """The board can select a local index, never a script, duration or entity."""
    pages["controls"] = pages["actions"]
    cards = []
    try:
        key = home._identity(view)
    except Fault:
        key = None
    ready = key and key[1] == "overworld" and view.get("survival") is True
    for mode, icon, label, caption, detail in (
        ("survival", "pickaxe", "Survival run", "Wood, stone and animals",
         "Cut wood, craft, dig and hunt up to 3 adult farm animals. This changes the world."),
        ("tour", "map", "Explore only", "Walk and look around",
         "Explore the terrain and return to the start. No digging, crafting or hunting."),
    ):
        card = dict(icon=icon, label=label, caption=caption, detail=detail, confirm=True)
        if not ready:
            card.update(disabled=True, caption="Open a Survival Overworld")
        else:
            card["index"] = len(choices)
            choices.append(Choice(showcase=(mode, key)))
        cards.append(card)
    cards.append(dict(icon="grid", label="All actions", page="controls", caption="Play one step at a time"))
    pages["actions"] = dict(title="Five-minute demo", showcase=True, cards=cards, more=[])
    if ready:
        pages["actions"]["progress"] = _preview(view)


def _destination(view, origin, recent, radius):
    """Rank dry sight lines, then let the normal terrain planner prove a route."""
    grid = _Grid(view)
    x, _, z = _at(view)
    angle = math.radians(view["yaw"])
    choices = []
    for (a, b), height in grid.floor.items():
        point = a+.5, height, b+.5
        dx, dz = point[0]-x, point[2]-z
        distance = math.hypot(dx, dz)
        if (not 3 <= distance <= 8 or abs(height-view["y"]) > 2
                or math.dist(point, origin) > radius or (a, b) in grid.ice):
            continue
        forward = (dz*math.cos(angle) - dx*math.sin(angle)) / distance
        space = sum((a+i, b+j) in grid.floor for i, j in ((0,1),(0,-1),(1,0),(-1,0)))
        novelty = min((math.dist(point, old) for old in recent), default=8)
        score = distance + 2*forward + space + min(8, novelty) - abs(height-view["y"])
        choices.append((score, point))
    # Try different bearings when a wall separates us from the best view.
    sectors = {}
    for score, point in sorted(choices, reverse=True):
        bearing = round(math.atan2(point[2]-z, point[0]-x)*8/math.pi) % 16
        if sectors.get(bearing, 0) >= 2:
            continue
        sectors[bearing] = sectors.get(bearing, 0)+1
        try:
            route = plan(view, point[0], point[2], .35, target_y=point[1])
        except Fault:
            continue
        if route and len(route) <= 6:
            return point, route
    return None


def _candidate(view, previous):
    """Only the mod certifies that an adult is eligible. Bind both entity and stamp."""
    if view.get("animalTrackingVersion") != 1:
        return None
    candidates = []
    for mob in view.get("visibleLivestock", ()):
        if (mob.get("id") not in LIVESTOCK or mob.get("eligible") is not True
                or mob.get("dead") is not False or not mob["health"] > 0):
            continue
        key = animal._key(mob)
        distance = animal._distance(view, mob)
        if key not in previous and distance <= 20 and abs(mob["y"]-view["y"]) <= 4:
            candidates.append((distance, key, animal._aim(mob)))
    return min(candidates, default=None)


class _Run:
    def __init__(self, session, mode, key, execute):
        self.s, self.bridge = session, session.bridge
        self.mode, self.key, self.execute = mode, key, execute
        self.until = time.monotonic() + DURATION
        self.recent = []
        self.hunted = set()
        self.legs = 0
        self.last_tick = -1

    def monitor(self, view):
        # Called on every Fabric observation, including the ones made inside
        # the existing route follower, crafting and animal controllers.
        if (home._identity(view) != self.key or view.get("survival") is not True
                or view["tick"] <= self.last_tick):
            raise Fault("The demo world or game mode changed. Choose the run again.")
        self.last_tick = view["tick"]
        _safe(view)
        if view["signals"]["health"] <= 6:
            raise Fault("Low health. Take over to recover before continuing.")

    def check(self):
        if self.s.check().key != "-":
            raise Fault("A movement key is still down")
        if self.s.profile != Profile.read():
            raise Fault("Controls changed during the demo")

    def read(self, kind="state"):
        view = self.bridge.read(kind)
        if not view["grounded"]:
            raise Fault("Stand on solid ground and start the demo again.")
        return view

    def chapter(self, index, title):
        self.check()
        total = 4 if self.mode == "survival" else 2
        self.s.overlay.chapter = (title, index, total, self.until)
        print(f"Demo {index}/{total}  ·  {title}", flush=True)

    def pause(self, title, seconds=2):
        """Let the audience read a verified result while still polling Stop and Fabric."""
        self.s.marker = None
        self.s.progress(title, "Demo")
        end = min(self.until-1, time.monotonic()+seconds)
        while (left := end-time.monotonic()) > 0:
            self.s.wait(min(.35, left))
            self.read()

    def next(self):
        self.check()
        self.s.state = self.s.check("next")
        self.s.marker = self.s.plan_target = None
        self.s.step_label = ""

    def step(self, text):
        self.check()
        self.s.result = ""
        self.s.progress(text.capitalize(), "Demo")
        self.execute(parse(text))
        self.check()

    def action(self, text):
        self.next()
        self.step(text)

    def walk(self, origin, radius):
        self.next()
        view = self.read("terrain")
        self.recent.append(_at(view))
        destination = _destination(view, origin, self.recent[-8:], radius)
        if not destination:
            return False
        point, route = destination
        self.s.waypoint(*point)
        for _ in range(7):
            if not route:
                break
            self.s.progress(f"Exploring   ·   {math.dist(point, _at(view)):.1f} blocks away", "Walking")
            before = _at(view)
            view = _move(self.s, self.bridge, lambda: self.bridge.read("terrain"),
                         view, route[0], path=route)
            if math.dist(before, _at(view)) < .025:
                break
            route = plan(view, point[0], point[2], .35, target_y=point[1])
        self.s.marker = None
        moved = math.dist(self.recent[-1], _at(view)) > 1
        self.legs += int(moved)
        return moved

    def wood(self):
        """Gather just the shortfall, including a bench and sticks on a partial start."""
        origin = _at(self.read())
        for _ in range(4):
            stock = goals._Stock.read(self.read("tables"))
            if stock.picks:
                boards = (0 if stock.placed or stock.tables else 4) + (0 if stock.sticks >= 2 else 2)
                need = math.ceil((boards-stock.boards)/4) - stock.logs
            else:
                need = goals._missing_logs("pickaxe", stock)
            if need <= 0:
                return
            loose = goals._loose_logs(self.read("drops"))
            if not loose:
                for location in range(3):
                    self.action("look around for a tree")
                    if any(harvest._log(t["id"]) and t["height"] >= 2 for t in self.read("trees")["trees"]):
                        break
                    if location == 2 or not self.walk(origin, 14):
                        raise Fault("No usable tree in sight. Start near an oak or birch.")
            self.s.harvest_limit = need
            try:
                self.action("pick up the wood" if loose else "mine the nearest tree")
            finally:
                del self.s.harvest_limit
            logs = goals._Stock.read(self.read()).logs
            if logs <= stock.logs:
                raise Fault("No new logs in the inventory. Check for loose wood.")
            self.pause(f"Wood collected   ·   {logs} logs in the bag")
        raise Fault("More wood is needed. Move closer to a full tree.")

    def tools(self):
        self.chapter(1, "Wooden pickaxe")
        view = self.read("tables")
        if view.get("offhand") != "air":
            raise Fault("Empty your offhand before starting the Survival run.")
        if mining.current_route(self.s, view):
            self.action("get back to the surface")
            view = self.read("tables")
        carried = _inventory(view)
        upgraded = next((item for item in _UPGRADED if carried[item]), None)
        if upgraded:
            self.pause(f"Already carrying a {upgraded.replace('_', ' ')}. Ready to explore.")
            return
        self.wood()
        stock = goals._Stock.read(self.read("tables"))
        if not stock.picks:
            self.next()
            # Prerequisite mode verifies every recipe without replacing a saved goal.
            goals.run(self.s, "pickaxe", "do", self.step, prerequisite=True)
            self.s.step_label = ""
            if not _inventory(self.read())["wooden_pickaxe"]:
                raise Fault("The first pickaxe could not be verified.")
            self.bridge.equip("wooden_pickaxe")
            self.pause("Wooden pickaxe crafted and equipped", 3)
        else:
            self.pause("Using your existing pickaxe")
        view = self.read("tables")
        if not view["tables"] and not _inventory(view)["crafting_table"]:
            while goals._Stock.read(view).boards < 4:
                self.action("craft planks")
                updated = self.read("tables")
                if goals._Stock.read(updated).boards <= goals._Stock.read(view).boards:
                    raise Fault("Couldn't verify the planks for the table.")
                view = updated
            self.action("craft a crafting table")
        if not self.read("tables")["tables"]:
            self.action("place the crafting table")
        bench = self.read("tables")
        if not bench["tables"]:
            raise Fault("Move closer to the crafting table to continue.")
        self.chapter(2, "Cobblestone")
        count = _inventory(bench)["cobblestone"]
        if count < 3:
            self.pause(f"Need {3-count} more cobblestone   ·   Planning a staircase")
            self.action("collect three cobblestone")
            count = _inventory(self.read())["cobblestone"]
            self.pause(f"Collected   ·   {count} cobblestone in the bag")
            self.action("get back to the surface")
            self.pause("Back on the surface")
        if _inventory(self.read())["cobblestone"] < 3:
            raise Fault("Check your inventory. Crafting needs three cobblestone.")
        self.chapter(3, "Stone pickaxe")
        if not self.read("tables")["tables"]:
            self.next()
            home.walk_to_marker(self.s, self.bridge, self.read("terrain"),
                                home._point(*_at(bench)), label="Workshop")
        self.action("craft a stone pickaxe")
        if not _inventory(self.read())["stone_pickaxe"]:
            raise Fault("The stone pickaxe could not be verified.")
        self.bridge.equip("stone_pickaxe")
        self.pause("Stone pickaxe crafted and equipped", 4)

    def hunt(self):
        if len(self.hunted) >= MAX_ANIMALS or self.until-time.monotonic() < 35:
            return False
        view = self.read("livestock")
        target = _candidate(view, self.hunted)
        if not target:
            return False
        distance, pin, aim = target
        species = pin[2]
        self.next()
        self.s.plan_target = species, pin
        self.s.animal_aim = aim
        self.s.waypoint(*aim)
        self.s.progress(f"Tracking one {species}   ·   {distance:.1f} blocks", "Exploring")
        if "air" in view["items"][:9]:
            self.bridge.select(view["items"][:9].index("air"))
        self.step(f"kill the nearest {species}")
        # The single-animal controller clears the pin only on confirmed death.
        if self.s.plan_target is not None:
            raise Fault("The selected animal's result was not confirmed.")
        self.hunted.add(pin)
        self.pause(f"{species.capitalize()} confirmed   ·   {len(self.hunted)} of {MAX_ANIMALS}", 3)
        return True

    def explore(self):
        survival = self.mode == "survival"
        origin = _at(self.read())
        self.chapter(4 if survival else 1, "Explore and hunt" if survival else "Explore the landscape")
        self.next()
        self.bridge.rotate(self.read()["yaw"], 2.)
        if not survival:
            self.action("look around for a tree")
            trees = self.read("trees")
            if any(math.dist(_at(t), origin) <= 15 for t in trees["trees"]):
                self.action("walk to the nearest tree")
                self.pause(self.s.result or "Tree reached", 3)
        self.recent.clear()
        stalled = 0
        while self.until-time.monotonic() > (12 if survival else 45):
            self.check()
            if survival and self.hunt():
                continue
            self.next()
            view = self.read()
            sweep = 60 if stalled or self.legs % 2 == 0 else -55
            self.s.progress("Looking for animals" if survival and len(self.hunted) < MAX_ANIMALS
                            else "Looking across the landscape", "Exploring")
            self.bridge.rotate(view["yaw"] + sweep, 4.)
            self.pause("Checking the view and nearby ground", 1.4)
            if survival and self.hunt():
                continue
            if self.walk(origin, 38 if survival else 14):
                stalled = 0
                self.pause("Checking the next route", 1.5)
            else:
                stalled += 1
                if stalled >= 3:
                    raise Fault("No open route here. Move into a clearing and restart the demo.")
        if not survival:
            self.chapter(2, "Return to the start")
            self.next()
            home.walk_to_marker(self.s, self.bridge, self.read("terrain"),
                                home._point(*origin), label="Start")

    def run(self):
        self.s.game_cues = True
        self.chapter(1, "Survival run" if self.mode == "survival" else "Explore only")
        self.pause("Checking the world and your inventory", 3)
        if self.mode == "survival":
            self.tools()
        self.explore()
        self.check()
        inventory = _inventory(self.read())
        if self.mode == "survival":
            item = next((name for name in _UPGRADED if inventory[name]), None)
            if not item:
                raise Fault("I couldn't verify the pickaxe at the end of the demo.")
            return f"{item.replace('_', ' ').capitalize()} in bag   ·   Animals hunted {len(self.hunted)}"
        return "Back at the start   ·   Exploration complete"


def play(session, request, execute):
    mode, key = request
    bridge = session.bridge
    if mode not in {"survival", "tour"} or key[1] != "overworld":
        raise Fault("Choose a demo in the Survival Overworld.")
    if (not bridge or not bridge.supports_survival or not bridge.supports_routes or not bridge.has_signals
            or mode == "survival" and not (bridge.supports_mining and bridge.supports_animal_tracking)):
        raise Fault("Restart Minecraft with the current InputX Fabric companion.")
    if session.inventory_open or session.table_open or session.overlay.mic:
        raise Fault("Close the menu and turn off the mic to start the demo.")
    show = _Run(session, mode, key, execute)
    session.hard_deadline = session.deadline = show.until
    bridge.monitor = show.monitor
    try:
        result = show.run()
    finally:
        bridge.monitor = session.hard_deadline = session.overlay.chapter = None
        session.plan_target = session.marker = session.animal_aim = None
        session.step_label = ""
        session.game_cues = False
        bridge.connection.hud = "-"
    session.report(result)
    session.overlay.show("done", result, "Run finished   ·   Super + F8 for actions", stage="Demo")
