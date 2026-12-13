"""Exercise the first-pickaxe path with moving drops and guarded table use."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ix.blocks import _inventory, _craft
from ix.desktop import Fault
from ix.harvest import collect, pickup, pick_up_wood
from ix.station import place, open_table, close_table
from ix.workbench import plan_tools, make_tools
from tests.test_harvest import Grove, item
from tests.test_workbench import made


class DemoCrafting(unittest.TestCase):
    def test_only_cut_the_missing_logs_then_fetch_a_tracked_drop(self):
        for n in (1,2,3):
            with self.subTest(n=n):
                grove = Grove()
                grove.give_logs = False
                grove.session.harvest_limit = n
                def spawn(hit):
                    Grove.break_block(grove,hit)
                    if len(grove.broken) == n:
                        grove.drops = [item(z=10,number=n)]
                grove.break_block = spawn
                collect(grove.session,grove,selector="nearest")
                self.assertEqual(grove.broken,[("oak_log",y) for y in (65,64,66)[:n]])
                self.assertEqual(grove.counts[0],n)
                self.assertFalse(grove.drops)
                self.assertFalse(grove.held)

    def test_stop_after_missing_logs_arrive_in_a_merged_stack(self):
        grove = Grove()
        grove.add("oak_log",1)
        grove.session.harvest_limit = 2
        grove.drops = [item(z=3,number=2),item(z=7,number=3,entity=2)]
        pick_up_wood(grove.session,grove)
        self.assertEqual(grove.counts[0],3)
        self.assertEqual([d["entity"] for d in grove.drops],[2])
        self.assertFalse(grove.held)

    def test_single_log_on_stump_reached_from_open_ground(self):
        grove = Grove()
        grove.trunk.remove(65)
        grove.drops = [dict(item(z=7,number=1),y=65.)]
        self.assertEqual(pickup(grove.session,grove),1)
        self.assertLess(grove.z,7.)
        self.assertFalse(grove.held)

    def test_missing_pickup_never_claims_goal_materials(self):
        grove = Grove()
        grove.session.harvest_limit = 2
        grove.give_logs = False
        with self.assertRaisesRegex(Fault,"0 of 2"):
            collect(grove.session,grove,selector="nearest")
        grove.session.report.assert_not_called()
        self.assertFalse(grove.held)

    def test_no_more_than_requested_even_when_starting_with_a_full_slot(self):
        grove = Grove()
        grove.items,grove.counts = ["oak_log"]+["stone"]*35,[62]+[64]*35
        grove.session.harvest_limit = 2
        collect(grove.session,grove)
        self.assertEqual(grove.counts[0],64)
        self.assertEqual(len(grove.broken),2)

    def test_table_can_use_verified_side_plot_to_finish_the_pickaxe(self):
        grove = Grove()
        session = grove.session
        session.harvest_limit = 3
        session.memory = SimpleNamespace(table=None)
        session.table_open = False
        collect(session,grove)

        def take(name,count):
            slot = grove.items.index(name)
            self.assertGreaterEqual(grove.counts[slot],count)
            grove.counts[slot] -= count
            if not grove.counts[slot]:
                grove.items[slot] = "air"

        def craft(before,target):
            if target == "planks":
                take("oak_log",1)
                grove.add("oak_planks",4)
                return made("oak_planks",4)
            count = 4 if target == "stick" else 1
            take("oak_planks",2 if target == "stick" else 4)
            grove.add(target,count)
            return made(target,count)

        grove.craft = craft
        for target in ("planks","planks","planks","stick","crafting_table"):
            _craft(session,grove,target)
        self.assertEqual(_inventory(grove.read()),{"oak_planks":6,"stick":4,"crafting_table":1})
        table = dict(x=2,y=64,z=7,aimX=2.5,aim=64.5,aimZ=7.5)
        def observe(view):
            held = grove.items[grove.selected]
            view.update(offhand="air",heldBlock=held,reach=4.5,
                        plots=[dict(x=0,y=63,z=9,soil="dirt",top="fern",clear=False),
                               dict(x=2,y=63,z=7,soil="grass_block",top="air",clear=True)],
                        tables=[table] if session.memory.table else [])
            if "safeBreak" in view:
                on_patch = grove.last_aim == (2,64,7)
                view["safePlace"] = on_patch and held == "crafting_table"
                if on_patch:
                    view["hit"] = dict(x=2,y=63,z=7,id="grass_block",face="up")
            if session.memory.table:
                view["hit"] = dict(x=2,y=64,z=7,id="crafting_table",face="west")
        grove.disturb = observe
        grove.use = Mock(side_effect=lambda: take("crafting_table",1) if not session.memory.table else None)
        grove.inspect = Mock(return_value="crafting_table")
        grove.table_open = Mock(return_value=True)
        grove.close_table = Mock()
        place(session,grove)
        self.assertEqual(session.memory.table,(2,64,7))
        batches = plan_tools(grove.read(),("wooden_pickaxe",))
        self.assertEqual(batches,("wooden_pickaxe",))
        def workbench(product):
            self.assertTrue(session.table_open)
            take("oak_planks",3)
            take("stick",2)
            grove.add(product,1)
            return made(product)
        grove.workbench = workbench
        open_table(session,grove)
        make_tools(session,grove,batches)
        close_table(session,grove)
        self.assertEqual(grove.use.call_count,2)
        self.assertEqual(_inventory(grove.read()),{"wooden_pickaxe":1,"oak_planks":3,"stick":2})
        self.assertFalse(session.table_open)
