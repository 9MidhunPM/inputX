"""Release 2 cannot be enlarged by a response or by a local feature preview."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ix import goals, home
from ix.phone_api import _parse
from ix.phone_protocol import COMMANDS, LIVE, RELEASE_2
from ix.phone_preview import context, suggest_action
from tests.test_goals import World
from tests.test_pictures import tree


class ContractBoundary(unittest.TestCase):
    def test_only_release_2_is_live(self):
        self.assertIs(LIVE,RELEASE_2)
        self.assertEqual(LIVE.release,2)
        self.assertEqual(set(LIVE.host),{"session","poll","result","end"})
        self.assertEqual(set(LIVE.phone),{"pair","command","status"})
        self.assertTrue(LIVE.accepts("GET","/api/ix/status"))
        self.assertFalse(LIVE.accepts("POST","/api/ix/status"))
        self.assertFalse(LIVE.accepts("GET","/api/ix/session"))
        with self.assertRaises(TypeError):
            LIVE.actions["TREE"] = LIVE.actions["HOME"]
        for action in COMMANDS:
            item=dict(id="example",action=action,remainingMs=1000)
            for extra in (dict(version=3),dict(text="go home"),dict(goal="wood"),dict(index=1),
                          dict(capabilities=[]),dict(observations={})):
                with self.assertRaises(ValueError):
                    _parse("poll",dict(paired=True,command=item|extra))

    def test_local_language_never_expands_the_live_allowlist(self):
        with patch("ix.luna.api_key",side_effect=AssertionError("model access")):
            for phrase,action in (
                ("please walk to that tree","TREE"), ("what's ahead?", "AHEAD"),
                ("hey luna, could you take me back home please?", "HOME"),
                ("stop walking","STOP"), ("go there","SPOT"), ("what is that block", "IDENTIFY"),
                ("do not walk to that tree",None), ("go home and jump",None),
                ("go to the nearest tree",None), ("walk to that oak tree",None),
                ("open inventory",None), ("enable my microphone",None), ("get a pickaxe",None),
                (None,None), ("stop\nhome",None),
            ):
                self.assertEqual(suggest_action(phrase),action)
                with self.assertRaises(ValueError):
                    _parse("poll",dict(paired=True,command=dict(id="a",action=phrase,remainingMs=800)))

    def test_local_goal_and_picture_preview_is_private_read_only_and_contextual(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(goals,"DIRECTORY",root/"goals"))
        self.enterContext(patch.object(home,"HOMES",root/"homes"))
        world=World()
        world.run("pickaxe","guide")
        view=world.read()
        view["signals"].update(ahead=dict(kind="step",distance=1.2),
                               crosshair=dict(kind="block",id="oak_log"),
                               health=11.25,entities=[dict(name="private player")])
        trees=dict(view,trees=[dict(tree("oak",15),y=76,aim=77.)])
        with patch.object(goals,"_save",side_effect=AssertionError("wrote a task")):
            preview=context(view,trees=trees)
            self.assertEqual(preview.current_goal,"pickaxe")
            self.assertEqual({g.goal for g in preview.goals},set(goals.GOALS))
            self.assertEqual(preview.ahead,"Step ahead")
            self.assertEqual(preview.block,"Oak log")
            self.assertEqual(preview.suggestions,("AHEAD","IDENTIFY","TREE","STOP"))
            self.assertNotIn("TREE",context(view,trees=dict(trees,world=88)).suggestions)
            self.assertNotIn("TREE",context(view,trees=dict(trees,save="f"*64)).suggestions)
            for forbidden in (view["save"],"11.25","private player","inventory","position","review=",
                              "signature","index","77.0","10.5","coordinates","health"):
                self.assertNotIn(forbidden,repr(preview))
            self.assertEqual(world.sent,[])
