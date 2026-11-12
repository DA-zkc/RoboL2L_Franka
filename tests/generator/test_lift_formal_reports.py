"""Offline scalar/contract tests; no fixture establishes native qualification."""
import copy
import importlib.util
import math
import unittest
import tempfile
from pathlib import Path


class LiftFormalReportTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('task_generator.lift_measurements'),'strict Lift measurement module absent')
        from task_generator import lift_measurements
        return lift_measurements

    def test_length_fit_uses_real_maximum_plus_spec_floor_and_never_clips_cap(self):
        module=self.module()
        fitted=module.fit_length_limit([.0002,.0003],feature_m=.04,cap_m=.003)
        self.assertAlmostEqual(fitted['value'],.00031)
        self.assertEqual(fitted['numerical_floor_m'],.00001)
        with self.assertRaisesRegex(ValueError,'cap'):
            module.fit_length_limit([.003],feature_m=.04,cap_m=.003)
        for measurements in ([],[float('nan')],[-1.]):
            with self.assertRaises(ValueError):module.fit_length_limit(measurements,feature_m=.04,cap_m=.003)

    def test_scope_ids_and_unknowns_cannot_be_downgraded_to_pass(self):
        self.assertIsNotNone(importlib.util.find_spec('task_generator.lift_verifier'),'strict Lift report module absent')
        from task_generator.lift_verifier import GLOBAL_CHECKS,SEED_CHECKS,unknown_report
        self.assertEqual(list(GLOBAL_CHECKS),['config_bindings','native_model_fidelity','goal_checker_controls','runtime_reopen'])
        self.assertIn('initial_conditions',SEED_CHECKS);self.assertIn('initial_hold_stability',SEED_CHECKS)
        for scope,expected in [('global',GLOBAL_CHECKS),('seed',SEED_CHECKS)]:
            report=unknown_report('task','a'*64,'verify:F01_v1',None if scope=='global' else 1001,'required actual observation absent')
            self.assertEqual(report['status'],'unknown')
            self.assertEqual({c['check_id'] for c in report['checks']},set(expected))
            self.assertTrue(all(c['required'] and c['status']=='unknown' for c in report['checks']))

    def test_orientation_is_computed_only_from_explicit_native_addresses(self):
        module=self.module()
        rows=[dict(qpos=[99.,0.,0.,0.,1.,0.,0.,0.]),dict(qpos=[99.,0.,0.,0.,math.cos(.1),0.,0.,math.sin(.1)])]
        self.assertIsNone(module.rotation_drift(rows,None))
        self.assertAlmostEqual(module.rotation_drift(rows,[1,2,3,4,5,6,7]),.2)
        with self.assertRaises(ValueError):module.rotation_drift(rows,[0,1])

    def test_physics_evaluation_is_numeric_and_does_not_raise_joint_caps(self):
        module=self.module()
        samples=[dict(model_fields_sha256='a'*64,feature_m=.04,cap_profile=dict(profile_ref='verify:F01_v1',max_penetration_m=.001,max_revolute_violation_rad=.001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[-1,-1,0],[1,1,2]],allowed_contact_depth_m={'7:83':.002}),pair_max_depth_m={'7:83':.0002})]
        evaluation,candidates=module.fit_physics_evaluation(samples)
        self.assertEqual(set(evaluation),{'profile_ref','max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m','workspace_bounds_m','allowed_contact_depth_m'})
        self.assertAlmostEqual(evaluation['allowed_contact_depth_m']['7:83'],.00021)
        self.assertEqual(evaluation['max_revolute_violation_rad'],.001)
        self.assertEqual(evaluation['max_prismatic_violation_m'],.0001)
        self.assertFalse(candidates['enabled']);self.assertFalse(candidates['qualified'])
        changed=copy.deepcopy(samples);changed[0]['pair_max_depth_m']['7:83']=.002
        with self.assertRaisesRegex(ValueError,'cap'):module.fit_physics_evaluation(changed)

    def test_aggregation_keeps_unknown_and_scope_and_rejects_duplicate_or_foreign_reports(self):
        from task_generator import lift_verifier as module
        self.assertTrue(hasattr(module,'aggregate_reports'),'strict scope aggregation absent')
        global_report=module.unknown_report('task','a'*64,'verify:F01_v1',None,'unobserved')
        seed_report=module.unknown_report('task','a'*64,'verify:F01_v1',1001,'unobserved')
        expected=[('task','a'*64,None),('task','a'*64,1001),('task','a'*64,1002)]
        result=module.aggregate_reports([global_report,seed_report],expected)
        self.assertEqual(result['status'],'unknown');self.assertFalse(result['qualified'])
        self.assertEqual(result['missing_reports'],[['task','a'*64,1002]])
        self.assertEqual(set(result['unknown_checks']['global']),set(module.GLOBAL_CHECKS))
        self.assertEqual(set(result['unknown_checks']['seed']),set(module.SEED_CHECKS))
        for invalid in ([seed_report,seed_report],[dict(seed_report,seed=9999)]):
            with self.assertRaises(ValueError):module.aggregate_reports(invalid,expected)
        modified=copy.deepcopy(seed_report);modified['checks'][0]['status']='fail';modified['status']='fail'
        self.assertEqual(module.aggregate_reports([modified],expected)['status'],'fail')

    def test_path_contract_requires_exact_unique_poses_profile_and_finite_candidate_scope(self):
        from task_generator import lift_verifier as module
        self.assertTrue(hasattr(module,'path_results'),'strict path evaluation absent')
        import hashlib,json
        rows=[dict(phase=phase,qpos=[1.,2.],eef=[0.,0.,1.]) for phase in ['approach','descend','grasp_hold']]
        dynamic=dict(rows=rows,metadata=dict(target_rotation=[[1,0,0],[0,1,0],[0,0,1]]))
        evaluation=dict(max_penetration_m=.001,allowed_contact_depth_m={})
        ref=dict(path='/synthetic-contract-only.json',sha256='a'*64)
        parameters=dict(max_penetration_m=.001,allowed_contact_depth_m={},sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2),attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=math.radians(5))
        poses=[dict(role=role,phase=row['phase'],target_position_m=row['eef'],target_rotation=dynamic['metadata']['target_rotation'],source_qpos_sha256=hashlib.sha256(json.dumps(row['qpos'],separators=(',',':')).encode()).hexdigest(),result=dict(status='pass',position_error_m=.001,rotation_error_rad=.01)) for role,row in zip(['pregrasp','grasp','lift'],rows)]
        path=dict(evaluation_profile=ref,evaluated_physics_profile=evaluation,search_parameters=parameters,key_poses=poses,approach=[dict(result=dict(status='pass',samples_checked=2))],attached_lift=dict(status='pass',samples_checked=2,scope='kinematic_attached_collision_witness_not_dynamic_grasp_proof'))
        self.assertTrue(all(module.path_results(dynamic,path,evaluation,ref).values()))
        for key in ['evaluation_profile','evaluated_physics_profile','search_parameters']:
            changed=copy.deepcopy(path);changed.pop(key)
            self.assertFalse(any(module.path_results(dynamic,changed,evaluation,ref).values()))
        changed=copy.deepcopy(path);changed['key_poses'].append(changed['key_poses'][0])
        self.assertFalse(module.path_results(dynamic,changed,evaluation,ref)['oracle.key_poses'])
        changed=copy.deepcopy(path);changed['attached_lift']['scope']='complete_dynamic_oracle'
        self.assertFalse(module.path_results(dynamic,changed,evaluation,ref)['oracle.attached_lift'])
        changed=copy.deepcopy(path);changed['approach'][0]['result']['samples_checked']=True
        self.assertFalse(module.path_results(dynamic,changed,evaluation,ref)['oracle.local_approach'])
        changed=copy.deepcopy(path);changed['key_poses'][0]['source_qpos_sha256']='b'*64
        with self.assertRaises(ValueError):module.path_results(dynamic,changed,evaluation,ref)

    def test_evidence_registry_detects_modified_raw_file_and_path_identity(self):
        from task_generator.lift_verifier import register
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/'a';b=Path(folder)/'b';a.write_bytes(b'raw');b.write_bytes(b'raw')
            registry={};ref=file_ref(a)
            self.assertNotEqual(register(registry,ref),register(registry,file_ref(b)))
            a.write_bytes(b'tampered')
            with self.assertRaises(ValueError):register(registry,ref)

    def test_formal_producer_exposes_separate_global_and_batch_reports(self):
        from task_generator.lift_verifier import LiftReportProducer
        self.assertTrue(callable(getattr(LiftReportProducer,'global_report',None)),'global report producer absent')
        self.assertTrue(callable(getattr(LiftReportProducer,'batch_reports',None)),'bound batch report producer absent')
        import inspect
        self.assertIn('goal_controls_ref',inspect.signature(LiftReportProducer.global_report).parameters)
        self.assertIn('reopen_controls_ref',inspect.signature(LiftReportProducer.global_report).parameters)
        self.assertIn('global_controls_refs',inspect.signature(LiftReportProducer.batch_reports).parameters)

    def test_selected_evaluation_cannot_borrow_an_omitted_pair_allowance(self):
        from task_generator.lift_verifier import validate_evaluation
        caps=dict(profile_ref='verify:F01_v1',max_penetration_m=.001,max_revolute_violation_rad=.001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[-1,-1,0],[1,1,2]],allowed_contact_depth_m={'1:2':.0001})
        chosen=copy.deepcopy(caps);chosen['allowed_contact_depth_m']={}
        with self.assertRaisesRegex(ValueError,'pair limit'):validate_evaluation(chosen,caps)
        chosen['max_penetration_m']=.00001;validate_evaluation(chosen,caps)
        for invalid in (True,float('nan'),-.001):
            bad=copy.deepcopy(chosen);bad['max_penetration_m']=invalid
            with self.assertRaises(ValueError):validate_evaluation(bad,caps)

    def test_path_pass_requires_recomputed_native_allowances_not_self_reported_pair_ids(self):
        from task_generator.lift_verifier import evaluate_seed
        # An internal scalar evaluator fixture only; it lacks the loader's native
        # proof and therefore cannot establish native path qualification.
        physics=dict(finite=True,mass_inertia_valid=True,target_collision_present=True,max_revolute_violation_rad=0.,max_prismatic_violation_m=0.,target_positions_m=[[0,0,1.]])
        rows=[dict(phase=phase,time=float(i),qpos=[0.],eef=[0,0,1.],object_position=[0,0,1.],physics=physics,goal=dict(success=False,condition_values={'g':False}),target_freebody_velocity=dict(linear_qvel_m_s=[0,0,0],angular_qvel_rad_s=[0,0,0])) for i,phase in enumerate(['initial_reset','initial_hold','grasp_hold'])]
        dynamic=dict(rows=rows,binding={},metadata={},reset_rgb=dict(status='pass'),initial_hold_observations=dict(tail_row_indices=[1]),grasp_hold_observations=dict(observed_hold_duration_s=1.))
        evaluation=dict(max_penetration_m=.001,max_revolute_violation_rad=.001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[-1,-1,0],[1,1,2]],allowed_contact_depth_m={})
        ref=dict(path='/contract-only.json',sha256='a'*64)
        path=dict(evaluation_profile=ref,evaluated_physics_profile=evaluation,search_parameters=dict(max_penetration_m=.001,allowed_contact_depth_m={},sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2)),approach=[dict(result=dict(status='pass',samples_checked=2))],attached_lift=dict(status='pass',samples_checked=2,scope='kinematic_attached_collision_witness_not_dynamic_grasp_proof'))
        sample=dict(dynamic=dynamic,path=path,supplement=None,evidence_ids=[],pair_max_depth_m={},config=dict(definition=dict(goal=dict(conditions=[dict(id='g')]))))
        checks,observations=evaluate_seed(sample,evaluation,ref,'verify:F01_v1');found={c['check_id']:c for c in checks}
        self.assertIs(observations['wrapper_goal_false_at_reset'],True)
        self.assertEqual(found['oracle.local_approach']['status'],'unknown')
        self.assertEqual(found['oracle.attached_lift']['status'],'unknown')
        self.assertEqual(found['initial_conditions']['status'],'unknown')
        self.assertEqual(found['initial_hold_stability']['status'],'unknown')
        self.assertEqual(found['reset_rgb']['status'],'unknown')
        self.assertEqual(found['goal_false_at_reset']['status'],'unknown')

    def test_measured_sdk_and_core_origins_must_match_verified_inventory_not_equal_bytes_elsewhere(self):
        from task_generator import lift_verifier as module
        self.assertTrue(callable(getattr(module,'validate_origin_inventory',None)),'exact measurement origin inventory check absent')
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);code=root/'frozen';origins={};files={};roots={};sdk_files={}
            for name in ('cap_harness','libero','robosuite','mujoco'):
                base=root/name;base.mkdir();path=base/'__init__.py';path.write_text('# SDK contract bytes\n');roots[name]=str(base);origins[name]=file_ref(path);sdk_files[name+'/__init__.py']=origins[name]['sha256']
            for name in ('task_generator.physics','task_generator.geometry','task_generator.kinematics','task_proposer.contracts','runtime_plugins.tg_generated_env.native_domain'):
                path=code/(name.replace('.','/')+'.py');path.parent.mkdir(parents=True,exist_ok=True);path.write_text('# frozen core contract bytes\n');origins[name]=file_ref(path);files[path.relative_to(code).as_posix()]=origins[name]['sha256']
            numpy=root/'actual-native-runtime-numpy.py';numpy.write_text('# actual-runtime fixture origin\n');numpy_ref=file_ref(numpy);origins['numpy']=numpy_ref
            sdk=dict(module_roots=roots,files=sdk_files);manifest=dict(files=files)
            module.validate_origin_inventory(origins,sdk,code,manifest,numpy_ref)
            clone=root/'same-bytes-outside-sdk.py';clone.write_bytes(Path(origins['robosuite']['path']).read_bytes())
            bad=copy.deepcopy(origins);bad['robosuite']=file_ref(clone)
            with self.assertRaisesRegex(ValueError,'SDK'):module.validate_origin_inventory(bad,sdk,code,manifest,numpy_ref)
            clone.write_bytes(Path(origins['task_generator.physics']['path']).read_bytes());bad=copy.deepcopy(origins);bad['task_generator.physics']=file_ref(clone)
            with self.assertRaisesRegex(ValueError,'frozen'):module.validate_origin_inventory(bad,sdk,code,manifest,numpy_ref)
            clone.write_bytes(numpy.read_bytes());bad=copy.deepcopy(origins);bad['numpy']=file_ref(clone)
            with self.assertRaisesRegex(ValueError,'NumPy'):module.validate_origin_inventory(bad,sdk,code,manifest,numpy_ref)
            bad=copy.deepcopy(sdk);bad['files']['robosuite/__init__.py']='f'*64
            with self.assertRaisesRegex(ValueError,'inventory'):module.validate_origin_inventory(origins,bad,code,manifest,numpy_ref)
            bad=copy.deepcopy(manifest);bad['files']['task_generator/physics.py']='f'*64
            with self.assertRaisesRegex(ValueError,'manifest'):module.validate_origin_inventory(origins,sdk,code,bad,numpy_ref)

    def test_report_process_must_be_the_actual_locked_native_interpreter_for_numpy_proof(self):
        from task_generator import lift_verifier as module
        self.assertTrue(callable(getattr(module,'validate_measurement_execution',None)))
        with tempfile.TemporaryDirectory() as folder:
            lock=dict(python=str(Path(folder)/'foreign-native-venv/bin/python'))
            with self.assertRaisesRegex(ValueError,'native interpreter'):module.validate_measurement_execution({},lock)
