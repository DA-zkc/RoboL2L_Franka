"""Explicit local collector routing and independent evidence status contracts."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class NecessaryLocalCollectorTests(unittest.TestCase):
    def test_explicit_v2_routes_to_local_collector_without_legacy_measurement(self):
        from task_generator.native_auto import measure
        ctx=SimpleNamespace(profile={'native_measurement_plan':{'schema_version':'automatic_native_v2'}})
        with patch('task_generator.local_collector.measure',return_value={'actual_local':'evidence'}) as local:
            self.assertEqual(measure(ctx,[],lambda:None),{'actual_local':'evidence'})
        local.assert_called_once()

    def test_ik_groups_can_pass_while_a_real_required_local_segment_is_unknown(self):
        from task_generator.local_collector import combine_measurements
        rows=[dict(status='pass',reason='actual_ik',samples_checked=8),dict(status='pass',reason='actual_ik',samples_checked=12)]
        self.assertEqual(combine_measurements(rows,'critical_poses')['status'],'pass')
        self.assertEqual(combine_measurements([dict(status='pass',reason='actual_segment',samples_checked=20),dict(status='unknown',reason='candidate_sweep_collision',samples_checked=5)],'local_segments')['status'],'unknown')
        self.assertEqual(combine_measurements(rows,'critical_poses')['samples_checked'],20)

    def test_local_support_operation_does_not_install_future_upper_goal(self):
        from task_generator.local_collector import local_configuration_values
        conditions=[dict(id='upper',subject='a',target='b'),dict(id='lower',subject='b',target='c')]
        c=SimpleNamespace(bindings={name:{'joint_names':[name+'_joint']} for name in ('a','b','c','background')})
        values={name+'_joint':[i] for i,name in enumerate(('a','b','c','background'))}
        self.assertEqual(local_configuration_values(c,conditions[1],conditions,values),{'b_joint':[1],'c_joint':[2]})
        self.assertEqual(local_configuration_values(c,conditions[0],conditions,values),{'a_joint':[0],'b_joint':[1],'c_joint':[2]})
        self.assertEqual(values['background_joint'],[3])

    def test_private_measurement_status_does_not_shadow_geometry_judgement(self):
        from task_generator.oracle_checks import evaluate_geometry,evaluate_shared_scene
        raw=dict(status='pass',reason='actual_measurement',samples_checked=3,native_geometry_witness=dict(status='pass',reason='actual_native_contact',samples_checked=3),source_functional_records={'records':[]})
        value=evaluate_geometry('grasp',raw)
        self.assertEqual(value['status'],'pass');self.assertEqual(value['measurements']['status'],'pass')
        shared=dict(status='pass',reason='actual_common_configuration',condition_ids=['x'],edges=[],terminal_boxes=[],state_requirements=[],geometry_complete=True,samples_checked=1)
        value=evaluate_shared_scene(shared)
        self.assertEqual(value['status'],'pass');self.assertEqual(value['measurements']['reason'],'actual_common_configuration')

    def test_released_target_hold_keeps_original_aperture_with_zero_increment(self):
        from task_generator.local_collector import direct_target_action
        ctx=SimpleNamespace(entry=SimpleNamespace(action_dim=8))
        conditions=[dict(id='placed',predicate='stack_stable')]
        with patch('task_generator.native_auto.stage_hold_action',side_effect=AssertionError('maximum opening is not a hold')):
            self.assertEqual(direct_target_action(ctx,conditions),[0.]*8)

    def test_held_target_exception_preserves_actual_hold_control(self):
        from task_generator.local_collector import direct_target_action
        ctx=SimpleNamespace(entry=SimpleNamespace(action_dim=8));conditions=[dict(id='held',predicate='lifted_held')]
        with patch('task_generator.native_auto.stage_hold_action',return_value=[0.]*7+[1.]) as held:
            self.assertEqual(direct_target_action(ctx,conditions),[0.]*7+[1.])
        held.assert_called_once_with(ctx,'held')

    def test_target_goal_observation_refreshes_current_fields_and_keeps_timer_history(self):
        import sys
        from task_generator.local_collector import observe_target_goal
        data=SimpleNamespace(qpos=1.,xpos=0.);timers=object()
        def observe():
            self.assertEqual(data.xpos,data.qpos)
            return {'condition_values':{'placed':True}}
        env=SimpleNamespace(observe_generated_goal=observe,_tg_leaf_candidates={},_tg_stack=timers)
        context=SimpleNamespace(model=object(),data=data,entry=env,bindings={'object':{'joint_ids':[]}})
        fake=SimpleNamespace(mj_forward=lambda model,state:setattr(state,'xpos',state.qpos))
        with patch.dict(sys.modules,{'mujoco':fake}):result=observe_target_goal(context,[dict(id='placed',subject='object',predicate='on_released')])
        self.assertIs(env._tg_stack,timers);self.assertTrue(result['candidate_values']['placed'])
