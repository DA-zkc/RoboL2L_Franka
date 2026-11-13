"""Preserve frozen sweep evidence while avoiding unused preprojection dynamics."""
import hashlib
import os
from pathlib import Path
import types
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class AttachedSweepForwardTests(unittest.TestCase):
    def setUp(self):
        import mujoco
        import numpy as np
        from task_generator import kinematics
        self.mj=mujoco;self.np=np;self.live=kinematics
        path=Path(__file__).parents[1]/'fixtures'/'kinematics-b26-reference.txt'
        source=path.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(),'49d7461cafc4fdb3252450bd12f4a55bedad2eba7d2f723a93cf6c16f39daa71')
        self.frozen=types.ModuleType('frozen_kinematics_b26')
        exec(compile(source,str(path),'exec'),self.frozen.__dict__)
        self.p=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.005,sweep_rotation_step_rad=.03,sweep_joint_step=.03)

    def scene(self,hinge=False,obstacle=False,shape='box'):
        joint='type="hinge" axis="0 0 1"' if hinge else 'type="slide" axis="1 0 0"'
        block='<geom type="box" pos=".25 0 .1" size=".025 .02 .02"/>' if obstacle else ''
        payload='type="box" size=".02 .020001 .02"' if shape=='box' else 'type="ellipsoid" size=".02 .020001 .02"'
        model=self.mj.MjModel.from_xml_string('<mujoco><option gravity="0 0 0"/><worldbody>'+block+'<body name="hand"><joint name="arm" '+joint+' range="-1 1"/><geom name="left" type="box" pos="0 .025 .1" size=".02 .005 .02" mass=".1"/><geom name="right" type="box" pos="0 -.025 .1" size=".02 .005 .02" mass=".1"/><site/></body><body pos="0 0 .1"><freejoint/><geom name="payload" '+payload+' mass=".1"/></body></worldbody><actuator><motor joint="arm"/></actuator></mujoco>')
        data=self.mj.MjData(model);self.mj.mj_forward(model,data)
        target=data.qpos.copy();target[0]=.5
        args=dict(object_joint_id=1,pad_geom_groups=[[model.geom('left').id],[model.geom('right').id]],object_geom_ids=[model.geom('payload').id],gripper_root_body_id=model.body('hand').id,parameters=self.p)
        return model,data,target,args

    def compare(self,model,data,target,args):
        fields=('qpos','qvel','ctrl','qacc_warmstart','qfrc_applied','xfrc_applied','act','mocap_pos','mocap_quat','userdata')
        before={k:getattr(data,k).copy() for k in fields};time=data.time
        old=self.frozen.check_attached_sweep(model,data,0,[0],target,**args)
        new=self.live.check_attached_sweep(model,data,0,[0],target,**args)
        self.assertEqual(new,old)
        for key,value in before.items():self.np.testing.assert_array_equal(getattr(data,key),value)
        self.assertEqual(data.time,time)
        return new

    def test_one_full_forward_per_sample_retains_identical_collision_witness(self):
        from unittest.mock import patch
        model,data,target,args=self.scene();args['parameters']=dict(self.p,sweep_translation_step_m=1.,sweep_rotation_step_rad=1.)
        forward=self.mj.mj_forward
        with patch.object(self.mj,'mj_forward',wraps=forward) as measured:
            result=self.live.check_attached_sweep(model,data,0,[0],target,**args)
        self.assertEqual(result['status'],'pass')
        # Initial contact validation needs one complete forward; each measured
        # sample needs one after placing the payload at the achieved hand pose.
        self.assertEqual(measured.call_count,result['samples_checked']+1)
        self.compare(model,data,target,args)

    def test_full_evidence_matches_frozen_for_geometry_and_state_variants(self):
        for hinge in (False,True):
            for obstacle in (False,True):
                for shape in ('box','ellipsoid'):
                    with self.subTest(hinge=hinge,obstacle=obstacle,shape=shape):
                        model,data,target,args=self.scene(hinge,obstacle,shape)
                        data.qvel[:]=.13;data.ctrl[:]=.7;data.qfrc_applied[:]=.11
                        data.xfrc_applied[:]=.12;data.qacc_warmstart[:]=.17
                        self.compare(model,data,target,args)
                        target[0]=1.01;self.compare(model,data,target,args)
                        data.qpos[2]=.1;self.mj.mj_forward(model,data)
                        self.assertEqual(self.compare(model,data,data.qpos.copy(),args)['reason'],'bilateral_gripper_contact_missing')

    def test_active_native_callback_preserves_original_forward_calls(self):
        model,data,target,args=self.scene();calls=[]
        previous=self.mj.get_mjcb_control()
        def control(model,data):calls.append(float(data.qpos[0]))
        try:
            self.mj.set_mjcb_control(control)
            old=self.frozen.check_attached_sweep(model,data,0,[0],target,**args);old_calls=list(calls);calls.clear()
            new=self.live.check_attached_sweep(model,data,0,[0],target,**args)
            self.assertEqual(new,old);self.assertEqual(calls,old_calls)
        finally:self.mj.set_mjcb_control(previous)
