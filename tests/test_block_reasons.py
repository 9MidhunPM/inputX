"""Block refusal feedback and point-blank interaction regressions."""
import unittest
from unittest.mock import Mock

from ix.blocks import block_refusal, perform
from ix.commands import parse
from ix.desktop import Fault
from tests.test_blocks import view


class BlockReasons(unittest.TestCase):
    def test_break_close_wall_ceiling_and_crafting_table(self):
        for name, z, y, face in (("stone", 1, 64, "north"),
                                 ("stone", 0, 66, "down"),
                                 ("crafting_table", 1, 64, "north")):
            with self.subTest(name=name, face=face):
                bridge = Mock()
                hit = dict(x=0, y=y, z=z, id=name, face=face)
                before = dict(view(), z=.7, hit=hit, breakReason="ok",
                              safePlace=False, placeReason="protected")
                bridge.read.side_effect = [before, dict(before, tick=43)]
                bridge.inspect.return_value = "air"
                perform(Mock(), bridge, parse("break this block"))
                bridge.break_block.assert_called_once_with(hit)
                bridge.inspect.assert_called_with(0, y, z)

    def test_soil_row_in_ceiling_can_pass_directly_overhead(self):
        session, bridge = Mock(), Mock()
        views = []
        for x in (1, 0, 2):
            hit = dict(x=x, y=66, z=0, id="dirt", face="down")
            for _ in range(2):
                views.append(dict(view(), tick=42+len(views), hit=hit,
                                  yaw=0., pitch=-60., x=.85, z=-.2))
        bridge.read.side_effect = views
        bridge.inspect.return_value = "air"
        perform(session, bridge, parse("mine the dirt blocks"))
        self.assertEqual([call.args[0]["x"] for call in bridge.break_block.call_args_list], [1, 0, 2])

    def test_floor_protection_for_legacy_and_actual_footprint(self):
        for observation in (dict(view(), z=2.01),
                            dict(view(), z=1.9, safeBreak=False, breakReason="footprint")):
            bridge = Mock()
            bridge.read.return_value = observation
            with self.assertRaisesRegex(Fault, "supports your feet"):
                perform(Mock(), bridge, parse("break block"))
            bridge.break_block.assert_not_called()

    def test_specific_refusals_on_either_read(self):
        for command, reason, expected in (
                ("break block", dict(safeBreak=False, breakReason="fluid"), "water|lava"),
                ("break block", dict(safeBreak=False, breakReason="falling"), "gravel"),
                ("break block", dict(safeBreak=False, breakReason="entity", hit=None), "creature"),
                ("break block", dict(safeBreak=False, breakReason="attachment"), "attachment"),
                ("place block", dict(safePlace=False, placeReason="occupied"), "occupied"),
                ("place block", dict(safePlace=False, placeReason="footprint"), "Step aside"),
                ("place block", dict(safePlace=False, placeReason="offhand"), "other hand")):
            for first in (True, False):
                with self.subTest(reason=reason, first=first):
                    bridge = Mock()
                    refused = dict(view(), tick=43, **reason)
                    bridge.read.side_effect = [refused] if first else [view(), refused]
                    with self.assertRaisesRegex(Fault, expected):
                        perform(Mock(), bridge, parse(command))
                    bridge.use.assert_not_called()
                    bridge.break_block.assert_not_called()

    def test_reach_includes_material_and_correct_distance(self):
        state = dict(view(), breakReason="out_of_reach", placeReason="out_of_reach",
                     reachLimit=4.5, targetDistance=5.25, placeDistance=6.15)
        for placing, distance in ((False, "5.25"), (True, "6.15")):
            message = block_refusal(state, placing)
            self.assertIn("dirt", message)
            self.assertIn("4.5", message)
            self.assertIn(distance, message)

    def test_old_companion_crafting_table_hint_never_bypasses_refusal(self):
        bridge = Mock()
        bridge.read.return_value = dict(view(), safeBreak=False,
                                        hit=dict(view()["hit"], id="crafting_table"))
        with self.assertRaisesRegex(Fault, r"Restart Minecraft.*1\.8\.1"):
            perform(Mock(), bridge, parse("break block"))
        bridge.break_block.assert_not_called()

    def test_named_crafting_table_matches_only_that_block(self):
        from ix.language import _validate
        table = dict(view(), hit=dict(view()["hit"], id="crafting_table"))
        for text in ("break this crafting table", "can you mine that crafting table please",
                     "remove my workbench", "break the crafting table in front of me"):
            with self.subTest(text=text):
                cmd = parse(text)
                self.assertEqual((cmd.action, cmd.target), ("break", "crafting_table"))
                bridge = Mock()
                bridge.read.side_effect = [table, dict(table, tick=43)]
                bridge.inspect.return_value = "air"
                perform(Mock(), bridge, cmd)
                bridge.break_block.assert_called_once_with(table["hit"])
        step = ["break the crafting table"]
        self.assertEqual(_validate("would you bust this crafting table", step), step)
        for phrase, result in (("remove a furnace", step), ("break a block", step),
                               ("break the block behind the crafting table", step),
                               ("look at a crafting table", step),
                               ("break this crafting table", ["break that block"])):
            with self.subTest(text=phrase), self.assertRaises(ValueError):
                _validate(phrase, result)
        for snapshots in ([view()], [dict(view(), hit=None)], [table, dict(view(), tick=43)]):
            bridge = Mock()
            bridge.read.side_effect = snapshots
            with self.assertRaises(Fault):
                perform(Mock(), bridge, parse("break this crafting table"))
            bridge.break_block.assert_not_called()

    def test_close_ore_does_not_need_to_be_a_minimum_distance_away(self):
        from ix import diamonds, prospect
        from tests.test_diamonds import ore
        search = Mock(protected=set())
        data = dict(view(), yaw=0., pitch=-75., ores=[ore(0, 66, 0)])
        self.assertEqual(diamonds._Search.scan(search, data), data["ores"][0])
        data["ores"] = [ore(0, 66, 0, "iron_ore")]
        self.assertEqual(prospect._exposed(search, data), data["ores"][0])
        data["ores"] = [ore(0, 63, 0)]
        with self.assertRaises(Fault):
            diamonds._Search.scan(search, data)
