"""Exercise planting decisions with observations only. No game controls."""
import copy
import unittest
from unittest.mock import Mock

from ix.desktop import Cancelled, Fault
from ix.plant import plant


def plot(x=0, z=2):
    return dict(x=x, y=63, z=z, soil="grass_block", top="air", clear=True)


class Garden:
    def __init__(self):
        self.site = plot()
        self.view = dict(x=.5, y=64., z=.5, yaw=0., pitch=0., eye=65.62, reach=4.5,
                         tick=101, world=4, grounded=True, flying=False, offhand="air",
                         hit=None, items=["air"]*36, selected=4,
                         plots=[plot(0,-2), plot(3,0), plot(1,2), self.site])
        self.view["items"][1] = "oak_sapling"
        self.prepare_sapling = Mock(side_effect=self.swap)
        self.select = Mock(side_effect=lambda i: self.view.update(selected=i))
        self.face = Mock(side_effect=self.aim)
        self.use = Mock(side_effect=self.place)
        self.rotate = Mock()

    def read(self, query):
        assert query == "plot"
        self.view["tick"] += 1
        return copy.deepcopy(self.view)

    def swap(self, view, src, dest):
        assert view["tick"] == self.view["tick"]
        items = self.view["items"]
        assert items[dest] == "air"
        items[src], items[dest] = items[dest], items[src]

    def aim(self, x, y, z):
        self.view.update(pitch=37., hit=dict(x=x-.5, y=y-1, z=z-.5, face="up", id="grass_block"))

    def place(self):
        self.site.update(clear=False, top=self.view["items"][self.view["selected"]])


class Plant(unittest.TestCase):
    def setUp(self):
        self.session = Mock()

    def test_exact_planting_and_camera(self):
        garden = Garden()
        plant(self.session, garden)
        garden.prepare_sapling.assert_not_called()
        garden.select.assert_called_once_with(1)
        garden.face.assert_called_once_with(.5,64.,2.5)
        garden.use.assert_called_once()
        garden.rotate.assert_called_once_with(0.,12.)
        self.session.report.assert_called_once_with("Planted one oak sapling")

    def test_uses_held_item_and_respects_manual_turn(self):
        garden = Garden()
        garden.view["items"][4] = "birch_sapling"
        garden.view["yaw"] = -90
        garden.site = garden.view["plots"][1]
        def place():
            garden.place()
            garden.view.update(yaw=-85)
        garden.use.side_effect = place
        plant(self.session, garden)
        garden.select.assert_not_called()
        garden.face.assert_called_once_with(3.5,64.,.5)
        garden.rotate.assert_not_called()
        self.session.report.assert_called_once_with("Planted one birch sapling")

    def test_storage_swap_only_to_empty_slot(self):
        garden = Garden()
        items = garden.view["items"]
        items[:9] = ["stone"] * 9
        items[7], items[31] = "air", "spruce_sapling"
        plant(self.session, garden)
        self.assertEqual(garden.prepare_sapling.call_args.args[1:], (31, 7))
        self.assertEqual(items[31], "air")
        self.assertEqual(items[4], "stone")
        garden.select.assert_called_once_with(7)
        garden.use.assert_called_once()

    def test_bad_initial_state_causes_no_actions(self):
        for condition in ("airborne", "flying", "offhand", "behind", "too far", "blocked", "missing", "full"):
            with self.subTest(condition=condition), self.assertRaises(Fault):
                garden = Garden()
                view = garden.view
                if condition == "airborne":
                    view["grounded"] = False
                elif condition == "flying":
                    view["flying"] = True
                elif condition == "offhand":
                    view["offhand"] = "bucket"
                elif condition == "behind":
                    view["plots"] = [plot(0,-2), plot(3,0)]
                elif condition == "too far":
                    view["plots"] = [plot(0,5)]
                elif condition == "blocked":
                    view["plots"] = [dict(plot(),clear=False), dict(plot(),top="water")]
                elif condition == "missing":
                    view["items"][1] = "stick"
                else:
                    view["items"][:9] = ["stone"]*9
                    view["items"][11] = "oak_sapling"
                try:
                    plant(self.session, garden)
                finally:
                    for op in (garden.select, garden.prepare_sapling, garden.face, garden.use):
                        op.assert_not_called()

    def test_revalidate_before_click(self):
        for condition in ("miss", "face", "other", "hand", "top", "world", "stale", "moved"):
            with self.subTest(condition=condition):
                garden = Garden()
                view = garden.view
                def change(*coords):
                    garden.aim(*coords)
                    if condition == "miss":
                        view["hit"] = None
                    if condition == "face":
                        view["hit"]["face"] = "south"
                    if condition == "other":
                        view["hit"]["x"] += 1
                    if condition == "hand":
                        view["items"][1] = "bucket"
                    if condition == "top":
                        garden.site["top"] = "short_grass"
                    if condition == "world":
                        view["world"] += 1
                    if condition == "stale":
                        view["tick"] -= 1
                    if condition == "moved":
                        view["z"] -= 1
                garden.face.side_effect = change
                with self.assertRaises(Fault):
                    plant(self.session, garden)
                garden.use.assert_not_called()

    def test_unverified_placement_never_retries(self):
        for top in ("air","birch_sapling","stone"):
            with self.subTest(top=top):
                garden = Garden()
                garden.use.side_effect = lambda: garden.site.update(top=top)
                with self.assertRaises(Fault):
                    plant(self.session, garden)
                garden.use.assert_called_once()
                garden.rotate.assert_not_called()
                self.session.report.assert_not_called()

    def test_stop_before_click(self):
        garden = Garden()
        def cancel(*coords):
            garden.aim(*coords)
            self.session.check.side_effect = Cancelled("stop")
        garden.face.side_effect = cancel
        with self.assertRaises(Cancelled):
            plant(self.session, garden)
        garden.use.assert_not_called()
