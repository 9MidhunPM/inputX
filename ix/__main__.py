"""The interactive application. Typed and voice commands share one guard and input path."""
import argparse
from contextlib import closing, ExitStack
import signal
import sys
import time

from .commands import Unrecognized, parse
from .plans import remember_target, resolve_follow_up, split_plan
from .desktop import Guard, Session, Fault, Cancelled, notify, command_bar
from .profile import Profile, ROOT
from .screen import world, resume, capture
from .companion import Bridge, location
from .routes import Memory
from .signals import Feed


SURVIVAL = {"harvest", "pickup", "place_table", "open_table", "close_table", "tools",
            "mine", "diamonds", "ore_view", "quarry", "surface", "animal", "livestock", "mark_home", "home"}


def _survival(session, cmd, image, args):
    bridge = session.bridge
    if not bridge or bridge.supports_survival is not True:
        raise Fault("Install the InputX 1.4 mod and restart Minecraft")
    if session.table_open and cmd.action not in {"close_table", "tools", "craft"}:
        raise Fault("Close the crafting table first")
    if cmd.action in {"mark_home", "home"}:
        from .home import mark, go_home
        (mark if cmd.action == "mark_home" else go_home)(session, bridge)
    elif cmd.action in {"diamonds", "ore_view"}:
        from .resource_goals import run
        run(session, cmd)
    elif cmd.action in {"mine", "quarry", "surface"}:
        from .mining import mine, surface
        if cmd.action == "surface":
            surface(session, bridge)
        elif cmd.action == "mine" and cmd.target in {"continue", "resume"}:
            if cmd.target == "resume":
                from .mining import current_route
                if not current_route(session, bridge.read("state")):
                    raise Fault("I couldn't find an active staircase. Which way should I dig?")
            mine(session, bridge, continuous=True)
        elif cmd.action == "quarry":
            def prepare():
                _goal(session, ("pickaxe", "do"), image, args, prerequisite=True)
                if session.profile != Profile.read():
                    raise Fault("Controls changed. Try again.")
            mine(session, bridge, int(cmd.target), more=cmd.after == "more", prepare=prepare)
        elif cmd.target:
            if cmd.target not in {"1", "2", "3", "4"}:
                raise Fault("Ask to dig down one to four steps")
            mine(session, bridge, steps=int(cmd.target))
        else:
            mine(session, bridge)
    elif cmd.action in {"harvest", "pickup"}:
        from .harvest import collect, pick_up_wood
        if cmd.action == "pickup":
            pick_up_wood(session, bridge)
        else:
            collect(session, bridge, axe=cmd.after == "axe", selector=cmd.selector, species=cmd.species)
    elif cmd.action == "animal":
        from .animal import perform
        perform(session, bridge, cmd.target, cmd.selector, once=cmd.after == "hit")
    elif cmd.action == "livestock":
        from .animal import approach, find
        if cmd.after == "find":
            find(session, bridge, cmd.target, selector=cmd.selector)
        else:
            approach(session, bridge, cmd.target, cmd.after == "walk", selector=cmd.selector)
    elif cmd.action in {"tools","craft"}:
        from .station import open_table
        from .workbench import make_tools, plan_tools
        state = bridge.read("table" if session.table_open else "state")
        batches = plan_tools(state, tuple(cmd.target.split(",")))
        if not session.table_open:
            open_table(session, bridge)
        make_tools(session, bridge, batches)
        bridge.close_table()
        session.table_open = False
    else:
        from .station import place, open_table, close_table
        {"place_table":place, "open_table":open_table, "close_table":close_table}[cmd.action](session, bridge)


def execute(session, cmd, image, args):
    p = session.profile
    if cmd.species and not session.bridge:
        raise Fault("Tree species need the InputX companion")
    if cmd.action == "display":
        if cmd.target == "help":
            session.report("Try “jump”, “back up”, “find a sheep”, “check my supplies” or “show details”.")
        elif cmd.target in {"bright_on", "bright_off"}:
            if not session.bridge or session.inventory_open or session.table_open:
                raise Fault("Return to first-person play in the InputX instance to change brightness.")
            enabled = cmd.target == "bright_on"
            session.bridge.fullbright(enabled)
            session.report("Fullbright on" if enabled else "Normal brightness restored")
        elif not session.overlay:
            session.report("Use ./inputx --voice or ./play to show the game overlay.")
        elif cmd.target in {"focus_off", "focus_on"}:
            if session.overlay.mic:
                raise ValueError("Change voice focus in Game details or with Super + F9")
            if cmd.target == "focus_on":
                from .speaker import load
                if load() is None:
                    raise ValueError("Run ./inputx --enroll-voice to set up voice focus")
            session.overlay.focus_paused = cmd.target == "focus_off"
            session.report("Standard mic   ·   Voice profile kept" if session.overlay.focus_paused
                           else "Voice focus on   ·   Ready to listen")
        else:
            session.overlay.expanded = cmd.target == "expanded"
            session.report("Details on   ·   Say “hide details” to collapse" if session.overlay.expanded
                           else "Compact display   ·   Say “show details” to expand")
        return
    if args.evidence:
        directory = ROOT / ".local" / "evidence"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        session.evidence = directory
        image.save(directory / f"{cmd.action}-before.png")
    if session.inventory_open:
        if cmd.action != "close":
            raise ValueError("Close the inventory first")
        session.bridge.connection.request("inventory")
        session.check("resume")
        session.wait(.18)
        session.bridge.read()
        session.inventory_open = False
        session.report("Inventory closed")
    elif cmd.action == "close":
        raise ValueError("Open the inventory with InputX first")
    elif cmd.action in SURVIVAL or session.table_open is True:
        _survival(session, cmd, image, args)
    elif cmd.action == "status" or cmd.action == "describe" and not args.vision and session.bridge:
        from .readout import describe
        target = "scene" if cmd.action == "describe" else cmd.target
        if target in {"focus", "scene"} and session.bridge and session.bridge.supports_routes is True:
            sample = session.bridge.read("pointed").get("signals")
        else:
            sample = session.bridge.read().get("signals") if session.bridge else None
        if sample is None:
            raise Fault("Install the updated InputX mod in MultiMC for live status")
        if target in {"ahead", "focus", "scene"}:
            session.reading = sample.get("ahead" if target == "ahead" else "crosshair")
        session.report(describe(sample, target))
    elif cmd.action in {"strafe_left", "strafe_right"}:
        session.press(p.strafe[int(cmd.action == "strafe_right")], cmd.seconds, travel=True)
    elif cmd.action in p.keys:
        if cmd.action in {"forward", "back"}:
            direction = "forward" if cmd.action == "forward" else "backward"
            session.progress(f"Moving {direction} for {cmd.seconds:g} s", "Walking")
        session.press(p.keys[cmd.action], cmd.seconds or .11, travel=cmd.action in {"forward", "back"})
        if cmd.action == "inventory" and session.bridge:
            session.wait(.16)
            session.bridge.connection.request("inventory")
            session.inventory_open = True
            if session.bridge.feed:
                session.bridge.feed.remove()
            if session.overlay:
                session.overlay.signals(None)
            session.report("Inventory open   ·   Actions → Close bag" if session.overlay else
                           "Inventory open   ·   Close it to return to the game")
    elif session.bridge and cmd.action in {"left", "right", "up", "down"}:
        v = session.bridge.read()
        dx = {"left": -1, "right": 1}.get(cmd.action, 0) * (cmd.degrees or p.turn)
        dy = {"up": -1, "down": 1}.get(cmd.action, 0) * (cmd.degrees or p.look)
        session.bridge.rotate(v["yaw"] + dx, max(-89.9, min(89.9, v["pitch"] + dy)))
    elif cmd.action == "orient":
        if not session.bridge:
            raise Fault("Use the InputX companion for precise camera alignment")
        view = session.bridge.read()
        session.bridge.rotate(view["yaw"], {"up": -89.9, "level": 0., "down": 89.9}[cmd.target])
    elif cmd.action in {"left", "right", "up", "down"}:
        from .pointer import turn
        turn(session, cmd.action, cmd.degrees)
    elif cmd.action in {"break","place","craft","select","equip","use"}:
        if not session.bridge:
            raise ValueError("Launch the InputX instance in MultiMC for this command")
        from .blocks import perform
        perform(session, session.bridge, cmd)
    elif cmd.action in {"plant","enter","exit"}:
        if not session.bridge:
            raise Fault("Launch the InputX instance in MultiMC for this command")
        if cmd.action == "plant":
            from .plant import plant
            plant(session, session.bridge)
        else:
            from .routes import traverse
            traverse(session, session.bridge, cmd.action == "enter")
    elif cmd.target == "pointed":
        if not session.bridge or not session.bridge.supports_routes:
            raise Fault("Aiming at a block needs the InputX 1.5 mod")
        from .travel import pointed
        pointed(session, session.bridge, cmd)
    elif cmd.target == "ground":
        if not session.bridge or not session.bridge.supports_routes:
            raise Fault("Walking to a spot needs the InputX 1.3 mod")
        from .travel import walk_there
        walk_there(session, session.bridge)
    elif (session.bridge and session.bridge.supports_routes is True
          and cmd.target in {"door", "chest"} and cmd.action in {"face", "approach"}):
        from .travel import landmark
        if not landmark(session, cmd, image):
            raise Fault(f"Aim closer to one visible {cmd.target}")
    elif cmd.action == "scan_trees":
        if not session.bridge:
            raise Fault("Open the InputX instance to look around for trees")
        from .tree_goal import scan
        scan(session, session.bridge)
    elif session.bridge and cmd.target == "tree":
        from .tree_goal import perform
        perform(session, session.bridge, cmd, image, args.debug)
    else:
        if not args.vision:
            raise Fault("Visual commands require ./inputx --vision and an OpenAI API key")
        from .vision import perform
        perform(session, cmd, image, args.debug)
    if args.evidence:
        frames = [capture(session)]
        if cmd.action == "jump":
            for _ in range(4):
                session.wait(.044)
                frames.append(capture(session))
        elif cmd.action in {"forward", "back"}:
            for _ in range(3):
                session.wait(.32)
                frames.append(capture(session))
        for i, frame in enumerate(frames):
            frame.save(directory / f"{cmd.action}-{i}.png", compress_level=1)


def interpret(session, text, image, vision):
    """Keep exact controls local. A free-form request always needs confirmation."""
    from .intents import candidate, resolve
    natural = session.natural_request
    phrase = " ".join("you" if w == "u" else w for w in text.casefold().split())
    try:
        local = parse(text)
    except Unrecognized:
        if not candidate(phrase):
            raise
    else:
        if (not natural and (not set(phrase.split()) & {"until", "till"}
                             or not vision or not candidate(phrase))):
            return local
    if not candidate(phrase):
        raise Unrecognized("Please repeat that request more clearly")
    if session.inventory_open or session.table_open is True or not vision:
        raise ValueError("Try a shorter navigation command")
    session.progress(phrase.capitalize(), "Luna")
    confirmed = resolve(session, image, phrase)
    if session.verify_destination is True:
        from .luna import Perception
        if confirmed.action != "approach" or confirmed.after:
            raise ValueError("Please repeat the destination")
        session.progress("Checking the " + confirmed.target + " ahead", "Luna")
        Perception(session).confirm_centered(image, confirmed.target)
    return confirmed


def _settle(bridge):
    """Observe a landing and the end of horizontal motion before the next step."""
    last = bridge.read()
    for _ in range(30):
        view = bridge.read()
        if view["flying"]:
            raise Fault("Stop flying before continuing")
        if (view["grounded"] and last["grounded"]
                and all(abs(view[k]-last[k]) < .02 for k in ("x","y","z"))):
            return
        last = view
    raise Fault("I couldn't confirm a safe landing")


def _goal(session, request, image, args, *, prerequisite=False):
    from . import goals

    def run_step(text):
        command = parse(text)
        if session.profile != Profile.read():
            raise Fault("Controls changed. Try again.")
        session.check()
        session.progress(text.capitalize(), "Goal")
        execute(session, command, image, args)
        if session.check().key != "-":
            raise Fault("A control is still held")

    previous_label = getattr(session, "step_label", "")
    previous_cues = getattr(session, "game_cues", False)
    try:
        session.game_cues = True
        message = goals.run(session, *request, run_step, prerequisite=prerequisite)
        if session.overlay and not prerequisite:
            session.overlay.show("done", message, "Actions → Goals", stage="Goal")
    finally:
        session.game_cues = previous_cues
        session.marker = session.plan_target = None
        session.step_label = previous_label if prerequisite else ""
        if session.bridge:
            session.bridge.connection.hud = "-"


def _requested_goal(session, request, image, args, *, picture=False):
    """Both local and Luna selections must resume the right save's objective."""
    if not picture and request in {("", "status"), ("", "continue")}:
        from .resource_goals import current
        pending = current(session)
        if pending:
            if request[1] == "continue":
                return f"get {pending['count']} diamonds"
            session.report(pending["text"])
            if session.overlay:
                session.overlay.show("done", pending["text"], "Super + F9   ·   Continue my task", stage="Goal")
            return None
    _goal(session, request, image, args)
    return None


def _understood(session, text):
    """Fix a typo or a misheard word in a deliberate request before anything else reads it."""
    from .understand import correct
    fixed = correct(text)
    if not fixed:
        return text
    print(f"Understood “{text}” as “{fixed}”", flush=True)
    session.progress(f"Understood as “{fixed}”", "Typing")
    return fixed


def act(session, text, image, args, *, goal=None, picture=False):
    from . import goals
    translated = False
    snapshot = getattr(session, "voice_animals", None)
    session.voice_animals = None
    button = picture or goal or getattr(getattr(session, "state", None), "reason", "") == "phone"
    try:
        if getattr(args, "luna", False) is True and not button:
            from .luna_mode import decide
            translated = True
            parts = decide(session, image, text)
        else:
            previous_target = getattr(getattr(session, "memory", None), "last_target", None)
            text = resolve_follow_up(session, text)
            if not (button or session.natural_request) and session.verify_destination is not True:
                text = _understood(session, text)
            request = goal or goals.match(text)
            if request and session.verify_destination is not True:
                text = _requested_goal(session, request, image, args, picture=bool(goal))
                if not text:
                    return
                session.natural_request = False
            try:
                parts = split_plan(text)
                commands = ([interpret(session, text, image, args.vision)] if len(parts) == 1
                            else [parse(part) for part in parts])
            except Unrecognized as error:
                # Never ask a second model to overrule a failed safety check.
                if (not args.vision or session.inventory_open or session.table_open is True
                        or session.verify_destination is True or button):
                    from .understand import suggest
                    hint = suggest(text, spoken=session.natural_request is True)
                    if hint:
                        raise Unrecognized(f"Did you mean “{hint}”? Try saying or typing it again.") from error
                    raise
                from .language import translate
                translated = True
                parts = translate(session, image, text, previous=previous_target)
        if translated:
            from .game_tools import Goal, Recipe
            if isinstance(parts, Recipe):
                from .recipe_check import check_recipe
                message = check_recipe(session, parts.item)
                session.report(message)
                if session.overlay:
                    session.overlay.show("done", message, "Recipe check   ·   No items used", stage="Luna")
                return True
            if isinstance(parts, Goal):
                request = (parts.objective, parts.mode)
                pending = _requested_goal(session, request, image, args)
                if not pending:
                    return
                parts = [pending]
            commands = [parse(part) for part in parts]
        if len(parts) > 1:
            if any(c.action in {"ore_view", "diamonds"} for c in commands):
                raise ValueError("Ask for the diamond goal separately so I can verify the pickup.")
            if (session.natural_request and not translated) or session.verify_destination:
                raise ValueError("Repeat the steps as separate commands")
            if not session.bridge or not session.bridge.supports_routes:
                raise ValueError("Sequences need the InputX 1.3 mod")
            if session.inventory_open != (commands[0].action == "close"):
                raise ValueError("Check whether the inventory is open")
            if not args.vision and any(c.action == "follow" or
                    (c.target in {"house", "water"} and c.action in {"face","find","approach"}) or
                    (c.action == "find" and c.target != "tree") for c in commands):
                raise ValueError("This sequence needs Luna vision")
        if any(c.action in SURVIVAL for c in commands):
            if not session.bridge or session.bridge.supports_survival is not True:
                raise ValueError("These actions need the InputX 1.4 mod")
            if any(c.action == "livestock" for c in commands) and not session.bridge.supports_livestock:
                raise ValueError("Install the InputX 1.4.3 mod to approach farm animals")
            if any(c.action in {"mine", "quarry"} for c in commands):
                session.deadline += 60
            if any(c.action == "surface" for c in commands):
                session.deadline += 20*60
    except ValueError as error:
        if session.overlay:
            session.overlay.show("error", str(error), "Ready for another command",
                                 stage="Luna" if translated else "")
        else:
            notify(str(error))
        print("Request declined. No input sent.", flush=True)
        return
    if commands[0].action == "stop":
        session.guard.rpc(session.state.epoch, "stop")
        raise Cancelled("Stopped")
    count = len(parts)
    try:
        if count == 1 and isinstance(snapshot, tuple):
            from .animal import bind_spoken_target
            bind_spoken_target(session, commands[0], snapshot)
        for i, (part, cmd) in enumerate(zip(parts, commands)):
            # Keep commands and markers out of the game images sent to Luna.
            visual = (cmd.action in {"describe", "follow"} or
                      cmd.action in {"find","face","approach"} and
                      (cmd.target in {"house","water"} or
                       cmd.action == "find" and cmd.target != "tree"))
            session.game_cues = not visual
            if i:
                previous = commands[i-1]
                if previous.action in {"jump","forward","back","strafe_left","strafe_right"}:
                    _settle(session.bridge)
                session.state = session.check("next")
                if visual and session.bridge.supports_survival is True and not session.inventory_open and not session.table_open:
                    session.bridge.connection.hud = "-"
                    session.bridge.read()
                    session.wait(.09)
                image = (capture if session.inventory_open or session.table_open else world)(session)
                if not (cmd.target == previous.target or {cmd.target, previous.target} == {"house","door"}):
                    session.plan_target = None
            session.step_label = f"{i+1}/{count} " if count > 1 else ""
            session.marker = None
            session.result = ""
            if session.profile != Profile.read():
                raise Fault("Controls changed. Try again.")
            session.progress(part.capitalize(), "Luna" if translated else "Executing")
            if session.bridge and not session.inventory_open and not session.table_open and cmd.action not in {"status","display"}:
                state = session.bridge.read()
                if cmd.action == "craft" and (not i or commands[i-1].action != "craft"):
                    from .blocks import craft_plan
                    requests = []
                    for recipe in commands[i:]:
                        if recipe.action != "craft":
                            break
                        requests.append(recipe.target)
                    if len(requests) > 1:
                        craft_plan(state, requests)
            print("Command", cmd.action, flush=True)
            execute(session, cmd, image, args)
            session.check()
            if i == count-1:
                remember_target(session, cmd)
            print("Input completed", cmd.action, flush=True)
    finally:
        session.game_cues = False
        session.step_label = ""
        session.plan_target = None
        session.marker = None
        if session.bridge and session.bridge.supports_survival is True:
            session.bridge.connection.hud = "-"
    if session.overlay:
        detail = ("Listening   ·   Super + Shift + ] to mute" if session.overlay.mic
                  else "Tap Actions or press Super + F8")
        if getattr(session.state, "reason", "") == "phone":
            detail = "Choose on your phone   ·   Ctrl + Shift + F10 to stop"
        prefix = f"{count} steps complete   ·   " if count > 1 else ""
        session.overlay.show("done", prefix + (session.result or parts[-1].capitalize()), detail,
                             stage="Luna" if translated else "")
    return True


def hands_free(session, decoder, args):
    from .handsfree import Listener
    from .luna import unchanged
    with Listener(session, decoder, session.overlay, session.state.live) as listener:
        while True:
            session.result = ""
            text, before = listener.listen()
            if not text:
                continue
            if text == "stop":
                session.guard.rpc(session.state.epoch, "stop")
                raise Cancelled("Spoken stop")
            session.poll_stop = listener.poll_stop
            try:
                session.check("heard")
                image = (capture if session.inventory_open or session.table_open else world)(session)
                if before is None or not unchanged(before,image):
                    session.overlay.show("error", "The view changed. Try again", "Listening for another command")
                else:
                    try:
                        act(session, text, image, args)
                    except Cancelled:
                        raise
                    except (Fault, ValueError) as exc:
                        # Re-enter listening only after verifying the same world,
                        # fresh focus and all keys released. Never retry an action.
                        if not session.bridge or session.check().key != "-" or not session.bridge.connection.sock:
                            raise
                        session.bridge.connection.request("inventory" if session.inventory_open else
                                                          "table" if session.table_open else "state")
                        session.overlay.show("error", str(exc), "Still listening   ·   Try another command")
                        print("Command stopped", str(exc), flush=True)
                if not session.bridge and text in {"open inventory", "open the inventory", "open my inventory"}:
                    session.check("finish", phase="armed")
                    session.overlay.mic = False
                    session.overlay.show("ready", "Inventory opened", "Close inventory, then press Super + Shift + ]")
                    return
                session.check()
                session.state = session.guard.rpc(session.state.epoch, "again")
            finally:
                session.poll_stop = None


_PAIR_AGAIN = object()


def run(args):
    profile = None
    bridge = memory = None
    inventory_open = table_open = False
    last = -1
    luna = getattr(args, "luna", False) is True
    if luna:
        print("Luna test • Every typed and spoken request goes to OpenAI. Audio stays local.\n"
              "Stop is local. No offline fallback. Restart without --luna to return to normal.",
              flush=True)
    with ExitStack() as stack:
        overlay = None
        if args.voice:
            from .speech import Decoder
            decoder = stack.enter_context(closing(Decoder()))
            # Optional local models can take longer to load than the guard's
            # heartbeat allows. Finish loading before accepting commands.
            if hasattr(decoder, "prepare"):
                print("Loading local speech models…", flush=True)
                decoder.prepare()
        if args.voice or args.pictures:
            from .overlay import Overlay
            overlay = stack.enter_context(Overlay())
            overlay.luna = luna
            overlay.showcase = getattr(args, "showcase", False) is True
        continuous = args.voice and not args.single
        origin = getattr(args, "companion", None)
        guard = stack.enter_context(Guard(voice=args.voice, pictures=args.pictures, hands_free=continuous,
                                          phone=bool(origin)))
        if overlay:
            from .pictures import Pictures
            pictures = Pictures(overlay, guard)
            overlay.pictures = pictures
            overlay.voice_enabled = args.voice
            stack.callback(pictures.close)
        feed = Feed(overlay)
        stack.callback(feed.remove)
        if origin:
            from .phone import serve
            from .phone_terminal import PrivateTerminal
            terminal = PrivateTerminal()
            serve(origin, guard, overlay, feed, act)
        if args.arm:
            guard.select(args.arm)
        else:
            voice_hint = ("Super+F8 for pictures • " if overlay else "") + (
                "Hold [ and ] to talk • Super+Shift+] for hands-free • " if args.voice else "")
            notify("Ready in single-player Minecraft • " + voice_hint + "Super+F9 to type • Ctrl+Shift+F10 to stop")
        while True:
            st = guard.rpc()
            if st.phase in {"idle","arming"}:
                if bridge:
                    bridge.connection.close()
                    feed.remove()
                bridge = memory = None
                inventory_open = table_open = False
                if origin and st.phase == "idle" and st.foreground == "-" and terminal.requested():
                    # Tear down the old guard and callbacks before the next
                    # pairing. No pending choice or arm can cross this boundary.
                    return _PAIR_AGAIN
            elif st.phase == "armed" and bridge:
                try:
                    if inventory_open:
                        bridge.connection.request("inventory")
                    elif table_open:
                        if not bridge.connection.request("table").get("table"):
                            raise Fault("Crafting table closed")
                    else:
                        bridge.observe()
                except Fault:
                    guard.rpc(st.epoch, "cancel")
                    continue
            if overlay and overlay.proc.poll() is not None:
                raise Fault("Voice overlay disconnected")
            if overlay:
                try:
                    overlay.sync(st, last != st.epoch)
                except Fault:
                    if st.phase == "idle":
                        raise
                    guard.rpc(st.epoch, "cancel")
                    continue
            if args.arm and st.phase == "idle":
                raise Fault(st.reason)
            if last != st.epoch:
                print(f"Session {st.epoch} {st.phase} {st.reason}", flush=True)
                if st.phase == "idle" and st.reason not in {"ready", "cancelled", "live-on", "live-off"} and (
                        not overlay or st.foreground == "-"):
                    notify({"not-singleplayer": "Focus a Minecraft Java single-player world first",
                            "focus-lost": "Stopped • Minecraft lost focus",
                            "release-failed": "Key release failed • check controls and restart InputX"}.get(
                                st.reason, "Stopped • " + st.reason))
                last = st.epoch
            if st.phase not in {"arming", "requested", "voice"}:
                time.sleep(.10 if st.phase == "idle" else .065)
                continue
            session = Session(guard, st, overlay)
            session.luna = luna
            session.memory, session.bridge = memory, bridge
            session.inventory_open = inventory_open
            session.table_open = table_open
            if bridge:
                bridge.session = session
            if args.evidence:
                session.evidence = ROOT / ".local" / "evidence"
                session.evidence.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                if st.phase == "arming":
                    if st.reason == "ptt-released":
                        if overlay:
                            overlay.heard("")
                        raise Fault("Hold both brackets until Push to talk appears, then speak.")
                    session.progress("Checking Minecraft", "Connecting")
                    profile = session.profile = Profile.read()
                    resume(session, "arming")
                    memory = session.memory = Memory()
                    if location(st.pid).is_socket():
                        bridge = session.bridge = Bridge(session)
                        bridge.observe()
                        print("InputX companion connected to private world", flush=True)
                        if not bridge.has_signals:
                            print("Update the InputX mod in MultiMC for live signals", flush=True)
                    # Verify the first request and service it in the same epoch.
                    # The guard retains a release that happens during startup.
                    phase = {"typed": "requested", "pictures": "requested",
                             "voice-start": "voice", "ptt-held": "voice",
                             "selected": "armed"}[st.reason]
                    st = session.state = session.check("arm", phase=phase)
                    # A cancelled capability probe must not publish a snapshot.
                    if bridge:
                        bridge.feed = feed
                    if args.arm:
                        guard.rpc(st.epoch, "open")
                        continue
                    if overlay:
                        overlay.place(st)
                        overlay.armed = True
                        pictures.sync(st)
                    if st.phase == "armed":
                        continue
                if profile is None or profile != Profile.read():
                    raise Fault("Controls changed. Check bindings and try again.")
                session.profile = profile
                choice = None
                if st.phase == "voice":
                    from . import push_to_talk
                    held = st.reason in (push_to_talk.HELD, push_to_talk.RELEASED)
                    if continuous and not held:
                        hands_free(session, decoder, args)
                        continue
                    from .luna import unchanged
                    retry = ""
                    if held:
                        text, before, retry = push_to_talk.listen(session, decoder, overlay)
                    else:
                        from .voice import listen
                        before = (capture if inventory_open or table_open else world)(session, "voice")
                        text = listen(session, decoder, overlay, st.live)
                    if text == "stop":
                        guard.rpc(op="stop")
                        continue
                    session.check("heard")
                    if text:
                        image = (capture if inventory_open or table_open else world)(session)
                        if not unchanged(before, image):
                            raise Fault("View changed while speaking. Discarded command.")
                    else:
                        overlay.show("error", retry or "No clear command",
                                     "Mic off   ·   Hold [ and ] to retry" if held else
                                     "Mic off   ·   Super + Shift + ] to try again")
                        print("Speech unclear. No input sent.", flush=True)
                else:
                    (capture if inventory_open or table_open else world)(session, "requested")
                    if st.reason == "pictures" and overlay:
                        session.progress("Checking your surroundings", "Actions")
                        choice = pictures.choose(session)
                        text = choice.text if choice else ""
                        if choice:
                            choice.bind(session)
                    else:
                        session.progress("Waiting for your command", "Typing")
                        text = command_bar(session)
                    if overlay and (text or choice) and not (choice and choice.voice):
                        overlay.submitted(text, picture=choice is not None)
                    image = capture(session) if inventory_open or table_open else resume(session)
                    if overlay:
                        overlay.place(st)
                        if not text and choice is None:
                            overlay.show("idle")
                if choice and choice.voice:
                    # The board has closed and resume() has verified the game.
                    # Start listening through the same guard as the shortcut.
                    session.check("finish", phase="armed")
                    guard.rpc(session.state.epoch, "voice-on")
                    continue
                if choice and choice.showcase and overlay.showcase:
                    from .showcase import play
                    play(session, choice.showcase, lambda cmd: execute(session, cmd, image, args))
                elif text or choice:
                    act(session, text, image, args, goal=choice.goal if choice else None, picture=choice is not None)
                session.check("finish", phase="armed")
                if args.arm:
                    return
            except Cancelled as e:
                cancelled = guard.rpc(session.state.epoch, "cancel")
                if overlay and cancelled.reason == "cancelled":
                    overlay.error = str(e) or "Command cancelled"
                if args.arm:
                    raise
            except (OSError, ValueError, KeyError, Fault, ImportError) as e:
                guard.rpc(session.state.epoch, "cancel")
                if overlay:
                    overlay.error = str(e)
                    print(f"Stopped • {e}", flush=True)
                else:
                    notify(f"Stopped • {e}")
                if args.arm:
                    return 1
            finally:
                inventory_open = session.inventory_open
                table_open = session.table_open


def main():
    parser = argparse.ArgumentParser(description="InputX • Minecraft Java single-player", allow_abbrev=False)
    voice = parser.add_mutually_exclusive_group()
    voice.add_argument("--voice", action="store_true", help="Super+Shift+] toggles hands-free speech with a Wayland overlay")
    voice.add_argument("--pictures", action="store_true", help="touch and Super+F8 actions without loading speech")
    voice.add_argument("--showcase", action="store_true", help="offer a locally confirmed five-minute Survival demo")
    voice.add_argument("--enroll-voice", action="store_true", help="learn your voice locally from four prompted phrases")
    voice.add_argument("--forget-voice", action="store_true", help="delete the local player voice profile")
    voice.add_argument("--voice-status", action="store_true", help="check player voice focus without opening the mic")
    voice.add_argument("--test-voice", action="store_true", help="try voice commands locally without controlling Minecraft")
    parser.add_argument("--single", action="store_true", help="Limit voice to one utterance per shortcut")
    parser.add_argument("--companion", metavar="HTTPS_ORIGIN", nargs="?", const=True,
                        help="pair with the supplied or locally configured site, then arm with Super+Shift+[")
    parser.add_argument("--check-companion", metavar="HTTPS_ORIGIN", nargs="?", const=True,
                        help="test the seven hosted Companion routes in an isolated session without Minecraft")
    voice.add_argument("--setup-voice", action="store_true", help="download and verify local speech and speaker models")
    parser.add_argument("--vision", action="store_true", help="allow sending selected game images, scene signals and unfamiliar command text to OpenAI")
    parser.add_argument("--luna", action="store_true",
                        help="test Luna on every typed and spoken request this session, including simple controls. "
                             "Sends text to OpenAI, enables --vision and keeps Stop local")
    parser.add_argument("--debug", action="store_true", help="save the latest target preview locally")
    parser.add_argument("--arm", metavar="ID", help="run one rofi command on the specified focused Minecraft window and exit")
    parser.add_argument("--evidence", action="store_true", help="save local before/after game frames in .local/evidence")
    parser.add_argument("--check", action="store_true", help="check this desktop without sending input")
    parser.add_argument("--probe", action="store_true", help="test local single-player window capture and pointer setup without moving")
    parser.epilog = "First run ./inputx --setup-voice for local speech."
    args = parser.parse_args()
    if args.showcase:
        if any(value not in (False, None) for name, value in vars(args).items() if name != "showcase"):
            parser.error("Run ./showcase by itself for the offline presentation.")
        args.pictures = True
    if args.luna:
        if (args.check or args.probe or args.setup_voice or args.enroll_voice or args.forget_voice
                or args.voice_status or args.test_voice):
            parser.error("--luna needs an interactive game session")
        args.vision = True
    if args.check_companion is not None:
        if any(value not in (False, None) for key, value in vars(args).items() if key != "check_companion"):
            parser.error("Run --check-companion by itself to keep the server check isolated")
        from .phone_api import launch_origin
        from .phone_check import run as check_companion
        try:
            url = launch_origin(args.check_companion, ROOT)
        except ValueError as error:
            parser.error(str(error))
        return check_companion(url)
    if args.companion is not None:
        if (args.arm is not None or args.setup_voice or args.enroll_voice or args.forget_voice
                or args.test_voice or args.voice_status or args.probe or args.check):
            parser.error("--companion requires an interactive launch with local arming")
        from .phone_api import launch_origin
        try:
            args.companion = launch_origin(args.companion, ROOT)
        except ValueError as error:
            parser.error(str(error))
    if args.enroll_voice or args.forget_voice or args.voice_status or args.test_voice:
        from . import speaker
        try:
            if args.forget_voice:
                speaker.PROFILE.unlink(missing_ok=True)
                print("Local voice profile removed. Restart listening to switch off voice focus.")
            elif args.enroll_voice:
                speaker.enroll()
            elif args.test_voice:
                from .voice_check import run as test_voice
                test_voice()
            else:
                from .parakeet import prepare
                print("Local speech • Parakeet + Vosk" if prepare() else
                      "Local speech • ./inputx --setup-voice adds Parakeet")
                print("Voice focus on" if speaker.load() else "Voice focus off • ./inputx --enroll-voice")
            return 0
        except (KeyboardInterrupt, EOFError):
            print("\nVoice test ended." if args.test_voice else "\nEnrollment cancelled. Your profile is unchanged.")
            return 1
        except (Fault, OSError, ValueError, ImportError) as error:
            print(f"Voice focus unavailable • {error}", file=sys.stderr)
            return 1
    if args.setup_voice:
        from .speech import install, Decoder
        from .parakeet import install as install_transcriber
        from .speaker import install as install_speaker
        try:
            install()
            install_transcriber()
            install_speaker()
            decoder = Decoder()
            decoder.prepare()
            decoder.start()
            decoder.close()
            print("Parakeet + Vosk ready • ./inputx --enroll-voice to focus on your voice")
            return 0
        except (Fault, OSError, ValueError) as e:
            print("Speech setup failed", e, file=sys.stderr)
            return 1
    if args.probe:
        from check_arch import probe
        return probe()
    if args.check:
        from check_arch import check
        return check()
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGHUP, interrupt)
    try:
        while True:
            result = run(args)
            if result is not _PAIR_AGAIN:
                return result
    except KeyboardInterrupt:
        return 0
    except (Fault, OSError, ValueError) as e:
        notify(f"InputX unavailable • {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
