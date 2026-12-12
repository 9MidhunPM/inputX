"""Offline interaction tests with recorded-shape observation dictionaries."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from ix.blocks import craft_plan, perform
from ix.commands import Command, parse
from ix.desktop import Cancelled, Fault


def view():
    return dict(world=1, tick=42, x=.5, y=64., z=.5, flying=False, grounded=True,
                hit=dict(x=0,y=63,z=2,id="dirt",face="up"), selected=1, offhand="air",
                safePlace=True, safeBreak=True, heldBlock="stone",
                items=["air","stone"]+["air"]*34, counts=[0,10]+[0]*34)


class Interactions(unittest.TestCase):
    def setUp(self):
        self.session, self.bridge = Mock(), Mock()
        self.state = view()
        def read(query="state"):
            self.state["tick"] += 1
            return deepcopy(self.state)
        self.bridge.read.side_effect = read

    def act(self, text):
        perform(self.session, self.bridge, parse(text))

    def test_no_payloads_or_invalid_slots(self):
        for cmd in (Command("use", target="chest"), Command("attack"), Command("place", target="lava"),
                    Command("break", target="block", seconds=3), Command("craft", target="anything"),
                    Command("select", target="10"), Command("select", target="0"), Command("select", target="")):
            with self.assertRaises(Fault):
                perform(self.session, self.bridge, cmd)
        self.assertFalse(self.bridge.mock_calls)

    def test_break_and_verify_exact_coordinates_even_when_aim_changes(self):
        hit = self.state["hit"]
        self.bridge.break_block.side_effect = lambda _: self.state.update(hit=None)
        self.bridge.inspect.side_effect = ["dirt", "air", "air"]
        self.act("break that block")
        self.bridge.break_block.assert_called_once_with(hit)
        self.bridge.inspect.assert_called_with(0,63,2)
        self.session.report.assert_called_once_with("Broke one dirt")

    def test_place_verifies_above_ground(self):
        self.bridge.inspect.side_effect = ["air", "stone", "stone"]
        self.act("place a block")
        self.bridge.use.assert_called_once()
        self.bridge.inspect.assert_called_with(0,64,2)
        self.session.report.assert_called_once_with("Placed one stone")

    def test_mine_alone_breaks_exactly_one_verified_block(self):
        self.bridge.inspect.return_value = "air"
        self.act("mine")
        self.bridge.break_block.assert_called_once_with(self.state["hit"])
        self.bridge.face.assert_not_called()

    def test_only_aimed_dirt_or_grass_is_eligible(self):
        self.bridge.inspect.return_value = "air"
        for block in ("stone", "oak_log", "sand", "short_grass", "air"):
            self.state["hit"]["id"] = block
            for phrase in ("mine dirt", "mine the dirt block", "mine the dirt blocks", "dig the dirt"):
                with self.subTest(block=block, phrase=phrase), self.assertRaisesRegex(Fault, "Aim at dirt"):
                    self.act(phrase)
        self.bridge.break_block.assert_not_called()
        self.state["hit"]["id"] = "grass_block"
        self.act("mine the dirt block")
        self.bridge.break_block.assert_called_once_with(self.state["hit"])

    def test_dirt_row_checks_every_ray_stays_put_and_restores_aim(self):
        self.state.update(yaw=13., pitch=38.)
        self.bridge.inspect.return_value = "air"
        def face(x, y, z):
            self.state["hit"] = dict(x=int(x-.5), y=63, z=2, id="dirt", face="up")
        self.bridge.face.side_effect = face
        self.act("mine the dirt blocks")
        self.assertEqual([c.args[0]["x"] for c in self.bridge.break_block.call_args_list], [0, -1, 1])
        self.bridge.rotate.assert_called_once_with(13., 38.)
        self.session.press.assert_not_called()
        self.session.report.assert_called_once_with("Mined 3 dirt blocks within reach")

    def test_empty_hand_can_receive_dirt_but_not_a_new_tool_mid_row(self):
        for pickup in ("dirt", "iron_pickaxe"):
            self.bridge.reset_mock()
            self.state = view()
            self.state.update(yaw=0., pitch=34.)
            self.state["items"][1] = "air"
            self.bridge.inspect.return_value = "air"
            def aim(x, y, z):
                self.state["items"][1] = pickup
                self.state["hit"] = dict(view()["hit"], x=int(x-.5))
            self.bridge.face.side_effect = aim
            if pickup == "dirt":
                self.act("mine the dirt blocks")
                self.assertEqual(self.bridge.break_block.call_count, 3)
            else:
                with self.assertRaisesRegex(Fault, "held item changed"):
                    self.act("mine the dirt blocks")
                self.assertEqual(self.bridge.break_block.call_count, 1)

    def test_dirt_row_skips_wrong_or_unverified_neighbors(self):
        self.state.update(yaw=0., pitch=40.)
        self.bridge.inspect.return_value = "air"
        for change in (dict(x=0), dict(z=3), dict(face="south"), dict(id="stone")):
            self.bridge.reset_mock()
            self.state["hit"] = view()["hit"]
            def face(x, y, z):
                self.state["hit"] = dict(view()["hit"], x=int(x-.5)) | change
            self.bridge.face.side_effect = face
            self.act("mine the dirt blocks")
            self.bridge.break_block.assert_called_once_with(view()["hit"])

    def test_cancelled_dirt_row_never_aims_again(self):
        self.state.update(yaw=0., pitch=40.)
        self.bridge.inspect.return_value = "air"
        self.session.check.side_effect = [None, Cancelled("stop")]
        with self.assertRaises(Cancelled):
            self.act("mine the dirt blocks")
        self.bridge.break_block.assert_called_once()
        self.bridge.face.assert_not_called()
        self.bridge.rotate.assert_not_called()

    def test_picture_mining_rechecks_the_chosen_block_and_face(self):
        from ix.pictures import catalog
        pages, choices = catalog(self.state)
        self.assertIn("mining", pages)
        self.assertIn("details", pages)
        cards = pages["mining"]["cards"]
        self.assertEqual([choices[c["index"]].text for c in cards], ["mine", "mine the dirt blocks"])
        for card in cards:
            self.assertTrue(card["confirm"])
            self.assertNotIn("pin", card)
            target = choices[card["index"]]
            self.session.plan_target = target.pin
            for delta in ({"z":3}, {"id":"stone"}, {"face":"east"}):
                self.state["hit"] = view()["hit"] | delta
                with self.assertRaisesRegex(Fault, "crosshair moved"):
                    self.act(target.text)
        self.bridge.break_block.assert_not_called()
        self.state["safeBreak"] = False
        self.assertNotIn("mining", catalog(self.state)[0])
        self.state["safeBreak"] = True
        self.state["hit"] = view()["hit"] | {"id":"stone"}
        self.assertEqual(len(catalog(self.state)[0]["mining"]["cards"]), 1)

    def test_no_repeat_on_unconfirmed_changes_or_rollback(self):
        for observed in (["air"]*6, ["stone","air"], ["oak_log"]):
            self.bridge.reset_mock()
            self.bridge.inspect.side_effect = observed
            with self.assertRaises(Fault):
                self.act("place block")
            self.bridge.use.assert_called_once()
            self.session.report.assert_not_called()

    def test_reject_unsafe_stale_moving_and_changed_targets(self):
        for action in ("place", "break"):
            conditions = [dict(grounded=False),dict(flying=True),dict(hit=None),
                          dict(safeBreak=False,safePlace=False),dict(tick=42),dict(world=2),
                          dict(hit=dict(self.state["hit"], id="chest")),dict(x=.7),dict(selected=0)]
            for fields in conditions:
                with self.subTest(action=action,fields=fields), self.assertRaises(Fault):
                    self.bridge.read.side_effect = [view(), {**view(),"tick":43,**fields}]
                    self.act(action+" block")
        self.bridge.break_block.assert_not_called()
        self.bridge.use.assert_not_called()

    def test_never_dig_under_feet_or_place_with_wrong_hand_or_on_side(self):
        self.state["hit"]["z"] = 0
        with self.assertRaises(Fault):
            self.act("break block")
        self.bridge.break_block.assert_not_called()
        for fields in (dict(offhand="other"), dict(heldBlock="air"),
                       dict(hit=dict(self.state["hit"],face="north"))):
            self.state = {**view(), **fields}
            with self.assertRaises(Fault):
                self.act("place block")
        self.bridge.use.assert_not_called()

    def test_cancel_before_use(self):
        self.session.check.side_effect = Cancelled("Stopped")
        with self.assertRaises(Cancelled):
            self.act("place block")
        self.bridge.use.assert_not_called()

    def test_opens_closed_door_only_once(self):
        self.state["hit"].update(id="oak_door",y=65)
        door = dict(x=0,y=64,z=2,wood=True,open=False,visible=True)
        self.state["doors"] = [door]
        self.bridge.use_door.side_effect = lambda _: door.update(open=True)
        self.act("open the door")
        self.session.report.assert_called_with("Opened the door")
        self.act("open the door")
        self.session.report.assert_called_with("The door is already open")
        self.bridge.use_door.assert_called_once()
        door["wood"] = False
        with self.assertRaises(Fault):
            self.act("open the door")

    def test_open_requires_same_selected_door_including_lower_half_y(self):
        self.state["hit"].update(id="oak_door", y=65)
        door = dict(x=0,y=64,z=2,wood=True,open=False,visible=True)
        self.state["doors"] = [door]
        for kind in ("door", "house"):
            for coords in ((1,64,2), (0,65,2), (0,64,3)):
                with self.subTest(kind=kind, coords=coords):
                    self.session.plan_target = (kind, coords)
                    with self.assertRaises(Fault):
                        self.act("open the door")
                    self.bridge.use_door.assert_not_called()
        self.session.plan_target = ("house", (0,64,2))
        self.bridge.use_door.side_effect = lambda _: door.update(open=True)
        self.act("open the door")
        self.bridge.use_door.assert_called_once()

    def test_hotbar_and_sapling_selection_without_placement(self):
        self.bridge.select.side_effect = lambda n: self.state.update(selected=n)
        self.act("select slot nine")
        self.bridge.select.assert_called_once_with(8)
        self.state["items"][20] = "oak_sapling"
        def swap(_,src,dest):
            items = self.state["items"]
            self.assertEqual((src,dest,items[dest]),(20,8,"air"))
            items[src],items[dest] = items[dest], items[src]
        self.bridge.prepare_sapling.side_effect = swap
        self.act("equip a sapling")
        self.assertEqual(self.state["items"][8], "oak_sapling")
        self.bridge.use.assert_not_called()

    def test_verify_exact_materials_and_result_count_for_each_recipe(self):
        for phrase, inputs, product, count in (
                ("craft planks", [("oak_log",1)], "oak_planks",4),
                ("make sticks", [("oak_planks",1),("birch_planks",1)], "stick",4),
                ("craft a crafting table", [("birch_planks",4)], "crafting_table",1),
                ("craft torches", [("charcoal",1),("stick",1)], "torch",4)):
            with self.subTest(phrase=phrase):
                self.state = view()
                self.state["items"][5],self.state["counts"][5] = product,2
                for i,(material,n) in enumerate(inputs,10):
                    self.state["items"][i],self.state["counts"][i] = material,n
                def recipe(state,target):
                    self.assertEqual(state["tick"],self.state["tick"])
                    for idx in range(10,10+len(inputs)):
                        self.state["items"][idx],self.state["counts"][idx] = "air",0
                    self.state["counts"][5] += count
                    return dict(craft="done",product=product,count=count)
                self.bridge.craft.side_effect = recipe
                self.act(phrase)
        self.assertEqual(self.session.report.call_count,4)

    def test_missing_inventory_delta_never_reported_as_success(self):
        self.state["items"][10], self.state["counts"][10] = "oak_log", 1
        self.bridge.craft.return_value = dict(craft="done",product="oak_planks",count=4)
        with self.assertRaises(Fault):
            self.act("craft planks")
        self.bridge.craft.assert_called_once()
        self.session.report.assert_not_called()

    def test_one_request_can_make_missing_sticks_and_planks(self):
        self.state["items"][10:12] = ["oak_log","charcoal"]
        self.state["counts"][10:12] = [1,1]
        batches = []
        def recipe(state, target):
            batches.append(target)
            product = "oak_planks" if target == "planks" else target
            items, counts = self.state["items"], self.state["counts"]
            if target == "planks":
                items[10], counts[10] = product,4
            elif target == "stick":
                counts[10] -= 2
                items[12], counts[12] = product,4
            else:
                counts[12] -= 1
                items[11], counts[11] = product,4
            return dict(craft="done", product=product, count=4)
        self.bridge.craft.side_effect = recipe
        self.act("make torches")
        self.assertEqual(batches, ["planks","stick","torch"])
        self.session.report.assert_called_once_with("Made 4 torches")

    def test_crafting_run_reserves_materials_and_reuses_leftovers(self):
        self.state["items"][9:11] = ["oak_log","coal"]
        self.state["counts"][9:11] = [1,2]
        self.assertEqual(craft_plan(self.state,["stick","torch","torch"]),
                         ["planks","stick","torch","torch"])
        with self.assertRaises(Fault):
            craft_plan(self.state,["crafting_table","stick"])
        self.state["counts"][9] = 2
        self.assertEqual(craft_plan(self.state,["crafting_table","stick"]),
                         ["planks","crafting_table","planks","stick"])

    def test_changed_inventory_between_batches_aborts_the_rest(self):
        self.state["items"][9],self.state["counts"][9] = "oak_log",1
        def recipe(state, target):
            self.state["items"][9],self.state["counts"][9] = "oak_planks",4
            return dict(craft="done",product="oak_planks",count=4)
        self.bridge.craft.side_effect = recipe
        read = self.bridge.read.side_effect
        def changed():
            if self.bridge.read.call_count == 3:
                self.state["counts"][9] += 1
            return read()
        self.bridge.read.side_effect = changed
        with self.assertRaisesRegex(Fault, "between recipes"):
            self.act("craft sticks")
        self.bridge.craft.assert_called_once()
        self.session.report.assert_not_called()

    def test_missing_ingredients_give_a_hint_without_starting_crafting(self):
        self.state["items"][10],self.state["counts"][10] = "stripped_oak_log",1
        self.state["items"][11],self.state["counts"][11] = "oak_planks",1
        for phrase, ingredient in (("craft planks","log"), ("craft sticks","planks"),
                                   ("craft a crafting table","planks"), ("craft torches","charcoal")):
            with self.assertRaisesRegex(Fault, ingredient):
                self.act(phrase)
        self.bridge.craft.assert_not_called()
