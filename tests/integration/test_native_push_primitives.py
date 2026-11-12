import os
import unittest
from types import SimpleNamespace


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativePushPrimitiveTests(unittest.TestCase):
    def test_wide_object_external_push_candidates_do_not_require_grasp_fit(self):
        import mujoco
        from task_generator.native_push import native_push_candidates
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="hand"><site name="eef"/><body pos="0 .01 -.05"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".01 .005 .02" mass=".1"/></body><body pos="0 -.01 -.05"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".01 .005 .02" mass=".1"/></body></body><body name="object" pos=".4 0 .1"><freejoint/><geom name="wide" type="box" size=".2 .2 .03" mass="1"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data);before=data.qpos.copy()
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        context=SimpleNamespace(model=model,data=data,bindings={'object':{'body_id':wrapper.body_name2id('object')}},profiles={'goal':{'process_profile':'process','region_xy_lower_m':[.5,-.2],'region_xy_upper_m':[.8,.2]},'process':{'pusher_geoms':['pad_l','pad_r']}},entry=SimpleNamespace(robots=[SimpleNamespace(gripper=gripper)],sim=SimpleNamespace(model=wrapper)))
        rows,morphology,_=native_push_candidates(context,{'subject':'object','profile_ref':'goal'},gap_m=.002)
        self.assertGreater(.4,morphology['max_jaw_width_m']);self.assertTrue(rows)
        self.assertEqual({row['pusher_geom'] for row in rows},{'pad_l','pad_r'})
        self.assertEqual(data.qpos.tolist(),before.tolist())
        alternatives=[{'joint_values':{'left':[q],'right':[q]},'normalized_target':a} for q,a in ((.02,0.),(.04,-1.))]
        variants,_,_=native_push_candidates(context,{'subject':'object','profile_ref':'goal'},gap_m=.002,openings=alternatives)
        half=len(variants)//2
        self.assertNotEqual(variants[0]['pose']['position_m'],variants[half]['pose']['position_m'])
        self.assertEqual({v['gripper_target'] for v in variants},{0.,-1.})
        self.assertEqual(data.qpos.tolist(),before.tolist())

    def test_action_uses_actual_original_joint_controller_scaling(self):
        import numpy as np
        from task_generator.native_control import joint_position_action
        controller=SimpleNamespace(name='JOINT_POSITION',impedance_mode='fixed',control_dim=7,qpos_index=list(range(7)),input_min=-np.ones(7),input_max=np.ones(7),output_min=-np.ones(7)*.05,output_max=np.ones(7)*.05)
        context=SimpleNamespace(model=SimpleNamespace(nq=9),data=SimpleNamespace(qpos=np.zeros(9)),entry=SimpleNamespace(action_dim=8,robots=[SimpleNamespace(controller=controller)]))
        target=np.zeros(9);target[0]=.005;target[1]=1.
        action=joint_position_action(context,target,gripper_action=-1.)
        self.assertAlmostEqual(action[0],.1);self.assertEqual(action[1],1.)
        self.assertEqual(action[2:],[0.,0.,0.,0.,0.,-1.])
        context.data.qpos[:]=target
        self.assertEqual(joint_position_action(context,target),[0.]*8)

    def test_target_action_synchronizes_original_gripper_latent_target(self):
        import numpy as np
        from robosuite.models.grippers.panda_gripper import PandaGripper
        from task_generator.native_control import target_hold_action
        gripper=PandaGripper()
        controller=SimpleNamespace(name='JOINT_POSITION',impedance_mode='fixed',qpos_index=list(range(7)),input_min=-np.ones(7),input_max=np.ones(7),output_min=-np.ones(7)*.05,output_max=np.ones(7)*.05)
        context=SimpleNamespace(model=SimpleNamespace(nq=9),data=SimpleNamespace(qpos=np.zeros(9)),entry=SimpleNamespace(action_dim=8,robots=[SimpleNamespace(controller=controller,gripper=gripper)]))
        for _ in range(201):gripper.format_action(np.array([-1.]))
        self.assertTrue(np.allclose(gripper.format_action(np.array([0.])),[1.,-1.]))
        action=target_hold_action(context,[{'predicate':'lifted_held'}])
        self.assertEqual(action,[0.]*7+[1.])
        self.assertTrue(np.allclose(gripper.format_action(np.array([action[-1]])),[-1.,1.]))
        action=target_hold_action(context,[{'predicate':'on_released'}])
        self.assertEqual(action,[0.]*7+[-1.])
        self.assertTrue(np.allclose(gripper.format_action(np.array([action[-1]])),[1.,-1.]))

    def test_simultaneous_release_preserves_other_held_object_controller(self):
        import numpy as np
        from robosuite.models.grippers.panda_gripper import PandaGripper
        from task_generator.native_auto import stage_hold_action
        gripper=PandaGripper()
        controller=SimpleNamespace(name='JOINT_POSITION',impedance_mode='fixed',qpos_index=list(range(7)),input_min=-np.ones(7),input_max=np.ones(7),output_min=-np.ones(7)*.05,output_max=np.ones(7)*.05)
        conditions=[dict(id='placed',predicate='on_released'),dict(id='held',predicate='lifted_held')]
        config=dict(definition=dict(goal=dict(mode='simultaneous_terminal',conditions=conditions,order_edges=[])))
        context=SimpleNamespace(config=config,model=SimpleNamespace(nq=9),data=SimpleNamespace(qpos=np.zeros(9)),entry=SimpleNamespace(action_dim=8,robots=[SimpleNamespace(controller=controller,gripper=gripper)]))
        self.assertEqual(stage_hold_action(context,'placed')[-1],1.)
        np.testing.assert_allclose(gripper.current_action,[-1.,1.])
        config['definition']['goal'].update(mode='ordered_events',order_edges=[['placed','held']])
        self.assertEqual(stage_hold_action(context,'placed')[-1],-1.)
        np.testing.assert_allclose(gripper.current_action,[1.,-1.])

    def test_source_interior_openings_preserve_maximum_and_original_formatter(self):
        import mujoco
        import numpy as np
        from robosuite.models.grippers.panda_gripper import PandaGripper
        from task_generator.native_control import source_gripper_openings,synchronize_gripper_target
        gripper=PandaGripper()
        xml='<mujoco><worldbody><body><joint name="'+gripper.joints[0]+'" type="slide" range="0 .04"/><geom size=".01" mass="1"/></body><body><joint name="'+gripper.joints[1]+'" type="slide" range="-.04 0"/><geom size=".01" mass="1"/></body></worldbody><actuator><position name="'+gripper.actuators[0]+'" joint="'+gripper.joints[0]+'" kp="100" ctrlrange="0 .04"/><position name="'+gripper.actuators[1]+'" joint="'+gripper.joints[1]+'" kp="100" ctrlrange="-.04 0"/></actuator></mujoco>'
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);data.qpos[:]=[.0387,-.0387];before=data.qpos.copy()
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('actuator','joint')})
        context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(robots=[SimpleNamespace(gripper=gripper)],sim=SimpleNamespace(model=wrapper)))
        rows=source_gripper_openings(context)
        self.assertEqual(rows[-1]['normalized_target'],-1.)
        self.assertLess(rows[0]['joint_values'][gripper.joints[0]][0],.04)
        self.assertTrue(np.array_equal(data.qpos,before))
        for row in rows:
            command=synchronize_gripper_target(context,row['normalized_target'])
            self.assertEqual(command,0.)
            actual=gripper.format_action(np.array([command]));bounds=model.actuator_ctrlrange
            targets=(bounds[:,0]+bounds[:,1])/2+(bounds[:,1]-bounds[:,0])/2*actual
            self.assertTrue(np.allclose(targets,[row['joint_values'][j][0] for j in gripper.joints]))

    def test_actual_source_gripper_interior_hold_avoids_dynamic_hard_stop_overshoot(self):
        import mujoco
        import numpy as np
        from robosuite.models.grippers.panda_gripper import PandaGripper
        from task_generator.native_control import synchronize_gripper_target
        gripper=PandaGripper();model=mujoco.MjModel.from_xml_string(gripper.get_xml())
        context=SimpleNamespace(entry=SimpleNamespace(robots=[SimpleNamespace(gripper=gripper)]))
        peaks={}
        for target in (-1.,-.94):
            data=mujoco.MjData(model);synchronize_gripper_target(context,target)
            normalized=gripper.format_action(np.array([0.]));ranges=model.actuator_ctrlrange
            controls=ranges.mean(axis=1)+(ranges[:,1]-ranges[:,0])/2*normalized
            data.qpos[:]=controls;data.ctrl[:]=controls
            # Actual matrix reset velocity, in the source gripper's own model.
            data.qvel[:]=[.0031880897,-.0031880866];peak=0.
            for _ in range(100):
                mujoco.mj_step(model,data)
                peak=max(peak,max(max(low-float(data.qpos[model.jnt_qposadr[j]]),float(data.qpos[model.jnt_qposadr[j]])-high,0.) for j,(low,high) in enumerate(model.jnt_range)))
            peaks[target]=peak
        self.assertGreater(peaks[-1.],1e-5)
        self.assertEqual(peaks[-.94],0.)
