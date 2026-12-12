"""Guardrails for untrusted recognition, stale targets and controller feedback."""
import json
import unittest
from unittest.mock import Mock, patch
from PIL import Image

from ix.desktop import Cancelled, Fault
from ix.luna import (Perception, Target, decode_response, decode_decisions, locator_image,
                     questions_for, unchanged, validate_appearance)
from ix.navigation import Controller
from ix.path import PathBoundary, detect, progress, cv
from ix.profile import ROOT
from ix.tracking import centered_water, track, panel_changed, water_aim, track_water

PROOF = ROOT/".local"/"proof"


def response(**updates):
    item = dict(description="An oak",visible=True, unique=True,confidence=.98,
                box=dict(left=410,top=400,right=550,bottom=640),
                aim=dict(x=475,y=530),foot=dict(x=470,y=615))
    item.update(updates)
    return {"status":"completed","output":[{"type":"message","content":[
        {"type":"output_text","text":json.dumps(item)}]}]}


class PerceptionSafety(unittest.TestCase):
    def test_bad_target(self):
        for data in [response(unique=False), response(visible=False), response(confidence=.3),
                     response(aim=dict(x=200,y=410)), response(foot=dict(x=450,y=403)),
                     response(confidence=float("nan")),response(confidence=True),
                     response(aim=dict(x=1e5,y=512)),response(command="jump"),
                     {"status":"incomplete"},{}]:
            with self.assertRaises(Fault):
                decode_response(data,(1406,843),"tree")
        _,t = decode_response(response(),(1000,1000),"tree")
        self.assertEqual(t.aim,(475,530))

    def test_square_coordinate_mapping(self):
        for size in ((1406,1713),(1406,843),(480,300)):
            padded, restore = locator_image(Image.new("RGB",size,"green"))
            self.assertEqual(padded.size,(1000,1000))
            t = restore(Target((460,460,540,540),(500,500),(500,540)))
            for coordinate,actual in zip(t.aim,size):
                self.assertAlmostEqual(coordinate,actual/2,delta=1.1)
            with self.assertRaises(Fault):
                restore(Target((0,0,40,40),(20,20),(20,40)))

    def test_rejects_grass_as_a_tree(self):
        t=Target((20,20,100,100),(60,60),(60,100))
        with self.assertRaises(Fault):
            validate_appearance(Image.new("RGB",(130,130),(70,103,40)),t,"tree")
        validate_appearance(Image.new("RGB",(130,130),(72,51,30)),t,"tree")

    @patch("builtins.print")
    def test_predicates_fail_closed(self,_):
        questions=questions_for("tree","depart")
        def answers(value):
            return {"answers":[{"type":"predicate","name":k,"probability":value} for k in questions]}
        self.assertTrue(decode_decisions(answers(.96),questions))
        for bad in (answers(.55),answers(-1),answers(True),answers(float("inf")),{"answers":[]},{}):
            with self.assertRaises(Fault):
                decode_decisions(bad,questions)
        with self.assertRaises(Fault):
            questions_for("water","depart")
        with self.assertRaises(Fault):
            questions_for("tree","use")

    def test_stale_image_never_reaches_controller(self):
        before = Image.new("RGB",(400,300))
        after = before.copy()
        after.paste("white",(152,130,177,158))
        self.assertTrue(unchanged(before,after))
        roi=(150,125,180,158)
        self.assertFalse(unchanged(before,after,roi))
        with patch("ix.luna._post",return_value=response()), patch("ix.luna.world",return_value=after):
            with self.assertRaisesRegex(Fault,"stale"):
                Perception(Mock()).ask("responses",{},before,roi)

    def test_deadline_and_cancel(self):
        frame=Image.new("RGB",(100,100))
        with patch("ix.luna._post",return_value=response()), patch("ix.luna.MAX_AGE",-1):
            with self.assertRaisesRegex(Fault,"expired"):
                Perception(Mock()).ask("responses",{},frame)
        session=Mock()
        session.check.side_effect=Cancelled("epoch")
        with patch("ix.luna._post") as post, self.assertRaises(Cancelled):
            Perception(session).ask("responses",{},frame)
        post.assert_not_called()


class Feedback(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new("RGB",(640,480))
        self.t=Target((305,200,335,290),(320,240),(320,290))
        self.session=Mock()
        self.session.profile.fov=70
        self.session.profile.keys={"forward":"w"}
        self.session.profile.sensitivity=.5
        self.controller=Controller(self.session,Mock(),self.frame,self.t,"tree",False)
        self.api=Mock()
        self.api.verify.return_value=(True,self.frame)

    def test_framing_a_house_needs_width_and_height(self):
        self.controller.subject="house"
        for w,h,close in ((390,190,True),(390,100,False),(200,240,False)):
            self.controller.target=Target((100,100,100+w,100+h),(200,150),(200,100+h))
            self.assertEqual(self.controller.near_house(),close)

    @unittest.skipUnless(cv, "OpenCV unavailable")
    def test_water_stays_inside_one_selected_surface(self):
        shot=self.frame.copy()
        shot.paste((47,74,129),(300,199,350,255))
        shot.paste((100,65,35),(312,203,322,251))
        found=water_aim(shot,self.t)
        self.assertGreater(found.aim[0],322)
        self.assertLess(found.aim[0],350)
        with self.assertRaises(Fault):
            water_aim(self.frame,self.t)

    @unittest.skipUnless((PROOF/"water-blue/observe-02-turn.png").is_file() and
                         (PROOF/"fountain-missed/observe-03-turn.png").is_file(), "Fountain images unavailable")
    def test_crosshair_must_be_over_water_in_all_four_quadrants(self):
        target = Target((630,825,740,887),(702,855),(699,882))
        centered_water(Image.open(PROOF/"water-blue/observe-02-turn.png").convert("RGB"), target)
        with self.assertRaisesRegex(Fault, "not surrounded"):
            centered_water(Image.open(PROOF/"fountain-missed/observe-03-turn.png").convert("RGB"), target)

    @unittest.skipUnless(cv and (PROOF/"water-tracking/before.png").is_file(), "Captured fountain unavailable")
    def test_fountain_tracking_across_two_camera_corrections(self):
        folder=PROOF/"water-tracking"
        a=Image.open(folder/"before.png").convert("RGB")
        t=water_aim(a, Target((770,834,842,895),(836,865),(811,895)))
        for idx,motion in enumerate(((-102,-7),(-64,-4)),1):
            b=Image.open(folder/f"observe-{idx:02}-turn.png").convert("RGB")
            t,scale=track_water(a,b,t,motion)
            self.assertAlmostEqual(scale,1,delta=.025)
            a=b
        self.assertAlmostEqual(t.aim[0],688,delta=3)
        blank=Image.new("RGB",a.size,"black")
        with self.assertRaises(Fault):
            track_water(a,blank,t,(15,0))

    @patch("builtins.print")
    def test_stall_stops_after_two_unproductive_steps(self,_):
        self.controller.confirm=Mock()
        self.controller.observe=Mock(return_value=1.)
        with self.assertRaisesRegex(Fault,"No forward progress"):
            self.controller.approach(self.api,self.frame,self.t)
        self.assertEqual(self.session.press.call_count,2)
        self.assertEqual(self.controller.observe.call_count,2)

    @patch("builtins.print")
    def test_lost_target_stops_after_one_step(self,_):
        self.controller.confirm=Mock()
        self.controller.observe=Mock(side_effect=Fault("lost"))
        with self.assertRaisesRegex(Fault,"lost"):
            self.controller.approach(self.api,self.frame,self.t)
        self.assertEqual(self.session.press.call_count,1)

    @patch("builtins.print")
    def test_unclear_route_never_starts(self,_):
        self.controller.confirm=Mock()
        self.api.verify.return_value=(False,self.frame)
        with self.assertRaises(Fault):
            self.controller.approach(self.api,self.frame,self.t)
        self.session.press.assert_not_called()

    def test_lost_texture_and_unchanged_door(self):
        self.assertFalse(panel_changed(self.frame,self.frame,self.t))
        with self.assertRaises(Fault):
            track(self.frame,self.frame,self.t)
        with self.assertRaises(Fault):
            track(self.frame,Image.new("RGB",(320,240)),self.t)

    @unittest.skipUnless(cv and (PROOF/"road/sample/forward-3.png").is_file(), "Captured path pair unavailable")
    @patch("builtins.print")
    def test_real_path_flow(self,_):
        a,b=[Image.open(PROOF/f"road/sample/forward-{i}.png").convert("RGB") for i in ("before","3")]
        self.assertGreater(progress(a,b),1)
        for old,new in ((b,b),(b,a)):
            with self.assertRaises(Fault):
                progress(old,new)
        with self.assertRaises(Fault):
            detect(Image.new("RGB",a.size,(128,109,62)))
        with self.assertRaises(Fault):
            detect(Image.new("RGB",a.size,"green"))

    @unittest.skipUnless(cv and all((PROOF/"road"/folder).is_dir() for folder in
                         ("trial-3","trial-4","live-path")), "Recorded village path unavailable")
    @patch("builtins.print")
    def test_ragged_edges_are_not_a_turn_but_an_interrupted_path_stops(self,_):
        for folder,step in (("trial-3","00"),("trial-4","03"),("live-path","05")):
            with self.subTest(folder=folder):
                a,b = [Image.open(PROOF/f"road/{folder}/path-{step}{suffix}.png").convert("RGB")
                       for suffix in ("-before","")]
                self.assertGreater(progress(a,b),1)
                for old,new in ((a,a),(b,a)):
                    with self.assertRaises(Fault):
                        progress(old,new)
                if folder == "live-path":
                    with self.assertRaises(PathBoundary):
                        detect(b)
                else:
                    target,_ = detect(b)
                    self.assertAlmostEqual(target.aim[0], b.width/2)

    @unittest.skipUnless(cv and (PROOF/"two-planes/preview.png").is_file(), "Captured tracking pairs unavailable")
    def test_real_two_plane_trunk_and_scaled_crosshair(self):
        for folder,t,expected,delta,scale in (
            ("two-planes",Target((613,790,805,943),(709,866.5),(709,943)),(0,0),(0,26),1.15),
            ("low-turn",Target((583,793,706,895),(644,842),(644,895)),(44,11),(45,13),1.0)):
            a,b=[Image.open(f).convert("RGB") for f in sorted((PROOF/folder).glob("observe*"))[-2:]]
            new,k = track(a,b,t,expected,walking=folder=="two-planes")
            self.assertAlmostEqual(k,scale,delta=.025)
            for u,v,motion in zip(t.aim,new.aim,delta):
                self.assertAlmostEqual(v-u,motion,delta=3)
