"""Check small alignment corrections with normal inertia and bunched ticks."""
import unittest
from ix import mining
from ix.desktop import Cancelled, Fault
from tests.test_travel import Motion


class StepMotion(Motion):
    def __init__(self, offset, ticks, missed=0):
        super().__init__()
        self.x -= offset
        self.ticks = ticks
        self.missed = missed
        self.session.press.side_effect = self.tap
        self.stair = mining.Staircase(4, [(0,64,0)])

    def read(self, query):
        if self.held:
            for _ in range(self.ticks-1):
                super().read(query)
        v = super().read(query)
        v["signals"]["dimension"] = "overworld"
        v["slippery"] = ["."*21]*21
        return v

    def tap(self, key, duration, *, travel):
        assert key == "q" and 0 < duration <= .05 and travel and not self.held
        if self.missed:
            self.missed -= 1
            return
        # A brief tap advances a single tick even if the next observation
        # arrives several ticks later. The usual inertia still applies.
        self.held = True
        try:
            super().read("terrain")
        finally:
            self.held = False


class Centering(unittest.TestCase):
    def test_delayed_feedback_does_not_bounce_between_edges(self):
        for distance in (.121, .2269, .299, .32, .49):
            for ticks in (1,2,3):
                with self.subTest(offset=distance,ticks=ticks):
                    m = StepMotion(distance,ticks,missed=1)
                    result = mining._center(m.session, m, m.stair)
                    self.assertTrue(mining._centered(result))
                    self.assertEqual(mining._feet(result), (0,64,0))
                    self.assertTrue(all(0<=x<1 and 0<=z<1 for x,z in m.path))
                    self.assertFalse(m.held)

    def test_cancelled_adjustment_never_repeats(self):
        m = StepMotion(.2269, 2)
        m.session.press.side_effect = Cancelled("stop")
        with self.assertRaises(Cancelled):
            mining._center(m.session, m, m.stair)
        self.assertEqual(m.session.press.call_count,1)
        self.assertFalse(m.held)

    def test_changed_tile_during_alignment_stops_before_tapping(self):
        m = StepMotion(.145,1)
        m.rotate = lambda yaw, pitch: setattr(m,"z",1.5)
        with self.assertRaises(Fault):
            mining._center(m.session,m,m.stair)
        m.session.press.assert_not_called()

    def test_slippery_tile_after_aiming_cancels_the_tap(self):
        m = StepMotion(.145,1)
        read = m.read
        def slippery(query):
            v = read(query)
            if len(m.path) >= 2:
                v["slippery"] = ["i"*21]*21
            return v
        m.read = slippery
        with self.assertRaises(Fault):
            mining._center(m.session, m, m.stair)
        m.session.press.assert_not_called()

    def test_no_retry_after_interrupting_the_settling_polls(self):
        m = StepMotion(.145,1)
        read = m.read
        def interrupt(query):
            if m.session.press.called:
                raise Cancelled("stop")
            return read(query)
        m.read = interrupt
        with self.assertRaises(Cancelled):
            mining._center(m.session, m, m.stair)
        m.session.press.assert_called_once()
        self.assertFalse(m.held)
