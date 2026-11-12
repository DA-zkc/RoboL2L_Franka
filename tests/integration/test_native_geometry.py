"""Actual compiled collision bounds, independent of approximate XML sites."""
import os
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo')
class NativeGeometryTest(unittest.TestCase):
    def setUp(self):
        import mujoco
        from task_generator.geometry import body_collision_bounds
        self.mj=mujoco;self.bounds=body_collision_bounds

    def model(self,body):
        m=self.mj.MjModel.from_xml_string('<mujoco><worldbody>'+body+'</worldbody></mujoco>')
        d=self.mj.MjData(m);self.mj.mj_forward(m,d);return m,d

    def test_rotated_box_uses_actual_compiled_extent(self):
        m,d=self.model('<body pos=".2 .3 .4" euler="0 0 90"><geom type="box" size=".01 .02 .03" mass="1"/>'
            '<site name="misleading_top" pos="0 0 5"/></body>')
        b=self.bounds(m,d,1)
        for actual,expected in zip(b['lower_m'],[.18,.29,.37]):self.assertAlmostEqual(actual,expected)
        for actual,expected in zip(b['upper_m'],[.22,.31,.43]):self.assertAlmostEqual(actual,expected)
        self.assertEqual(b['scope'],'conservative_collision_bounds_not_cavity_or_grasp_proof')

    def test_child_colliders_included_visual_and_unrelated_geometry_excluded(self):
        m,d=self.model('<body><geom type="sphere" size=".01"/><geom pos="5 0 0" type="sphere" size="1" contype="0" conaffinity="0"/>'
            '<body pos=".1 0 0"><geom type="sphere" size=".02"/></body></body>'
            '<body pos="10 0 0"><geom type="sphere" size="1"/></body>')
        b=self.bounds(m,d,1)
        self.assertEqual(len(b['geom_ids']),2);self.assertAlmostEqual(b['upper_m'][0],.12)

    def test_bounds_follow_native_joint_state_without_mutating_it(self):
        m,d=self.model('<body><joint type="slide" axis="1 0 0"/><geom type="box" size=".01 .02 .03" mass="1"/></body>')
        d.qpos[0]=.5;self.mj.mj_forward(m,d);before=d.qpos.copy();b=self.bounds(m,d,1)
        self.assertAlmostEqual(b['lower_m'][0],.49);self.assertEqual(before.tolist(),d.qpos.tolist())

    def test_missing_collision_and_infinite_plane_are_not_usable_bounds(self):
        for geom in ('<geom type="sphere" size=".1" contype="0" conaffinity="0"/>','<geom type="plane" size="1 1 .1"/>'):
            m,d=self.model('<body>'+geom+'</body>')
            with self.assertRaises(ValueError):self.bounds(m,d,1)


if __name__=='__main__':unittest.main(verbosity=2)
