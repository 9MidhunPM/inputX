"""Replay a saved detour with a dead end and a usable earlier fork."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from ix import mining
from ix.desktop import Cancelled, Fault
from tests.test_dig_route import EAST, NORTH, SOUTH, WEST, Rock


class ForkRecovery(TestCase):
    fork = (-2, 59, 12)
    end = (-2, 59, 14)

    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(mining, "_MINES", directory))
        self.file = directory / (Rock.save + "-overworld.json")
        self.original = json.dumps(dict(v=3, start=[0, 64, 0], heading=SOUTH,
                                        legs="SSSSSwss", tunnel=0))
        self.file.write_text(self.original)
        self.session = Mock(memory=SimpleNamespace())
        self.rock = Rock(5)
        self.rock.clear(-1, 59, 10)
        for z in range(10, 15):
            self.rock.clear(-2, 59, z)
        self.rock.clear(-1, 59, 12, height=3)  # Room to jump back up from the west.
        self.rock.pos = self.end
        # At the fork the abandoned branch still looks like a valid straight cut.
        self.rock.options = lambda: (SOUTH, NORTH, WEST) if self.rock.pos == self.fork else (NORTH,)
        self.move = self.enterContext(patch.object(mining, "_move", side_effect=self.rock.move))

    def advance(self):
        state, = mining.travel(self.session, self.rock, limit=1)
        return state

    def verify_exit_after_restart(self):
        before = self.rock.broken.copy()
        self.session.memory = SimpleNamespace()
        self.rock.world += 1
        mining.surface(self.session, self.rock)
        self.assertEqual(self.rock.pos, (0, 64, 0))
        self.assertEqual(self.rock.broken, before)
        self.assertFalse(self.file.exists())

    def test_retrace_one_pair_then_descend_without_cutting_the_abandoned_floor(self):
        state = self.advance()
        self.assertEqual(state["y"], 58)
        self.assertEqual(self.rock.pos, (-4, 58, 12))
        self.assertEqual(self.rock.moves, ["walk", "walk", "drop", "walk"])
        self.assertTrue(self.rock.broken)
        self.assertTrue(all(x < -2 and z == 12 for x, _, z in self.rock.broken))
        self.assertEqual(json.loads(self.file.read_text())["legs"], "SSSSSwsW")
        self.verify_exit_after_restart()

    def test_stop_before_first_reverse_step_keeps_the_exit(self):
        self.move.side_effect = Cancelled("manual input")
        with self.assertRaises(Cancelled):
            self.advance()
        self.move.assert_called_once()
        self.assertEqual(self.rock.pos, self.end)
        self.assertFalse(self.rock.broken)
        self.assertEqual(self.file.read_text(), self.original)
        self.move.side_effect = self.rock.move
        self.verify_exit_after_restart()

    def test_second_dead_end_rechecks_earlier_junction_and_finds_stairs(self):
        # First side passage ends against the old way out. The only path
        # down starts three flat pairs back at the original landing.
        def choices():
            if self.rock.pos == self.fork:
                return (SOUTH, NORTH, WEST)
            if self.rock.pos == (0, 59, 10):
                return (WEST, NORTH, SOUTH)
            if self.rock.pos in ((-4, 59, 12), (-2, 59, 10)):
                return (EAST,)
            return (NORTH,)
        self.rock.options = choices
        self.rock.air.add((-4,57,12))  # The first fork only supports level travel.
        self.advance()
        self.assertEqual(self.rock.pos, (0, 58, 12))
        self.assertEqual(self.rock.moves, ["walk"]*10 + ["drop", "walk"])
        self.assertNotIn((-4,58,12), self.rock.broken)
        self.verify_exit_after_restart()

    def test_stale_fork_sample_cannot_truncate_the_saved_exit(self):
        def stale(view):
            if self.rock.pos == self.fork and "quarry" in view:
                view["tick"] -= 1
        self.rock.change = stale
        with self.assertRaisesRegex(Fault, "out of date"):
            self.advance()
        self.assertEqual(self.rock.moves, ["walk", "walk"])
        self.assertFalse(self.rock.broken)
        self.assertEqual(self.file.read_text(), self.original)

    def test_missing_tunnel_observation_never_starts_backtracking(self):
        self.rock.change = lambda view: view.pop("tunnel", None)
        with self.assertRaises(Fault):
            self.advance()
        self.assertFalse(self.rock.moves)
        self.assertFalse(self.rock.broken)
        self.assertEqual(self.file.read_text(), self.original)

    def test_lost_observation_at_fork_keeps_original_exit(self):
        def lose_observation(view):
            if self.rock.pos == self.fork and "quarry" in view:
                raise Fault("lost observation")

        self.rock.change = lose_observation
        with self.assertRaisesRegex(Fault, "lost observation"):
            self.advance()
        self.assertEqual(self.rock.moves, ["walk", "walk"])
        self.assertFalse(self.rock.broken)
        self.assertEqual(self.file.read_text(), self.original)
        self.rock.change = lambda view: None
        self.verify_exit_after_restart()

    def test_failed_replacement_preserves_original_exit_at_fork(self):
        with patch("ix.mining.os.replace", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(Fault, "save"):
                self.advance()
        self.assertEqual(self.rock.pos, self.fork)
        self.assertEqual(self.rock.moves, ["walk", "walk"])
        self.assertFalse(self.rock.broken)
        self.assertEqual(self.file.read_text(), self.original)
        self.assertEqual(self.session.memory.mine.path[-1], self.end)
        self.verify_exit_after_restart()
