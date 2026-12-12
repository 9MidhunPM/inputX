"""Workbench plans and guarded result checks without game input."""
import unittest
from unittest.mock import Mock, call

from ix.desktop import Cancelled, Fault
from ix.workbench import make_tools, plan_tools


def stock(**counts):
    return dict(items=list(counts)+["air"]*(36-len(counts)),
                counts=list(counts.values())+[0]*(36-len(counts)))


def made(product, count=1):
    return dict(craft="done", product=product, count=count)


class Workbench(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock()
        self.session = Mock(table_open=True)

    def test_starter_pick_reuses_explicit_sticks(self):
        for request in (["stick","wooden_pickaxe"], ["wooden_pickaxe"]):
            batches = plan_tools(stock(oak_log=2), request)
            self.assertEqual(batches, ("planks","stick","planks","wooden_pickaxe"))
        self.assertEqual(plan_tools(stock(birch_planks=5), ["stick","wooden_pickaxe"]),
                         ("stick","wooden_pickaxe"))
        self.assertEqual(plan_tools(stock(spruce_planks=3,stick=2), ["wooden_axe"]),
                         ("wooden_axe",))

    def test_two_tools_need_one_batch_of_sticks_and_six_stones(self):
        tools = ["stone_pickaxe","stone_axe"]
        for state in (stock(stick=4,cobblestone=5), stock(stick=2,cobblestone=12),
                      stock(cobblestone=6,stripped_oak_log=1)):
            with self.assertRaises(Fault):
                plan_tools(state,tools)
        self.assertEqual(plan_tools(stock(stick=4,cobblestone=6),tools),tuple(tools))
        batches = plan_tools(stock(oak_log=1,cobblestone=12),tools)
        self.assertEqual(batches, ("planks","stick",*tools))
        self.bridge.workbench.side_effect = [made("oak_planks",4), made("stick",4),
                                              made("stone_pickaxe"), made("stone_axe")]
        make_tools(self.session, self.bridge, batches)
        self.assertEqual(self.bridge.workbench.call_args_list, [call(b) for b in batches])
        self.session.report.assert_called_once()

    def test_invalid_batch_cannot_start(self):
        for products in [[], "stone_axe", ["stick","arbitrary"], ["stick"]*16]:
            with self.assertRaises(Fault):
                make_tools(self.session, self.bridge, products)
        self.session.table_open = False
        with self.assertRaises(Fault):
            make_tools(self.session,self.bridge,["stick"])
        self.bridge.workbench.assert_not_called()

    def test_stale_or_unexpected_result_stops_before_second_recipe(self):
        for result in (made("wooden_axe"),made("stone_pickaxe",True),made("stone_pickaxe",2),
                       dict(craft="waiting"),dict(craft="failed",reason="table closed")):
            self.bridge.workbench.reset_mock()
            self.bridge.workbench.return_value = result
            with self.assertRaises(Fault):
                make_tools(self.session,self.bridge,["stone_pickaxe","stone_axe"])
            self.bridge.workbench.assert_called_once_with("stone_pickaxe")
            self.session.report.assert_not_called()

    def test_no_retry_on_stop(self):
        self.bridge.workbench.return_value = made("stick",4)
        self.session.check.side_effect = [None,Cancelled("stop")]
        with self.assertRaises(Cancelled):
            make_tools(self.session,self.bridge,["stick","stone_axe"])
        self.bridge.workbench.assert_called_once_with("stick")
        self.session.report.assert_not_called()
