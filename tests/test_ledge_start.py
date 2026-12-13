"""A grounded player can overlap two floor heights at the start of a route."""
from copy import deepcopy
import unittest

from ix.desktop import Fault
from ix.terrain import Segment, plan, validate
from ix.travel import _move
from tests.test_terrain import cell, scene
from tests.test_travel import Motion


def ledge(x=1.07, height=63.):
    v = scene()
    v["x"] = x
    cell(v, 1, 0, height)
    return v


class LedgeStart(unittest.TestCase):
    def test_return_to_overlapping_upper_block_before_planning_the_rest(self):
        for height in (63., 63.5, 63.75):
            v = ledge(height=height)
            steps = plan(v, -2.5, .5, 0.)
            self.assertEqual(steps, [Segment(.5,.5,64.,"walk"), Segment(-2.5,.5,64.,"walk")])
            for x in (1.07, 1., .83, .6, .5):
                self.assertTrue(validate(dict(v,x=x),v,steps[0]))
            self.assertFalse(validate(dict(v, x=.96, grounded=False),v,steps[0]))

    def test_diagonal_corner_must_already_overlap_support(self):
        v = ledge(x=1.16)
        v["z"] = 1.14
        for x,z in ((0,1),(1,1)):
            cell(v,x,z,63.)
        step = plan(v, -3.5, -2.5, .1)[0]
        self.assertEqual(step, Segment(.5,.5,64.,"walk"))
        self.assertTrue(validate(v,v,step))
        cell(v,0,1,None)
        self.assertFalse(validate(v,v,step))
        with self.assertRaises(Fault):
            plan(v, -3.5, -2.5, .1)

    def test_unsupported_or_changed_edge_never_authorizes_a_step(self):
        for v in (ledge(x=1.30), ledge(height=None), ledge(height=62.),
                  dict(ledge(), grounded=False), dict(ledge(), flying=True)):
            with self.assertRaises(Fault):
                plan(v, -2.5, .5, 0.)
        start = ledge()
        for change in (lambda v: cell(v,0,0,None), lambda v: cell(v,1,0,63.,65.6),
                       lambda v: cell(v,1,0,None), lambda v: cell(v,1,0,62.),
                       lambda v: v.update(steps=[dict(x=0,z=0,facing="west")]),
                       lambda v: v.update(slippery=["i"*21]*21)):
            view = deepcopy(start)
            change(view)
            with self.assertRaises(Fault):
                plan(view, -2.5, .5, 0.)
            self.assertFalse(validate(view,start,Segment(.5,.5,64.,"walk")))

    def test_landing_recheck_with_real_walking_and_key_release(self):
        game = Motion()
        game.x = 1.08
        def sample():
            v = game.read("terrain")
            cell(v,1,0,63.)
            return v
        start = sample()
        step = plan(start,-3.5,.5,0.)[0]
        end = _move(game.session,game,sample,start,step)
        self.assertLess(abs(end["x"]-.5),.18)
        self.assertFalse(game.held)
        self.assertEqual(game.events[-1][0], "up")
