"""Offline regressions for moving Minecraft livestock and off-screen detours."""
import math
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import __main__ as app
from ix.animal import _next_step, approach, perform, voice_snapshot
from ix.desktop import Fault
from ix.routes import Memory
from ix.terrain import validate
from tests.test_animal import FleeingMob, Herd, mob, observed, view
from tests.test_terrain import cell, scene
from tests.test_travel import Motion


class AnimalRequests(unittest.TestCase):
    """Run the same command dispatch as speech and the floating bar."""
    def setUp(self):
        game = self.game = FleeingMob()
        game.target.update(id="sheep", eligible=True)
        game.supports_survival = True
        game.track_animal = Mock(return_value={"locked": True})
        game.session.memory = Memory()
        game.session.inventory_open = game.session.table_open = False
        game.session.natural_request = game.session.verify_destination = False
        game.session.overlay = None
        self.enterContext(patch.object(app.Profile, "read", return_value=game.session.profile))
        read = game.read
        game.read = lambda query="state": Motion.read(game, query) if query == "state" else read(query)

    def request(self, text):
        args = SimpleNamespace(vision=False, evidence=False)
        self.assertTrue(app.act(self.game.session, text, None, args))

    def test_kill_that_sheep_locks_the_first_crosshair_before_it_moves(self):
        game = self.game
        other = mob(id="sheep", entity=77, stamp=105, eligible=True)

        def observe(frame):
            frame.update(animalTrackingVersion=1, visibleLivestock=[other])
            if game.track_animal.called:
                frame["pinnedAnimal"] = game.target.copy()
                if game.connection.tick < 7:
                    frame.update(entityHit=True, animal=other, ready=True)

        game.disturb = observe
        self.request("kill that sheep")
        game.track_animal.assert_called_once_with(42, 94)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)
        game.session.report.assert_called_once_with("The selected sheep is down")

    def test_follow_up_uses_remembered_position_only_to_look_for_same_identity(self):
        game = self.game
        game.target.update(z=6.5)
        other = mob(id="sheep", entity=77, stamp=105, eligible=True, z=3.)

        def observe(frame):
            visible = [other] if game.yaw > 80 else [game.target.copy()]
            frame.update(animalTrackingVersion=1, visibleLivestock=visible)
            if game.track_animal.called:
                frame["pinnedAnimal"] = game.target.copy()

        game.disturb = observe
        self.request("find the nearest sheep")
        game.yaw = 105
        game.session.animal_aim = None  # Next command can use only the saved reference.
        self.request("attack it")
        self.assertEqual(game.face.call_args_list[0].args, (.5, 64.5, 6.5))
        game.track_animal.assert_called_once_with(42, 94)
        self.assertEqual(game.hits, [42])
        self.assertFalse(game.held)

    def test_spoken_target_exits_during_speech_and_another_sheep_replaces_it(self):
        game = self.game
        game.supports_animal_tracking = True
        game.target.update(z=6.5)
        game.connection.request = Mock(return_value=view(1, world=game.connection.world,
            eye=65.62, visibleLivestock=[game.target.copy()]))
        voice_snapshot(game.session)
        game.connection.request.assert_called_once_with("livestock")
        other = mob(id="sheep", entity=77, stamp=105, eligible=True)
        game.yaw = -93.

        def observe(frame):
            frame.update(animalTrackingVersion=1)
            if not game.face.called:
                frame.update(entityHit=True, animal=other, ready=True, visibleLivestock=[other])
            else:
                frame["visibleLivestock"] = [game.target.copy()]
            if game.track_animal.called:
                frame["pinnedAnimal"] = game.target.copy()

        game.disturb = observe
        self.request("could you please kill that sheep")
        game.track_animal.assert_called_once_with(42, 94)
        self.assertIsNone(game.session.voice_animals)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)

    def test_expired_voice_subject_cannot_be_replaced(self):
        game = self.game
        game.session.voice_animals = (game.connection.world, -30, {"sheep": ((44, 77, "sheep"), (1.,64.,3.))})
        with self.assertRaisesRegex(Fault, "expired"):
            self.request("kill that sheep")
        self.assertIsNone(game.session.voice_animals)
        self.assertFalse(game.hits)
        self.assertFalse(game.face.called)
        game.track_animal.assert_not_called()


class AnimalRoutes(unittest.TestCase):
    def test_species_selection_filters_other_animals_and_obeys_nearest(self):
        for selector, expected in (("", 71), ("nearest", 42)):
            game = FleeingMob()
            game.target.update(id="sheep", eligible=True, z=5.)
            other = mob(id="sheep", entity=71, eligible=True, z=9., pointed=True)
            def observe(frame):
                frame.update(animalTrackingVersion=1, visibleLivestock=[
                    mob(id="cow", eligible=True), other, game.target,
                    mob(id="sheep", eligible=False, entity=77)])
            game.disturb = observe
            game.track_animal = Mock(return_value={"locked": False})
            with self.assertRaisesRegex(Fault, "select"):
                perform(game.session, game, "sheep", selector)
            game.track_animal.assert_called_once_with(expected, 94)
            self.assertFalse(game.hits)
            self.assertFalse(game.events)

    def test_single_hit_waits_for_damage_and_does_not_continue_pursuit(self):
        game = FleeingMob()
        game.target.update(id="sheep")
        game.others = [mob(entity=17, id="cow")]
        perform(game.session, game, "sheep", once=True)
        self.assertEqual(game.hits, [42])
        self.assertGreater(game.target["health"], 0)
        game.session.report.assert_called_once_with("Hit the selected sheep once")
        self.assertFalse(game.held)

    def test_failed_pin_never_downgrades_to_a_matching_crosshair(self):
        game = FleeingMob()
        game.target.update(id="sheep", eligible=True)
        game.track_animal = Mock(return_value={"locked": True})
        game.disturb = lambda v: v.update(animalTrackingVersion=1, visibleLivestock=[game.target])
        with self.assertRaisesRegex(Fault, "lost sight"):
            perform(game.session, game, "sheep")
        self.assertFalse(game.hits)
        self.assertFalse(game.events)

    def test_follow_up_cannot_select_a_new_sheep_or_an_ineligible_one(self):
        for previous in (None, ("sheep", (11, 94, "sheep"))):
            game = FleeingMob()
            game.target.update(id="sheep", eligible=bool(previous))
            game.session.plan_target = previous
            game.track_animal = Mock()
            game.disturb = lambda v: v.update(animalTrackingVersion=1, visibleLivestock=[game.target])
            with self.assertRaises(Fault):
                perform(game.session, game, "sheep")
            game.track_animal.assert_not_called()
            self.assertFalse(game.hits)

    def test_occupied_four_tile_footprint_can_be_approached_from_the_side(self):
        sheep = mob(id="sheep", x=.95, z=5.)
        frame = scene()
        # A short fence directly in front and a sheep straddling four tiles.
        for z in (1, 2, 3):
            cell(frame, 0, z, None)
        for x in (0, 1):
            for z in (4, 5):
                cell(frame, x, z, None)
        for _ in range(8):
            step = _next_step(frame, sheep, can_route=True)
            if step is None:
                break
            self.assertTrue(validate(frame, frame, step))
            frame.update(x=step.x, y=step.y, z=step.z, tick=frame["tick"]+1)
        self.assertLessEqual(math.hypot(frame["x"] - sheep["x"], frame["z"] - sheep["z"]), 2.5)

    def test_late_reappearance_does_not_restart_expired_pursuit(self):
        for missing in (80, 81):
            with self.subTest(missing=missing):
                session = Mock(step_label="")
                bridge = Mock(supports_livestock=True)
                bridge.interact_animal.return_value = {"sent": True}
                # Last confirmed sighting at tick 4. Reacquire directly
                # under the crosshair after the stationary camera search.
                absent = dict(entityHit=False, animal=None, trackedAnimal=None, yaw=0.)
                bridge.read.side_effect = [
                    view(1), view(2), observed(4, entityHit=False, animal=None),
                    view(5, **absent), view(6, **absent, livestock=[]),
                    observed(4 + missing), observed(5 + missing, 0),
                ]
                if missing > 80:
                    with self.assertRaises(Fault):
                        perform(session, bridge)
                    bridge.interact_animal.assert_called_once_with(42)
                    session.report.assert_not_called()
                else:
                    perform(session, bridge)
                    self.assertEqual(bridge.interact_animal.call_count, 2)
                    session.report.assert_called_once()
                bridge.rotate.assert_called_once()

    def test_pursuit_follows_same_sheep_beyond_nearby_list_and_outside_frame(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=24.5)
        game.track_animal = Mock(return_value={"locked": True})
        offscreen = []

        def observe(frame):
            frame.update(animalTrackingVersion=1, renderDistance=96)
            sheep = dict(game.target, eligible=not game.target["dead"])
            if game.track_animal.called:
                frame["pinnedAnimal"] = sheep
            if "livestock" not in frame:
                return
            frame["visibleLivestock"] = [] if sheep["dead"] else [sheep]
            if game.track_animal.called and math.hypot(sheep["x"]-game.x, sheep["z"]-game.z) > 3:
                # The player faces away during a detour. A closer
                # sheep enters the frame while the selected one leaves.
                other = mob(id="sheep", entity=17, stamp=55, eligible=True, z=game.z+4)
                frame.update(visibleLivestock=[other], livestock=[other])
                if game.held:
                    offscreen.append(frame["tick"])

        game.disturb = observe
        perform(game.session, game, "sheep")
        game.track_animal.assert_called_once_with(42, 94)
        self.assertTrue(offscreen)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)
        game.session.report.assert_called_once()

    def test_reused_offscreen_entity_id_releases_forward_without_interacting(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=9.5, eligible=True)
        game.track_animal = Mock(return_value={"locked": True})

        def replacement(frame):
            frame.update(animalTrackingVersion=1, renderDistance=96)
            if game.track_animal.called:
                frame["pinnedAnimal"] = game.target.copy()
            if "livestock" not in frame:
                return
            frame["visibleLivestock"] = [game.target.copy()]
            if game.held:
                frame.update(visibleLivestock=[], livestock=[])
                frame["pinnedAnimal"]["stamp"] += 1

        game.disturb = replacement
        with self.assertRaises(Fault):
            perform(game.session, game, "sheep")
        self.assertEqual([op for op, _ in game.events], ["hold", "up"])
        self.assertFalse(game.held)
        self.assertFalse(game.hits)
        game.session.report.assert_not_called()

    def test_passive_detour_uses_the_pin_and_requires_a_final_crosshair_hit(self):
        game = Herd()
        game.track_animal = Mock(return_value={"locked": True})
        game.target.update(id="sheep", z=9.5)
        offscreen = []

        def observe(frame):
            frame.update(animalTrackingVersion=1, renderDistance=96)
            if "livestock" not in frame:
                return
            hit = game.face.called and abs(game.z-9.5) <= 2.6
            sheep = dict(game.target, hit=hit)
            frame.update(visibleLivestock=[sheep], livestock=[])
            if game.track_animal.called:
                frame["pinnedAnimal"] = sheep
                if game.held:
                    offscreen.append(frame["tick"])
                    frame["visibleLivestock"] = []

        game.disturb = observe
        approach(game.session, game, "sheep", True)
        game.track_animal.assert_called_once_with(42, 94)
        self.assertTrue(offscreen)
        self.assertLessEqual(abs(game.z-9.5), 2.6)
        self.assertFalse(game.held)
        game.interact_animal.assert_not_called()
        game.session.report.assert_called_once_with("Stopped near the sheep")
