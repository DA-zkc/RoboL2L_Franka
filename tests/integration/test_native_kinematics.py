"""Real MuJoCo IK/collision witnesses, not a claim of a complete task solution."""
import os
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeKinematicsTest(unittest.TestCase):
    def setUp(self):
        import mujoco
        from task_generator.kinematics import find_pose_witness, check_local_sweep
        self.mj=mujoco;self.solve=find_pose_witness;self.sweep=check_local_sweep
        self.parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.0872665,
            damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,
            sweep_translation_step_m=.005,sweep_rotation_step_rad=.0349066,sweep_joint_step=.0349066)

    def scene(self,obstacle=None):
        block='' if obstacle is None else f'<geom name="obstacle" type="sphere" pos="{obstacle} 0 0" size=".04"/>'
        xml='<mujoco><option gravity="0 0 0"/><worldbody>'+block
        for i,axis in enumerate(('1 0 0','0 1 0','0 0 1')):
            xml+=f'<body name="link{i}"><joint type="slide" axis="{axis}" limited="true" range="-1 1"/>'
            xml+='<geom type="sphere" size=".01" mass=".1" contype="0" conaffinity="0"/>'
        xml+='<geom name="tip" type="sphere" size=".01" mass=".1"/><site name="eef"/>'+'</body>'*3+'</worldbody></mujoco>'
        m=self.mj.MjModel.from_xml_string(xml);d=self.mj.MjData(m);self.mj.mj_forward(m,d)
        return m,d

    def test_reachable_pose_produces_a_collision_checked_witness_without_changing_source(self):
        m,d=self.scene();q=d.qpos.copy()
        result=self.solve(m,d,0,[0,1,2],[.2,.1,.3],parameters=self.parameters,seed=4)
        self.assertEqual(result['status'],'pass');self.assertLessEqual(result['position_error_m'],.002)
        self.assertEqual(q.tolist(),d.qpos.tolist())
        sweep=self.sweep(m,d,0,[0,1,2],result['qpos'],parameters=self.parameters)
        self.assertEqual(sweep['status'],'pass');self.assertGreater(sweep['samples_checked'],1)

    def test_finite_ik_miss_is_unknown_not_a_proof_of_impossibility(self):
        m,d=self.scene();r=self.solve(m,d,0,[0,1,2],[.2,.1,2.0],parameters=self.parameters)
        self.assertEqual(r['status'],'unknown');self.assertEqual(r['reason'],'finite_ik_search_exhausted')

    def test_collision_at_target_and_in_the_middle_cannot_pass(self):
        m,d=self.scene(obstacle=.5)
        result=self.solve(m,d,0,[0,1,2],[.5,0,0],parameters=self.parameters)
        self.assertEqual(result['status'],'unknown')
        self.assertTrue(result['collision_rejections'])
        self.assertLessEqual(len(result['collision_rejections']),self.parameters['attempts'])
        self.assertTrue(result['collision_rejections'][0]['collision_evidence']['violating_contacts'])
        m,d=self.scene(obstacle=.25)
        result=self.solve(m,d,0,[0,1,2],[.5,0,0],parameters=self.parameters)
        self.assertEqual(result['status'],'pass')
        self.assertEqual(self.sweep(m,d,0,[0,1,2],result['qpos'],parameters=self.parameters)['status'],'unknown')

    def test_collision_inside_pose_tolerance_refines_instead_of_abandoning_attempt(self):
        m,d=self.scene(obstacle=.149995)
        parameters=dict(self.parameters,attempts=1,max_penetration_m=.000001)
        result=self.solve(m,d,0,[0,1,2],[.2,0,0],parameters=parameters)
        self.assertEqual(result['status'],'pass')
        self.assertLess(result['position_error_m'],.000001)

    def test_invalid_binding_is_not_a_search_miss(self):
        m,d=self.scene()
        with self.assertRaises(ValueError):self.solve(m,d,99,[0,1,2],[0,0,0],parameters=self.parameters)


if __name__=='__main__':unittest.main(verbosity=2)
