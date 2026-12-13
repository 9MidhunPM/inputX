"""Everyday building-material requests, from the microphone boundary to the miner."""
from contextlib import closing
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ix import __main__ as app, goals, home, mining, parakeet, push_to_talk, speech, voice
from ix.commands import Command, parse
from ix.desktop import Cancelled, Fault
from ix.hearing import choose, resource_recheck
from ix.intent_match import task
from ix.language import _validate
from ix.plans import remember_target, resolve_follow_up, split_plan
from tests.test_mining import Hill
from tests.test_spoken_controls import _sample
from tests.test_starter_journey import Clearing
from tests.test_survival_commands import words
from tests.voice_fixture import ROOT as SYNTH


class ResourceLanguage(unittest.TestCase):
    def test_typing_and_speech_preserve_amount_and_scope(self):
        for amount, extra, phrases in (
            (6, True, ("get some cobblestone", "mine cobblestone", "collect cobblestone",
                       "get me some cobble", "gather cobble stone", "i need some cobblestone",
                       "can you please get us some cobblestones", "go mine some cobble",
                       "mine down for cobblestone", "dig down to get some cobble")),
            (3, True, ("get a few cobblestones", "mine three more cobblestone")),
            (2, True, ("get a couple of cobblestones", "get two extra cobble")),
            (3, False, ("get 3 cobble", "collect three cobblestone", "get enough cobble for a stone axe",
                        "i need cobblestone to make a stone pickaxe")),
            (8, False, ("get enough cobblestone for a furnace", "mine until i have eight cobblestone")),
            (6, False, ("get cobblestone for stone tools", "get cobble for a stone pickaxe and a stone axe")),
        ):
            expected = Command("quarry",target=str(amount),after="more" if extra else "")
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(parse(phrase), expected)
                    self.assertEqual(task(phrase), expected)
                    spoken = choose(phrase,speech.accepted(words(phrase)),phrase,confidence=1.)
                    self.assertFalse(spoken.natural)
                    self.assertEqual(parse(spoken.text), expected)
        for phrase in ("mine down", "dig down", "start digging down", "dig a staircase down",
                       "start mining down", "mine down here", "dig a path down"):
            self.assertEqual(parse(phrase),Command("mine"))
        self.assertEqual(parse("mine"),Command("break",target="block"))
        self.assertEqual(parse("look down"),Command("down"))
        for phrase in ("check my cobble", "do i have any cobblestone", "how much cobblestone do i have"):
            self.assertEqual(parse(phrase),Command("status",target="cobblestone"))
        self.assertEqual(split_plan("get some cobble then get back to the surface"),
                         ["collect 6 more cobblestone","get back to the surface"])

    def test_local_and_model_paths_refuse_ambiguous_or_unapproved_digging(self):
        for phrase in ("do not mine cobblestone", "mine straight down", "mine 17 cobble", "collect zero cobblestone",
                       "get negative two cobble","mine cobblestone under my feet", "how do i mine cobblestone",
                       "mine that cobblestone block", "get a stack of cobble", "get dirt or cobble",
                       "what is cobblestone", "get cobble and burn it", "collect cobblestone in slot 3"):
            with self.subTest(phrase=phrase):
                with self.assertRaises(ValueError):
                    parse(phrase)
                with self.assertRaises(ValueError):
                    _validate(phrase,["collect 6 more cobblestone"])
        for wrong in ("collect 6 cobblestone","collect 3 more cobblestone","mine a staircase down","break that block"):
            with self.assertRaises(ValueError):
                _validate("get some cobblestone",[wrong])
        self.assertEqual(_validate("get some cobblestone",["collect 6 more cobblestone"]),
                         ["collect 6 more cobblestone"])
        for other in ("get seven cobble", "get diamonds", "get six cobble", "stop mining",
                      "get six more cobble", "check my cobblestone", "do not mine cobblestone",
                      "mine down", "mine dirt"):
            self.assertNotEqual(choose("mine cobblestone","mine cobblestone",other,confidence=1.).text,
                                "mine cobblestone")

    def test_short_lived_follow_up_needs_the_previous_resource_in_the_same_world(self):
        session = Mock(memory=app.Memory(),natural_request=False,verify_destination=False)
        session.bridge.connection.world = 42
        for phrase in ("get five more","mine some more","gather two more"):
            for previous in ("mine cobblestone","how much cobblestone do i have"):
                remember_target(session,parse(previous))
                heard=choose(phrase,speech.accepted(words(phrase)),phrase,confidence=1.)
                self.assertEqual(heard.text,phrase)
                follow = parse(resolve_follow_up(session,heard.text))
                self.assertEqual((follow.action,follow.after),("quarry","more"))
                with self.assertRaises(ValueError):
                    resolve_follow_up(session,phrase)
        self.assertFalse(choose("get three more","get three more","get five more",confidence=1.).text)
        remember_target(session,parse("get cobble"))
        session.bridge.connection.world+=1
        with self.assertRaises(ValueError):
            resolve_follow_up(session,"get more")
        remember_target(session,parse("get cobble"))
        resolve_follow_up(session,"jump")
        with self.assertRaises(ValueError):
            resolve_follow_up(session,"get more")
        with patch("ix.plans.time.monotonic",side_effect=[12.,33.]):
            remember_target(session,parse("get cobble"))
            with self.assertRaises(ValueError):
                resolve_follow_up(session,"get more")

    def test_exact_descent_needs_matching_quantity_and_direction(self):
        for n, phrase in enumerate(("dig down one step","mine two blocks down","dig down 3 levels",
                                    "mine down four steps"), 1):
            command=Command("mine", target=str(n))
            self.assertEqual(parse(phrase),command)
            self.assertEqual(task(phrase),command)
            self.assertEqual(choose(phrase,speech.accepted(words(phrase)),phrase,confidence=1.).text,phrase)
            self.assertFalse(choose(phrase,phrase,"mine down",confidence=1.).text)
            selected = [f"mine down {n} steps"]
            self.assertEqual(_validate(phrase,selected),selected)
            with self.assertRaises(ValueError):
                _validate(phrase,["mine a staircase down"])
        for phrase in ("dig down zero blocks","mine down 5 steps","mine straight down three blocks",
                       "mine down 2 seconds","do not dig two steps down","dig two blocks up"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)

    def test_numeric_recheck_cannot_change_amount_direction_or_use_a_partial(self):
        local = "dig down two blocks"
        self.assertIsNotNone(resource_recheck(local, local, "big down two blocks", 1., False))
        for other in ("big down four blocks", "big up two blocks", "big down two levels",
                      "big down two blocks then jump", "not big down two blocks", "big down"):
            with self.subTest(other=other):
                self.assertIsNone(resource_recheck(local, local, other, 1., False))
                self.assertFalse(choose(local, local, other, direct=True, confidence=1.).text)

    def test_inventory_question_with_unclear_last_word_stays_read_only(self):
        for noun in ("cobblestone", "carblestone", "cobbleston"):
            question = f"how much {noun} do i have"
            answer = choose("how much cobblestone do my", "", question)
            self.assertEqual(parse(answer.text), Command("status", target="cobblestone"))
        for conflicting in ("how much dirt do i have", "do not count cobblestone",
                            "mine cobblestone", "how much cobblestone do i have then mine down"):
            self.assertFalse(choose("how much cobblestone do my", "", conflicting).text)

    def test_spelling_recovery_needs_the_entire_same_cobblestone_request(self):
        for paired, score in ((False, 1.), (True, .70), (True, 1.)):
            result = choose("mine cobblestone", "mine cobblestone", "mine carblestone",
                            confidence=score, mining_match=paired)
            self.assertEqual(result.text, "mine cobblestone")
        self.assertEqual(choose("mine cobblestone", "mine cobblestone", "mine carblestone now",
                                confidence=1.).text, "mine cobblestone")
        for wrong in ("mine carblestone and jump", "find carblestone",
                      "mine four carblestone", "don't mine carblestone", "mine stone", "mine dirt"):
            self.assertFalse(choose("mine cobblestone", "mine cobblestone", wrong,
                                    confidence=1., mining_match=True).text)

    def test_dirt_retry_needs_two_matching_full_phrases_and_a_clear_contrast_result(self):
        text = "mine the dirt blocks"
        decoder = Mock(enhanced=True, heard=text, weakest=.83, mining_match=False, hint="")
        for spoken, contrast, expected in (
                (text, words(text), text),
                (text, words("mind the dirt blocks"), text),
                (text, words("mine the dirt box"), text),
                ("do not mine the dirt blocks", words(text), ""),
                ("mine the dirt block", words(text), "")):
            decoder.transcribe.return_value = spoken
            decoder._recognize.return_value = contrast
            result = voice.resolve_turn(decoder, bytes(32000), "", lambda:None, None, direct=True)
            self.assertEqual(result.text, expected)


class Outcomes(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(goals,"DIRECTORY",folder/"goals"))
        self.enterContext(patch.object(home,"HOMES",folder/"homes"))
        self.enterContext(patch.object(mining,"_MINES",folder/"mines"))
        self.enterContext(patch("ix.luna.Perception.ask",side_effect=AssertionError("unexpected model")))
        self.h=Hill()
        self.s=Mock(memory=app.Memory(),inventory_open=False,table_open=False,deadline=90.,
                    natural_request=False,verify_destination=False,step_label="")
        self.s.bridge=self.h
        self.h.supports_survival=True
        self.h.connection=SimpleNamespace(world=self.h.world,hud=None)
        read=self.h.read
        self.h.read=lambda query="state":read(query)
        self.enterContext(patch.object(app.Profile,"read",return_value=self.s.profile))
        self.enterContext(patch.object(mining,"_move",side_effect=self.h.move))
        self.args=SimpleNamespace(vision=True,debug=False,evidence=False)

    def test_get_more_uses_real_pickups_even_if_already_carrying_a_stack(self):
        self.h.cobble=22
        app.act(self.s,"get some cobblestone",None,self.args)
        first=self.h.cobble
        self.assertGreaterEqual(first,28)
        self.assertTrue(self.h.broken)
        app.act(self.s,"get two more",None,self.args)
        self.assertGreaterEqual(self.h.cobble,first+2)
        count=len(self.h.broken)
        app.act(self.s,"get enough cobble for a furnace",None,self.args)
        self.assertEqual(len(self.h.broken),count)
        app.act(self.s,"get back to the surface",None,self.args)
        self.assertEqual(self.h.y,64)

    def test_steps_are_verified_vertical_levels_and_never_retrace_past_the_target(self):
        app.act(self.s,"dig down one step",None,self.args)
        self.assertEqual((self.h.y,self.h.z),(63,2))
        app.act(self.s,"mine three blocks down",None,self.args)
        self.assertEqual((self.h.y,self.h.z),(60,8))
        self.h.y,self.h.z=63,2
        before=self.h.moves.copy(),self.h.broken.copy()
        with self.assertRaisesRegex(Fault,"last landing"):
            app.act(self.s,"mine down one block",None,self.args)
        for bad in (0,5,False,2.5):
            with self.subTest(steps=bad), self.assertRaises(Fault):
                mining.mine(self.s,self.h,steps=bad)
        self.assertEqual((self.h.moves,self.h.broken),before)

    def test_dont_spend_silk_touch_or_claim_missing_drops(self):
        self.h.supports_mining=True
        def gear(_query,view):
            view.update(remaining=[20]*36,silkTouch=[True]+[False]*35)
        self.h.disturb=gear
        with self.assertRaisesRegex(Fault,"Silk Touch"):
            app.act(self.s,"mine cobblestone",None,self.args)
        self.assertFalse(self.h.broken)
        self.assertFalse(self.h.moves)
        view=self.h.read("quarry")
        view["items"][8]="iron_pickaxe"
        self.assertEqual(mining._tool(view,"stone",False,cobble=True),8)
        self.h.disturb=lambda *_: None
        self.h.pickup=False
        with self.assertRaisesRegex(Fault,"drops"):
            app.act(self.s,"mine cobblestone",None,self.args)
        self.assertFalse(self.s.report.called)

    def test_cancellation_and_changed_save_stop_prerequisites_before_any_excavation(self):
        self.h.pick=False
        save=["a"*64]
        self.h.disturb=lambda _,view:view.update(save=save[0],survival=True)
        for effect in (Cancelled("stop"),lambda:save.__setitem__(0,"b"*64)):
            with self.assertRaises(Fault):
                mining.mine(self.s,self.h,6,more=True,prepare=Mock(side_effect=effect))
            self.assertFalse(self.h.moves or self.h.broken)

    def test_empty_inventory_can_make_a_pick_before_excavation_without_replacing_saved_goals(self):
        game=Clearing()
        game.session.deadline=90.
        game.session.step_label=""
        game.session.natural_request=game.session.verify_destination=False
        with (patch.object(app.Profile,"read",return_value=game.session.profile),
              patch.object(goals,"_save",side_effect=AssertionError("overwrote goal")),
              patch.object(mining,"_start",side_effect=Cancelled("verified tool")) as start,
              self.assertRaisesRegex(Cancelled,"verified tool")):
            app.act(game.session,"get some cobblestone",None,self.args)
        self.assertTrue(game.placed)
        self.assertIn("wooden_pickaxe",start.call_args.args[2]["items"])
        self.assertFalse(game.held or game.opened or game.session.table_open)

    def test_empty_inventory_and_no_trees_reports_the_actual_blocker(self):
        game=Clearing()
        game.session.deadline=90.
        game.session.natural_request=game.session.verify_destination=False
        game.disturb=lambda view: view.update(trees=[])
        start=game.x,game.z,game.yaw
        with (patch.object(app.Profile,"read",return_value=game.session.profile),
              patch.object(goals,"_save",side_effect=AssertionError("overwrote goal")),
              patch.object(mining,"_start",side_effect=AssertionError("started digging")),
              self.assertRaisesRegex(Fault,"No trees in sight")):
            app.act(game.session,"get some cobblestone",None,self.args)
        self.assertEqual(start,(game.x,game.z,game.yaw))
        self.assertFalse(game.held or game.broken or game.placed)


@unittest.skipUnless(SYNTH.exists() and speech.installed() and (speech.DATA/parakeet.NAME).is_dir(),
                     "Optional local speech models unavailable")
class OfflineSpeech(unittest.TestCase):
    def test_held_requests_at_other_speeds_and_with_room_noise(self):
        import numpy as np
        with closing(speech.Decoder()) as decoder:
            decoder.enhanced = parakeet.prepare() is not None
            for phrase in ("mine town", "mind down", "mine down", "mine", "my", "mile",
                           "mine the dirt blocks", "mine the dirt box", "mind the dirt blocks",
                           "get some cobblestone", "how much cobblestone do i have", "don't mine down"):
                # A brief hold around each word with a quiet fan and constant noise.
                samples = np.frombuffer(_sample(phrase, speed=145), dtype="<i2").astype(float)
                active = np.flatnonzero(abs(samples) > 10)
                samples = samples[max(0,active[0]-1300):active[-1]+2300]
                samples += 75*np.sin(2*np.pi*np.arange(len(samples))*140/16000)
                samples += np.random.default_rng(29).normal(0,25,len(samples))
                pcm = np.clip(samples, -32767, 32767).astype("<i2").tobytes()
                expected = {"mine town": "mine down", "mind down": "mine down",
                            "mine the dirt box": "mine the dirt blocks", "mind the dirt blocks": "mine the dirt blocks",
                            }.get(phrase, phrase if phrase in {"mine down", "mine", "mine the dirt blocks",
                                  "get some cobblestone", "how much cobblestone do i have"} else "")
                with self.subTest(phrase=phrase):
                    text, _, _, reason = push_to_talk._decode(decoder, pcm, lambda:None, None, False)
                    self.assertEqual(text, expected, reason)
            for phrase in ("mine cobblestone", "get some cobblestone", "do not mine cobblestone"):
                with self.subTest(phrase=phrase):
                    pcm = _sample(phrase, voice="en-us+f3", speed=155)
                    text, _, _, reason = push_to_talk._decode(decoder, pcm, lambda:None, None, False)
                    self.assertEqual(text, "" if phrase.startswith("do not") else phrase, reason)

    def test_held_commands_with_existing_quiet_margins(self):
        cases = ("mine", "mine down", "mine down two levels", "dig down one step",
                 "mine the dirt blocks", "mine cobblestone", "get some cobblestone", "get ready to mine")
        sound_alikes = {"mine town": "mine down", "mind down": "mine down",
                        "mine town two levels": "mine down two levels", "mind down two levels": "mine down two levels"}
        vetoes = (*sound_alikes, "big down one step", "do not mine down", "mile", "mind")
        with closing(speech.Decoder()) as decoder:
            decoder.enhanced = parakeet.prepare() is not None
            for phrase in cases + vetoes:
                with self.subTest(phrase=phrase):
                    text, natural, verify, reason = push_to_talk._decode(
                        decoder, _sample(phrase), lambda: None, None, False)
                    self.assertEqual(text, sound_alikes.get(phrase, phrase if phrase in cases else ""), reason)
                    self.assertFalse(natural or verify)

    def test_real_models_agree_before_mining(self):
        with closing(speech.Decoder()) as decoder:
            decoder.enhanced=parakeet.prepare() is not None
            for phrase in ("mine down","mine cobblestone","get some cobblestone","get ready to mine",
                           "mine town","mind down","don't mine down","do not mine cobblestone","look down"):
                with self.subTest(phrase=phrase):
                    pcm=_sample(phrase)
                    decoder.start()
                    for i in range(0,len(pcm),640):
                        decoder.feed(pcm[i:i+640])
                    local=decoder.finish()
                    heard=voice.resolve_turn(decoder,pcm,local,lambda:None,None)
                    if phrase in {"mine town","mind down"}:
                        self.assertEqual(heard.text,"mine down",heard.reason)
                    elif phrase in {"don't mine down","do not mine cobblestone"}:
                        self.assertFalse(heard.text)
                    else:
                        self.assertEqual(heard.text,phrase,heard.reason)
                        self.assertFalse(heard.natural)
