"""Actual small MuJoCo scenes; no renderer, rollout policy, or family admission."""
import os
import unittest

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class CommonNativePrimitiveTests(unittest.TestCase):
    def setUp(self):
        import mujoco
        self.mj=mujoco
        self.parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.01,sweep_rotation_step_rad=.03,sweep_joint_step=.03)

    def scene(self,obstacle=False):
        wall='<geom name="wall" type="box" pos=".25 0 0" size=".02 .1 .1"/>' if obstacle else ''
        model=self.mj.MjModel.from_xml_string('<mujoco><option gravity="0 0 0"/><worldbody>'+wall+'<body><joint name="slide" type="slide" axis="1 0 0" range="0 1"/><geom size=".01" mass="1"/></body><body pos="0 .5 0"><freejoint name="object"/><geom type="box" size=".02 .02 .02" mass=".1"/></body></worldbody></mujoco>')
        data=self.mj.MjData(model);self.mj.mj_forward(model,data);return model,data

    def test_integration_state_clone_is_independent_and_complete(self):
        from task_generator.kinematics import clone_native_data
        import numpy as np
        model,data=self.scene();data.time=.25;data.qvel[0]=.1;data.qfrc_applied[0]=.2
        clone=clone_native_data(model,data)
        self.assertEqual(clone.time,data.time);self.assertEqual(clone.qvel.tolist(),data.qvel.tolist());self.assertEqual(clone.qfrc_applied.tolist(),data.qfrc_applied.tolist())
        clone.qpos[0]=.8;self.assertEqual(data.qpos[0],0)

    def test_mechanism_and_object_sweeps_do_not_change_original_state(self):
        from task_generator.kinematics import check_joint_sweep,check_free_body_sweep
        model,data=self.scene();original=data.qpos.copy()
        self.assertEqual(check_joint_sweep(model,data,0,[.4,.5],parameters=self.parameters)['status'],'pass')
        self.assertEqual(check_free_body_sweep(model,data,1,[.4,.5,0,1,0,0,0],parameters=self.parameters)['status'],'pass')
        self.assertEqual(data.qpos.tolist(),original.tolist())

    def test_blocked_mechanism_candidate_is_unknown_not_impossibility(self):
        from task_generator.kinematics import check_joint_sweep
        model,data=self.scene(obstacle=True)
        result=check_joint_sweep(model,data,0,[.4,.5],parameters=self.parameters)
        self.assertEqual(result['status'],'unknown');self.assertGreater(result['samples_checked'],1)
        self.assertTrue(result['collision_evidence']['violating_contacts'])
        self.assertGreater(result['collision_evidence']['qpos'][0],0)

    def test_gripper_geometry_is_measured_from_actual_joint_limits_and_pad_colliders(self):
        from types import SimpleNamespace
        from task_generator.native_candidates import measure_gripper_geometry
        model=self.mj.MjModel.from_xml_string('<mujoco><worldbody><body name="hand"><site name="eef"/><body pos="0 .01 -.05"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".01 .005 .02" mass=".1"/></body><body pos="0 -.01 -.05"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".01 .005 .02" mass=".1"/></body></body></worldbody></mujoco>')
        data=self.mj.MjData(model);self.mj.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:self.mj.mj_name2id(model,getattr(self.mj.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(robots=[SimpleNamespace(gripper=gripper)],sim=SimpleNamespace(model=wrapper)))
        measured=measure_gripper_geometry(context)
        self.assertAlmostEqual(measured['max_jaw_width_m'],.09)
        self.assertEqual(measured['pad_geom_groups'],[['pad_l'],['pad_r']])
        self.assertEqual(data.qpos.tolist(),[0,0])

    def test_calibration_faults_are_detected_from_native_measurement(self):
        from types import SimpleNamespace
        from task_generator.native_verifier_child import apply_calibration_fault
        from task_generator.physics import measure_native,judge_native
        profile=dict(profile_ref='actual_native_fault_test',max_penetration_m=.001,max_revolute_violation_rad=.001,max_prismatic_violation_m=.001,workspace_bounds_m=[[-1,-1,-1],[1,1,1]])
        faults=[({'kind':'negative_mass','entity':'object','mass_kg':1},'mass_inertia_valid'),
                ({'kind':'nonfinite_state'},'native_state_finite'),
                ({'kind':'joint_limit','joint':'slide','excess':.1},'joint_limits'),
                ({'kind':'collision_disabled','entity':'object'},'collision_geometry'),
                ({'kind':'workspace_exit','entity':'object','excess_m':.2},'target_workspace'),
                ({'kind':'deep_penetration','entity':'object','target_entity':'slider'},'penetration')]
        for fault,check in faults:
            with self.subTest(fault=fault):
                model,data=self.scene()
                wrapper=SimpleNamespace(joint_name2id=lambda name:self.mj.mj_name2id(model,self.mj.mjtObj.mjOBJ_JOINT,name))
                bindings={'slider':{'body_id':1,'joint_ids':[0],'geom_ids':{'slider':0}},'object':{'body_id':2,'joint_ids':[1],'geom_ids':{'object':1}}}
                context=SimpleNamespace(model=model,data=data,bindings=bindings,profile={'physics':profile},entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper)))
                apply_calibration_fault(context,fault)
                checks={c['check_id']:c for c in judge_native(measure_native(model,data,[1,2]),profile)}
                self.assertEqual(checks[check]['status'],'fail')

    def test_candidate_goal_observation_restores_native_state_and_tracker_identity(self):
        from types import SimpleNamespace
        from task_generator.native_context import observe_candidate_state
        from task_generator.kinematics import clone_native_data
        model,data=self.scene();candidate=clone_native_data(model,data);candidate.qpos[0]=.5
        tracker={'frames':0};env=SimpleNamespace(sim=SimpleNamespace(data=SimpleNamespace(_data=data)),_tg_bridge=tracker,_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        def observe():
            env._tg_bridge['frames']+=1
            return {'condition_values':{'moved':bool(data.qpos[0]>.4)}}
        env.observe_generated_goal=observe
        result=observe_candidate_state(SimpleNamespace(entry=env,model=model),candidate)
        self.assertTrue(result['candidate_values']['moved']);self.assertEqual(data.qpos[0],0)
        self.assertIs(env._tg_bridge,tracker);self.assertEqual(tracker['frames'],0)
        def fail():
            env._tg_bridge['frames']+=1;raise ValueError('actual checker error')
        env.observe_generated_goal=fail
        with self.assertRaisesRegex(ValueError,'actual checker error'):observe_candidate_state(SimpleNamespace(entry=env,model=model),candidate)
        self.assertEqual(data.qpos[0],0);self.assertIs(env._tg_bridge,tracker);self.assertEqual(tracker['frames'],0)

    def test_target_poses_align_actual_object_bottom_with_source_support_frame(self):
        from types import SimpleNamespace
        from task_generator.native_candidates import native_target_candidates,install_candidate_joints
        from task_generator.kinematics import clone_native_data
        from task_generator.geometry import body_collision_bounds
        model,data=self.scene();before=data.qpos.copy()
        wrapper=SimpleNamespace(joint_id2name=lambda j:self.mj.mj_id2name(model,self.mj.mjtObj.mjOBJ_JOINT,j),joint_name2id=lambda n:self.mj.mj_name2id(model,self.mj.mjtObj.mjOBJ_JOINT,n))
        context=SimpleNamespace(model=model,data=data,bindings={'object':{'body_id':2,'joint_ids':[1]}},profiles={'support':{}},entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper)))
        condition={'id':'on','predicate':'on_released','subject':'object','target':'support','profile_ref':'support'}
        record={'records':[{'kind':'support','entity':'support','frame':{'position_m':[.2,.3,.4],'rotation':[[1,0,0],[0,1,0],[0,0,1]]},'dimensions':{'half_extents_m':[.1,.1]},'native_refs':{'geoms':['actual_surface']}}]}
        candidates=native_target_candidates(context,condition,record);self.assertGreaterEqual(len(candidates),24)
        self.assertEqual(candidates[0]['pose']['rotation'],data.xmat[2].reshape(3,3).tolist())
        proposed=clone_native_data(model,data);install_candidate_joints(context,proposed,candidates[0]['joint_values'])
        bound=body_collision_bounds(model,proposed,2);self.assertAlmostEqual(bound['lower_m'][2],.4)
        self.assertAlmostEqual(proposed.subtree_com[2][0],.2);self.assertAlmostEqual(proposed.subtree_com[2][1],.3)
        self.assertEqual(data.qpos.tolist(),before.tolist())

    def test_controller_probe_restores_robot_latent_state_and_native_integration_state(self):
        from types import SimpleNamespace
        from task_generator.native_control import controller_probe
        model,data=self.scene();sim=SimpleNamespace(data=SimpleNamespace(_data=data));controller={'calls':0};robot=SimpleNamespace(sim=sim,controller=controller)
        env=SimpleNamespace(sim=sim,robots=[robot],action_dim=1,control_timestep=.01,_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        env._pre_action=lambda action,policy_step=False:env.robots[0].controller.update(calls=env.robots[0].controller['calls']+1)
        context=SimpleNamespace(model=model,data=data,entry=env,bindings={'object':{'body_id':2}})
        result=controller_probe(context,joint_values={},action=[0],duration_s=.01,max_duration_s=.02,heartbeat=lambda:None)
        self.assertGreater(result['samples_checked'],0);self.assertEqual(data.time,0)
        self.assertIs(env.robots[0],robot);self.assertEqual(controller['calls'],0)

    def test_ordered_measurements_use_their_actual_predecessor_scene(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_generator.native_auto import measure
        from task_generator.oracle_checks import CheckSpec
        model,data=self.scene()
        wrapper=SimpleNamespace(_model=model,joint_name2id=lambda n:self.mj.mj_name2id(model,self.mj.mjtObj.mjOBJ_JOINT,n),joint_id2name=lambda j:self.mj.mj_id2name(model,self.mj.mjtObj.mjOBJ_JOINT,j),site_name2id=lambda n:0)
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=['slide']))],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        conditions=[dict(id=cid,predicate='joint_in_state',subject='slider',target=None,profile_ref='p') for cid in ('first','second')]
        context=SimpleNamespace(model=model,data=data,entry=entry,seed=1,bindings={'slider':{'body_id':1}},profiles={'p':{'joint_ref':'slide'}},config={'definition':{'goal':{'mode':'ordered','conditions':conditions,'order_edges':[['first','second']]}}},profile={'id':'v','physics':{},'kinematics':{},'native_measurement_plan':{'schema_version':'automatic_native_v1','generator':'source_functional_v1','search':{'gripper_closure_samples':2}}})
        def target(ctx, rows, **kwargs):
            cid=rows[0]['id']
            return dict(status='pass',joint_values={'slide':[.4 if cid=='first' else .8]},source_functional_records={cid:{}},condition_results={})
        plan=[CheckSpec('oracle.'+c['id']+'.joint','joint',c['id'],'p') for c in conditions]
        with patch('task_generator.native_mechanism_contact.contact_candidates',return_value=[]), patch('task_generator.native_candidates.construct_native_target_scene',side_effect=target), patch('task_generator.native_candidates.measure_gripper_geometry',return_value={'site_name':'unused'}), patch('task_generator.native_candidates.native_grasp_candidates',return_value={'candidates':[]}), patch('task_generator.native_verifier_child._joint_measurements',side_effect=lambda ctx,*args:{'initial_qpos':float(ctx.data.qpos[0])}):
            result=measure(context,plan,lambda:None)
        self.assertEqual(result['oracle.first.joint']['initial_qpos'],0.)
        self.assertEqual(result['oracle.second.joint']['initial_qpos'],.4)
        self.assertEqual(data.qpos[0],0.)

    def test_probe_refreshes_original_controller_cache_after_candidate_install(self):
        from types import SimpleNamespace
        from task_generator.native_control import controller_probe
        model,data=self.scene();wrapper=SimpleNamespace(joint_name2id=lambda n:self.mj.mj_name2id(model,self.mj.mjtObj.mjOBJ_JOINT,n));sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data))
        class Controller:
            qpos_index=[0]
            def __init__(self,sim):self.sim=sim;self.cached=0.
            def update(self,force=False):
                if force:self.cached=float(self.sim.data._data.qpos[0])
        controller=Controller(sim);robot=SimpleNamespace(sim=sim,controller=controller);observed=[]
        env=SimpleNamespace(sim=sim,robots=[robot],action_dim=1,control_timestep=.01,_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        env._pre_action=lambda action,policy_step=False:observed.append(env.robots[0].controller.cached)
        context=SimpleNamespace(model=model,data=data,entry=env,bindings={'object':{'body_id':2}})
        controller_probe(context,joint_values={'slide':[.3]},action=[0],duration_s=.002,max_duration_s=.01,heartbeat=lambda:None)
        self.assertTrue(observed);self.assertAlmostEqual(observed[0],.3)
        self.assertEqual(controller.cached,0.);self.assertEqual(data.qpos[0],0.)

    def test_interaction_pose_follows_actual_joint_child_not_fixed_root(self):
        import numpy as np
        from types import SimpleNamespace
        from task_generator.native_auto import transfer_interaction_poses
        from task_generator.kinematics import clone_native_data
        for kind,axis,target,expected in [('hinge','0 0 1',np.pi/2,[0.,.2,0.]),('slide','0 1 0',.3,[.2,.3,0.])]:
            with self.subTest(kind=kind):
                model=self.mj.MjModel.from_xml_string('<mujoco><compiler angle="radian"/><worldbody><body name="fixed"><body name="moving"><joint name="mechanism" type="'+kind+'" axis="'+axis+'" range="-2 2"/><geom pos=".2 0 0" size=".01" mass="1"/></body></body></worldbody></mujoco>')
                data=self.mj.MjData(model);self.mj.mj_forward(model,data);proposed=clone_native_data(model,data);proposed.qpos[0]=target;self.mj.mj_forward(model,proposed)
                context=SimpleNamespace(model=model,data=data,profiles={'p':{'joint_ref':'mechanism'}},bindings={'device':{'body_id':1}},entry=SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(joint_name2id=lambda n:0))))
                pose={'frame':'world','position_m':[.2,0,0],'rotation':np.eye(3).tolist()}
                rows=transfer_interaction_poses(context,{'subject':'device','predicate':'joint_in_state','profile_ref':'p'},proposed,[{'pose':pose}])
                self.assertTrue(np.allclose(rows[0]['position_m'],expected,atol=1e-12))
                self.assertEqual(float(data.qpos[0]),0.)

    def test_native_grasp_search_continues_after_source_only_candidate(self):
        import numpy as np
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_generator.native_candidates import find_native_grasp_candidate
        model=self.mj.MjModel.from_xml_string('<mujoco><option gravity="0 0 0"/><worldbody><body name="hand"><joint name="arm" type="slide" axis="1 0 0" range="-1 1"/><geom type="sphere" size=".01" mass="1" contype="0" conaffinity="0"/><site name="eef"/><body pos="0 .01 .1"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".02 .005 .02" mass=".1"/></body><body pos="0 -.01 .1"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".02 .005 .02" mass=".1"/></body></body><body name="payload" pos="0 0 .1"><freejoint name="payload_joint"/><geom name="object" type="box" size=".02 .020001 .02" mass=".1"/></body></worldbody></mujoco>')
        data=self.mj.MjData(model);data.qpos[1:3]=.04;self.mj.mj_forward(model,data);before=data.qpos.copy()
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:self.mj.mj_name2id(model,getattr(self.mj.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        context=SimpleNamespace(model=model,data=data,seed=1,semantic_parts={},bindings={'payload':{'body_id':int(wrapper.body_name2id('payload')),'geom_ids':{'object':int(wrapper.geom_name2id('object'))}}},entry=SimpleNamespace(robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=['arm']),gripper=gripper)],sim=SimpleNamespace(model=wrapper)))
        pool=[{'candidate_id':str(i),'pose':{'frame':'world','position_m':[0,0,0],'rotation':np.eye(3).tolist()}} for i in range(2)]
        measured=[]
        def continuation(candidate):
            measured.append(candidate['candidate']['candidate_id'])
            return {'status':'pass' if len(measured)==2 else 'unknown','reason':'actual_target_continuation_fixture'}
        with patch('task_generator.native_candidates.native_grasp_candidates',return_value={'candidates':pool}):
            result=find_native_grasp_candidate(context,'payload',joint_values={},parameters=self.parameters,closure_samples=9,heartbeat=lambda:None,continuation=continuation)
        self.assertEqual(measured,['0','1']);self.assertEqual(result['candidate']['candidate_id'],'1')
        self.assertEqual(result['continuation']['status'],'pass')
        self.assertEqual(result['attempts'][0]['continuation']['status'],'unknown')
        self.assertIs(context.data,data);self.assertTrue(np.array_equal(data.qpos,before))
        model.geom_margin[:]=.03
        with patch('task_generator.native_candidates.native_grasp_candidates',return_value={'candidates':pool[:1]}):
            gap=find_native_grasp_candidate(context,'payload',joint_values={},parameters=self.parameters,closure_samples=2,heartbeat=lambda:None)
        self.assertEqual(gap['status'],'unknown')
