import math
import unittest
from task_generator.geometry import transform_bounds


class GeometryTest(unittest.TestCase):
    def test_rotated_translated_bounds_use_half_extents_and_center_offset(self):
        lower,upper=transform_bounds([1,0,0],[.1,.2,.3],[[0,-1,0],[1,0,0],[0,0,1]],[.2,.3,.4])
        for a,b in zip(lower,[0,1.2,.1]):self.assertAlmostEqual(a,b)
        for a,b in zip(upper,[.4,1.4,.7]):self.assertAlmostEqual(a,b)

    def test_oblique_box_is_conservative_in_world_axes(self):
        v=math.sqrt(.5)
        lo,hi=transform_bounds([0,0,0],[1,2,3],[[v,-v,0],[v,v,0],[0,0,1]],[0,0,0])
        self.assertAlmostEqual(hi[0],3*v);self.assertAlmostEqual(hi[1],3*v)
        self.assertEqual(lo[2],-3);self.assertEqual(hi[2],3)

    def test_nonfinite_negative_or_invalid_rotation_cannot_make_usable_bounds(self):
        for center,size,rotation in ([0,0,float('nan')],[1,1,1],[[1,0,0],[0,1,0],[0,0,1]]),([0,0,0],[-1,1,1],[[1,0,0],[0,1,0],[0,0,1]]),([0,0,0],[1,1,1],[[2,0,0],[0,1,0],[0,0,1]]):
            with self.assertRaises(ValueError):transform_bounds(center,size,rotation,[0,0,0])
