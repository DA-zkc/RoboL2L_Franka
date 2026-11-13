"""Actual MuJoCo coordinate/frame adversaries; not full original-entry evidence."""
import os,unittest
from types import SimpleNamespace

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeGlobalPrimitiveTests(unittest.TestCase):
    def context(self):
        import mujoco
        from task_generator.physics import measure_native
        model=mujoco.MjModel.from_xml_string('<mujoco><compiler angle="radian"/><option gravity="0 0 0"/><worldbody><body name="lever"><joint name="angle" type="hinge" range="-1 1"/><geom name="lever_geom" type="sphere" size=".02" mass=".1"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('joint','body','geom','site')})
        wrapper.joint_id2name=lambda joint:mujoco.mj_id2name(model,mujoco.mjtObj.mjOBJ_JOINT,joint)
        goal=lambda:{'condition_values':{'angle_goal':bool(.4<=float(data.qpos[0])<=.5)}}
        config={'definition':{'entities':[{'id':'lever'}]}}
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),action_dim=1,control_timestep=.01,_observe_push_monitors=lambda:None,observe_generated_goal=goal,_tg_bridge=SimpleNamespace(query=goal),_pre_action=lambda action,policy_step:None,_tg={'config':config,'assets':[{'entity':'lever','asset_ref':'source'}]})
        physics={'max_penetration_m':.003,'max_revolute_violation_rad':1e-5,'max_prismatic_violation_m':1e-5,'workspace_bounds_m':[[-2,-2,-2],[2,2,2]]}
        profile={'id':'native-test','physics':physics,'max_checker_control_steps':10}
        return SimpleNamespace(model=model,data=data,entry=entry,profile=profile,config=config,profiles={'goal':{'joint_ref':'angle','target_interval':[.4,.5]}},bindings={'lever':{'body_id':1,'joint_ids':[0],'geom_ids':{'lever_geom':0},'site_ids':{}}},snapshot=lambda:{'physics':measure_native(model,data,[1])})

    def test_source_positive_and_displaced_coordinate_use_same_actual_checker(self):
        from task_generator.native_global import replay_goal_frames,displaced_positive_frames
        context=self.context();condition={'id':'angle_goal','subject':'lever','predicate':'joint_in_state','profile_ref':'goal'}
        frames=[{'joint_values':{'angle':[.45]},'physics_steps':2,'action':[0]}]
        positive=replay_goal_frames(context,frames,lambda:None)
        self.assertTrue(positive['goal']['condition_values']['angle_goal']);self.assertTrue(positive['physical'])
        self.assertEqual(len(positive['observations']),3);self.assertGreater(context.data.time,0)
        changed=displaced_positive_frames(context,condition,frames);negative=replay_goal_frames(context,changed,lambda:None)
        self.assertFalse(negative['goal']['condition_values']['angle_goal']);self.assertTrue(negative['physical'])
        self.assertEqual(frames[0]['joint_values']['angle'],[.45])

    def test_source_binding_omission_is_observed_against_actual_named_model(self):
        from task_generator.native_global import measure_config_bindings
        context=self.context();build={'binding_map':[{'entity':'lever','body':'lever','joints':['angle'],'geoms':['lever_geom'],'sites':[]}]}
        self.assertEqual(measure_config_bindings(context,build)['status'],'pass')
        context.entry._tg['assets']=[]
        self.assertEqual(measure_config_bindings(context,build)['status'],'fail')

    def test_continuous_source_actions_preserve_velocity_and_refresh_controller(self):
        from task_generator.native_global import replay_goal_frames
        context=self.context();cached=[]
        context.entry.robots=[SimpleNamespace(controller=SimpleNamespace(update=lambda force:cached.append(float(context.data.qpos[0]))))]
        frames=[dict(joint_values={'angle':[.3]},native_qvel=[.2],reset_velocities=False,physics_steps=1,action=[0]),dict(joint_values={},reset_velocities=False,physics_steps=1,action=[0])]
        replay_goal_frames(context,frames,lambda:None)
        self.assertEqual(cached,[.3]);self.assertAlmostEqual(float(context.data.qvel[0]),.2)
        self.assertGreater(float(context.data.qpos[0]),.3)

    def test_positive_observation_stops_when_actual_source_checker_succeeds(self):
        from task_generator.native_global import replay_goal_frames
        context=self.context();result=replay_goal_frames(context,[dict(joint_values={'angle':[.45]},physics_steps=10,action=[0])],lambda:None,stop_condition_id='angle_goal')
        self.assertTrue(result['goal']['condition_values']['angle_goal'])
        self.assertEqual(len(result['observations']),1);self.assertEqual(context.data.time,0)

    def test_source_control_intent_is_bound_and_recorded_in_actual_replay(self):
        from task_generator.native_global import replay_goal_frames
        from unittest.mock import patch
        context=self.context();condition={'id':'angle_goal','profile_ref':'goal','predicate':'joint_in_state'}
        context.config['definition']['goal']={'conditions':[condition]}
        commands=[];context.entry._pre_action=lambda action,policy_step:commands.append(action.tolist())
        with patch('task_generator.native_control.target_hold_action',return_value=[.25]) as helper:
            result=replay_goal_frames(context,[dict(joint_values={'angle':[.3]},physics_steps=1,controller_condition_ids=['angle_goal']),dict(joint_values={},physics_steps=1,reset_velocities=False)],lambda:None)
        helper.assert_called_once_with(context,[condition]);self.assertEqual(commands,[[.25],[.25]])
        self.assertEqual([r['physics_steps'] for r in result['applied_actions']],[1,1])

    def test_measured_push_aperture_replays_before_actual_zero_gripper_action(self):
        from task_generator.native_global import replay_goal_frames
        from unittest.mock import patch
        context=self.context();events=[]
        context.entry._pre_action=lambda action,policy_step:events.append(('action',action.tolist()))
        with patch('task_generator.native_control.synchronize_gripper_target',side_effect=lambda ctx,value:events.append(('aperture',value))):
            result=replay_goal_frames(context,[dict(joint_values={'angle':[.3]},physics_steps=1,action=[0.],native_gripper_target=-.94),dict(joint_values={},physics_steps=1,action=[0.],reset_velocities=False)],lambda:None)
        self.assertEqual(events,[('aperture',-.94),('action',[0.]),('action',[0.])])
        self.assertEqual(result['applied_actions'][0]['native_gripper_target'],-.94)
