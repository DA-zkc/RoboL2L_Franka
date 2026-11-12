import math
from types import SimpleNamespace
import unittest

class NativeFrameGeometryTests(unittest.TestCase):
    def test_rotated_box_is_bounded_directly_in_target_frame(self):
        from runtime_plugins.tg_generated_env.parts import collision_bounds_in_frame
        c=math.sqrt(.5);rotation=[[c,-c,0],[c,c,0],[0,0,1]]
        model=SimpleNamespace(nbody=2,ngeom=1,body_parentid=[0,0],geom_bodyid=[1],geom_contype=[1],geom_conaffinity=[1],geom_type=[6],geom_aabb=[[0,0,0,.1,.03,.02]])
        data=SimpleNamespace(geom_xpos=[[1.,2.,3.]],geom_xmat=[[v for row in rotation for v in row]])
        bounds=collision_bounds_in_frame(model,data,1,origin=[1.,2.,3.],rotation=rotation)
        for actual,expected in zip(bounds['upper_m'],[.1,.03,.02]):self.assertAlmostEqual(actual,expected)
        self.assertEqual(bounds['geom_ids'],[0])
