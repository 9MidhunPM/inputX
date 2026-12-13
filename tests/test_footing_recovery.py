"""An occupied origin can clear while the player waits with all keys up."""
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ix import animal, harvest, home, travel
from ix.desktop import Cancelled, Fault
from tests.test_animal import FleeingMob, Herd
from tests.test_harvest import Grove, item
from tests.test_home import Walker
from tests.test_terrain import cell
from tests.test_travel import Motion


class FootingRecovery(unittest.TestCase):
    def obstruct(self, game, *, samples=3, change=None):
        """Hide the current column on the first few terrain observations."""
        blocked = []

        def observe(view):
            if isinstance(game, (Herd, FleeingMob)) and "livestock" not in view:
                return
            if len(blocked) >= samples:
                return
            self.assertFalse(game.held)
            self.assertFalse(game.events)
            blocked.append(view["tick"])
            cell(view, math.floor(view["x"]), math.floor(view["z"]), None)
            if change and len(blocked) == 2:
                change(view)

        game.disturb = observe
        return blocked

    def assert_resumed(self, game, blocked):
        self.assertEqual(len(blocked), 3)
        self.assertEqual(sorted(set(blocked)), blocked)
        self.assertEqual(game.events[0][0], "hold")
        self.assertGreater(game.events[0][1], blocked[-1])
        self.assertEqual(game.events[-1][0], "up")
        self.assertFalse(game.held)

    def test_legacy_pursuit_rechecks_same_sheep_before_walking(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=8.5)
        blocked = self.obstruct(game)
        animal.perform(game.session, game, "sheep", once=True)
        self.assert_resumed(game, blocked)
        self.assertEqual(game.hits, [42])

    def test_legacy_passive_approach_waits_for_clear_origin(self):
        game = Herd()
        blocked = self.obstruct(game)
        animal.approach(game.session, game, "cow", True)
        self.assert_resumed(game, blocked)
        game.interact_animal.assert_not_called()
        game.session.report.assert_called_once_with("Stopped near the cow")

    def test_log_pickup_still_checks_inventory_after_blocked_start(self):
        game = Grove()
        game.drops = [item(3)]
        blocked = self.obstruct(game)
        self.assertEqual(harvest.pickup(game.session, game), 3)
        self.assert_resumed(game, blocked)

    def tree(self, game):
        target = dict(id="oak_log", x=0, y=64, z=9, aim=66., height=5)
        return travel.approach(game.session, game, target, "tree", 3.25)

    def test_tree_waits_for_clear_origin(self):
        game = Motion()
        blocked = self.obstruct(game)
        final = self.tree(game)
        self.assert_resumed(game, blocked)
        self.assertLessEqual(abs(final["z"]-9.5), 3.25)

    def test_mid_stride_blockage_releases_before_waiting_and_replanning(self):
        game = Motion()
        blocked = []

        def obstruct_stride(view):
            if not blocked and not game.held:
                return
            if len(blocked) < 6:
                if blocked:
                    self.assertFalse(game.held)
                blocked.append(view["tick"])
                cell(view, math.floor(view["x"]), math.floor(view["z"]), None)

        game.disturb = obstruct_stride
        final = self.tree(game)
        self.assertEqual(len(blocked), 6)
        self.assertEqual(game.events[1], ("up", blocked[0]))
        self.assertGreater(game.events[2][1], blocked[-1])
        self.assertFalse(game.held)
        self.assertLessEqual(abs(final["z"]-9.5), 3.25)

    def test_home_waits_without_changing_the_saved_marker(self):
        game = Walker()
        with tempfile.TemporaryDirectory() as temp, patch.object(home, "HOMES", Path(temp)):
            game.mark()
            game.z = 7.5
            blocked = self.obstruct(game)
            game.go_home()
        self.assert_resumed(game, blocked)
        self.assertLess(abs(game.z-.5), .35)
        game.session.report.assert_called_once_with("You're home")

    def test_permanent_obstruction_stops_without_input(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=8.5)
        blocked = self.obstruct(game, samples=100)
        with self.assertRaises(Fault):
            animal.perform(game.session, game, "sheep")
        self.assertGreater(len(blocked), 2)
        self.assertLess(len(blocked), 40)
        self.assertFalse(game.events or game.hits)
        game.session.report.assert_not_called()

    def test_stop_during_wait_is_immediate(self):
        game = Motion()
        blocked = self.obstruct(game)

        def stop(*args):
            if len(blocked) >= 2:
                raise Cancelled("stop")
            game.check(*args)

        game.session.check.side_effect = stop
        with self.assertRaises(Cancelled):
            self.tree(game)
        self.assertEqual(len(blocked), 2)
        self.assertFalse(game.events)

    def test_tree_replacement_during_wait_invalidates_the_route(self):
        game = Motion()
        blocked = self.obstruct(game, change=lambda v: v["focus"].update(id="birch_log"))
        with self.assertRaisesRegex(Fault, "tree"):
            self.tree(game)
        self.assertEqual(len(blocked), 2)
        self.assertFalse(game.events)

    def test_legacy_pursuit_checks_for_recycled_entity_during_wait(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=8.5)
        # The second map starts planning. Replace the sheep in the next one.
        blocked = self.obstruct(game, change=lambda _: game.target.update(stamp=95))
        with self.assertRaisesRegex(Fault, "sheep changed"):
            animal.perform(game.session, game, "sheep")
        self.assertEqual(len(blocked), 3)
        self.assertFalse(game.events or game.hits)

    def test_stale_sample_during_passive_wait_stops_the_command(self):
        game = Herd()
        blocked = self.obstruct(game, change=lambda v: v.update(tick=v["tick"]-1))
        with self.assertRaisesRegex(Fault, "expired"):
            animal.approach(game.session, game, "cow", True)
        self.assertEqual(len(blocked), 2)
        self.assertFalse(game.events)
        game.interact_animal.assert_not_called()
