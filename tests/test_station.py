"""Exercise crafting table controls against recorded-shape observations."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ix.desktop import Cancelled, Fault
from ix.station import close_table, include_pointed_table, open_table, place


def station(z=2):
    return dict(x=0,y=64,z=z,aimX=.5,aim=64.5,aimZ=z+.5)


def hit(z=2):
    return dict(x=0,y=64,z=z,id="crafting_table",face="north")


class Stations(unittest.TestCase):
    def setUp(self):
        self.session = Mock(table_open=False, memory=SimpleNamespace(table=None))
        self.view = dict(world=3, tick=10, x=.5, y=64., z=.5, yaw=0., eye=65.62, reach=4.5,
                         grounded=True, flying=False, offhand="air", selected=0,
                         items=["air","crafting_table"]+["air"]*34,
                         safePlace=False, heldBlock="air", hit=None, tables=[station()],
                         plots=[dict(x=0,y=63,z=2,soil="dirt",top="air",clear=True)])
        self.bridge = Mock()
        def read(query="state"):
            self.view["tick"] += 1
            return deepcopy(self.view)
        self.bridge.read.side_effect = read
        self.bridge.equip.side_effect = lambda item: self.view.update(selected=1,heldBlock=item)
        self.bridge.select.side_effect = lambda slot: self.view.update(selected=slot)
        self.bridge.inspect.return_value = "crafting_table"
        self.bridge.table_open.return_value = True
        self.bridge.face.side_effect = self.aim

    def aim(self,x,y,z):
        if y == 64.:
            self.view.update(hit=dict(x=0,y=63,z=2,id="dirt",face="up"),safePlace=True)
        else:
            self.view.update(hit=hit(int(z-.5)))

    def test_auto_aim_equip_and_verify_placement(self):
        place(self.session,self.bridge)
        self.bridge.equip.assert_called_once_with("crafting_table")
        self.bridge.face.assert_called_once_with(.5,64.,2.5)
        self.bridge.use.assert_called_once()
        self.bridge.inspect.assert_called_with(0,64,2)
        self.assertEqual(self.bridge.inspect.call_count,2)
        self.assertEqual(self.session.memory.table,(0,64,2))

    def test_clear_top_already_targeted_wins_over_plot(self):
        self.view.update(hit=dict(x=1,y=63,z=1,id="stone",face="up"),safePlace=True)
        place(self.session,self.bridge)
        self.bridge.face.assert_not_called()
        self.bridge.inspect.assert_called_with(1,64,1)
        self.assertEqual(self.session.memory.table,(1,64,1))

    def test_blocked_unsteady_or_changed_target_never_clicks(self):
        for change in (dict(grounded=False),dict(offhand="shield"),dict(safePlace=False),
                       dict(world=11),dict(x=.61),dict(selected=4),dict(tick=8),
                       dict(hit=dict(x=1,y=63,z=2,id="dirt",face="up"))):
            with self.subTest(change=change), self.assertRaises(Fault):
                self.setUp()
                def disturb(*args):
                    self.aim(*args)
                    self.view.update(change)
                self.bridge.face.side_effect = disturb
                place(self.session,self.bridge)
            self.bridge.use.assert_not_called()
            self.assertIsNone(self.session.memory.table)

    def test_predicted_block_rolled_back_never_retries_or_remembers(self):
        self.bridge.inspect.side_effect = ["crafting_table","air"]
        with self.assertRaises(Fault):
            place(self.session,self.bridge)
        self.bridge.use.assert_called_once()
        self.assertIsNone(self.session.memory.table)
        self.session.report.assert_not_called()

    def test_open_and_close_real_selected_table(self):
        self.view["selected"] = 1
        open_table(self.session,self.bridge)
        self.bridge.select.assert_called_once_with(0)
        self.bridge.face.assert_called_once_with(.5,64.5,2.5)
        self.bridge.use.assert_called_once()
        self.assertTrue(self.session.table_open)
        close_table(self.session,self.bridge)
        self.assertFalse(self.session.table_open)
        self.bridge.close_table.assert_called_once()
        with self.assertRaises(Fault):
            close_table(self.session,self.bridge)
        self.bridge.close_table.assert_called_once()

    def _partial_table(self):
        # The table center and top are behind leaves, but a lower point on
        # its near face is under the player's crosshair, one block away.
        self.view.update(z=1.4, eye=65.6, pitch=53.130102, tables=[], hit=hit(),
                         signals=dict(crosshair=dict(id="crafting_table", kind="block", distance=1.)))
        read = self.bridge.read.side_effect
        def observe(query):
            view = read(query)
            include_pointed_table(view)
            return view
        self.bridge.read.side_effect = observe

    def test_use_visible_lower_face_when_canopy_hides_table_center(self):
        self._partial_table()
        open_table(self.session,self.bridge)
        self.bridge.face.assert_not_called()
        self.bridge.use.assert_called_once()
        self.assertTrue(self.session.table_open)
        self.assertEqual(self.session.memory.table, (0,64,2))

    def test_crosshair_table_requires_matching_ray_reach_and_a_second_fresh_hit(self):
        for change in (dict(hit=hit(3)), dict(hit=dict(hit(), face="south")), dict(x=2.),
                       dict(yaw=90.), dict(reach=.98), dict(signals={}),
                       dict(pitch=float("inf")), dict(yaw=None), dict(reach=float("nan")),
                       dict(hit=dict(hit(), face=[])), dict(hit=dict(hit(), x=False)),
                       dict(signals=dict(crosshair=dict(kind="entity",id="crafting_table",distance=1.))),
                       dict(signals=dict(crosshair=dict(kind="block",id="crafting_table",distance=2.)))):
            with self.subTest(change=change), self.assertRaises(Fault):
                self.setUp()
                self._partial_table()
                self.view.update(change)
                open_table(self.session,self.bridge)
            self.bridge.use.assert_not_called()
        self.setUp()
        self._partial_table()
        self.view["selected"] = 1
        self.bridge.select.side_effect = lambda slot: self.view.update(selected=slot, hit=None)
        with self.assertRaises(Fault):
            open_table(self.session,self.bridge)
        self.bridge.use.assert_not_called()

    def test_full_hotbar_uses_stick_instead_of_block(self):
        self.view["items"][:9] = ["dirt"]*8+["stick"]
        open_table(self.session,self.bridge)
        self.bridge.select.assert_called_once_with(8)
        self.bridge.use.assert_called_once()

    def test_ambiguous_tables_require_memory_or_crosshair(self):
        self.view["tables"].append(station(3))
        with self.assertRaises(Fault):
            open_table(self.session,self.bridge)
        self.bridge.face.assert_not_called()
        self.session.memory.table = (0,64,3)
        open_table(self.session,self.bridge)
        self.bridge.face.assert_called_once_with(.5,64.5,3.5)
        close_table(self.session,self.bridge)
        self.view.update(hit=hit(2))
        open_table(self.session,self.bridge)
        self.bridge.face.assert_called_with(.5,64.5,2.5)
        self.assertEqual(self.session.memory.table,(0,64,2))

    def test_lost_or_wrong_table_never_clicks(self):
        for change in (dict(hit=hit(3)),dict(tables=[]),dict(world=4),dict(flying=True),
                       dict(selected=1),dict(signals=dict(crouching=True))):
            with self.subTest(change=change), self.assertRaises(Fault):
                self.setUp()
                def disturb(*args):
                    self.aim(*args)
                    self.view.update(change)
                self.bridge.face.side_effect = disturb
                open_table(self.session,self.bridge)
            self.bridge.use.assert_not_called()
            self.assertFalse(self.session.table_open)

    def test_unconfirmed_or_cancelled_use_does_not_mark_open(self):
        self.bridge.table_open.return_value = False
        with self.assertRaises(Fault):
            open_table(self.session,self.bridge)
        self.bridge.use.assert_called_once()
        self.assertFalse(self.session.table_open)
        self.session.check.side_effect = Cancelled("stopped")
        with self.assertRaises(Cancelled):
            open_table(self.session,self.bridge)
        self.bridge.use.assert_called_once()
        self.assertFalse(self.session.table_open)

    def test_failed_close_does_not_assume_play_resumed(self):
        self.session.table_open = True
        self.bridge.close_table.side_effect = Fault("Still open")
        with self.assertRaises(Fault):
            close_table(self.session,self.bridge)
        self.assertTrue(self.session.table_open)
        self.session.report.assert_not_called()
