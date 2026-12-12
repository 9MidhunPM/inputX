"""Picture controls tested with local Fabric snapshots and a private socket pair."""
import json
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from ix import animal, goals, tree_goal
from ix.commands import LIVESTOCK, TREE_SPECIES, parse
from ix.desktop import Cancelled, Fault
from ix.pictures import Choice, Pictures, catalog
from ix.profile import ROOT


def view(**changes):
    return dict(dict(world=7, tick=10, x=.5, y=64., eye=65.62, z=.5, yaw=0, pitch=0), **changes)


def tree(name, z):
    return dict(id=name + "_log", x=0, y=64, z=z, height=5, aim=65.5)


def mob(name, entity, z):
    return dict(id=name, entity=entity, stamp=100+entity, x=.5, y=65., z=z, health=8, dead=False)


def tiles(page):
    return [*page["cards"], *page["more"]]


class Catalog(unittest.TestCase):
    def test_suggestions_change_without_moving_the_main_buttons(self):
        base, _ = catalog(view())
        nearby, choices = catalog(view(items=["oak_sapling", "oak_log"], hit={"id": "oak_door"}))
        actions = base["actions"]["cards"]
        self.assertEqual([t["icon"] for t in actions], ["jump", "walk", "look", "bag"])
        self.assertEqual([t["page"] for t in actions], ["", "move", "look", "bag"])
        self.assertEqual(nearby["actions"]["cards"], actions)
        self.assertEqual(choices[actions[0]["index"]], Choice("jump"))
        self.assertNotEqual(nearby["actions"]["more"], base["actions"]["more"])
        self.assertIn("open the door", [choices[t["index"]].text for t in nearby["actions"]["more"]
                                       if "index" in t])

    def test_all_cards_resolve_to_local_actions_or_pages_with_art(self):
        trees = view(tick=11, trees=[tree(kind, n+2) for n, kind in enumerate(TREE_SPECIES)])
        mobs = view(tick=12, visibleLivestock=[mob(name, n, 8) for n, name in enumerate(LIVESTOCK)])
        pages, choices = catalog(view(items=["oak_log", "oak_sapling"], hit={"id":"oak_door"}), trees, mobs)
        self.assertLessEqual(len(pages["actions"]["more"]), 3)
        visited, indices = set(), set()
        pending = ["actions"]
        while pending:
            name = pending.pop()
            if name in visited:
                continue
            visited.add(name)
            for tile in tiles(pages[name]):
                self.assertTrue((ROOT / "ix" / "art" / (tile["icon"] + ".svg")).is_file(), tile)
                self.assertTrue(tile["label"])
                self.assertTrue({"text", "pin", "signature", "goal"}.isdisjoint(tile))
                if tile["page"]:
                    self.assertNotIn("index", tile)
                    pending.append(tile["page"])
                    continue
                index = tile["index"]
                self.assertIs(type(index), int)
                self.assertIn(index, range(len(choices)))
                indices.add(index)
                action = parse(choices[index].text).action
                self.assertNotIn(action, {"animal", "mine", "quarry", "describe", "follow"})
                if action in {"craft", "mark_home", "plant", "harvest"}:
                    self.assertTrue(tile["confirm"], tile)
        self.assertTrue(set(LIVESTOCK).issubset(visited))
        self.assertTrue({"tree-" + kind for kind in TREE_SPECIES}.issubset(visited))
        self.assertEqual(indices, set(range(len(choices))))

    def test_close_screen_never_offers_movement(self):
        for close in ("close inventory", "close the crafting table"):
            with self.subTest(close=close):
                pages, choices = catalog(view(), close=close)
                self.assertEqual(list(pages), ["actions"])
                self.assertEqual(choices, [Choice(close)])
                self.assertEqual([t["index"] for t in tiles(pages["actions"])], [0])
        with self.assertRaises(Fault):
            catalog(view(), close="jump")

    def test_other_world_never_contributes_targets(self):
        for original, other in ((7, 8), (None, None), (True, True)):
            with self.subTest(original=original, other=other):
                pages, choices = catalog(view(world=original), view(world=other, tick=11, trees=[tree("oak", 2)]),
                                         view(world=other, tick=12, visibleLivestock=[mob("sheep", 3, 5)]))
                self.assertFalse(any(c.pin for c in choices))
                self.assertNotIn("tree-oak", pages)
                self.assertNotIn("sheep", pages)

    def test_the_chosen_tree_keeps_its_identity_or_fails_closed(self):
        birch = tree("birch", 6)
        snapshot = view(tick=11, trees=[tree("oak", 2), tree("birch", 12), birch])
        pages, choices = catalog(view(), snapshot)
        cards = pages["tree-birch"]["cards"]
        actions = [choices[t["index"]] for t in cards]
        self.assertEqual([parse(c.text).action for c in actions], ["face", "approach", "harvest", "find"])
        for choice in actions:
            self.assertEqual(parse(choice.text).species, "birch")
            session = SimpleNamespace(plan_target=choice.pin, tree_signature=choice.signature)
            new = view(tick=12, trees=[tree("birch", 3), birch])
            self.assertIs(tree_goal._plan_tree(session, new, selector="nearest", species="birch"), birch)
            for stale in (view(world=8, trees=[birch]), view(trees=[dict(birch, height=4)]),
                          view(trees=[tree("birch", 4)])):
                with self.assertRaises(Fault):
                    tree_goal._plan_tree(session, stale, selector="nearest", species="birch")

    def test_animal_guidance_cannot_switch_to_a_replacement(self):
        sheep = mob("sheep", 4, 6)
        pages, choices = catalog(view(), animals=view(tick=11, visibleLivestock=[sheep, mob("sheep", 9, 15)]))
        for tile in pages["sheep"]["cards"]:
            choice = choices[tile["index"]]
            self.assertEqual(parse(choice.text).action, "livestock")
            session = SimpleNamespace(plan_target=choice.pin)
            fresh = view(visibleLivestock=[mob("sheep", 9, 2), sheep])
            self.assertIs(animal._choose(session, fresh, "sheep", "nearest"), sheep)
            fresh["visibleLivestock"] = [dict(sheep, stamp=311)]
            with self.assertRaises(Fault):
                animal._choose(session, fresh, "sheep", "nearest")

    def test_goal_modes_and_completed_goal_no_longer_offers_continue(self):
        current = {"id":"pickaxe", "done": False}
        with patch.object(goals, "preview", return_value=current):
            for done in (False, True):
                current["done"] = done
                pages, choices = catalog(view(save="a"*64), goals=goals)
                for goal in goals.GOALS:
                    cards = pages["goal-"+goal]["cards"]
                    self.assertEqual([choices[t["index"]].goal for t in cards],
                                     [(goal, mode) for mode in ("guide", "help", "do")])
                    self.assertTrue(cards[2]["confirm"])
                more = {choices[t["index"]].goal:t for t in pages["goals"]["more"]}
                self.assertIn(("", "status"), more)
                self.assertEqual(("", "continue") in more, not done)
                if not done:
                    self.assertTrue(more["", "continue"]["confirm"])
            self.assertNotIn("goals", catalog(view(), goals=goals)[0])


class PictureEvents(unittest.TestCase):
    def setUp(self):
        conn, self.peer = socket.socketpair()
        self.addCleanup(conn.close)
        self.addCleanup(self.peer.close)
        conn.settimeout(.02)
        self.overlay, self.guard = Mock(conn=conn), Mock()
        self.overlay.proc.pid = 1024
        self.menu = Pictures(self.overlay, self.guard)
        self.addCleanup(self.menu.close)
        self.state = SimpleNamespace(epoch=3, phase="armed", foreground="a2", focused=True)
        self.guard.rpc.return_value = self.state
        self.session = Mock(bridge=None, state=self.state, inventory_open=False, table_open=False)
        # A lost message in this fixture must fail rather than wait forever.
        self.session.check.side_effect = [self.state]*20

    def test_dock_rechecks_the_window_epoch_phase_and_token(self):
        with patch("ix.pictures.game_geometry", return_value=("eDP-1", 200, 100, 1000, 700)):
            self.menu.sync(self.state)
            dock = self.overlay._send.call_args.args[0]
            self.menu.sync(self.state)
            self.overlay._send.assert_called_once()
            event = dict(event="open", token=dock["token"])
            self.menu._receive(dict(event, token="old"))
            self.guard.rpc.assert_not_called()
            for foreground, epoch, phase, focused in (
                    ("a3", 3, "armed", True), ("a2", 4, "armed", True),
                    ("a2", 3, "running", True), ("a2", 3, "voice", True),
                    ("a2", 3, "idle", False), ("a2", 3, "armed", False)):
                self.state.foreground, self.state.epoch = foreground, epoch
                self.state.phase, self.state.focused = phase, focused
                self.guard.rpc.reset_mock()
                self.menu._receive(event)
                self.guard.rpc.assert_called_once_with()
            self.state.focused = True
            self.menu._receive(event)
            self.guard.rpc.assert_called_with(3, "pictures")
            self.state.foreground = "-"
            self.menu.sync(self.state)
            self.assertIsNone(self.menu.dock)
            self.guard.rpc.reset_mock()
            self.menu._receive(event)
            self.guard.rpc.assert_not_called()

    @patch("ix.pictures.game_geometry", return_value=("eDP-1", 0, 0, 1125, 674))
    def test_idle_dock_requests_verification_of_displayed_game_only(self, _):
        # Idle has a foreground game but no selected window yet. The guard
        # verifies the stable ID and epoch before accepting either button.
        self.state.phase, self.state.focused = "idle", False
        self.guard.voice = True
        self.menu.sync(self.state)
        dock = self.overlay._send.call_args.args[0]
        self.assertEqual(dock["phase"], "idle")
        self.menu._receive(dict(event="arm", token=dock["token"]))
        self.guard.select.assert_not_called()
        self.guard.rpc.assert_not_called()
        for event, op in (("open", "pictures"), ("voice-on", "voice-on")):
            self.guard.rpc.reset_mock()
            self.menu._receive(dict(event=event, token=dock["token"], window="other"))
            self.assertEqual(self.guard.rpc.call_args_list, [call(), call(3, op, "a2")])
        self.guard.rpc.reset_mock()
        self.menu._receive(dict(event="voice-off", token=dock["token"]))
        self.guard.voice = False
        self.menu._receive(dict(event="voice-on", token=dock["token"]))
        self.assertEqual(self.guard.rpc.call_args_list, [call(), call()])

    @patch("ix.pictures.game_geometry", return_value=("eDP-1", 0, 0, 1125, 674))
    def test_idle_token_expires_on_focus_epoch_or_phase_change(self, _):
        self.state.phase, self.state.focused = "idle", False
        self.guard.voice = True
        self.menu.sync(self.state)
        token = self.overlay._send.call_args.args[0]["token"]
        for window, epoch, phase in (("a3", 3, "idle"), ("-", 3, "idle"),
                                     ("a2", 4, "idle"), ("a2", 3, "armed")):
            self.state.foreground, self.state.epoch = window, epoch
            self.state.phase, self.state.focused = phase, phase == "armed"
            for action in ("open", "voice-on"):
                self.guard.rpc.reset_mock()
                self.menu._receive(dict(event=action, token=token))
                self.guard.rpc.assert_called_once_with()
        self.menu.sync(self.state)
        self.guard.rpc.reset_mock()
        self.menu._receive(dict(event="open", token=token))
        self.guard.rpc.assert_not_called()

    @patch("ix.pictures.game_geometry", return_value=("eDP-1", 0, 0, 1125, 674))
    def test_dock_replaced_while_waiting_for_guard(self, _):
        self.state.phase, self.state.focused = "idle", False
        self.menu.sync(self.state)
        token = self.overlay._send.call_args.args[0]["token"]
        def recheck():
            # The main loop hides and redraws the same game while the
            # touch reader is waiting for the guard's reply.
            self.menu.sync(SimpleNamespace(foreground="-"))
            self.menu.sync(self.state)
            return self.state
        self.guard.rpc.side_effect = recheck
        self.menu._receive(dict(event="open", token=token))
        self.guard.rpc.assert_called_once_with()
        self.assertNotEqual(self.overlay._send.call_args.args[0]["token"], token)

    @patch("ix.pictures.game_geometry", return_value=("eDP-1", 0, 0, 1125, 674))
    def test_selected_game_voice_requires_focused_and_current_tap(self, _):
        self.guard.voice = True
        self.menu.sync(self.state)
        dock = self.overlay._send.call_args.args[0]
        self.assertIs(dock["voice"], True)
        start = dict(event="voice-on", token=dock["token"])
        self.menu._receive(dict(start, token="stale"))
        self.guard.rpc.assert_not_called()
        for phase in ("idle", "arming", "running", "voice", "bar"):
            self.state.phase = phase
            self.menu._receive(start)
        self.state.phase, self.state.focused = "armed", False
        self.menu._receive(start)
        self.assertNotIn(call(3, "voice-on"), self.guard.rpc.call_args_list)
        self.state.focused = True
        self.menu._receive(start)
        self.guard.rpc.assert_called_with(3, "voice-on")
        self.state.phase, self.state.epoch = "voice", 4
        self.menu.sync(self.state)
        mute = dict(event="voice-off", token=self.overlay._send.call_args.args[0]["token"])
        self.menu._receive(mute)
        self.guard.rpc.assert_called_with(4, "voice-off")
        self.guard.rpc.reset_mock()
        self.menu._receive(start)
        self.guard.rpc.assert_not_called()

    def test_menu_voice_choice_is_local_and_opt_in(self):
        self.state.phase = "running"
        for enabled in (False, True):
            self.guard.voice = enabled
            def pick(event):
                if event["mode"] == "pictures":
                    page = event["pages"]["actions"]
                    self.assertEqual("voiceIndex" in page, enabled)
                    self.menu._receive(dict(event="pick", token=event["token"],
                                            index=page.get("voiceIndex", -1)))
            self.overlay._send.side_effect = pick
            self.assertEqual(self.menu.choose(self.session), Choice(voice=True) if enabled else None)

    def test_fragmented_frames_reject_bad_indices_text_and_old_tokens(self):
        self.menu.token = "current"
        self.peer.sendall(b'bad json\n[]\n{"event":"pick","token":"old","index":6}\n')
        for index in (False, True, 1.0, "1", "jump", {}, None):
            self.peer.sendall((json.dumps(dict(event="pick", token="current", index=index))+"\n").encode())
        self.peer.sendall(b'{"event":"pick","token":"cur')
        self.peer.sendall(b'rent","index":2}\n{"event":"stop"}\n')
        self.peer.shutdown(socket.SHUT_WR)
        self.assertTrue(self.menu.closed.wait(2))
        self.assertEqual(self.menu.responses.get_nowait(), 2)
        self.assertTrue(self.menu.responses.empty())
        self.guard.rpc.assert_called_once_with(op="stop")
        with self.assertRaises(Fault):
            self.menu.sync(self.state)

    def respond(self, index):
        def send(event):
            if event["mode"] == "pictures":
                self.menu._receive(dict(event="pick", token=event["token"], index=index, text="go home"))
        self.overlay._send.side_effect = send

    def test_only_current_index_and_focused_game_can_produce_a_choice(self):
        self.menu.responses.put_nowait(1)
        self.respond(0)
        self.state.phase = "running"
        self.assertEqual(self.menu.choose(self.session), Choice("jump"))
        self.session.check.assert_any_call("picturebar", ms=1024, phase="bar")
        self.guard.rpc.assert_called_once_with(3, "submit")
        self.assertIsNone(self.menu.token)
        self.overlay._send.assert_called_with(dict(mode="dismiss"))
        for index in (-1, -2, 100000):
            self.respond(index)
            self.assertIsNone(self.menu.choose(self.session))

    def test_fabric_observations_precede_selection_and_never_leak_positions_to_ui(self):
        bridge = self.session.bridge = Mock(supports_survival=True, supports_livestock=True)
        bridge.connection.request.side_effect = [
            view(), view(tick=11, trees=[tree("oak", 5)]), view(tick=12, visibleLivestock=[])]
        bridge._record.side_effect = lambda v: v
        self.state.phase = "running"

        def pick(event):
            if event["mode"] == "pictures":
                self.assertEqual(bridge.connection.request.call_args_list,
                                 [call("tables"), call("trees"), call("livestock")])
                card = event["pages"]["tree-oak"]["cards"][1]
                self.assertNotIn("pin", card)
                self.assertNotIn("signature", card)
                self.menu._receive(dict(event="pick", token=event["token"], index=card["index"]))

        self.overlay._send.side_effect = pick
        selected = self.menu.choose(self.session)
        self.assertEqual(selected.pin, ("tree", (0, 64, 5)))
        self.assertEqual(selected.text, "walk to the nearest oak tree")
        self.session.inventory_open = True
        self.respond(0)
        self.assertEqual(self.menu.choose(self.session), Choice("close inventory"))
        self.assertEqual(bridge.connection.request.call_count, 3)

    def test_lost_focus_or_cancel_never_returns_selected_action(self):
        self.respond(0)
        self.state.phase, self.state.focused = "running", False
        with patch("ix.pictures.time.sleep"), self.assertRaises(Cancelled):
            self.menu.choose(self.session)
        self.guard.rpc.reset_mock()
        self.session.check.side_effect = [self.state, self.state, Cancelled("stop")]
        with self.assertRaises(Cancelled):
            self.menu.choose(self.session)
        self.guard.rpc.assert_not_called()
        self.assertIsNone(self.menu.token)
        self.overlay._send.assert_called_with(dict(mode="dismiss"))
