"""Offline checks of the single-player mob interaction loop."""
import math
import unittest
from unittest.mock import Mock, call, patch

from ix.animal import approach, perform
from ix.desktop import Cancelled, Fault
from tests.test_terrain import scene, cell
from tests.test_travel import Motion


def mob(**changes):
    return dict(dict(id="pig",entity=42,stamp=94,health=10,dead=False,x=.5,y=64.5,z=2.5),
                **changes)


def view(tick, **changes):
    return dict(dict(world=7,tick=tick,selected=0,items=["air"]*36,grounded=True,
                     flying=False,x=.5,y=64.,z=.5,entityHit=True,animalMode=True,animal=mob(),
                     ready=True,signals={}),**changes)


def observed(tick, health=4, **changes):
    subject = mob(health=health,dead=health==0)
    return view(tick, **dict(dict(trackedAnimal=subject, animal=subject),**changes))


class AnimalInteraction(unittest.TestCase):
    def setUp(self):
        self.session, self.bridge = Mock(step_label=""), Mock()
        self.send = self.bridge.interact_animal
        self.send.return_value = {"sent":True}

    def run_views(self,*views):
        self.bridge.read.side_effect = views
        perform(self.session,self.bridge)

    def test_no_initial_target_never_selects_a_tracked_animal(self):
        for candidate in (None,mob(id="wolf"),mob(id="player"),mob(stamp=True),mob(entity=2.5)):
            with self.subTest(candidate=candidate), self.assertRaises(Fault):
                self.run_views(view(1,animal=candidate,trackedAnimal=mob()))
        self.send.assert_not_called()

    def test_wrong_mode_changed_world_hazard_or_target_change_before_start(self):
        for second in (view(2,animalMode=False),view(2,entityHit=False),view(1), view(2,world=8),
                       view(2,signals={"inLava":True}),view(2,animal=mob(entity=43)),
                       view(2,animal=mob(stamp=13)),view(2,selected=1),view(2,animal=None)):
            with self.subTest(second=second), self.assertRaises(Fault):
                self.run_views(view(1),second)
        self.session.step_label = "1/2 "
        with self.assertRaises(Fault):
            self.run_views(view(1))
        self.send.assert_not_called()

    def test_fresh_crosshair_and_health_required_each_time(self):
        self.run_views(view(1),view(2,ready=False),view(3),observed(4,10),observed(5,ready=False),
                       observed(12),observed(14,0,animal=None))
        self.assertEqual(self.send.call_args_list,[call(42),call(42)])
        self.session.report.assert_called_once()

    def test_no_retry_on_declined_input(self):
        self.send.return_value = {"sent":False}
        with self.assertRaises(Fault):
            self.run_views(view(1),view(2))
        self.send.assert_called_once_with(42)

    def test_refuses_replacement_after_action_and_never_claims_disappearance(self):
        for later in (observed(7,animal=mob(entity=44)),observed(4,trackedAnimal=None),
                      observed(7,trackedAnimal=mob(stamp=95)),observed(5,animal=None),
                      observed(8,trackedAnimal=mob(health=4,dead=True)),observed(13,10)):
            self.send.reset_mock()
            with self.subTest(later=later),self.assertRaises(Fault):
                self.run_views(view(1),view(2),later)
            self.send.assert_called_once()
        self.session.report.assert_not_called()

    def test_stop_between_observation_and_action(self):
        self.session.check.side_effect = [None,None,Cancelled("Stopped")]
        with self.assertRaises(Cancelled):
            self.run_views(view(1),view(2))
        self.send.assert_not_called()

    def test_aim_correction_needs_current_hit(self):
        target = mob(x=1.,health=4)
        lost = observed(5,entityHit=False,animal=None,trackedAnimal=target)
        self.run_views(view(1),view(2),lost,observed(10),observed(12,0))
        self.bridge.face.assert_called_once_with(1.,64.5,2.5)
        self.assertEqual(self.send.call_args_list,[call(42),call(42)])

    def test_only_follow_the_same_mob_on_clear_ground(self):
        target = mob(z=4.5,health=4)
        lost = observed(5,entityHit=False,animal=None,trackedAnimal=target)
        floor = dict(scene(),**dict(lost,tick=6))
        with patch("ix.animal._move") as move:
            self.run_views(view(1),view(2),lost,floor,observed(19),observed(20,0))
            self.assertEqual(move.call_args.args[-1].kind,"walk")
            self.assertEqual(self.send.call_args_list,[call(42),call(42)])
            move.reset_mock()
            cell(floor,0,1,None)
            with self.assertRaisesRegex(Fault, "No clear short approach"):
                self.run_views(view(1),view(2),lost,floor)
            move.assert_not_called()

    def test_follow_limit_explains_why_we_stop_even_on_open_ground(self):
        samples = [view(1), view(2)]
        for i in range(3):
            lost = observed(3+2*i, entityHit=False, animal=None,
                            trackedAnimal=mob(z=5.5,health=4))
            samples.extend([lost, dict(scene(), **dict(lost,tick=4+2*i))])
        with patch("ix.animal._move") as move:
            with self.assertRaisesRegex(Fault, "pig ran too far.*7 blocks"):
                self.run_views(*samples)
            self.assertEqual(move.call_count, 2)
        self.send.assert_called_once_with(42)
        self.session.report.assert_not_called()


class Herd(Motion):
    """Exercise the real planner and key renewals with a sliding local map."""
    def __init__(self):
        super().__init__()
        self.target = mob(id="cow",z=9.5)
        self.others = [mob(entity=70)]
        self.face.side_effect = self.aim
        self.interact_animal = Mock(side_effect=AssertionError("Unexpected interaction"))
        self.queries = []

    def aim(self,x,y,z):
        self.rotate(math.degrees(math.atan2(self.x-x,z-self.z)),
                    math.degrees(math.atan2(65.62-y,math.hypot(self.x-x,self.z-z))))

    def read(self,query):
        assert query in ("animal","livestock")
        self.queries.append(query)
        current = super().read(query)
        if query == "livestock":
            current["livestock"] = [*self.others,self.target.copy()]
            cell(current,0,9,None)
        else:
            close = math.hypot(self.x-self.target["x"], self.z-self.target["z"]) <= 3
            current.update(entityHit=close,animalMode=True,animal=self.target.copy() if close else None)
        self.disturb(current)
        return current


class Guidance(unittest.TestCase):
    def setUp(self):
        self.b = Herd()

    def tearDown(self):
        self.b.interact_animal.assert_not_called()
        self.assertFalse(self.b.held)

    def test_look_only_filters_by_species_and_never_moves(self):
        approach(self.b.session,self.b,"cow",False)
        self.b.face.assert_called_once_with(.5,64.5,9.5)
        self.assertFalse(self.b.events)
        self.assertEqual(self.b.queries,["livestock","livestock"])

    def test_unavailable_or_ambiguous_animals_do_not_move_camera(self):
        self.b.others.append(mob(id="cow",entity=77,stamp=18,x=.6,z=9.5))
        for species in ("wolf","chicken","cow"):
            with self.subTest(species=species), self.assertRaises(Fault):
                approach(self.b.session,self.b,species,True)
        self.b.face.assert_not_called()
        self.assertFalse(self.b.events)

    def test_approach_over_multiple_segments_verifies_real_crosshair(self):
        approach(self.b.session,self.b,"cow",True)
        self.assertEqual(self.b.queries[-1],"animal")
        self.assertLessEqual(abs(self.b.z-9.5),2.6)
        self.assertGreaterEqual(sum(op=="hold" for op,_ in self.b.events),2)
        self.b.session.report.assert_called_once()

    def test_replans_when_the_same_animal_walks_away_during_aim(self):
        self.b.target["z"] = 2.5
        def walk_away(x,y,z):
            self.b.aim(x,y,z)
            self.b.target["z"] = 6.5
        self.b.face.side_effect = walk_away
        approach(self.b.session,self.b,"cow",True)
        self.assertGreater(self.b.z,3.9)
        self.assertEqual(self.b.queries[-1],"animal")

    def test_corrects_for_observed_lateral_motion_during_camera_turn(self):
        self.b.target["z"] = 2.5
        def moving(x,y,z):
            self.b.aim(x,y,z)
            self.b.connection.tick += 4
            self.b.target["x"] += .25
        self.b.face.side_effect = moving
        approach(self.b.session,self.b,"cow",True)
        self.assertEqual(self.b.face.call_count,2)
        self.assertAlmostEqual(self.b.face.call_args.args[0],self.b.target["x"])
        self.assertEqual(self.b.queries[-1],"animal")

    def test_reused_entity_id_or_stale_sample_mid_walk_releases_immediately(self):
        for change in ({"livestock":[dict(self.b.target,stamp=42)]},{"tick":2},
                       {"world":11},{"livestock":[]},{"signals":{"onFire":True}}):
            self.b = Herd()
            def interrupt(v):
                if self.b.held:
                    v.update(change)
            self.b.disturb = interrupt
            with self.subTest(change=change), self.assertRaises(Fault):
                approach(self.b.session,self.b,"cow",True)
            self.assertFalse(self.b.held)
            self.assertEqual([op for op,_ in self.b.events],["hold","up"])
            self.b.session.report.assert_not_called()

    def test_wrong_crosshair_on_arrival_is_never_a_success(self):
        def replace(v):
            if "animal" in v:
                v["animal"]["entity"] = 100
        self.b.disturb = replace
        with self.assertRaisesRegex(Fault, "within reach"):
            approach(self.b.session,self.b,"cow",True)
        self.b.session.report.assert_not_called()

    def test_previous_look_does_not_transfer_to_another_cow(self):
        approach(self.b.session,self.b,"cow",False)
        self.b.target["stamp"] += 1
        with self.assertRaisesRegex(Fault, "lost sight"):
            approach(self.b.session,self.b,"cow",True)
        self.assertFalse(self.b.events)
