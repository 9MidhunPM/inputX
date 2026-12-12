"""Exercise only the local protocol parser, with a simulated Fabric connection."""
import json
import unittest
from unittest.mock import Mock, patch

from ix.companion import Bridge
from ix.desktop import Cancelled, Fault


class DiamondBridge(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.session.state.pid = 73
        self.bridge = Bridge(self.session)
        self.sock = Mock()
        conn = self.bridge.connection
        self.enterContext(patch.object(conn, "_connect", side_effect=lambda: setattr(conn,"sock",self.sock)))
        self.hit = dict(x=-6, y=-50, z=14, id="deepslate_diamond_ore", face="north")
        self.ore = dict(x=-6, y=-50, z=14, id="deepslate_diamond_ore", aimX=-5.5, aim=-49.5, aimZ=14.0001)
        self.state = dict(miningVersion=1, x=-5.5, eye=-49.38, z=11.5, reach=4.5,
                          grounded=True, flying=False, survival=True, creative=False,
                          selected=0, items=["iron_pickaxe"]+["air"]*35,
                          remaining=[120]+[0]*35, silkTouch=[False]*36)
        self.block = dict(self.state, hit=self.hit, safeBreak=True, canHarvest=True)

    def replies(self, *views):
        start = max(self.bridge.connection.tick+1, 10)
        self.sock.recv.side_effect = [
            (json.dumps(dict(pid=73,world=4,tick=tick,protocol=2,ok=True) | view)+"\n").encode()
            for tick,view in enumerate(views,start)]

    def sent(self):
        return [c.args[0].decode().strip() for c in self.sock.sendall.call_args_list]

    def test_visible_ores_provide_no_dig_permission(self):
        second = dict(self.ore, id="diamond_ore", x=-5, aimX=-4.5)
        self.replies(dict(self.state,ores=[self.ore,second]))
        view = self.bridge.read("ores")
        self.assertTrue(self.bridge.supports_mining)
        self.assertEqual(view["ores"],[self.ore,second])
        with self.assertRaises(Fault):
            self.bridge.break_block(self.hit)
        with self.assertRaises(Fault):
            self.bridge.read("ores -6 -50 14")
        self.assertEqual(self.sent(),["ores"])

    def test_invalid_ore_location_range_or_material_stops_before_aim(self):
        for bad in (dict(id="coal_ore"),dict(x=-6.0),dict(aimX=-4.5),dict(aim=float("nan")),
                    dict(aimZ=True),dict(z=22,aimZ=22.0001)):
            with self.subTest(bad=bad), self.assertRaises(Fault):
                self.replies(dict(self.state,ores=[self.ore | bad]))
                self.bridge.read("ores")
        self.assertEqual(set(self.sent()),{"ores"})

    def test_missing_capability_or_invalid_durability_is_not_an_empty_search(self):
        for bad in (dict(miningVersion=0),dict(miningVersion=True),dict(ores=[self.ore]*33),
                    dict(remaining=[-1]*36),dict(remaining=[True]*36),dict(remaining=[]),
                    dict(silkTouch=[False]*35),dict(silkTouch=[0]*36)):
            with self.subTest(bad=bad), self.assertRaises(Fault):
                self.replies(dict(self.state,ores=[]) | bad)
                self.bridge.read("ores")

    def test_flat_tunnel_options_are_distinct_cardinal_directions(self):
        step = dict(dx=0,dz=-1,near=2,far=3)
        self.replies(dict(self.state,quarry=[],tunnel=[step]))
        self.assertEqual(self.bridge.read("quarry")["tunnel"],[step])
        for bad in ([step,step],[dict(step,dx=1)],[dict(step,dz=0)],[dict(step,near=-1)],
                    [dict(step,far=4)],[dict(step,near=False)]):
            with self.subTest(bad=bad), self.assertRaises(Fault):
                self.replies(dict(self.state,quarry=[],tunnel=bad))
                self.bridge.read("quarry")
        self.replies(dict(quarry=[]))
        self.assertEqual(self.bridge.read("quarry")["quarry"],[])
        self.assertFalse(self.bridge.supports_mining)

    def test_verified_hit_is_single_use_and_dig_renews_the_same_block(self):
        self.replies(self.block,dict(done=False),dict(done=True))
        hit = self.bridge.read("block")["hit"]
        self.bridge.break_block(hit)
        with self.assertRaises(Fault):
            self.bridge.break_block(hit)
        self.assertEqual(self.sent(),["block","dig 4 10 -6 -50 14 deepslate_diamond_ore",
                                      "mine 4 11 -6 -50 14 deepslate_diamond_ore"])

    def test_old_companion_allows_manual_creative_removal_but_no_survival_dig(self):
        view = dict(hit=self.hit,safeBreak=True,grounded=True,flying=False)
        self.replies(dict(view,survival=True),dict(view,creative=True),dict(done=True))
        with self.assertRaises(Fault):
            self.bridge.break_block(self.bridge.read("block")["hit"])
        self.bridge.break_block(self.bridge.read("block")["hit"])
        self.assertEqual(self.sent(),["block","block","dig 4 11 -6 -50 14 deepslate_diamond_ore"])

    def test_mutating_the_latest_hit_cannot_redirect_a_dig(self):
        self.replies(self.block)
        hit = self.bridge.read("block")["hit"]
        hit["y"] += 1
        with self.assertRaises(Fault):
            self.bridge.break_block(hit)
        self.assertEqual(self.sent(),["block"])

    def test_changed_crosshair_tool_or_support_prevents_dig(self):
        for bad in (dict(hit=dict(self.hit, x=-5)),dict(canHarvest=False),dict(safeBreak=False),
                    dict(grounded=False),dict(flying=True),dict(remaining=[0]*36),
                    dict(items=["stone_pickaxe"]+["air"]*35)):
            with self.subTest(bad=bad), self.assertRaises(Fault):
                self.replies(self.block | bad)
                self.bridge.read("block")
                self.bridge.break_block(self.hit)
        self.assertEqual(set(self.sent()),{"block"})

    def test_later_observation_or_cancel_revokes_dig(self):
        self.replies(self.block,{},self.block)
        self.bridge.read("block")
        self.bridge.read()
        with self.assertRaises(Fault):
            self.bridge.break_block(self.hit)
        self.bridge.read("block")
        self.session.check.side_effect = Cancelled("focus lost")
        with self.assertRaises(Cancelled):
            self.bridge.break_block(self.hit)
        self.session.check.side_effect = None
        with self.assertRaises(Fault):
            self.bridge.break_block(self.hit)
        self.assertEqual(self.sent(),["block","state","block"])

    def test_duplicate_picks_use_the_specified_slot_even_if_one_is_in_the_hotbar(self):
        items = self.state["items"].copy()
        items[23] = "iron_pickaxe"
        swapped = items.copy()
        swapped[1],swapped[23] = swapped[23],swapped[1]
        self.replies(dict(items=items),{},dict(items=swapped),dict(items=swapped,selected=1))
        with patch.object(self.bridge,"select") as select:
            self.bridge.equip("iron_pickaxe",src=23)
        select.assert_called_once_with(1)
        self.assertEqual(self.sent(),["state","equip 4 10 23 1 iron_pickaxe","state","state"])

    def test_changed_or_out_of_bounds_equipment_slot_does_not_fall_back(self):
        for slot in (True,-1,36,23):
            with self.subTest(slot=slot), self.assertRaises(Fault):
                self.replies(self.state)
                self.bridge.equip("iron_pickaxe",src=slot)
        self.assertEqual(set(self.sent()),{"state"})
