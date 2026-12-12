"""Offline recovery across failed saves, stops and new client sessions."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix.desktop import Cancelled, Fault
from ix.mining import mine, surface
from tests.test_mining import Hill


class MineRecovery(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("ix.mining._MINES", self.directory))
        self.hill = Hill()
        self.session = Mock(memory=SimpleNamespace())
        self.move = self.enterContext(patch("ix.mining._move", side_effect=self.hill.move))
        self.save = "a" * 64
        self.record = self.directory / (self.save + "-overworld.json")
        self.hill.disturb = lambda query, view: view.update(save=self.save)

    def test_empty_identity_refuses_before_cutting(self):
        self.save = ""
        with self.assertRaises(Fault):
            mine(self.session, self.hill)
        self.assertFalse(self.hill.broken)
        self.assertFalse(self.hill.moves)
        self.assertFalse(list(self.directory.iterdir()))

    def test_current_companion_cannot_omit_identity_or_change_it_mid_dig(self):
        self.hill.disturb = lambda query, view: view.update(survivalVersion=1)
        with self.assertRaises(Fault):
            mine(self.session, self.hill)
        self.assertFalse(self.hill.broken)

        def swap(query, view):
            view["save"] = "b" * 64 if self.hill.broken and query == "terrain" else self.save

        self.hill.disturb = swap
        with self.assertRaisesRegex(Fault, "world changed"):
            mine(self.session, self.hill)
        self.assertFalse(self.hill.moves)
        self.assertEqual(list(self.directory.iterdir()), [self.record])
        self.assertEqual(json.loads(self.record.read_text())[-1], 0)

    def test_fixture_without_save_stays_in_memory(self):
        self.hill.disturb = lambda query, view: None
        mine(self.session, self.hill)
        self.assertTrue(self.hill.broken)
        self.assertFalse(list(self.directory.iterdir()))
        surface(self.session, self.hill)
        self.assertEqual((self.hill.y, self.hill.z), (64, 0))

    def test_failed_landing_write_keeps_only_the_committed_entrance(self):
        replace = os.replace

        def fail_after_entrance(source, destination):
            if self.record.exists():
                raise OSError("out of space")
            replace(source, destination)

        with patch("ix.mining.os.replace", side_effect=fail_after_entrance) as write:
            with self.assertRaises(Fault):
                mine(self.session, self.hill)
        self.assertEqual(write.call_count, 2)
        self.assertFalse(self.hill.moves)
        self.assertEqual(self.session.memory.mine.path, [(0, 64, 0)])
        self.assertEqual(list(self.directory.iterdir()), [self.record])
        self.assertEqual(json.loads(self.record.read_text()), [0, 64, 0, 0, 1, 0])

    def interrupt_before_drop(self):
        self.move.side_effect = Cancelled("Stopped")
        with self.assertRaises(Cancelled):
            mine(self.session, self.hill)
        self.assertEqual(self.hill.broken, [(0, 63, 1), (0, 63, 2)])
        self.assertFalse(self.hill.moves)
        self.assertEqual(json.loads(self.record.read_text()), [0, 64, 0, 0, 1, 1])
        self.assertEqual(self.session.memory.mine.path[-3], (0, 64, 0))
        self.hill.world += 1
        self.session = Mock(memory=SimpleNamespace())
        self.move.side_effect = self.hill.move

    def test_explicit_retry_crosses_both_saved_tiles_before_new_cuts(self):
        self.interrupt_before_drop()
        previous = self.hill.broken.copy()
        landings = []

        def cross(*args):
            view = self.hill.move(*args)
            landings.append((self.hill.y, self.hill.z, self.hill.broken.copy()))
            return view

        self.move.side_effect = cross
        mine(self.session, self.hill)
        self.assertEqual(landings[:2], [(63, 1, previous), (63, 2, previous)])
        self.assertEqual(self.hill.moves[:2], ["drop", "walk"])
        new = self.hill.broken[len(previous):]
        self.assertTrue(new)
        self.assertTrue(all(z > 2 for _, _, z in new))
        surface(self.session, self.hill)
        self.assertEqual((self.hill.y, self.hill.z), (64, 0))
        self.assertFalse(self.record.exists())

    def test_loose_drops_on_saved_landing_can_satisfy_request_without_more_cuts(self):
        self.interrupt_before_drop()
        self.hill.drops = [1, 2]
        previous = self.hill.broken.copy()
        mine(self.session, self.hill, 2)
        self.assertEqual(self.hill.moves, ["drop", "walk"])
        self.assertEqual(self.hill.broken, previous)
        self.assertEqual(self.hill.cobble, 2)

    def test_retry_from_half_landing_rechecks_exit_before_moving_forward(self):
        self.interrupt_before_drop()
        self.hill.y, self.hill.z = 63, 1
        self.hill.blocks[0, 64, 0] = "stone"
        previous = self.hill.broken.copy()
        with self.assertRaisesRegex(Fault, "way back"):
            mine(self.session, self.hill)
        self.assertFalse(self.hill.moves)
        self.assertEqual(self.hill.broken, previous)

    def test_blocked_landing_stops_before_moving_or_redigging(self):
        self.interrupt_before_drop()
        previous = self.hill.broken.copy()
        record = self.record.read_bytes()
        for tile in previous:
            with self.subTest(tile=tile):
                # A previously cleared tile now has solid dirt at foot height.
                self.hill.air.remove(tile)
                with self.assertRaises(Fault):
                    mine(self.session, self.hill)
                self.assertFalse(self.hill.moves)
                self.assertEqual(self.hill.broken, previous)
                self.assertEqual(self.record.read_bytes(), record)
                self.hill.air.add(tile)
                self.session = Mock(memory=SimpleNamespace())
