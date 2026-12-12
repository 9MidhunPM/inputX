"""Mining workstation placement and tool preparation without game input."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from ix.desktop import Cancelled, Fault
from ix.mining import Staircase
from ix.mining_tools import NoSite, craft_pick, place_station
from tests.test_station import station
from tests.test_terrain import cell, scene
from tests.test_workbench import made, stock


class MiningTools(unittest.TestCase):
    def setUp(self):
        self.view = scene(False)
        for x in (-2,-1,0,1,2):
            cell(self.view,x,0)
        cell(self.view,0,1)  # Only the side alcove is outside the tunnel.
        self.view.update(stock(crafting_table=1,stick=2,iron_ingot=3,cobblestone=3),
                         save="a"*64, signals=dict(dimension="overworld",health=20),
                         survival=True, offhand="air", selected=1, tables=[], hit=None,
                         reach=4.5, eye=65.62, yaw=25., pitch=-8., safePlace=False)
        mine = Staircase(4,[(-2,64,0),(-1,64,0),(0,64,0)],(1,0),self.view["save"])
        self.session = Mock(table_open=False, memory=SimpleNamespace(table=None,mine=mine))
        self.bridge = Mock()
        self.bridge.read.side_effect = self.read
        self.bridge.face.side_effect = self.face
        self.bridge.equip.side_effect = lambda item: self.view.update(selected=0,heldBlock=item)
        self.bridge.select.side_effect = lambda index: self.view.update(selected=index)
        self.bridge.use.side_effect = self.use
        self.bridge.inspect.side_effect = lambda *pos: self.placed.get(pos,"air")
        self.bridge.table_open.return_value = True
        self.bridge.workbench.side_effect = self.make
        self.placed = {}

    def read(self, kind="state"):
        self.assertNotEqual(kind,"plot")
        self.view["tick"] += 1
        return deepcopy(self.view)

    def face(self,x,y,z):
        if y == 64:
            self.view.update(hit=dict(x=int(x-.5),y=63,z=int(z-.5),face="up",id="stone"),
                             safePlace=True)
        else:
            self.view.update(hit=dict(x=int(x-.5),y=64,z=int(z-.5),face="north",id="crafting_table"))

    def use(self):
        hit = self.view["hit"]
        if hit["id"] == "stone":
            item = self.view["items"][0]
            self.placed[hit["x"],64,hit["z"]] = item
            self.view["items"][0], self.view["counts"][0] = "air", 0
            if item == "crafting_table":
                self.view["tables"] = [station(hit["z"])]

    def make(self, product):
        self.assertTrue(self.session.table_open)
        self.view["items"][9], self.view["counts"][9] = product, 1
        return made(product)

    def test_places_in_stone_alcove_then_uses_new_epoch_and_restores_camera(self):
        craft_pick(self.session,self.bridge,"iron_pickaxe")
        self.assertEqual(self.placed,{(0,64,1):"crafting_table"})
        self.assertEqual(self.session.memory.table,(0,64,1))
        self.assertEqual(self.session.check.call_args_list.count(call("next")),2)
        self.assertEqual(self.bridge.use.call_count,2)
        self.bridge.workbench.assert_called_once_with("iron_pickaxe")
        self.bridge.close_table.assert_called_once()
        self.assertFalse(self.session.table_open)
        self.bridge.rotate.assert_called_once_with(25.,-8.)

    def test_existing_table_preferred_even_with_one_in_inventory(self):
        self.view["tables"] = [station()]
        craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.bridge.equip.assert_not_called()
        self.bridge.use.assert_called_once()
        self.bridge.workbench.assert_called_once_with("stone_pickaxe")
        self.assertFalse(self.session.table_open)

    def test_craft_furnace_at_an_existing_table(self):
        self.view["tables"] = [station()]
        self.view["counts"][3] = 8
        craft_pick(self.session,self.bridge,"furnace")
        self.bridge.workbench.assert_called_once_with("furnace")
        self.bridge.rotate.assert_called_once_with(25.,-8.)

    def test_furnace_uses_same_placement_without_replacing_table_memory(self):
        self.view["items"][0] = "furnace"
        self.session.memory.table = (0,64,2)
        self.assertEqual(place_station(self.session,self.bridge,self.read(),"furnace"),(0,64,1))
        self.assertEqual(self.placed,{(0,64,1):"furnace"})
        self.assertEqual(self.session.memory.table,(0,64,2))
        self.bridge.use.assert_called_once()

    def test_no_placement_over_tunnel_or_next_landing_after_restoring_route(self):
        recorded = self.session.memory.mine
        self.session.memory.mine = None
        cell(self.view,0,1,None)
        with patch("ix.mining._restore",return_value=recorded), self.assertRaises(NoSite):
            place_station(self.session,self.bridge,self.read())
        self.bridge.equip.assert_not_called()
        self.bridge.use.assert_not_called()

    def test_table_then_furnace_share_one_alcove(self):
        cell(self.view,0,2)
        craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.assertEqual(self.placed,{(0,64,2):"crafting_table"})
        cell(self.view,0,2,65)
        self.view["items"][0], self.view["counts"][0] = "furnace", 1
        with patch("ix.alcove.prepare") as clear:
            place_station(self.session,self.bridge,self.read(),"furnace",mining=True)
        clear.assert_not_called()
        self.assertEqual(self.placed,{(0,64,2):"crafting_table",(0,64,1):"furnace"})
        self.assertEqual(self.session.memory.table,(0,64,2))

    def test_do_not_signal_missing_site_after_only_five_inspections(self):
        for x in (-1,0,1):
            for z in (-1,1):
                cell(self.view,x,z)
        self.bridge.inspect.side_effect = ["fern"]*5 + ["air","crafting_table","crafting_table"]
        place_station(self.session,self.bridge,self.read())
        self.assertEqual(self.bridge.inspect.call_count,8)
        self.bridge.use.assert_called_once()

    def test_no_placement_on_return_jump_runout(self):
        # The first drop leaves the cell behind its takeoff for the return jump.
        self.session.memory.mine.path = [(0,64,0),(0,63,-1),(0,63,-2)]
        self.session.memory.mine.direction = (0,-1)
        for x in (-2,-1,1,2):
            cell(self.view,x,0,None)
        cell(self.view,0,-1,63)
        cell(self.view,0,-2,63)
        with self.assertRaises(NoSite):
            place_station(self.session,self.bridge,self.read())
        self.bridge.use.assert_not_called()

    def test_prepare_one_alcove_then_recheck_before_placement(self):
        cell(self.view,0,1,None)
        def prepare(session,bridge):
            cell(self.view,0,1)
            return (0,64,1)
        with patch("ix.alcove.prepare",side_effect=prepare) as clear:
            craft_pick(self.session,self.bridge,"stone_pickaxe")
        clear.assert_called_once_with(self.session,self.bridge)
        self.assertEqual(self.placed,{(0,64,1):"crafting_table"})

    def test_unconfirmed_alcove_or_fault_no_retry(self):
        cell(self.view,0,1,None)
        with patch("ix.alcove.prepare",return_value=(0,64,1)) as clear:
            with self.assertRaises(Fault):
                craft_pick(self.session,self.bridge,"stone_pickaxe")
            clear.assert_called_once()
            self.view["signals"]["inWater"] = True
            with self.assertRaises(Fault):
                craft_pick(self.session,self.bridge,"stone_pickaxe")
            clear.assert_called_once()
        self.bridge.use.assert_not_called()

    def test_wrong_or_blocked_crosshair_cannot_redirect_to_another_site(self):
        for change in (dict(safePlace=False), dict(hit=dict(x=-1,y=63,z=0,id="stone",face="up"))):
            def disturb(*args):
                self.face(*args)
                self.view.update(change)
            self.bridge.face.side_effect = disturb
            with self.assertRaises(Fault):
                craft_pick(self.session,self.bridge,"stone_pickaxe")
            self.bridge.use.assert_not_called()

    def test_missing_materials_unsupported_product_or_ambiguous_target_no_input(self):
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"stone_axe")
        self.view["counts"][2] = 2
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"iron_pickaxe")
        self.view["tables"] = [station(),station(3)]
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.bridge.equip.assert_not_called()
        self.bridge.use.assert_not_called()

    def test_placement_must_be_reachable_and_confirmed_before_open(self):
        def replaced():
            self.use()
            self.view["tables"] = [station(2)]
        self.bridge.use.side_effect = replaced
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.bridge.use.assert_called_once()
        self.bridge.workbench.assert_not_called()

    def test_unconfirmed_output_or_changed_save_never_rotates_or_retries(self):
        self.view["tables"] = [station()]
        self.bridge.workbench.side_effect = lambda product: made(product)
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.bridge.workbench.assert_called_once()
        self.bridge.workbench.side_effect = self.make
        self.bridge.close_table.side_effect = lambda: self.view.update(save="b"*64)
        with self.assertRaises(Fault):
            craft_pick(self.session,self.bridge,"stone_pickaxe")
        self.bridge.rotate.assert_not_called()

    def test_cancel_after_placement_prevents_open_or_additional_use(self):
        def check(op="poll"):
            if op == "next" and self.placed:
                raise Cancelled("stop")
        self.session.check.side_effect = check
        with self.assertRaises(Cancelled):
            craft_pick(self.session,self.bridge,"iron_pickaxe")
        self.bridge.use.assert_called_once()
        self.bridge.workbench.assert_not_called()
        self.bridge.rotate.assert_not_called()
