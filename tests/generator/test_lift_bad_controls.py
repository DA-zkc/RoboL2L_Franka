"""Typed known-fault report contracts; no synthetic native qualification."""
import copy
import importlib.util
import unittest


class LiftBadControlTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('task_generator.lift_bad_controls'),'separate known-fault mapper absent')
        from task_generator import lift_bad_controls
        return lift_bad_controls

    def test_control_report_only_claims_the_observed_target_check(self):
        module=self.module()
        for status in ('fail','unknown'):
            report=module.control_report('task','a'*64,'verify:F01_v1',1001,'initial_conditions',status,['raw-contract-only'],[],'actual fault measured')
            found={c['check_id']:c for c in report['checks']}
            self.assertEqual(found['initial_conditions']['status'],status)
            self.assertEqual(report['status'],status)
            self.assertTrue(all(c['status']=='unknown' for key,c in found.items() if key!='initial_conditions'))

    def test_known_fault_kind_cannot_choose_arbitrary_check_or_expected_outcome(self):
        module=self.module()
        value=dict(schema_version='private_player_entry_fault_v2',normal_entry_eligible=False,qualified=False,kind='missing_grasp_hold',check_id='oracle.grasp_hold',expected_status='unknown')
        self.assertEqual(module.validate_fault_kind(value),('oracle.grasp_hold','unknown'))
        for key,replacement in [('check_id','reset_rgb'),('expected_status','pass'),('schema_version','private_player_entry_hold_v2'),('normal_entry_eligible',True)]:
            bad=copy.deepcopy(value);bad[key]=replacement
            with self.assertRaises(ValueError):module.validate_fault_kind(bad)

    def test_raw_fault_hold_measures_one_second_and_final_tail_without_normal_entry_relabelling(self):
        module=self.module()
        rows=[dict(phase='fault_initial_state' if i==0 else 'fault_hold',time=i/20,object_position=[i*.001,0.,1.],qpos=[i*.001,0.,1.,1.,0.,0.,0.],target_freebody_velocity=dict(linear_qvel_m_s=[.03,0,0],angular_qvel_rad_s=[0,0,.1])) for i in range(21)]
        result=module.fault_hold_measurements(rows,list(range(7)))
        self.assertAlmostEqual(result['translation_drift_m'],.02)
        self.assertAlmostEqual(result['tail_linear_speed_m_s'],.03)
        self.assertAlmostEqual(result['tail_span_s'],.2)
        self.assertEqual(result['duration_s'],1.)
        bad=copy.deepcopy(rows);bad[-1]['phase']='grasp_hold'
        with self.assertRaises(ValueError):module.fault_hold_measurements(bad,list(range(7)))

    def test_fault_outcome_comes_from_raw_goal_rgb_force_or_drift_not_expected_label(self):
        module=self.module();self.assertTrue(callable(getattr(module,'evaluate_fault',None)))
        names=['g'+str(i) for i in range(85)];names[73]='left';names[77]='right'
        native=dict(geom_names=names,pad_names=[['left'],['right']],object_geom_ids=[83])
        rows=[dict(phase='fault_initial_state' if i==0 else 'fault_hold',time=i/20,object_position=[0.,0.,1.],qpos=[0.,0.,1.,1.,0.,0.,0.],target_freebody_velocity=dict(linear_qvel_m_s=[0.,0.,0.],angular_qvel_rad_s=[0.,0.,0.]),goal=dict(success=True,condition_values={'g':True}),grasped=True,contacts=[dict(geom_pair=pair,signed_distance_m=-.00001,normal_force_n=1.) for pair in ([73,83],[77,83])]) for i in range(21)]
        supplement=dict(target=dict(qpos_indices=list(range(7))))
        def fault(kind):
            cid,expected=module.FAULTS[kind]
            return dict(schema_version='private_player_entry_fault_v2',normal_entry_eligible=False,qualified=False,kind=kind,check_id=cid,expected_status=expected,rows=copy.deepcopy(rows),observations=dict(initial_goal_success=False,grasp_hold_observed=False),reset_rgb=dict(status='pass'))
        value=fault('goal_already_true');self.assertEqual(module.evaluate_fault(value,supplement,{},native,rgb_valid=True)['status'],'fail')
        value['rows'][0]['goal']=dict(success=False,condition_values={'g':False})
        self.assertEqual(module.evaluate_fault(value,supplement,{},native,rgb_valid=True)['status'],'pass')
        self.assertEqual(module.evaluate_fault(fault('blank_rgb_copy'),supplement,{},native,rgb_valid=False)['status'],'fail')
        value=fault('missing_grasp_hold');self.assertEqual(module.evaluate_fault(value,supplement,{},native,rgb_valid=True)['status'],'pass')
        value['rows'][-1]['contacts']=[]
        self.assertEqual(module.evaluate_fault(value,supplement,{},native,rgb_valid=True)['status'],'unknown')
        value=fault('target_velocity_kick')
        for i,row in enumerate(value['rows']):row['object_position'][0]=i*.001
        self.assertEqual(module.evaluate_fault(value,supplement,{},native,rgb_valid=True)['status'],'fail')

    def test_fresh_fault_source_cannot_be_replaced_by_copied_baseline_execution(self):
        module=self.module();self.assertTrue(callable(getattr(module,'validate_fresh_fault_binding',None)))
        helper=dict(path='/trusted-fault-helper.py',sha256='a'*64)
        native=dict(model_fields_sha256='b'*64,initial_qpos_sha256='c'*64,target_velocity_binding={},native_bindings=[],pad_names=[],object_geom_ids=[],geom_names=[])
        binding=dict(schema_version='private_player_entry_native_binding_v1',config={},build_manifest={},profile={},contract_helper={},seed=1001,execution=dict(actual='pinned_runtime_origins'),native_binding=native)
        baseline=dict(binding=binding,entry_binding=dict(control=dict(controller_class='JointPositionController',control_dim=7,action_dim=8)))
        fresh=dict(binding,schema_version='private_lift_binding_v4',helper=helper)
        fault=dict(fresh_binding=fresh,execution=binding['execution'],baseline_execution=binding['execution'],producer=helper,source_entry_binding=baseline['entry_binding'],baseline_qpos_sha256='c'*64,model_fields_sha256='b'*64,config={},build_manifest={},actual_control=dict(controller_class='JointPositionController',control_dim=7,action_dim=8))
        module.validate_fresh_fault_binding(fault,baseline,helper)
        for key in ('fresh_binding','baseline_execution'):
            bad=copy.deepcopy(fault);bad.pop(key)
            with self.assertRaises(ValueError):module.validate_fresh_fault_binding(bad,baseline,helper)
        bad=copy.deepcopy(fault);bad['fresh_binding']['execution']={'borrowed':'old'}
        with self.assertRaises(ValueError):module.validate_fresh_fault_binding(bad,baseline,helper)
        bad=copy.deepcopy(fault);bad['fresh_binding']['helper']=dict(helper,sha256='d'*64)
        with self.assertRaises(ValueError):module.validate_fresh_fault_binding(bad,baseline,helper)

    def test_explicit_fault_index_loader_is_separate_from_normal_entry(self):
        module=self.module();self.assertTrue(callable(getattr(module,'entry_fault_reports',None)))

    def test_bad_report_publisher_links_real_report_not_raw_fault_and_refuses_overwrite(self):
        self.assertIsNotNone(importlib.util.find_spec('tests.integration.audit_lift_bad_reports'))
        from tests.integration.audit_lift_bad_reports import publish_bad_reports
        from task_generator.lift_verifier import unknown_report
        import tempfile,json
        from pathlib import Path
        report=unknown_report('task','a'*64,'verify:F01_v1',1001,'not measured by unit contract')
        bundle=dict(reports=[dict(label='unit',kind='unsupported_initial_pose',report=report)],bad_cases=[dict(kind='unsupported_initial_pose',check_id='initial_conditions',expected_status='fail',observed_status='unknown',status='not_detected',raw_evidence=dict(path='/raw-fault-not-a-report.json',sha256='b'*64))],evidence_registry={},qualified=False,normal_entry_eligible=False,diagnostics=[])
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'negative';manifest=publish_bad_reports(output,bundle,dict(scope='contract-only'))
            self.assertNotEqual(manifest['bad_cases'][0]['evidence'],manifest['bad_cases'][0]['raw_evidence'])
            self.assertEqual(json.loads(Path(manifest['bad_cases'][0]['evidence']['path']).read_bytes())['schema_version'],'verifier_report_v1')
            with self.assertRaises(ValueError):publish_bad_reports(output,bundle,{})
