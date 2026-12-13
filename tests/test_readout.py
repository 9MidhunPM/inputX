"""Read-only Minecraft questions using the typed and offline speech paths."""
import unittest
from unittest.mock import Mock, patch

from ix.__main__ import execute, interpret
from ix.commands import Command, parse
from ix.desktop import Fault
from ix.readout import describe
from ix.speech import Decoder, accepted, installed
from tests.voice_fixture import ROOT as SYNTH, synthesize


QUESTIONS = {
    "check my status": "player",
    "what am i holding": "held",
    "what is that block": "focus",
    "what is ahead": "ahead",
    "what is nearby": "nearby",
}


class Questions(unittest.TestCase):
    def test_offline_scene_uses_one_fabric_observation_and_keeps_vision_opt_in(self):
        session = Mock(inventory_open=False, table_open=False)
        session.profile.keys = {}
        session.bridge.supports_routes = True
        hit = dict(id="oak_log", distance=7.5)
        session.bridge.read.return_value = dict(signals=dict(
            crosshair=hit, ahead=dict(kind="drop", distance=1.0), entities=[]))
        cmd = parse("What am I looking at?")
        with patch("ix.vision.perform") as cloud:
            execute(session, cmd, None, Mock(evidence=False, vision=False))
            cloud.assert_not_called()
            session.bridge.read.assert_called_once_with("pointed")
            session.report.assert_called_once_with("Oak log · 7.5 blocks away   ·   Drop · 1 block ahead")
            self.assertEqual(session.reading, hit)
            session.press.assert_not_called()
            execute(session, cmd, None, Mock(evidence=False, vision=True, debug=False))
            cloud.assert_called_once_with(session, cmd, None, False)

    def test_offline_scene_distinguishes_nearby_creatures_from_a_crosshair_hit(self):
        sample = dict(crosshair=None, ahead=dict(kind="clear", distance=3), entities=[])
        self.assertIn("Nothing under the crosshair", describe(sample, "scene"))
        sample["entities"].append(dict(side="left", id="sheep", distance=5))
        self.assertIn("Sheep on the left", describe(sample, "scene"))
        sample["crosshair"] = dict(id="stone", distance=3)
        self.assertEqual(describe(sample, "scene"), "Stone · 3.0 blocks away")

    def test_status_takes_one_local_sample_without_input(self):
        session = Mock(inventory_open=False, natural_request=False)
        session.bridge.read.return_value = dict(signals=dict(held="air", slot=2))
        with patch("ix.luna.Perception.ask") as ask:
            cmd = interpret(session, "what am I holding?", None, vision=True)
            execute(session, cmd, None, Mock(evidence=False, vision=True))
            ask.assert_not_called()
        session.bridge.read.assert_called_once_with()
        session.report.assert_called_once_with("Empty hand · Slot 2")
        session.press.assert_not_called()

    def test_missing_or_older_mod_never_falls_back_to_vision(self):
        legacy = Mock()
        legacy.read.return_value = {}
        for bridge in (None, legacy):
            session = Mock(inventory_open=False, bridge=bridge)
            with self.subTest(bridge=bridge), self.assertRaisesRegex(Fault, "InputX mod"):
                execute(session, parse("what is ahead"), None, Mock(evidence=False, vision=True))
            session.report.assert_not_called()
            session.press.assert_not_called()

    def test_status_is_a_separate_intent(self):
        for question, target in QUESTIONS.items():
            with self.subTest(question=question):
                self.assertEqual(parse(question.capitalize() + "?"), Command("status", target=target))
        self.assertEqual(parse("What's ahead?"), parse("what is ahead"))
        self.assertEqual(parse("What am I looking at?"), Command("describe"))

    def test_negations_and_compound_requests_are_rejected(self):
        for question in ("do not check my status", "what is nearby and jump", "what is ahead stop"):
            with self.subTest(question=question):
                with self.assertRaises(ValueError):
                    parse(question)
                self.assertEqual(accepted(dict(text=question, result=[
                    dict(word=w, conf=1) for w in question.split()])), "")

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional speech fixtures unavailable")
    def test_questions_through_offline_decoder(self):
        decoder = Decoder()
        self.addCleanup(decoder.close)
        for question, target in QUESTIONS.items():
            with self.subTest(question=question):
                audio = synthesize(question)
                decoder.start()
                for i in range(0, len(audio), 1600):
                    if decoder.feed(audio[i:i+1600]):
                        break
                self.assertEqual(parse(decoder.finish()), Command("status", target=target))


class Readout(unittest.TestCase):
    def test_local_inventory_summary_and_clock(self):
        from ix.signals import decode
        from tests.test_signals import observation
        view = observation(dayTime=6500, weather="rain")
        view["items"][:10] = ["oak_log", "birch_log", "stripped_oak_log", "stick", "torch",
                              "cherry_planks", "cobblestone", "cobbled_deepslate", "dirt", "stone"]
        view["counts"][:10] = [2, 4, 2, 11, 17, 6, 15, 27, 3, 5]
        sample = decode(view)
        self.assertEqual(sample["supplies"], dict(logs=6, planks=6, sticks=11, torches=17,
                                                  cobblestone=15, freeSlots=26))
        self.assertEqual(describe(sample, parse("what time is it").target), "Overworld time 12:30 · Raining")
        self.assertEqual(describe(sample, parse("how many torches do I have?").target), "Torches · 17")
        self.assertIn("Free slots 26", describe(sample, "supplies"))
        self.assertIn("Facing NE", describe(sample, parse("which direction am I facing?").target))
        view["counts"][-1] = -1
        with self.assertRaises(Fault):
            decode(view)

    def test_explicit_camera_alignment_preserves_heading(self):
        session = Mock(inventory_open=False, table_open=False)
        session.profile.keys = {}
        session.bridge.read.return_value = dict(yaw=122., pitch=66.)
        for phrase, expected in (("look straight ahead", 0), ("look straight down", 89.9),
                                 ("look all the way up", -89.9)):
            execute(session, parse(phrase), None, Mock(evidence=False))
            session.bridge.rotate.assert_called_with(122., expected)
        session.press.assert_not_called()

    def test_player_prioritizes_danger_and_air(self):
        sample = dict(health=6.5, maxHealth=20, armor=4, food=12, air=-3, maxAir=300,
                      bearing="NE", inWater=True, inLava=False, onFire=False)
        self.assertEqual(describe(sample, "player"),
                         "In water · Air 0/300 · Health 6.5/20 · Food 12/20 · Armor 4 · Facing NE")
        sample.update(inWater=False, air=300, onFire=True)
        self.assertTrue(describe(sample, "player").startswith("On fire · Health"))

    def test_selected_stack_or_empty_hand(self):
        sample = dict(slot=9, held="air", count=0, durability=None)
        self.assertEqual(describe(sample, "held"), "Empty hand · Slot 9")
        sample.update(held="oak_planks", count=5)
        self.assertEqual(describe(sample, "held"), "Oak planks ×5 · Slot 9")
        sample.update(held="iron_pickaxe", count=1, durability=dict(remaining=9, max=250))
        self.assertEqual(describe(sample, "held"), "Iron pickaxe · Durability 9/250 · Slot 9")

    def test_focus_is_separate_from_ground_ahead(self):
        sample = dict(crosshair=dict(id="oak_log", distance=2.6, kind="block"),
                      ahead=dict(kind="drop", distance=1, id="air"))
        self.assertEqual(describe(sample, "focus"), "Oak log · 2.6 blocks away")
        self.assertEqual(describe(sample, "ahead"), "Drop · 1 block ahead")
        sample.update(crosshair=None, ahead=dict(kind="unknown", distance=0, id="air"))
        self.assertIn("No target", describe(sample, "focus"))
        self.assertIn("can't check", describe(sample, "ahead"))
        sample.update(ahead=dict(kind="clear", distance=3, id="dirt"))
        self.assertIn("next 3.0 blocks", describe(sample, "ahead"))
        sample.update(ahead=dict(kind="hazard", distance=.4, id="magma_block"))
        self.assertEqual(describe(sample, "ahead"), "Hazard (magma block) · 0.4 blocks ahead")

    def test_nearby_is_limited_to_observed_entities(self):
        self.assertIn("in view", describe(dict(entities=[]), "nearby"))
        sample = dict(entities=[dict(id="cow", side="left", distance=2.1),
                                dict(id="iron_golem", side="center", distance=6.2)])
        self.assertEqual(describe(sample, "nearby"),
                         "Cow on the left, 2.1 blocks · Iron golem ahead, 6.2 blocks")
