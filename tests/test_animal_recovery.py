"""Offline regressions for a sheep leaving the frame during a pursuit."""
import math
import unittest
from unittest.mock import Mock

from ix.animal import perform
from ix.desktop import Fault
from tests.test_animal import FleeingMob, mob


class SheepRecovery(unittest.TestCase):
    def pursue(self, *, tracking=False, hidden_ticks=0, replace=False):
        game = FleeingMob()
        # Start just inside the old twelve-block list, then cross that
        # boundary on the first walking tick, while Forward is still held.
        game.target.update(id="sheep", z=12.39)
        game.track_animal = Mock(return_value={"locked": True})
        lost = None
        distant = []

        def observe(frame):
            nonlocal lost
            tick = frame["tick"]
            if tracking:
                frame["animalTrackingVersion"] = 1
            if game.held and lost is None:
                lost = tick
                game.target["z"] += .35
            hidden = lost is not None and tick < lost + hidden_ticks
            sheep = game.target.copy()
            if tracking:
                sheep["eligible"] = not sheep["dead"]
            if replace and lost is not None:
                sheep["stamp"] += 1
            if hidden and tick > lost:
                self.assertFalse(game.held, "Forward stayed held without a sighting")
                self.assertFalse(game.hits)
            if tracking and game.track_animal.called and not hidden:
                frame["pinnedAnimal"] = sheep
            if "livestock" not in frame:
                return
            frame.update(renderDistance=96, livestock=[], visibleLivestock=[])
            if lost is not None:
                # A closer sheep enters the frame. It never inherits the command.
                other = mob(id="sheep", entity=17, stamp=55, x=game.x+2, z=game.z+4)
                if tracking:
                    other["eligible"] = True
                frame["livestock"].append(other)
                frame["visibleLivestock"].append(other)
            if hidden or sheep["dead"]:
                return
            frame["visibleLivestock"].append(sheep)
            if math.hypot(game.x-sheep["x"], game.z-sheep["z"]) <= 12:
                frame["livestock"].append(sheep)
            else:
                distant.append(tick)

        game.disturb = observe
        if replace:
            with self.assertRaises(Fault):
                perform(game.session, game, "sheep")
            self.assertFalse(game.hits)
            game.session.report.assert_not_called()
            self.assertFalse(any(op == "hold" and tick >= lost for op, tick in game.events))
        else:
            perform(game.session, game, "sheep")
            self.assertTrue(distant)
            self.assertEqual(game.hits, [42]*5)
            game.session.report.assert_called_once_with("The selected sheep is down")
        self.assertIsNotNone(lost)
        self.assertFalse(game.held)
        if hidden_ticks:
            self.assertIn(("up", lost), game.events)
            self.assertFalse(any(op in {"hold", "renew"} and lost <= tick < lost + hidden_ticks
                                 for op, tick in game.events))
        if tracking:
            game.track_animal.assert_called_once_with(42, 94)
        else:
            game.track_animal.assert_not_called()

    def test_legacy_rendered_sheep_outruns_nearby_list(self):
        self.pursue()

    def test_legacy_original_reappears_beyond_twelve_blocks_beside_another_sheep(self):
        self.pursue(hidden_ticks=5)

    def test_legacy_reused_id_is_never_reacquired(self):
        self.pursue(hidden_ticks=5, replace=True)

    def test_current_pin_disappears_briefly_then_returns(self):
        self.pursue(tracking=True, hidden_ticks=5)

    def test_current_pin_with_changed_stamp_cannot_restart_movement(self):
        self.pursue(tracking=True, hidden_ticks=5, replace=True)
