import unittest
from runtime_plugins.tg_generated_env.functional_geometry import box_support_faces
class FunctionalGeometryTests(unittest.TestCase):
    def test_exact_rotated_box_faces_remain_right_handed_and_physical(self):
        faces=box_support_faces([1,2,3],[[0,-1,0],[1,0,0],[0,0,1]],[.1,.2,.3])
        self.assertEqual(len(faces),6)
        self.assertEqual({tuple(round(x,5) for x in f['position_m']) for f in faces},{(1,1.9,3),(1,2.1,3),(1.2,2,3),(.8,2,3),(1,2,2.7),(1,2,3.3)})
        from task_generator.geometry import transform_bounds
        for f in faces:transform_bounds([0,0,0],[0,0,0],f['rotation'],f['position_m'])
    def test_invalid_rotation_is_not_a_support_certificate(self):
        with self.assertRaises(ValueError):box_support_faces([0,0,0],[[1,0,0],[0,1,0],[0,0,-1]],[1,1,1])
