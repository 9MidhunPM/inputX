"""Offline language checks. No game, microphone or cloud requests."""
from contextlib import closing
import unittest

from ix.commands import Command, parse
from ix.live import normalize
from ix.speech import Decoder, accepted, installed
from tests.voice_fixture import ROOT as SYNTH, synthesize


class Goals(unittest.TestCase):
    def test_goal_phrases(self):
        examples = {
            Command("plant", target="tree"): (
                "Plant a tree", "plant the sapling", "Place a sapling here.",
                "Can you plant a tree in front of me?", "plant my sapling, please!",
            ),
            Command("exit", target="house"): (
                "Leave the house", "exit this house", "take me back outside", "go outside",
                "get me out of here", "walk out of the house", "go back outside",
            ),
            Command("enter", target="house"): (
                "enter that house", "go inside", "walk into the house", "take me inside",
            ),
            Command("approach", target="tree"): (
                "go to that tree", "walk over to the tree", "move towards a tree",
                "Hey Input X, could you please take me to that tree?", "walk up to that tree",
            ),
            Command("stop"): ("stop now", "cancel", "stop moving", "stop walking", "halt"),
            Command("break", target="block"): ("Break that block", "break this block"),
            Command("place", target="block"): ("Place a block", "please place the block"),
            Command("craft", target="planks"): ("craft planks", "make wooden planks"),
            Command("craft", target="stick"): ("make sticks", "craft a stick"),
            Command("craft", target="crafting_table"): ("craft a crafting table", "make a crafting table"),
            Command("craft", target="torch"): ("craft torches", "make a torch"),
            Command("select", target="3"): ("select slot three", "select hotbar slot 3"),
            Command("equip", target="sapling"): ("equip the sapling", "equip a sapling"),
            Command("use", target="door"): ("open the door", "open that door"),
            Command("inventory"): ("open inventory", "open my inventory"),
            Command("close", target="inventory"): ("close inventory", "close my inventory"),
            Command("right", degrees=180): ("turn around",),
            Command("strafe_left", seconds=.6): ("sidestep left", "strafe left"),
            Command("strafe_right", seconds=.6): ("sidestep right", "strafe right"),
            Command("strafe_left", seconds=2): ("strafe left for 2 seconds",),
        }
        for goal, phrases in examples.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(parse(phrase), goal)
                    self.assertEqual(parse(normalize(phrase)), goal)

    def test_only_single_supported_goals(self):
        for phrase in (
            "do not leave the house", "please don't go inside", "don't plant a tree",
            "take me back outside and jump", "walk to that tree or enter that house",
            "place a tree", "plant a forest", "go to water", "go into the water",
            "can you tell me how to plant a tree?", "stop planting", "enter chat",
            "walk to the house and plant a tree", "go outside; echo hello",
            "don't break that block", "break two blocks", "break that block and place a block",
            "make sticks or torches", "craft whatever you want", "craft a chest", "make ten sticks",
            "select slot 0", "select slot ten", "select slot 10", "select slot three and drop it",
            "sidestep right for 100 seconds", "strafe down", "stop turning around",
            "don't open the door", "close chat", "do not place a block",
        ):
            with self.subTest(phrase=phrase):
                with self.assertRaises(ValueError):
                    parse(phrase)
                self.assertEqual(normalize(phrase), "")

    def test_weak_verb_or_object_cannot_change_blocks(self):
        for phrase in ("break that block", "place a block"):
            for uncertain in (0, 2):
                words = [dict(word=w, conf=.79 if i == uncertain else 1.)
                         for i, w in enumerate(phrase.split())]
                self.assertEqual(accepted(dict(text=phrase, result=words)), "")

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional speech fixtures unavailable")
    def test_local_speech(self):
        phrases = {
            "plant a tree": "plant", "plant a sapling": "plant",
            "can you plant a tree": "plant", "please take me back outside": "exit",
            "leave the house": "exit", "take me back outside": "exit",
            "enter that house": "enter", "go inside": "enter",
            "go to that tree": "approach", "stop moving": "stop",
            "do not leave the house": "", "don't plant a tree": "",
            "don't go outside": "", "do not go inside": "",
            "can you not leave the house": "", "please don't plant a tree": "",
            "break that block": "break", "place a block": "place",
            "craft planks": "craft", "make sticks": "craft",
            "craft a crafting table": "craft", "craft torches": "craft",
            "select slot three": "select", "equip the sapling": "equip",
            "open the door": "use", "close inventory": "close",
            "turn around": "right", "strafe left": "strafe_left", "sidestep right": "strafe_right",
            "do not make sticks": "", "don't break that block": "",
            "please don't place a block": "", "select slot ten": "", "break two blocks": "",
            "play a block": "", "break that clock": "", "stop please": "stop",
        }
        with closing(Decoder()) as decoder:
            for phrase, expected in phrases.items():
                with self.subTest(phrase=phrase):
                    audio = synthesize(phrase)
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        if decoder.feed(audio[i:i+640]):
                            break
                    heard = decoder.finish()
                    if expected:
                        self.assertEqual(parse(phrase).action, expected)
                        self.assertEqual(parse(heard), parse(phrase))
                    else:
                        self.assertEqual(heard, "")
