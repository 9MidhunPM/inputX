"""Offline checks of the single-player mob interaction loop."""
import math
import unittest
from unittest.mock import Mock, call, patch

from ix.animal import approach, find, perform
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

    def test_out_of_reach_entity_ray_needs_a_new_in_range_observation(self):
        self.bridge.supports_livestock = True
        self.send.side_effect = [{"sent": True}, {"sent": False}, {"sent": True}]
        self.run_views(view(1), view(2), observed(4, 6), observed(6, 6, entityHit=True, animal=None),
                       observed(8, 6, ready=False), observed(10, 6), observed(12, 0, animal=None))
        self.assertEqual(self.send.call_args_list, [call(42)]*3)
        self.bridge.face.assert_called_once()
        self.session.report.assert_called_once()

    def test_declined_action_never_switches_targets_or_retries_without_a_new_tick(self):
        self.bridge.supports_livestock = True
        self.send.return_value = {"sent": False}
        for later in (view(2), view(3, animal=mob(entity=97)), view(3, animal=mob(stamp=85)),
                      view(3, selected=1), view(3, world=6)):
            self.send.reset_mock()
            with self.subTest(later=later), self.assertRaises(Fault):
                self.run_views(view(1), view(2), later)
            self.send.assert_called_once_with(42)
        self.session.report.assert_not_called()

    def test_livestock_view_cannot_authorize_an_interaction(self):
        self.bridge.supports_livestock = True
        self.run_views(view(1, entityHit=False, animal=None), view(2, livestock=[mob()]),
                       view(3, entityHit=False, animal=None), view(4, livestock=[mob()]),
                       view(5), observed(7, 0))
        self.bridge.face.assert_called_once()
        self.send.assert_called_once_with(42)
        self.assertEqual(self.bridge.read.call_args_list, [
            call("animal"), call("livestock"), call("animal"),
            call("livestock"), call("animal"), call("animal")])

    def test_search_levels_pitch_and_follows_last_lateral_direction_without_walking(self):
        self.bridge.supports_livestock = True
        for side in (-1, 1):
            self.bridge.reset_mock()
            first_turn = mob(x=.5+side, health=4)
            lost = dict(entityHit=False, animal=None, trackedAnimal=None, yaw=0., pitch=45.)
            empty = dict(lost, livestock=[mob(entity=52)])
            with self.subTest(side=side), patch("ix.animal._move") as move:
                self.run_views(view(1), view(2), observed(4, entityHit=False, animal=None,
                               trackedAnimal=first_turn), view(6, **lost), view(7, **empty),
                               view(13, **lost), view(14, **empty), observed(22), observed(23, 0))
                first, second = [c.args for c in self.bridge.rotate.call_args_list]
                self.assertEqual((first[1], second[1]), (12., 12.))
                self.assertGreater(-side*first[0], 45)
                self.assertAlmostEqual(second[0]-first[0], -side*60)
                move.assert_not_called()
                self.assertEqual(self.send.call_args_list, [call(42), call(42)])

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

    def test_follow_continues_past_seven_blocks_until_confirmed_death(self):
        samples = [view(1), view(2)]
        for i in range(5):
            lost = observed(3+2*i, entityHit=False, animal=None,
                            trackedAnimal=mob(z=5.5,health=4))
            samples.extend([lost, dict(scene(), **dict(lost,tick=4+2*i))])
        samples.extend([observed(14), observed(16,0,animal=None)])
        with patch("ix.animal._move") as move:
            self.run_views(*samples)
            self.assertEqual(move.call_count, 5)
        self.assertEqual(self.send.call_args_list, [call(42), call(42)])
        self.session.report.assert_called_once()

    def test_terminal_confirmation_during_follow_is_success_even_if_item_broke(self):
        target = mob(z=5.5, health=4)
        lost = observed(4, entityHit=False, animal=None, trackedAnimal=target)
        floor = dict(scene(), **dict(lost, tick=5))
        end = dict(floor, tick=6, trackedAnimal=mob(health=0, dead=True), items=["stick"]*36)
        with patch("ix.animal._move", side_effect=lambda s,b,sample,start,step: sample()):
            self.run_views(view(1), view(2), lost, floor, end)
        self.send.assert_called_once_with(42)
        self.session.report.assert_called_once()

    def test_productive_pursuit_outlasts_old_turn_tick_and_action_limits(self):
        samples = [view(1), view(2)]
        for n in range(1, 14):
            health = 10 - n / 2
            samples.append(observed(n*30-26, health, entityHit=False, animal=None))
            samples.append(observed(n*30+2, health))
        samples.append(observed(394, 0))
        self.run_views(*samples)
        self.assertEqual(self.send.call_count, 14)
        self.assertEqual(self.bridge.face.call_count, 13)
        self.session.report.assert_called_once()

    def test_no_progress_expires_without_another_interaction(self):
        with self.assertRaisesRegex(Fault, "progress"):
            self.run_views(view(1), view(2), observed(5,ready=False), observed(246,ready=False))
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
            x, z = math.floor(self.target["x"]), math.floor(self.target["z"])
            if current["x0"] <= x < current["x0"]+21 and current["z0"] <= z < current["z0"]+21:
                cell(current,x,z,None)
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

    def test_rendered_sheep_beyond_local_map_replans_until_in_reach(self):
        self.b.target.update(id="sheep", z=44.5)
        def rendered(v):
            hit = self.b.face.called and abs(self.b.z-44.5) <= 2.6
            v.update(renderDistance=96, livestock=[],
                     visibleLivestock=[dict(self.b.target, pointed=True, hit=hit, aimY=64.8)])
        self.b.disturb = rendered
        approach(self.b.session,self.b,"sheep",True)
        self.assertEqual(set(self.b.queries), {"livestock"})
        self.assertGreater(self.b.z,41.9)
        self.b.face.assert_called_once_with(.5,64.8,44.5)
        self.b.session.report.assert_called_once_with("Stopped near the sheep")

    def test_find_nearest_reports_direction_without_camera_or_input(self):
        near = mob(id="sheep", entity=17, x=-4.5, z=5.5)
        far = mob(id="sheep", z=29.5, pointed=True)
        self.b.disturb = lambda v: v.update(visibleLivestock=[far,near])
        find(self.b.session,self.b,"sheep","nearest")
        self.b.session.waypoint.assert_called_once_with(-4.5,64.5,5.5)
        self.b.session.report.assert_called_once_with("Sheep   ·   7.2 blocks   ·   45° right")
        self.b.face.assert_not_called()
        self.assertFalse(self.b.events)
        self.assertEqual(self.b.queries,["livestock"])

    def test_face_prefers_pointed_sheep_unless_nearest_was_explicit(self):
        near = mob(id="sheep", entity=17, x=-4.5, z=5.5)
        far = mob(id="sheep", z=29.5, pointed=True, aimY=65.)
        self.b.disturb = lambda v: v.update(visibleLivestock=[far,near])
        approach(self.b.session,self.b,"sheep",False)
        self.b.face.assert_called_once_with(.5,65.,29.5)
        self.b.session.plan_target = None
        approach(self.b.session,self.b,"sheep",False,selector="nearest")
        self.b.face.assert_called_with(-4.5,64.5,5.5)
        self.assertFalse(self.b.events)

    def test_empty_visibility_wins_over_legacy_nearby_list(self):
        self.b.disturb = lambda v: v.update(visibleLivestock=[])
        with self.assertRaisesRegex(Fault, "can't see"):
            find(self.b.session,self.b,"cow")
        self.b.face.assert_not_called()
        self.assertFalse(self.b.events)

    def test_obstructed_crosshair_does_not_confirm_arrival(self):
        self.b.target.update(id="sheep", z=2.5)
        self.b.disturb = lambda v: v.update(visibleLivestock=[dict(self.b.target,hit=False)])
        with self.assertRaisesRegex(Fault,"within reach"):
            approach(self.b.session,self.b,"sheep",True)
        self.b.session.report.assert_not_called()

    def test_lost_rendered_observation_never_falls_back_while_walking(self):
        def disappear(v):
            if not self.b.held:
                v["visibleLivestock"] = [self.b.target.copy()]
        self.b.disturb = disappear
        with self.assertRaisesRegex(Fault, "Lost"):
            approach(self.b.session,self.b,"cow",True)
        self.assertEqual([op for op,_ in self.b.events],["hold","up"])
        self.b.session.report.assert_not_called()


class FleeingMob(Motion):
    """An ordinary farm mob, knockback and movement with a fresh map each tick."""
    supports_livestock = True

    def __init__(self):
        super().__init__()
        self.session.step_label = ""
        self.target = mob(z=2.5)
        self.hits = []
        self.others = []
        self.face.side_effect = self.aim
        self.vanish = False
        self.hidden = 0
        self.flee = 0
        self.last_hit = -1000

    def aim(self, x, y, z):
        self.rotate(math.degrees(math.atan2(self.x-x, z-self.z)),
                    math.degrees(math.atan2(65.62-y, math.hypot(self.x-x, self.z-z))))

    def interact_animal(self, entity):
        assert self.target["entity"] == entity and self.target["health"] > 0
        assert not self.held and self.connection.tick - self.last_hit >= 10
        self.hits.append(entity)
        self.last_hit = self.connection.tick
        self.target["health"] -= 2
        self.target["dead"] = self.target["health"] == 0
        if not self.target["dead"]:
            self.target["z"] += 1.8
            self.flee = 25
        return {"sent": True}

    def read(self, query):
        assert query in {"animal", "livestock"}
        current = super().read(query)
        if self.flee:
            self.flee -= 1
            self.target["z"] += .14
            self.target["x"] += .045 if len(self.hits) % 2 else -.045
        if self.held and self.vanish:
            self.vanish = False
            self.hidden = 4
        subject = self.target.copy()
        dx, dz = subject["x"]-self.x, subject["z"]-self.z
        distance = math.hypot(dx, dz)
        elapsed = self.connection.tick - self.last_hit
        visible = not self.hidden and distance <= 12
        if self.hidden:
            self.hidden -= 1
        current.update(selected=0, items=["air"]*36)
        if query == "livestock":
            current["livestock"] = self.others.copy()
            if visible and not subject["dead"]:
                current["livestock"].append(subject)
            if distance < 9:
                cell(current,math.floor(subject["x"]),math.floor(subject["z"]),None)
        else:
            yaw = math.degrees(math.atan2(-dx,dz))
            close = visible and not subject["dead"] and distance <= 3 and abs((yaw-self.yaw+180)%360-180)<8
            current.update(entityHit=close, animalMode=True, ready=close and elapsed >= 10,
                           animal=subject if close else None)
            if elapsed <= 120 and visible and distance <= 7:
                current["trackedAnimal"] = subject
        self.disturb(current)
        return current


class Pursuit(unittest.TestCase):
    def setUp(self):
        self.b = FleeingMob()

    def tearDown(self):
        self.assertFalse(self.b.held)
        ops = [op for op, _ in self.b.events]
        self.assertEqual(ops.count("hold"), ops.count("up"))

    def run_command(self):
        perform(self.b.session, self.b)

    def test_chases_moving_mob_and_never_switches_to_nearer_same_species(self):
        self.b.others = [mob(entity=43, stamp=305)]
        self.run_command()
        self.assertGreater(self.b.z, 17)
        self.assertEqual(self.b.hits, [42]*5)
        self.b.session.report.assert_called_once_with("The selected pig is down")

    def test_one_visible_target_can_start_outside_reach(self):
        self.b.target["z"] = 10.5
        self.run_command()
        self.assertEqual(self.b.hits, [42]*5)
        self.assertTrue(self.b.target["dead"])

    def test_multiple_initial_candidates_require_crosshair_selection(self):
        self.b.target["z"] = 7.5
        self.b.others = [mob(entity=43, stamp=305)]
        with self.assertRaisesRegex(Fault, "Aim at one"):
            self.run_command()
        self.assertFalse(self.b.hits)
        self.assertFalse(self.b.events)

    def test_detours_when_direct_approach_tile_is_blocked(self):
        self.b.target["z"] = 9.5
        def obstacle(v):
            if "livestock" in v and v["z0"] <= 7 < v["z0"]+21:
                cell(v, 0, 7, None)
        self.b.disturb = obstacle
        self.run_command()
        self.assertTrue(self.b.target["dead"])
        self.assertTrue(any(abs(x - .5) > .8 for x, z in self.b.path if 6 < z < 9))
        self.assertFalse(any(-.3 < x < 1.3 and 6.7 < z < 8.3 for x, z in self.b.path))

    def test_unsafe_route_never_starts(self):
        self.b.target["z"] = 8.5
        def blocked(v):
            if "livestock" in v:
                for x in range(-10, 11):
                    cell(v, x, 1, None)
        self.b.disturb = blocked
        with self.assertRaises(Fault):
            self.run_command()
        self.assertFalse(self.b.events)
        self.assertFalse(self.b.hits)

    def test_brief_loss_stops_movement_and_reacquires_only_original(self):
        self.b.vanish = True
        self.b.others = [mob(entity=43, stamp=305)]
        self.run_command()
        self.assertEqual(self.b.hits, [42]*5)
        self.assertTrue(self.b.target["dead"])

    def test_animal_doubling_back_releases_forward_before_the_next_hit(self):
        def turn_back(current):
            if self.b.held:
                self.b.flee = 0
                self.b.target.update(x=self.b.x,z=self.b.z+2)
                current["livestock"] = [self.b.target.copy()]
        self.b.disturb = turn_back
        self.run_command()
        self.assertEqual(self.b.hits, [42]*5)
        self.assertEqual([op for op,_ in self.b.events], ["hold","up"]*4)

    def test_disappearance_during_follow_never_means_success(self):
        def remove(current):
            if self.b.held:
                self.b.hidden = 200
                current["livestock"] = []
        self.b.disturb = remove
        with self.assertRaisesRegex(Fault, "lost sight"):
            self.run_command()
        self.assertEqual(self.b.hits, [42])
        self.b.session.report.assert_not_called()
        self.assertEqual([op for op,_ in self.b.events], ["hold","up"])

    def test_reused_id_and_manual_cancel_during_pursuit_release_keys(self):
        for cancel in (True, False):
            self.b = FleeingMob()
            def interrupt(current):
                if self.b.held:
                    if cancel:
                        raise Cancelled("stop")
                    current["livestock"][0]["stamp"] += 1
            self.b.disturb = interrupt
            with self.subTest(cancel=cancel), self.assertRaises(Cancelled if cancel else Fault):
                self.run_command()
            self.assertFalse(self.b.held)
            self.assertEqual(self.b.hits, [42])
            self.b.session.report.assert_not_called()
            self.assertEqual([op for op,_ in self.b.events], ["hold","up"])
