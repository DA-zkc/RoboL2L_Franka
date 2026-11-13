"""Real native carried-object sweep; deliberately separates geometry from dynamics."""
import os
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeAttachmentTests(unittest.TestCase):
    def setUp(self):
        import mujoco
        import numpy as np
        from task_generator.kinematics import check_attached_sweep
        self.mj=mujoco;self.np=np;self.check=check_attached_sweep
        self.parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.0872665,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.005,sweep_rotation_step_rad=.0349066,sweep_joint_step=.0349066)
    def scene(self,obstacle=False):
        block='<geom name="obstacle" type="box" pos=".25 0 .1" size=".025 .02 .02"/>' if obstacle else ''
        xml='<mujoco><option gravity="0 0 0"/><worldbody>'+block+'''<body name="hand"><joint name="arm" type="slide" axis="1 0 0" range="-1 1"/>
        <geom name="left" type="box" pos="0 .025 .1" size=".02 .005 .02" mass=".1"/>
        <geom name="right" type="box" pos="0 -.025 .1" size=".02 .005 .02" mass=".1"/>
        <site name="eef" pos="0 0 0"/></body><body name="payload" pos="0 0 .1"><freejoint name="payload_joint"/>
        <geom name="object" type="box" size=".02 .020001 .02" mass=".1"/></body></worldbody></mujoco>'''
        model=self.mj.MjModel.from_xml_string(xml);data=self.mj.MjData(model);self.mj.mj_forward(model,data)
        return model,data
    def invoke(self,m,d,target=None):
        if target is None:target=d.qpos.copy();target[0]=.5
        gid=lambda name:int(self.mj.mj_name2id(m,self.mj.mjtObj.mjOBJ_GEOM,name))
        return self.check(m,d,0,[0],target,object_joint_id=1,pad_geom_groups=[[gid('left')],[gid('right')]],object_geom_ids=[gid('object')],gripper_root_body_id=int(self.mj.mj_name2id(m,self.mj.mjtObj.mjOBJ_BODY,'hand')),parameters=self.parameters)
    def test_attachment_follows_eef_and_preserves_source(self):
        m,d=self.scene();before=d.qpos.copy();r=self.invoke(m,d)
        self.assertEqual(r['status'],'pass');self.assertGreater(r['samples_checked'],2)
        self.assertAlmostEqual(r['qpos'][1],.5);self.assertAlmostEqual(r['qpos'][3],.1)
        self.assertTrue(self.np.array_equal(d.qpos,before));self.assertEqual(d.time,0)
        self.assertEqual(r['scope'],'kinematic_attached_collision_witness_not_dynamic_grasp_proof')
    def test_object_collision_on_sweep_cannot_pass(self):
        m,d=self.scene(True);r=self.invoke(m,d)
        self.assertEqual(r['status'],'unknown');self.assertEqual(r['reason'],'candidate_attached_sweep_collision')
    def test_missing_bilateral_contact_is_unknown(self):
        m,d=self.scene();d.qpos[2]=.1;self.mj.mj_forward(m,d)
        r=self.invoke(m,d);self.assertEqual(r['status'],'unknown');self.assertEqual(r['reason'],'bilateral_gripper_contact_missing')
    def test_no_other_objects_or_fingers_can_teleport(self):
        m,d=self.scene();target=d.qpos.copy();target[1]=.3
        with self.assertRaisesRegex(ValueError,'nonrobot'):self.invoke(m,d,target)
        with self.assertRaisesRegex(ValueError,'free'):self.check(m,d,0,[0],d.qpos,object_joint_id=0,pad_geom_groups=[[0],[1]],object_geom_ids=[2],gripper_root_body_id=int(self.mj.mj_name2id(m,self.mj.mjtObj.mjOBJ_BODY,'hand')),parameters=self.parameters)
    def test_unrelated_pad_geom_cannot_claim_grasp(self):
        m,d=self.scene()
        with self.assertRaisesRegex(ValueError,'disjoint'):self.check(m,d,0,[0],d.qpos,object_joint_id=1,pad_geom_groups=[[0],[2]],object_geom_ids=[2],gripper_root_body_id=int(self.mj.mj_name2id(m,self.mj.mjtObj.mjOBJ_BODY,'hand')),parameters=self.parameters)

    def test_positive_contact_margin_gap_is_not_actual_touch(self):
        m,d=self.scene();m.geom_size[2,1]=.015;m.geom_margin[:]=.01
        self.mj.mj_forward(m,d)
        self.assertGreater(d.ncon,0)
        self.assertTrue(all(d.contact[i].dist>0 for i in range(d.ncon)))
        self.parameters['max_penetration_m']=.01
        result=self.invoke(m,d)
        self.assertEqual(result['status'],'unknown')
        self.assertEqual(result['reason'],'bilateral_gripper_contact_missing')

    def test_world_supports_cannot_act_as_gripper_pads(self):
        xml='''<mujoco><worldbody>
        <geom name="left" type="box" pos="0 .025 .1" size=".02 .005 .02"/>
        <geom name="right" type="box" pos="0 -.025 .1" size=".02 .005 .02"/>
        <body name="hand"><joint type="slide" axis="1 0 0" range="-1 1"/>
        <geom type="sphere" pos="0 0 .5" size=".01" mass=".1" contype="0" conaffinity="0"/>
        <site name="eef"/></body><body name="payload" pos="0 0 .1"><freejoint/>
        <geom name="object" type="box" size=".02 .020001 .02" mass=".1"/></body>
        </worldbody></mujoco>'''
        m=self.mj.MjModel.from_xml_string(xml);d=self.mj.MjData(m);self.mj.mj_forward(m,d)
        with self.assertRaisesRegex(ValueError,'gripper chain'):
            self.invoke(m,d)

    def test_common_attached_transport_uses_measured_contact_and_checks_carried_collision(self):
        from types import SimpleNamespace
        from task_generator.attached_path import measure_attached_transport
        for obstacle in (False,True):
            with self.subTest(obstacle=obstacle):
                model,data=self.scene(obstacle);before=data.qpos.copy()
                wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:self.mj.mj_name2id(model,getattr(self.mj.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
                robot=SimpleNamespace(robot_model=SimpleNamespace(joints=['arm']),gripper=SimpleNamespace(root_body='hand',joints=[]))
                binding={'body_id':int(wrapper.body_name2id('payload')),'joint_ids':[1],'geom_ids':{'object':int(wrapper.geom_name2id('object'))}}
                context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[robot]),bindings={'payload':binding},seed=1)
                morphology={'site_name':'eef','pad_geom_groups':[['left'],['right']]}
                target={'status':'pass','joint_values':{'payload_joint':[.5,0,.1,1,0,0,0]}}
                result=measure_attached_transport(context,{'subject':'payload'}, {'status':'pass','qpos':data.qpos.tolist()},target,morphology,parameters=self.parameters,heartbeat=lambda:None)
                self.assertEqual(result['status'],'unknown' if obstacle else 'pass')
                self.assertTrue(self.np.array_equal(data.qpos,before));self.assertEqual(data.time,0)

    def test_target_ik_checks_carried_object_at_destination_without_teleporting_source(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_generator.attached_path import measure_attached_transport
        from task_generator.kinematics import find_pose_witness
        model,data=self.scene();before=data.qpos.copy()
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:self.mj.mj_name2id(model,getattr(self.mj.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        robot=SimpleNamespace(robot_model=SimpleNamespace(joints=['arm']),gripper=SimpleNamespace(root_body='hand',joints=[]))
        context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[robot]),bindings={'payload':{'body_id':int(wrapper.body_name2id('payload')),'joint_ids':[1],'geom_ids':{'object':int(wrapper.geom_name2id('object'))}}},seed=1)
        target={'status':'pass','joint_values':{'payload_joint':[.5,0,.1,1,0,0,0]}}
        observed=[]
        def inspect(model,source,*args,**kwargs):
            observed.append(source.qpos.copy())
            self.assertAlmostEqual(source.qpos[1],.5,msg='target IK must collide against the carried object at its destination')
            from task_generator.kinematics import clone_native_data
            projected=clone_native_data(model,source);projected.qpos[0]=.25
            self.mj.mj_forward(model,projected)
            self.assertIn('state_projector',kwargs)
            kwargs['state_projector'](model,projected)
            self.assertAlmostEqual(projected.qpos[1],.25,msg='collision scene must follow the achieved hand, not the nominal target')
            return find_pose_witness(model,source,*args,**kwargs)
        with patch('task_generator.kinematics.find_pose_witness',side_effect=inspect):
            result=measure_attached_transport(context,{'subject':'payload'},{'status':'pass','qpos':before.tolist()},target,{'site_name':'eef','pad_geom_groups':[['left'],['right']]},parameters=self.parameters,heartbeat=lambda:None)
        self.assertTrue(observed);self.assertEqual(result['status'],'pass')
        self.assertEqual(data.qpos.tolist(),before.tolist())
