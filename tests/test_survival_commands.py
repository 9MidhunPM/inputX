"""Offline survival language tests. No game controls, microphone or API calls."""
from contextlib import closing
import unittest

from ix.commands import Command, NUMBER_WORDS, parse
from ix.plans import split_plan
from ix.speech import Decoder, accepted, installed
from tests.voice_fixture import ROOT as SYNTH, synthesize


GOALS = {
    "collect some wood from that tree": Command("harvest", target="tree"),
    "pick up all the wood": Command("pickup", target="wood"),
    "craft a crafting table": Command("craft", target="crafting_table"),
    "place the crafting table": Command("place_table"),
    "open the crafting table and make some sticks and then a pickaxe":
        Command("tools", target="stick,wooden_pickaxe"),
    "open the crafting table": Command("open_table"),
    "close the crafting table": Command("close_table"),
    "make a pickaxe": Command("tools", target="wooden_pickaxe"),
    "mine down": Command("mine"),
    "collect cobble stone atleast 12 of it": Command("quarry", target="12"),
    "get back to surface": Command("surface"),
    "craft new stone pickaxe and axe": Command("tools", target="stone_pickaxe,stone_axe"),
    "kill that animal": Command("animal"),
    "kill a animal": Command("animal"),
    "kill an animal": Command("animal"),
    "collect more wood with that axe": Command("harvest", target="tree", after="axe"),
    "this is home remember this spot": Command("mark_home"),
    "take me back home": Command("home"),
    **{f"{verb} that {species}": Command("livestock", target=species, after=action)
       for species in ("cow", "pig", "sheep", "chicken")
       for verb, action in (("walk to", "walk"), ("look at", "look"))},
}


def words(text):
    return dict(text=text, result=[dict(word=w, conf=1.) for w in text.split()])


class SurvivalCommands(unittest.TestCase):
    def test_animal_requires_one_exact_standalone_request(self):
        for text in ("kill that animal", "kill a animal", "kill an animal"):
            with self.subTest(text=text):
                self.assertEqual(parse(text.capitalize() + "!"), Command("animal"))
                self.assertEqual(split_plan(text), [text])
                for index in range(3):
                    sample = words(text)
                    sample["result"][index]["conf"] = .95
                    self.assertEqual(accepted(sample), text)
                    sample["result"][index]["conf"] = .949
                    self.assertEqual(accepted(sample), "")
                for modified in (f"don't {text}", f"do not {text}", f"never {text}", f"please {text}",
                                 f"can you {text}", f"{text} please", f"{text}?", f"{text} now",
                                 text.replace("kill", "heal"), text.replace("kill", "keep"),
                                 text.replace("animal", "horse")):
                    with self.assertRaises(ValueError):
                        parse(modified)
                    self.assertFalse(accepted(words(modified)))
                for chain in (f"jump then {text}", f"{text} and go home"):
                    with self.assertRaises(ValueError):
                        split_plan(chain)
                    self.assertFalse(accepted(words(chain)))

    def test_species_interaction_is_distinct_from_passive_guidance(self):
        for species in ("cow", "pig", "sheep", "chicken"):
            self.assertEqual(parse("go to the " + species), Command("livestock", target=species, after="walk"))
            self.assertEqual(parse("face this " + species), Command("livestock", target=species, after="look"))
            for verb in ("kill", "attack", "hit"):
                text = f"{verb} that {species}"
                self.assertEqual(parse(text), Command("animal", target=species,
                                                      after="" if verb == "kill" else "hit"))
                self.assertEqual(accepted(words(text)), text)
                self.assertFalse(accepted(words("don't " + text)))
            with self.assertRaises(ValueError):
                split_plan(f"walk to that {species} then kill that animal")
        for text in ("look at that animal", "walk to that animal", "walk to that horse", "look at that wolf",
                     "look at that cow or pig", "attack that horse", "find that horse"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)
            self.assertFalse(accepted(words(text)))

    def test_exact_goals_and_negations(self):
        for text, goal in GOALS.items():
            with self.subTest(text=text):
                self.assertEqual(parse(text.capitalize()), goal)
                self.assertEqual(split_plan(text), [text])
                self.assertEqual(parse(accepted(words(text))), goal)
                for prefix in ("do not ", "don't ", "never ", "say "):
                    with self.assertRaises(ValueError):
                        parse(prefix + text)
                    self.assertEqual(accepted(words(prefix + text)), "")

    def test_variants_and_counts(self):
        for phrase, expected in (
            ("please chop down that tree", Command("harvest", target="tree")),
            ("pick up the logs", Command("pickup", target="wood")),
            ("craft sticks and a wooden pickaxe", Command("tools", target="stick,wooden_pickaxe")),
            ("make a stone pick axe and a stone axe", Command("tools", target="stone_pickaxe,stone_axe")),
            ("make a wooden axe", Command("tools", target="wooden_axe")),
            ("mine a staircase down", Command("mine")),
            ("return to the surface", Command("surface")),
            ("This is home, remember this spot.", Command("mark_home")),
            ("remember this spot as home", Command("mark_home")),
            ("go back home", Command("home")),
            ("stop mining", Command("stop")),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase), expected)
        for word, count in NUMBER_WORDS.items():
            if count > 16:
                continue
            expected = Command("quarry", target=str(count))
            self.assertEqual(parse(f"collect {word} cobblestone"), expected)
            self.assertEqual(parse(f"mine at least {count} blocks of cobblestone"), expected)
            self.assertEqual(parse(f"collect cobble stone at least {word} of it"), expected)

    def test_bounded_survival_plans(self):
        cases = {
            "walk to that tree then collect some wood from that tree then pick it up":
                ["approach", "harvest", "pickup"],
            "craft a crafting table then place it then open it then close it":
                ["craft", "place_table", "open_table", "close_table"],
            "open the crafting table then craft sticks": ["open_table", "craft"],
            "place the crafting table then open the crafting table and make some sticks and then a pickaxe "
            "then mine down then collect twelve cobblestone then get back to surface":
                ["place_table", "tools", "mine", "quarry", "surface"],
            "get back to surface then craft new stone pickaxe and axe then collect more wood with that axe":
                ["surface", "tools", "harvest"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                steps = split_plan(text)
                self.assertEqual([parse(t).action for t in steps], expected)
                self.assertEqual(split_plan(accepted(words(text))), steps)

    def test_reject_unsafe_or_incomplete_phrases(self):
        for phrase in ("kill animal", "kill animals", "kill any animal", "kill two animals",
                       "keep that animal", "kill the animal", "mine straight down", "collect",
                       "collect zero cobblestone", "mine 17 cobblestone", "collect 100 cobblestone",
                       "collect cobblestone at least seventeen of it", "collect -1 cobblestone",
                       "collect 1.5 cobblestone", "craft a diamond pickaxe", "make a pickaxe or axe",
                       "chop down every tree", "collect wood from the house", "delete home"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                parse(phrase)
            self.assertFalse(accepted(words(phrase)))
        for text in ("jump then kill that animal", "kill that animal and go home",
                     "mine down then don't go home", "mine down then stop mining",
                     "collect wood and run", "open the crafting table then jump",
                     "jump then close the crafting table", "open inventory then close the crafting table",
                     "make a pickaxe then collect 17 cobblestone", "jump then place it"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                split_plan(text)
            self.assertFalse(accepted(words(text)))

    def test_critical_words_must_be_clear(self):
        for text, index in (("mine down", 0), ("collect twelve cobblestone", 1), ("place the crafting table", 0),
                            ("walk to that cow", 0), ("look at that sheep", 3)):
            data = words(text)
            data["result"][index]["conf"] = .88
            self.assertFalse(accepted(data))

    @unittest.skipUnless(installed() and SYNTH.exists(), "Optional local speech fixtures unavailable")
    def test_synthetic_survival_speech(self):
        negatives = ("do not mine down", "mind down", "my down", "don't kill that animal", "keep that animal",
                     "kill the animal", "kill animal", "heal an animal", "keep an animal", "feed a animal",
                     "do not kill a animal", "don't kill an animal", "kill an animal then jump",
                     "heal that animal", "kill that animal then jump", "don't place the crafting table",
                     "collect seventeen cobblestone", "don't take me home", "look at that animal",
                     "walk to that animal", "don't kill that cow", "don't walk to that cow", "don't look at that sheep")
        with closing(Decoder()) as decoder:
            for text in (*GOALS, *negatives):
                with self.subTest(text=text):
                    # Separate adjacent vowels for eSpeak, which otherwise swallows
                    # the article in "a animal". Apply to veto phrases as well.
                    audio = synthesize(text.replace(" a animal", " a, animal"), speed=145)
                    decoder.start()
                    for i in range(0, len(audio), 640):
                        if decoder.feed(audio[i:i+640]):
                            break
                    heard = decoder.finish()
                    if text in GOALS:
                        self.assertTrue(heard)
                        self.assertEqual(parse(heard), GOALS[text])
                    else:
                        self.assertFalse(heard)
