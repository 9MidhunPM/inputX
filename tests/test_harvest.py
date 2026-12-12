"""Run harvest and pickup against a ticking inventory and the actual path planner."""
import math
import unittest
from unittest.mock import Mock

from ix.commands import parse
from ix.desktop import Cancelled, Fault
from ix.harvest import collect, pickup, pick_up_wood
from ix.tree_goal import _plan_tree
from tests.test_terrain import cell
from tests.test_travel import Motion


class Grove(Motion):
    def __init__(self):
        super().__init__()
        self.face = self.aim
        self.equip = Mock(side_effect=self.equip_tool)
        self.tree = dict(x=0, y=64, z=7, height=5, id="oak_log", aim=65.5)
        self.trunk = set(range(64,69))
        self.items = ["air"]*36
        self.counts = [0]*36
        self.drops = []
        self.selected = 0
        self.broken = []
        self.obstruction = None
        self.natural = False
        self.give_logs = True
        self.consume = True
        self.last_aim = None
        self.drop_tick = 0

    def equip_tool(self, name):
        self.selected = self.items.index(name)

    def aim(self, x,y,z):
        self.last_aim = (math.floor(x), math.floor(y), math.floor(z))
        self.rotate(math.degrees(math.atan2(self.x-x,z-self.z)), 0)

    def add(self, name, count):
        slot = self.items.index(name if name in self.items else "air")
        self.items[slot] = name
        self.counts[slot] += count

    def break_block(self, hit):
        assert not self.held
        self.broken.append((hit["id"],hit["y"]))
        if hit["id"] == "oak_log":
            self.trunk.remove(hit["y"])
            if self.give_logs:
                self.add("oak_log",1)
        else:
            self.obstruction = None

    def inspect(self,x,y,z):
        return "oak_log" if x == 0 and z == 7 and y in self.trunk else "air"

    def read(self, query="state"):
        view = super().read(query)
        if self.consume:
            for d in self.drops.copy():
                if math.hypot(self.x-d["x"],self.z-d["z"]) < 1.1:
                    self.drops.remove(d)
                    self.add(d["id"],d["count"])
                    self.drop_tick = view["tick"]
        view.update(items=self.items.copy(), counts=self.counts.copy(), drops=self.drops.copy(),
                    selected=self.selected, creative=False, trees=[self.tree.copy()])
        if query == "block":
            pos = self.last_aim
            if self.pitch < -85 and self.trunk:
                assert math.hypot(self.x-.5,self.z-7.5) < .31
                pos = (0,min(self.trunk),7)
            x,y,z = pos
            view["hit"] = self.obstruction or dict(x=x,y=y,z=z,id=self.inspect(x,y,z),face="north")
            view.update(safeBreak=True,naturalLeaf=self.natural)
        if query == "terrain" and abs(view["x"]) < 10 and abs(view["z"]-7)<10:
            if not self.trunk or min(self.trunk) >= 66:
                cell(view,0,7,64,66)
            else:
                cell(view,0,7,None)
        self.disturb(view)
        return view


def item(z=5, name="oak_log", number=3, entity=1):
    return dict(x=.5,y=64.,z=z+.5,id=name,count=number,entity=entity)


class Harvest(unittest.TestCase):
    def test_mining_nearest_ignores_a_farther_tree_in_the_crosshair(self):
        grove = Grove()
        def aimed_at_other(view):
            if "safeBreak" not in view:
                view["trees"].insert(0,dict(grove.tree,x=2,z=11))
                view["hit"] = dict(x=2,y=65,z=11,id="oak_log")
        grove.disturb = aimed_at_other
        cmd = parse("mine the cloest tree")
        self.assertEqual(cmd.action,"harvest")
        collect(grove.session,grove,selector=cmd.selector)
        self.assertEqual(grove.session.plan_target,("tree",(0,64,7)))
        self.assertEqual(len(grove.broken),5)

    def test_mining_nearest_keeps_previously_pinned_tree(self):
        grove = Grove()
        _plan_tree(grove.session,grove.read("trees"),selector="nearest")
        grove.disturb = lambda v: v["trees"].insert(0,dict(grove.tree,x=1,z=4))
        collect(grove.session,grove,selector="nearest")
        self.assertEqual(grove.session.plan_target,("tree",(0,64,7)))
        self.assertEqual(len(grove.broken),5)

    def test_tied_or_replaced_trees_never_start_harvesting(self):
        for variant in ("tie","lost","species","height"):
            grove = Grove()
            if variant == "tie":
                grove.disturb = lambda v: v["trees"].append(dict(grove.tree,x=7,z=0))
            else:
                _plan_tree(grove.session,grove.read("trees"),selector="nearest")
                grove.tree.update({"lost":{"x":1},"species":{"id":"birch_log"},"height":{"height":4}}[variant])
            with self.subTest(variant=variant), self.assertRaises(Fault):
                collect(grove.session,grove,selector="nearest")
            self.assertFalse(grove.events)
            self.assertFalse(grove.broken)

    def test_walk_to_tree_then_collect_one_pinned_column_and_level_camera(self):
        grove = Grove()
        collect(grove.session,grove)
        self.assertEqual(grove.broken,[("oak_log",i) for i in (65,64,66,67,68)])
        self.assertEqual(grove.session.plan_target,("tree",(0,64,7)))
        self.assertEqual(grove.counts[0],5)
        self.assertLess(abs(grove.pitch),25)
        self.assertFalse(grove.held)

    def test_low_canopy_uses_an_axis_and_a_one_block_corridor(self):
        grove = Grove()
        grove.x, grove.z = 1.5, 2.5
        grove.tree["aim"] = 64.45
        grove.natural = True
        grove.obstruction = dict(x=0,y=65,z=5,id="oak_leaves",face="north")
        def canopy(v):
            if "terrain" not in v:
                return
            for x in range(-2,3):
                for z in range(5,10):
                    if not x and z <= 7 and not grove.obstruction:
                        continue
                    cell(v,x,z,None)
        grove.disturb = canopy
        collect(grove.session,grove)
        x,_ = min(grove.path,key=lambda p:abs(p[1]-5))
        self.assertLess(abs(x-.5),.2)
        self.assertEqual(grove.broken[0],("oak_leaves",65))
        self.assertFalse(grove.held)

    def test_axe_collects_at_most_six_reachable_logs(self):
        grove = Grove()
        grove.tree["height"] = 9
        grove.trunk.update(range(69,73))
        grove.add("stone_axe",1)
        collect(grove.session,grove,axe=True)
        self.assertEqual(len(grove.broken),6)
        self.assertEqual(grove.trunk,{70,71,72})
        grove.equip.assert_called_once_with("stone_axe")

    def test_only_clear_matching_natural_leaves_or_grass_on_the_ray(self):
        for name,natural in (("oak_leaves",True),("tall_grass",False)):
            grove = Grove()
            grove.natural = natural
            grove.obstruction = dict(x=0,y=65,z=6,id=name,face="north")
            collect(grove.session,grove)
            self.assertEqual(grove.broken[0],(name,65))
        for name,natural,z in (("oak_leaves",False,6),("birch_leaves",True,6),
                               ("oak_leaves",True,4),("oak_planks",False,6)):
            grove = Grove()
            grove.obstruction = dict(x=0,y=65,z=z,id=name,face="north")
            grove.natural = natural
            with self.assertRaises(Fault):
                collect(grove.session,grove)
            self.assertFalse(grove.broken)

    def test_refuse_creative_inventory_full_and_changed_destination(self):
        for kind in ("creative","full","other"):
            grove = Grove()
            if kind == "creative":
                grove.disturb = lambda v: v.update(creative=True)
            if kind == "other":
                grove.session.plan_target = ("tree",(1,64,7))
            if kind == "full":
                grove.items = ["stone"] * 36
            with self.assertRaises(Fault):
                collect(grove.session,grove)
            self.assertFalse(grove.events)
            self.assertFalse(grove.broken)

    def test_named_axe_required_and_rechecked_for_every_log(self):
        grove = Grove()
        with self.assertRaisesRegex(Fault,"axe"):
            collect(grove.session,grove,axe=True)
        self.assertFalse(grove.events)
        grove.items[4],grove.counts[4] = "stone_axe",1
        def lose_tool(v):
            if len(grove.broken) == 2:
                v["items"][4] = "air"
        grove.disturb = lose_tool
        with self.assertRaisesRegex(Fault,"tool"):
            collect(grove.session,grove,axe=True)
        grove.equip.assert_called_once_with("stone_axe")
        self.assertEqual(len(grove.broken),2)

    def test_cancel_after_one_block_and_no_silent_success_without_drops(self):
        grove = Grove()
        def cancel(view):
            if grove.broken:
                raise Cancelled("stop")
        grove.disturb = cancel
        with self.assertRaises(Cancelled):
            collect(grove.session,grove)
        self.assertEqual(len(grove.broken),1)
        self.assertFalse(grove.held)
        grove = Grove()
        grove.give_logs = False
        with self.assertRaisesRegex(Fault,"0 of 5"):
            collect(grove.session,grove)
        grove.session.report.assert_not_called()

    def test_wrong_hit_before_break_aborts(self):
        grove = Grove()
        def shift(v):
            if "safeBreak" in v and grove.session.progress.call_args.args[-1] == "Harvesting":
                v["hit"]["x"] = 1
        grove.disturb = shift
        with self.assertRaises(Fault):
            collect(grove.session,grove)
        self.assertFalse(grove.broken)


class Pickup(unittest.TestCase):
    def test_multiple_stacks_are_counted_and_key_released_by_pickup_tick(self):
        grove = Grove()
        grove.drops = [item(3),item(6,"birch_log",2,2),item(10,"birch_log",1,3)]
        self.assertEqual(pickup(grove.session,grove),5)
        self.assertEqual(len(grove.drops),1)
        self.assertFalse(grove.held)
        # The last item may enter pickup range during the coast after key-up.
        self.assertEqual(grove.events[-1][0],"up")
        self.assertLessEqual(grove.events[-1][1],grove.drop_tick)

    def test_pickup_counts_only_requested_items(self):
        grove = Grove()
        grove.drops = [item(2),item(4,"cobblestone",2,2)]
        self.assertEqual(pickup(grove.session,grove,"cobblestone"),2)
        self.assertFalse(grove.held)

    def test_pickup_cancellation_during_motion_releases_forward(self):
        grove = Grove()
        grove.drops = [item()]
        def cancel(view):
            if view["tick"] >= 8:
                raise Cancelled("focus lost")
        grove.disturb = cancel
        with self.assertRaises(Cancelled):
            pick_up_wood(grove.session,grove)
        self.assertEqual(grove.events[-1][0],"up")
        self.assertFalse(grove.held)

    def test_lost_item_or_no_pickup_does_not_report_success(self):
        for mode in ("vanished","moved","stuck"):
            grove = Grove()
            grove.drops = [item()]
            grove.consume = False
            def change(view):
                if view["tick"] >= 8:
                    if mode == "vanished":
                        view["drops"] = []
                    elif mode == "moved":
                        view["drops"] = [item(7)]
            grove.disturb = change
            with self.assertRaises(Fault):
                pick_up_wood(grove.session,grove)
            grove.session.report.assert_not_called()
            self.assertFalse(grove.held)

    def test_no_drop_does_not_move_or_invent_logs(self):
        grove = Grove()
        grove.drops = [item(name="cobblestone")]
        self.assertEqual(pickup(grove.session,grove),0)
        self.assertFalse(grove.events)
