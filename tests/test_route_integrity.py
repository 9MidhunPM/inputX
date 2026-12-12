"""Exercise the real excavation loop against changing Survival observations."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import diamonds, mining
from ix.companion import Bridge
from ix.desktop import Fault
from tests.test_mining import Hill


class RouteIntegrity(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(mining, "_MINES", root / "mines"))
        self.enterContext(patch.object(diamonds, "DIRECTORY", root / "diamonds"))
        self.session = Mock(memory=SimpleNamespace(), deadline=time.monotonic()+1200)
        self.hill = Hill()
        self.hill.supports_mining = True
        self.hill.rotate = Mock()
        self.hill.equip = lambda item, src: self.hill.select(src)
        self.hill.disturb = self.observe
        self.move = self.enterContext(patch.object(mining, "_move", side_effect=self.hill.move))
        self.change = lambda kind, view: None

    def observe(self, kind, view):
        view.update(save="a"*64, survival=True, creative=False, pitch=0., drops=[], ores=[],
                    remaining=[50]+[0]*35, silkTouch=[False]*36, canHarvest=self.hill.held == 0)
        view["signals"]["health"] = 20
        view["items"][0] = "iron_pickaxe"
        self.change(kind, view)

    def test_damage_between_cuts_stops_before_next_aim(self):
        def hurt(kind, view):
            if kind == "quarry" and self.hill.broken:
                view["signals"]["health"] = 19
        self.change = hurt
        with self.assertRaisesRegex(Fault, "health"):
            diamonds.run(self.session, self.hill)
        self.assertEqual(self.hill.broken, [(0,63,1)])
        self.assertEqual(len(self.hill.aims), 1)
        self.assertFalse(self.hill.moves)

    def test_real_camera_helper_checks_its_own_observation_before_turning(self):
        game = Bridge(self.session)
        game.supports_mining = True
        game._action = Mock(side_effect=AssertionError("Unexpected camera action"))
        def read(kind="state"):
            view = self.hill.read(kind)
            if kind == "ores":
                view["ores"] = [dict(id="diamond_ore", x=0, y=64, z=2, aim=64.5)]
            if kind == "state" and game.read.call_count > 1:
                view["signals"]["health"] = 18
            return view
        game.read = Mock(side_effect=read)
        with self.assertRaisesRegex(Fault, "health"):
            diamonds.run(self.session, game)
        game._action.assert_not_called()

    def test_lost_survival_at_last_block_read_stops_before_dig(self):
        def change_mode(kind, view):
            if kind == "block" and self.hill.held != 0:
                view["survival"] = False
        self.change = change_mode
        with self.assertRaisesRegex(Fault, "Survival"):
            diamonds.run(self.session, self.hill)
        self.assertFalse(self.hill.broken)
        self.assertFalse(self.hill.moves)

    def test_stale_tick_inside_leg_stops_before_next_cut(self):
        def repeat(kind, view):
            if kind == "quarry" and self.hill.broken:
                view["tick"] -= 1
        self.change = repeat
        with self.assertRaisesRegex(Fault, "expired"):
            diamonds.run(self.session, self.hill)
        self.assertEqual(self.hill.broken, [(0,63,1)])
        self.assertFalse(self.hill.moves)

    def lower_drop(self, damage):
        # The second cut exposes a diamond below the player. Verify a brief
        # airborne sample is allowed, but taking damage in that sample stops.
        ore = (0,63,2)
        self.hill.blocks[ore] = "diamond_ore"
        airborne = False

        def observe(kind, view):
            if airborne:
                view["grounded"] = False
                if damage:
                    view["signals"]["health"] -= 1
            if ore in self.hill.broken:
                if self.hill.z == 2:
                    view["items"][2], view["counts"][2] = "diamond", 1
                else:
                    view["drops"] = [dict(entity=5, id="diamond", x=.5, y=63., z=2.5)]
            elif self.hill.target == ore:
                view["ores"] = [dict(id="diamond_ore", x=0, y=63, z=2, aim=63.9999)]
        self.change = observe

        def move(session, bridge, sample, start, segment):
            nonlocal airborne
            if segment.kind == "drop":
                airborne = True
                sample()
                airborne = False
            return self.hill.move(session, bridge, sample, start, segment)
        self.move.side_effect = move
        diamonds.run(self.session, self.hill)

    def test_damage_during_pickup_drop_stops_mid_crossing(self):
        with self.assertRaisesRegex(Fault, "health"):
            self.lower_drop(True)
        self.assertFalse(self.hill.moves)
        self.session.report.assert_not_called()

    def test_normal_airborne_tick_allows_pickup(self):
        self.lower_drop(False)
        self.assertEqual(self.hill.moves, ["drop","walk"])
        self.session.report.assert_called_once()

    def test_off_route_after_rearm_keeps_exit_and_reports_nearest_step(self):
        mining.mine(self.session, self.hill)
        record = next(mining._MINES.iterdir())
        saved = record.read_bytes()
        actions = self.hill.broken.copy(), self.hill.moves.copy()
        self.hill.z += 1
        for restart in (False, True):
            if restart:
                self.session.memory = SimpleNamespace()
                self.hill.world += 1
            for action in (mining.mine, mining.surface, diamonds.run):
                with self.subTest(restart=restart, action=action.__name__):
                    with self.assertRaisesRegex(Fault, "X 0 Y 62 Z 4"):
                        action(self.session, self.hill)
                    self.assertEqual(record.read_bytes(), saved)
                    self.assertEqual((self.hill.broken,self.hill.moves), actions)
        self.hill.z -= 1
        mining.surface(self.session, self.hill)
        self.assertEqual((self.hill.y, self.hill.z), (64,0))
        self.assertFalse(record.exists())
