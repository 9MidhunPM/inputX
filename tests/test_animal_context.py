"""Reproduce a moving target leaving view while another sheep stays on screen."""
import math
import unittest
from unittest.mock import Mock, patch

from ix.animal import approach, perform, voice_snapshot
from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.plans import remember_target, resolve_follow_up
from ix.routes import Memory
from ix.travel import _move
from tests.test_animal import FleeingMob, Herd, mob
from tests.test_terrain import cell
from tests.test_watch_motion import Keyboard


class RecoverSubject(unittest.TestCase):
    def test_temporary_blocker_clears_before_camera_leaves_original_bearing(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=6.5)
        crossing = []
        other = mob(id="sheep", entity=71, stamp=303)

        def observe(frame):
            angle = math.degrees(math.atan2(game.x-game.target["x"],game.target["z"]-game.z))
            blocked = (game.held and not crossing) or 0 < len(crossing) < 5
            if blocked:
                crossing.append(frame["tick"])
            if blocked or abs((angle-game.yaw+180)%360-180) > 45:
                frame.pop("trackedAnimal", None)
                if "livestock" in frame:
                    frame.update(livestock=[other], visibleLivestock=[other])
                else:
                    frame.update(entityHit=True, animal=other, ready=True)
            elif "livestock" in frame:
                frame["visibleLivestock"] = [game.target.copy()]

        game.disturb = observe
        perform(game.session, game, "sheep")
        self.assertEqual(len(crossing), 5)
        self.assertIn(("up", crossing[0]), game.events)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)

    def test_first_person_detour_keeps_the_same_subject_in_view_without_a_pin(self):
        game = Keyboard()
        game.session.check.side_effect = lambda op="poll", *args: None if op == "poll" else game.check(op,*args)
        game.face.side_effect = lambda x,y,z: game.rotate(
            math.degrees(math.atan2(game.x-x, z-game.z)), 12.)
        game.read = lambda kind: game.sample()
        keys = []

        def observe(frame):
            for z in (1,2,3):
                cell(frame, 0, z, None)
            cell(frame, 0, 8, None)
            direction = math.degrees(math.atan2(game.x-.5, 8.5-game.z))
            error = abs((direction - frame["yaw"] + 180) % 360 - 180)
            hit = math.hypot(game.x-.5, game.z-8.5) <= 2.6 and error < 2
            subject = mob(id="sheep", z=8.5, hit=hit)
            frame.update(visibleLivestock=[subject] if error < 50 else [])
            if game.held:
                keys.append(game.key)

        game.disturb = observe
        approach(game.session, game, "sheep", True)
        self.assertTrue({"j","l"}.intersection(keys))
        self.assertFalse(game.held)
        game.session.report.assert_called_once_with("Stopped near the sheep")

    def test_sheep_runs_sideways_during_speech_beyond_last_camera_angle(self):
        game = Herd()
        game.target.update(id="sheep", x=6.5, z=2.5)
        game.session.plan_target = ("sheep", (42,94,"sheep"))
        game.session.animal_aim = (.5, 64.5, 6.5)
        other = mob(id="sheep", entity=73, z=2.5)

        def observe(frame):
            error = abs((frame["yaw"] + 71.565 + 180) % 360 - 180)
            frame["visibleLivestock"] = [game.target.copy()] if error < 37 else [other]

        game.disturb = observe
        approach(game.session, game, "sheep", False)
        self.assertAlmostEqual(game.yaw, -71.565, places=2)
        self.assertFalse(game.events)
        game.interact_animal.assert_not_called()

    def test_follow_a_sheep_when_it_leaves_view_during_a_walk(self):
        for tracking in (False, True):
            with self.subTest(tracking=tracking):
                game = Herd()
                game.target.update(id="sheep")
                game.track_animal = Mock(return_value={"locked": True})
                missed = []

                def observe(frame):
                    if tracking:
                        frame.update(animalTrackingVersion=1)
                    if (game.held and not missed) or 0 < len(missed) < 3:
                        missed.append(frame["tick"])
                        frame.update(visibleLivestock=[mob(id="sheep",entity=21)],livestock=[])
                        return
                    sheep = dict(game.target, hit=game.face.called and abs(game.z-9.5) < 2.6)
                    frame["visibleLivestock"] = [sheep]
                    if tracking and game.track_animal.called:
                        frame["pinnedAnimal"] = sheep

                game.disturb = observe
                approach(game.session, game, "sheep", True)
                self.assertEqual(len(missed), 3)
                self.assertEqual(game.events[1], ("up", missed[0]))
                self.assertGreater(game.events[2][1], missed[-1])
                self.assertFalse(game.held)
                self.assertLessEqual(abs(game.z-9.5), 2.6)
                game.interact_animal.assert_not_called()

    def test_old_companion_crossing_sheep_does_not_end_original_pursuit(self):
        game = FleeingMob()
        game.target.update(id="sheep")
        other = mob(id="sheep", entity=75, stamp=205)
        crossing = []

        def observe(frame):
            if len(game.hits) == 1 and len(crossing) < 5:
                crossing.append(frame["tick"])
                frame.pop("trackedAnimal", None)
                if "livestock" in frame:
                    frame.update(livestock=[other],visibleLivestock=[other])
                else:
                    frame.update(animal=other, entityHit=True, ready=True)

        game.disturb = observe
        perform(game.session, game, "sheep")
        self.assertEqual(len(crossing), 5)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)

    def test_reopen_lost_pin_only_for_fresh_original_after_reappearance(self):
        game = FleeingMob()
        game.target.update(id="sheep", eligible=True, z=7.5)
        game.track_animal = Mock(return_value={"locked": True})
        other = mob(id="sheep", entity=22, eligible=True)
        dropped = []

        def observe(frame):
            frame.update(animalTrackingVersion=1, visibleLivestock=[game.target.copy()])
            if game.held and not dropped:
                dropped.append(frame["tick"])
            if dropped and game.track_animal.call_count < 2:
                frame.update(livestock=[other], visibleLivestock=[other])
                if frame["tick"] > dropped[0] + 3:
                    frame["visibleLivestock"].append(game.target.copy())
            elif game.track_animal.called:
                frame["pinnedAnimal"] = game.target.copy()

        game.disturb = observe
        perform(game.session, game, "sheep")
        self.assertEqual(game.events[1], ("up", dropped[0]))
        self.assertEqual([c.args for c in game.track_animal.call_args_list], [(42,94), (42,94)])
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)

    def test_remember_surviving_sheep_after_a_single_hit_for_follow_up(self):
        game = FleeingMob()
        game.session.memory = Memory()
        game.target.update(id="sheep")
        perform(game.session, game, "sheep", once=True)
        remember_target(game.session, parse("attack that sheep"))
        game.session.plan_target = None
        self.assertEqual(resolve_follow_up(game.session, "walk to it"), "walk to that sheep")
        self.assertEqual(game.session.plan_target, ("sheep", (42,94,"sheep")))
        self.assertAlmostEqual(game.session.animal_aim[2], game.target["z"])

    def test_legacy_voice_onset_keeps_original_identity(self):
        game = FleeingMob()
        game.session.inventory_open = game.session.table_open = False
        game.target.update(id="sheep")
        game.connection.request = Mock(return_value=dict(world=4, eye=65.62, x=.5, z=.5,
            visibleLivestock=[game.target.copy()]))
        voice_snapshot(game.session)
        self.assertEqual(game.session.voice_animals[2]["sheep"][0], (42,94,"sheep"))

    def test_airborne_loss_waits_for_ground_before_resuming(self):
        game = FleeingMob()
        game.target.update(id="sheep", z=7.5)
        airborne = []

        def observe(frame):
            if airborne and len(airborne) < 4:
                airborne.append(frame["tick"])
                frame.update(grounded=False, animalMode=False, livestock=[], visibleLivestock=[])
                self.assertFalse(game.held)

        def jump(session, bridge, sample, view, step, **kwargs):
            if airborne:
                self.assertEqual(len(airborne), 4)
                return _move(session, bridge, sample, view, step, **kwargs)
            airborne.append(view["tick"])
            return sample()

        game.disturb = observe
        with patch("ix.animal._move", side_effect=jump):
            perform(game.session, game, "sheep")
        self.assertEqual(len(airborne), 4)
        self.assertEqual(game.hits, [42]*5)
        self.assertFalse(game.held)

    def test_search_cancellation_or_permanent_disappearance_never_resume(self):
        for cancel in (False, True):
            game = Herd()
            game.target.update(id="sheep")
            missing = []

            def observe(frame):
                if game.held or missing:
                    missing.append(frame["tick"])
                    if cancel and len(missing) > 1:
                        raise Cancelled("Stopped")
                    frame.update(visibleLivestock=[mob(id="sheep",entity=21)], livestock=[])
                else:
                    frame["visibleLivestock"] = [game.target.copy()]

            game.disturb = observe
            with self.assertRaisesRegex(Cancelled if cancel else Fault, "Stopped" if cancel else "lost sight"):
                approach(game.session, game, "sheep", True)
            self.assertEqual([op for op, _ in game.events], ["hold", "up"])
            self.assertLessEqual(len(missing), 25)
            game.session.report.assert_not_called()
            game.interact_animal.assert_not_called()
            self.assertFalse(game.held)
