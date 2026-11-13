"""Shared target selection must commit the same scene its access witness used."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class TargetBacktrackingTests(unittest.TestCase):
    def test_rejected_complete_scene_backtracks_earlier_condition_and_keeps_selected_evidence(self):
        import mujoco
        from task_generator.native_candidates import construct_native_target_scene
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><joint name="a" type="slide" axis="1 0 0"/><geom size=".01"/></body><body pos="0 1 0"><joint name="b" type="slide" axis="1 0 0"/><geom size=".01"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id,joint_id2name=lambda j:model.joint(j).name)
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        context=SimpleNamespace(model=model,data=data,entry=entry,bindings={})
        conditions=[dict(id=n,predicate='joint_in_state',subject=n) for n in ('a','b')]
        seen=[]
        def candidates(ctx,c,records):
            return [dict(joint_values={c['id']:[v]}) for v in ([.1,.2] if c['id']=='a' else [.3])]
        def continuation(stage):
            seen.append(dict(stage['joint_values']))
            return dict(status='pass' if stage['joint_values']['a']==[.2] else 'unknown',measured_values=dict(stage['joint_values']))
        with patch('runtime_plugins.tg_generated_env.functional_geometry.collect_functional_records',return_value={}),patch('task_generator.native_candidates.native_target_candidates',side_effect=candidates),patch('task_generator.physics.measure_native',return_value={}),patch('task_generator.physics.judge_native',return_value=[]),patch('task_generator.native_context.observe_candidate_state',return_value={'candidate_values':{'a':True,'b':True}}):
            result=construct_native_target_scene(context,conditions,physics={},kinematics={},closure_samples=2,heartbeat=lambda:None,continuation=continuation)
        self.assertEqual(result['status'],'pass')
        self.assertEqual([row['a'] for row in seen],[[.1],[.2]])
        self.assertEqual(result['joint_values']['a'],[.2])
        self.assertEqual(result['joint_values'],result['continuation']['measured_values'])
        self.assertEqual(result['condition_results']['a']['attempts'][-1]['candidate']['joint_values']['a'],[.2])
        self.assertEqual(data.qpos.tolist(),[0,0])

    def test_stage_access_reuses_source_ik_but_rechecks_each_actual_target(self):
        import mujoco
        from task_generator.target_continuation import stage_access_continuation
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><freejoint name="object"/><geom size=".01"/><site name="eef"/></body><body pos="0 1 0"><joint name="unrelated" type="slide"/><geom size=".01"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id,site_name2id=lambda n:model.site(n).id)
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=[]),gripper=SimpleNamespace(joints=[]))],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        context=SimpleNamespace(model=model,data=data,entry=entry,seed=3,bindings={'object':{'body_id':1,'joint_ids':[0]}})
        condition=dict(id='goal',predicate='inside_released',subject='object');context.profile={'physics':{},'id':'profile'}
        source_calls=[];destinations=[]
        def sources(*args,**kwargs):
            for index in range(2):
                source_calls.append(index)
                yield dict(status='pass',qpos=[float(v)+(.01*index if i==0 else 0.) for i,v in enumerate(data.qpos)],candidate={'candidate_id':str(index)},pose={},approach_qpos=data.qpos.tolist(),approach_ik={'status':'pass'},attempts=[])
        def transport(ctx,c,grasp,target,*args,**kwargs):
            destinations.append(target['joint_values']['object'][0])
            return dict(status='pass' if destinations[-1]==.2 else 'unknown',reason='measured_target',ik={'status':'pass'})
        with patch('task_generator.native_candidates.iter_native_grasp_candidates',side_effect=sources),patch('task_generator.native_precision.measure_precision_parameters',return_value={'status':'not_applicable','parameters':{}}),patch('task_generator.target_continuation.measure_source_approach',return_value={'status':'pass'}),patch('task_generator.attached_path.measure_attached_transport',side_effect=transport),patch('task_generator.native_release.measure_release_transport',return_value={'status':'unknown','reason':'actual_release_fixture_miss'}) as release:
            measure=stage_access_continuation(context,data,[condition],morphology={'site_name':'eef'},kinematics={},search={'gripper_closure_samples':2},heartbeat=lambda:None)
            first=measure({'joint_values':{'object':[.1,0,0,1,0,0,0]}})
            repeated=measure({'joint_values':{'object':[.1,0,0,1,0,0,0],'unrelated':[.4]}})
            self.assertEqual(repeated['status'],'unknown')
            second=measure({'joint_values':{'object':[.2,0,0,1,0,0,0]}})
        self.assertEqual(first['status'],'unknown');self.assertEqual(second['status'],'pass')
        self.assertEqual(release.call_count,2) # same subject, distinct full stages: release must rerun
        self.assertEqual(source_calls,[0]);self.assertEqual(destinations,[.1,.2])
        self.assertEqual(data.qpos[0],0)

    def test_source_approach_measures_gripper_opening_before_arm_path(self):
        import mujoco
        from task_generator.target_continuation import measure_source_approach
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom type="box" pos="0 .03 0" size=".01 .005 .01"/><body><joint name="arm" type="slide" axis="1 0 0" range="0 1"/><site name="eef"/><geom size=".001" contype="0" conaffinity="0"/><body><joint name="finger" type="slide" axis="0 1 0" range="0 .04"/><geom size=".005"/></body></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id)
        context=SimpleNamespace(model=model,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[SimpleNamespace(gripper=SimpleNamespace(joints=['finger']))]),seed=1)
        parameters=dict(attempts=1,max_iterations=2,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.001,sweep_translation_step_m=.005,sweep_rotation_step_rad=.03,sweep_joint_step=.03)
        grasp={'approach_qpos':[.2,.04]}
        with patch('task_generator.path_search.find_local_path',return_value={'status':'pass'}) as arm:
            result=measure_source_approach(context,data,model.site('eef').id,[model.joint('arm').id],grasp,parameters=parameters,heartbeat=lambda:None)
        self.assertEqual(result['status'],'unknown');self.assertEqual(result['reason'],'source_aperture_access_blocked');arm.assert_not_called()
        self.assertEqual(data.qpos.tolist(),[0,0])

    def test_target_round_precedes_expanding_source_grasps_and_keeps_same_target(self):
        import mujoco
        from task_generator.native_candidates import construct_native_target_scene
        from task_generator.target_continuation import stage_access_continuation
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><freejoint name="object"/><geom size=".01"/><site name="eef"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id,joint_id2name=lambda j:model.joint(j).name,site_name2id=lambda n:model.site(n).id)
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=[]),gripper=SimpleNamespace(joints=[]))],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        context=SimpleNamespace(model=model,data=data,entry=entry,seed=3,bindings={'object':{'body_id':1,'joint_ids':[0]}})
        condition=dict(id='goal',predicate='threaded',subject='object');source_calls=[];measured=[]
        def sources(*args,**kwargs):
            for index in range(3):
                source_calls.append(index)
                yield dict(status='pass',qpos=[float(v)+(.01*index if i==0 else 0.) for i,v in enumerate(data.qpos)],candidate={'candidate_id':str(index)},pose={},approach_qpos=data.qpos.tolist(),approach_ik={'status':'pass'},attempts=[])
        def transport(ctx,c,grasp,target,*args,**kwargs):
            pair=(target['joint_values']['object'][0],int(grasp['candidate']['candidate_id']));measured.append(pair)
            # Both can pass: fairness must reach target2/grasp0 before spending
            # source IK on grasp1 at the first target.
            return dict(status='pass' if pair in permitted else 'unknown',reason='actual_pair',ik={'status':'pass'})
        scenarios=[({(.1,1),(.2,0)},.2,[0],[(.1,0),(.2,0)]),
                   ({(.2,1)},.2,[0,1],[(.1,0),(.2,0),(.1,1),(.2,1)]),
                   (set(),None,[0,1,2],[(target,index) for index in range(3) for target in (.1,.2)])]
        for permitted,expected,expected_sources,expected_pairs in scenarios:
            source_calls.clear();measured.clear()
            with patch('task_generator.native_candidates.iter_native_grasp_candidates',side_effect=sources),patch('task_generator.native_precision.measure_precision_parameters',return_value={'status':'not_applicable','parameters':{}}),patch('task_generator.target_continuation.measure_source_approach',return_value={'status':'pass'}),patch('task_generator.attached_path.measure_attached_transport',side_effect=transport),patch('runtime_plugins.tg_generated_env.functional_geometry.collect_functional_records',return_value={}),patch('task_generator.native_candidates.native_target_candidates',return_value=[{'joint_values':{'object':[x,0,0,1,0,0,0]}} for x in (.1,.2)]),patch('task_generator.physics.measure_native',return_value={}),patch('task_generator.physics.judge_native',return_value=[]),patch('task_generator.native_context.observe_candidate_state',return_value={'candidate_values':{'goal':True}}):
                continuation=stage_access_continuation(context,data,[condition],morphology={'site_name':'eef'},kinematics={},search={'gripper_closure_samples':2},heartbeat=lambda:None)
                result=construct_native_target_scene(context,[condition],physics={},kinematics={},closure_samples=2,heartbeat=lambda:None,continuation=continuation)
            self.assertEqual(result['status'],'pass' if expected is not None else 'unknown')
            self.assertEqual(source_calls,expected_sources);self.assertEqual(measured,expected_pairs)
            if expected is not None:
                self.assertEqual(result['joint_values']['object'][0],expected)
                selected=result['continuation']['conditions']['goal']['interaction']['candidate']['candidate_id']
                self.assertEqual((expected,int(selected)),expected_pairs[-1])
                self.assertEqual(result['condition_results']['goal']['attempts'][-1]['candidate']['joint_values']['object'][0],expected)
            else:
                self.assertFalse(continuation.has_more(result))
            self.assertEqual(data.qpos.tolist(),[0,0,0,1,0,0,0])
    def test_actual_release_state_is_revalidated_and_propagated_or_rejected(self):
        import mujoco
        from task_generator.native_candidates import construct_native_target_scene
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><joint name="a" type="slide"/><geom size=".01"/></body></worldbody></mujoco>');data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id,joint_id2name=lambda j:model.joint(j).name)
        context=SimpleNamespace(model=model,data=data,bindings={},entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={}))
        conditions=[dict(id='a',predicate='joint_in_state',subject='a')]
        for actual_valid in (True,False):
            def observe(ctx,state):return {'candidate_values':{'a':actual_valid or abs(state.qpos[0]-.3)>.001}}
            with patch('runtime_plugins.tg_generated_env.functional_geometry.collect_functional_records',side_effect=lambda ctx,c:{'actual_position':float(ctx.data.qpos[0])}),patch('task_generator.native_candidates.native_target_candidates',return_value=[{'joint_values':{'a':[.1]}}]),patch('task_generator.physics.measure_native',return_value={}),patch('task_generator.physics.judge_native',return_value=[]),patch('task_generator.native_context.observe_candidate_state',side_effect=observe):
                result=construct_native_target_scene(context,conditions,physics={},kinematics={},closure_samples=2,heartbeat=lambda:None,continuation=lambda stage:{'status':'pass','realized_joint_values':{'a':[.3]}})
            self.assertEqual(result['status'],'pass' if actual_valid else 'unknown')
            if actual_valid:
                self.assertEqual(result['joint_values']['a'],[.3]);self.assertEqual(result['source_functional_records']['a']['actual_position'],.3)
            self.assertEqual(data.qpos.tolist(),[0.])
    def test_rejected_realized_goal_or_precision_continues_finite_source_choices(self):
        import mujoco
        from task_generator.target_continuation import stage_access_continuation
        from task_generator.native_candidates import construct_native_target_scene
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><freejoint name="object"/><geom size=".01"/><site name="eef"/></body><body pos="0 1 0"><joint name="other" type="slide"/><geom size=".01"/></body></worldbody></mujoco>');data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(joint_name2id=lambda n:model.joint(n).id,joint_id2name=lambda j:model.joint(j).name,site_name2id=lambda n:model.site(n).id)
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=[]),gripper=SimpleNamespace(joints=[]))],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        context=SimpleNamespace(model=model,data=data,entry=entry,seed=3,bindings={'object':{'body_id':1,'joint_ids':[0]}},profile={'physics':{},'id':'profile'})
        conditions=[dict(id='placed',predicate='inside_released',subject='object'),dict(id='other',predicate='joint_in_state',subject='other')]
        params={'position_tolerance_m':.002,'rotation_tolerance_rad':.1,'max_penetration_m':.003}
        for blocker,second_succeeds in (('goal',True),('precision',True),('goal',False)):
            calls=[]
            def sources(*args,**kwargs):
                for index in range(2):
                    q=data.qpos.copy();q[0]=index*.01
                    yield dict(status='pass',qpos=q.tolist(),candidate={'candidate_id':str(index)},pose={},approach_qpos=data.qpos.tolist(),approach_ik={'status':'pass'},attempts=[])
            def released(ctx,c,grasp,*args,**kwargs):
                index=int(grasp['candidate']['candidate_id']);calls.append(index);x=.2 if index==1 and second_succeeds else .3
                return {'status':'pass','ik':{'status':'pass'},'realized_joint_values':{'object':[x,0,0,1,0,0,0]}}
            def observed(ctx,state):return {'candidate_values':{'placed':True,'other':not(blocker=='goal' and state.qpos[0]>.25)}}
            def precision(ctx,*args,**kwargs):return {'status':'unknown' if blocker=='precision' and ctx.data.qpos[0]>.25 else 'not_applicable','parameters':params}
            def targets(ctx,c,r):return [{'joint_values':{'object':[.1,0,0,1,0,0,0]}}] if c['id']=='placed' else [{'joint_values':{'other':[.1]}}]
            with patch('task_generator.native_candidates.iter_native_grasp_candidates',side_effect=sources),patch('task_generator.native_precision.measure_precision_parameters',side_effect=precision),patch('task_generator.target_continuation.measure_source_approach',return_value={'status':'pass'}),patch('task_generator.attached_path.measure_attached_transport',return_value={'status':'unknown','reason':'rest_blocked'}),patch('task_generator.native_release.measure_release_transport',side_effect=released),patch('runtime_plugins.tg_generated_env.functional_geometry.collect_functional_records',return_value={}),patch('task_generator.native_candidates.native_target_candidates',side_effect=targets),patch('task_generator.physics.measure_native',return_value={}),patch('task_generator.physics.judge_native',return_value=[]),patch('task_generator.native_context.observe_candidate_state',side_effect=observed):
                continuation=stage_access_continuation(context,data,conditions,morphology={'site_name':'eef'},kinematics=params,search={'gripper_closure_samples':2},heartbeat=lambda:None)
                result=construct_native_target_scene(context,conditions,physics={},kinematics=params,closure_samples=2,heartbeat=lambda:None,continuation=continuation)
            self.assertEqual(calls,[0,1]);self.assertEqual(result['status'],'pass' if second_succeeds else 'unknown')
            if second_succeeds:self.assertAlmostEqual(result['joint_values']['object'][0],.2)
            self.assertEqual(data.qpos[0],0.)
