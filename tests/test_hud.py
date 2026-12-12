"""Test cue serialization without a live Minecraft client."""
from types import SimpleNamespace
import unittest

from ix.hud import publish


class Hud(unittest.TestCase):
    def setUp(self):
        self.bridge = SimpleNamespace(connection=SimpleNamespace(tick=5))

    def test_queue_does_not_consume_observation_or_append_actions(self):
        publish(self.bridge, "First step", "Preparing")
        publish(self.bridge, "Tree   ·   22.4 blocks away", "2/3 Jumping up", (-26, 65.5, 32.125))
        self.assertEqual(self.bridge.connection.hud, "2/3_Jumping_up Tree -26.000 65.500 32.125")
        self.assertEqual(self.bridge.connection.tick, 5)
        publish(self.bridge, "", "")
        self.assertEqual(self.bridge.connection.hud, "-")

    def test_invalid_destination_is_omitted(self):
        for point in ((1, 2), [1, 2, float("nan")], [1, -30_000_001, 2], [0, True, 1], "xyz", None):
            publish(self.bridge, "Making sticks   ·   1/2", "Crafting", point)
            self.assertEqual(self.bridge.connection.hud, "Crafting Making_sticks_-_1/2")

    def test_payload_is_bounded_and_stays_one_plain_line(self):
        point = (-30_000_000,)*3
        publish(self.bridge, "A\n|B §à_😃"*50, "b"*30, point)
        cue = self.bridge.connection.hud
        self.assertLessEqual(len(cue.encode("ascii")), 150)
        self.assertNotIn("|", cue)
        self.assertNotIn("\n", cue)
        self.assertEqual(len(cue.split()), 5)
