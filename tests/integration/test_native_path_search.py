"""Real native obstacle detours and carried geometry, without state mutation."""
import os
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativePathSearchTests(unittest.TestCase):
    def setUp(self):
        import mujoco
        self.mj=mujoco
        self.p=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.0872665,
            damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,
            sweep_translation_step_m=.005,sweep_rotation_step_rad=.0349066,sweep_joint_step=.0349066)

    def scene(self,carried=False):
        if carried:
            hand='<geom name="left" type="box" pos="0 .025 .1" size=".02 .005 .02" mass=".1"/><geom name="right" type="box" pos="0 -.025 .1" size=".02 .005 .02" mass=".1"/>'
            payload='<body name="payload" pos="0 0 .1"><freejoint/><geom name="object" type="box" size=".02 .020001 .02" mass=".1"/></body>'
        else:hand='<geom name="tip" type="sphere" pos="0 0 .1" size=".01" mass=".1"/>';payload=''
        xml='<mujoco><option gravity="0 0 0"/><worldbody><geom name="obstacle" type="box" pos=".25 0 .1" size=".025 .02 .02"/><body name="hand"><joint type="slide" axis="1 0 0" range="-1 1"/><joint type="slide" axis="0 1 0" range="-1 1"/>'+hand+'<site name="eef"/></body>'+payload+'</worldbody></mujoco>'
        m=self.mj.MjModel.from_xml_string(xml);d=self.mj.MjData(m);self.mj.mj_forward(m,d);return m,d

    def test_robot_detour_checks_all_edges_and_preserves_source(self):
        from task_generator.kinematics import check_local_sweep
        from task_generator.path_search import find_local_path
        m,d=self.scene();before=d.qpos.copy();target=before.copy();target[0]=.5
        self.assertEqual(check_local_sweep(m,d,0,[0,1],target,parameters=self.p)['status'],'unknown')
        result=find_local_path(m,d,0,[0,1],target,parameters=self.p,seed=9)
        self.assertEqual(result['status'],'pass');self.assertGreater(len(result['segments']),1)
        self.assertEqual(result['reason'],'native_checked_joint_detour')
        self.assertTrue(all(s['status']=='pass' for s in result['segments']))
        self.assertEqual(d.qpos.tolist(),before.tolist());self.assertEqual(result['qpos'],target.tolist())

    def test_carried_object_detour_keeps_measured_attachment(self):
        from task_generator.kinematics import check_attached_sweep
        from task_generator.path_search import find_attached_path
        m,d=self.scene(True);before=d.qpos.copy();target=before.copy();target[0]=.5
        gid=lambda n:int(m.geom(n).id)
        binding=dict(object_joint_id=2,pad_geom_groups=[[gid('left')],[gid('right')]],
                     object_geom_ids=[gid('object')],gripper_root_body_id=int(m.body('hand').id),parameters=self.p)
        self.assertEqual(check_attached_sweep(m,d,0,[0,1],target,**binding)['status'],'unknown')
        result=find_attached_path(m,d,0,[0,1],target,seed=9,**binding)
        self.assertEqual(result['status'],'pass');self.assertGreater(len(result['segments']),1)
        self.assertAlmostEqual(result['qpos'][2],.5);self.assertAlmostEqual(result['qpos'][3],0.)
        self.assertEqual(d.qpos.tolist(),before.tolist());self.assertEqual(d.time,0.)
        bad=target.copy();bad[2]=.2
        with self.assertRaisesRegex(ValueError,'nonrobot'):find_attached_path(m,d,0,[0,1],bad,**binding)

    def test_obstructed_endpoint_cannot_be_bypassed(self):
        from task_generator.path_search import find_local_path
        m,d=self.scene();target=d.qpos.copy();target[0]=.25
        result=find_local_path(m,d,0,[0,1],target,parameters=self.p,seed=9)
        self.assertEqual(result['status'],'unknown')

    def test_valid_endpoints_separated_by_native_wall_keep_complete_original_search(self):
        from task_generator.kinematics import clone_native_data,check_local_sweep
        from task_generator.path_search import find_local_path
        m,d=self.scene();g=m.geom('obstacle').id
        m.geom_size[g,1]=2.;m.geom_aabb[g,3:]=m.geom_size[g]
        import numpy as np
        m.geom_rbound[g]=float(np.linalg.norm(m.geom_size[g]));self.mj.mj_forward(m,d)
        target=d.qpos.copy();target[0]=.5;end=clone_native_data(m,d);end.qpos[:]=target;self.mj.mj_forward(m,end)
        p=dict(self.p,attempts=2,max_iterations=20)
        self.assertEqual(check_local_sweep(m,d,0,[0,1],d.qpos,parameters=p)['status'],'pass')
        self.assertEqual(check_local_sweep(m,end,0,[0,1],target,parameters=p)['status'],'pass')
        result=find_local_path(m,d,0,[0,1],target,parameters=p,seed=9)
        self.assertEqual(result['status'],'unknown')
        self.assertEqual(result['reason'],'finite_checked_path_search_exhausted')
        self.assertEqual(result['attempts_used'],40)

