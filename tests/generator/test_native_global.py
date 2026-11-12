import unittest
from types import SimpleNamespace
from task_generator.native_global import measure_config_bindings,measure_reopen,global_negative_controls,validate_global_fault

class NativeGlobalTests(unittest.TestCase):
    def test_binding_measurement_detects_missing_actual_source_asset(self):
        config={'definition':{'entities':[{'id':'box'}]}}
        row={'entity':'box','body':'body','joints':['free'],'geoms':['shape'],'sites':[]}
        binding={'body_id':1,'joint_ids':[0],'geom_ids':{'shape':0},'site_ids':{}}
        wrapper=SimpleNamespace(body_name2id=lambda n:1,joint_name2id=lambda n:0,geom_name2id=lambda n:0,site_name2id=lambda n:0)
        env=SimpleNamespace(_tg={'assets':[{'entity':'box','asset_ref':'source'}],'config':config},sim=SimpleNamespace(model=wrapper))
        context=SimpleNamespace(config=config,entry=env,bindings={'box':binding})
        self.assertEqual(measure_config_bindings(context,{'binding_map':[row]})['status'],'pass')
        env._tg['assets']=[]
        result=measure_config_bindings(context,{'binding_map':[row]})
        self.assertEqual(result['status'],'fail');self.assertIn('source_asset_coverage',result['failures'])

    def test_original_reopen_judgment_is_measured_not_assumed(self):
        first={'seed':1};other={'seed':2}
        def compare(a,b):
            if a['seed']!=b['seed']:raise ValueError('reopen seed changed')
            return {'seed':a['seed'],'max_position_error_m':0}
        self.assertEqual(measure_reopen(first,first,compare)['status'],'pass')
        result=measure_reopen(first,other,compare);self.assertEqual(result['status'],'fail');self.assertIn('seed changed',result['reason'])

    def test_global_faults_are_private_calibration_inputs(self):
        config={'definition':{'entities':[{'id':'box'}],'goal':{'conditions':[{'id':'goal'}]}}}
        controls=global_negative_controls(config)
        self.assertEqual({r['check_id'] for r in controls},{'config_bindings','runtime_reopen','goal_checker_controls'})
        self.assertTrue(all(row['stage']=='global' for row in controls))
        for row in controls:
            self.assertEqual(validate_global_fault({'collection_mode':'calibration','operation':'global','fault':row['fault']}),row['fault'])
            with self.assertRaisesRegex(ValueError,'calibration-only'):validate_global_fault({'collection_mode':'production','operation':'global','fault':row['fault']})

    def test_callback_dispatches_global_fault_without_seed_field(self):
        from task_generator.native_verifier import NativeVerifierCallbacks
        from unittest.mock import patch
        callback=NativeVerifierCallbacks(None,'.',{'path':'unused','sha256':'0'*64});fault={'kind':'source_binding_missing','entity':'box'}
        with patch.object(callback,'_dispatch',return_value={'result_ref':{'path':'actual','sha256':'1'*64}}) as dispatch:
            callback.collect_calibration({},stage='global',heartbeat=lambda:None,fault=fault)
        kwargs=dispatch.call_args.kwargs;self.assertEqual(kwargs['fault'],fault);self.assertNotIn('seed',kwargs)

    def test_process_coverage_cannot_be_replaced_by_leaf_success(self):
        from task_generator.native_global import process_control_coverage
        config={'definition':{'goal':{'process_constraints':['push']}}}
        self.assertEqual(process_control_coverage(config,[])['status'],'unknown')
        positive={'process_ref':'push','expected':True,'actual':True,'passed':True}
        self.assertEqual(process_control_coverage(config,[positive])['status'],'unknown')
        negative={'process_ref':'push','expected':False,'actual':False,'passed':True}
        self.assertEqual(process_control_coverage(config,[positive,negative])['status'],'pass')
        self.assertEqual(process_control_coverage(config,[positive,dict(negative,passed=False,actual=True)])['status'],'fail')

    def test_shared_process_profile_needs_controls_for_each_actual_condition(self):
        from task_generator.native_global import process_control_coverage
        config={'definition':{'goal':{'process_constraints':['push'],'conditions':[{'id':'a','predicate':'pushed_to_region'},{'id':'b','predicate':'pushed_to_region'}]}}}
        rows=[dict(process_ref='push',condition_id='a',expected=value,actual=value,passed=True) for value in (True,False)]
        self.assertEqual(process_control_coverage(config,rows)['status'],'unknown')
        rows += [dict(row,condition_id='b') for row in rows]
        self.assertEqual(process_control_coverage(config,rows)['status'],'pass')

    def test_source_positive_frames_include_settling_and_complete_observation(self):
        from task_generator.native_global import source_positive_frames
        frames=source_positive_frames({'joint':[.3]},action_dim=8,timestep=.002,settling_s=.2,stable_duration_s=.2,max_steps=120)
        self.assertEqual(sum(row['physics_steps'] for row in frames),201)
        self.assertEqual(frames[0]['joint_values'],{'joint':[.3]})
        self.assertTrue(all(not row['joint_values'] and row['reset_velocities'] is False for row in frames[1:]))
        self.assertTrue(all(row['physics_steps']<=120 for row in frames))
