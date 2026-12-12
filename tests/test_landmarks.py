"""Geometry and ambiguity checks with synthetic client observations."""
import unittest

from ix.landmarks import choose


def door(x=0, z=10, **changes):
    return dict(dict(kind="door", id="oak_door", x=x, y=64, z=z, aim=65.35, open=False), **changes)


def chest(x=0, z=10, **changes):
    return dict(dict(kind="chest", id="chest", x=x, y=64, z=z, aim=64.44), **changes)


class Landmarks(unittest.TestCase):
    def setUp(self):
        # At 90 degrees vertical FOV, each block subtends 30 px ten blocks ahead.
        self.view = dict(x=.5, y=64, z=.5, eye=65.62, yaw=0, pitch=0, hit=None)
        self.box = (400,230,600,350)

    def pick(self, subject, *items, box=None):
        return choose(dict(self.view,landmarks=items), subject, (1000,600), 90, box)

    def test_prefer_central_item_and_fail_on_ties(self):
        self.assertIsNone(self.pick("chest"))
        self.assertEqual(self.pick("chest", chest(-3,5), door(), chest()), chest())
        self.assertIsNone(self.pick("chest",chest(1),chest(-1)))
        self.assertIsNone(self.pick("door",door(4,12),door(4,13)))

    def test_hit_on_upper_half_identifies_door_and_missing_object_is_never_used(self):
        self.view["hit"] = dict(id="oak_door", x=-1, y=65, z=3)
        self.assertEqual(self.pick("door",door(1,3),door(-1,3)), door(-1,3))
        self.assertIsNone(self.pick("door"))
        self.assertIsNone(self.pick("door",door(-1,3),box=(0,0,100,100)))
        self.view["hit"] = dict(id="chest",x=-1,y=64,z=3)
        self.assertEqual(self.pick("chest",chest(-1,3),chest(1,3)),chest(-1,3))

    def test_only_supported_landmarks_in_view(self):
        self.assertIsNone(self.pick("tree",door(),chest()))
        for item in (door(id="iron_door"),door(id="oak_trapdoor"),door(z=-1),
                     door(z=34),door(10,2),door(aim=float("nan"))):
            with self.subTest(item=item):
                self.assertIsNone(self.pick("door",item))
        self.assertIsNone(self.pick("chest",chest(id="trapped_chest")))
        self.assertEqual(self.pick("door",door(id="poplar_door")),door(id="poplar_door"))

    def test_render_distance_limits_loaded_landmarks(self):
        self.view["renderDistance"] = 160
        self.assertEqual(self.pick("door", door(z=150)), door(z=150))
        self.assertIsNone(self.pick("chest", chest(z=161)))
        self.view["renderDistance"] = float("inf")
        self.assertIsNone(self.pick("door", door()))

    def test_house_requires_one_door_matching_the_facade(self):
        self.assertIsNone(self.pick("house",door()))
        self.assertIsNone(self.pick("house",chest(),box=self.box))
        self.assertIsNone(self.pick("house",door(1),door(-1),box=self.box))
        self.assertEqual(self.pick("house",door(6),door(),box=self.box),door())
        # These both put an aim point in the box but the size or the bottom
        # of the panel indicates a different building.
        self.assertIsNone(self.pick("house",door(z=30),box=self.box))
        self.assertIsNone(self.pick("house",door(y=65,aim=66.35),box=(400,240,600,395)))

    def test_physical_panel_offset_and_camera_yaw(self):
        self.view["yaw"] = 90
        # Facing west, the player sees +Z to screen left. The slab's center
        # is on that side of its block, considerably off the block midpoint.
        panel = door(-5,0,open=True,aimX=-4.5,aimZ=.90625)
        self.assertEqual(self.pick("door",panel,box=(470,300,480,325)),panel)
        self.assertIsNone(self.pick("door",panel,box=(495,300,505,325)))

    def test_camera_pitch_moves_projected_landmark(self):
        self.view["pitch"] = 20
        self.assertIsNone(self.pick("house",door(),box=self.box))
        self.assertEqual(self.pick("house",door(),box=(400,115,600,245)), door())
