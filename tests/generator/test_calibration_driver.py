import tempfile,unittest
from pathlib import Path
from task_proposer.artifacts import seal,read_ref

class CalibrationDriverTests(unittest.TestCase):
    def test_known_bad_plan_reports_unimplemented_coverage(self):
        from task_generator.calibration_driver import negative_control_plan
        profile=dict(robot_binding={'joint_names':['robot_joint']},required_checks={'global_checks':['native_model_fidelity','goal_checker_controls'],'seed_checks':['native_state_finite','joint_limits','oracle.key_poses']})
        descriptor={'assets':[{'entity':'cube','native_kind':'object'}]}
        plan=negative_control_plan(descriptor,profile)
        self.assertIn('goal_checker_controls',plan['missing_checks'])
        self.assertIn('oracle.key_poses',plan['missing_checks'])
        self.assertEqual(plan['missing_search_controls'],['ik_search_miss','path_search_miss'])
        self.assertTrue(any(c['fault']['kind']=='nonfinite_state' for c in plan['controls']))

    def test_shared_scheduler_collects_two_configs_twenty_seeds_without_claiming_calibration(self):
        self._pipeline(False)

    def test_complete_measured_control_collection_reaches_assembler_and_promotion(self):
        self._pipeline(True)

    def _pipeline(self,complete,transient=False,global_fail=False,dynamic=False):
        from task_generator.calibration_driver import run_calibration_matrix
        from unittest.mock import patch
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();calls=[];cases={};matrix={'cases':[]}
            runtime=seal(root,{'mode':'calibration'});catalog=seal(root,{});annotations=seal(root,{})
            from task_generator.native_device import current_execution_device
            devices=[]
            class Compiler:
                runtime_lock=runtime
                def __call__(self,config,work,heartbeat):
                    if dynamic:devices.append(current_execution_device())
                    work.mkdir(parents=True,exist_ok=True);p=work/'native-task.json';p.write_text('{"assets":[{"entity":"cube","native_kind":"object"}]}')
                    return seal(root,{'config':seal(root,config),'task_fingerprint':config['definition']['task_id'],'native_files':[file_ref(p)]})
            class Callbacks:
                def __init__(self,store,artifact_root,policy_ref):self.policy_ref=policy_ref
                def prepare_inputs(self,job,protocol_ref,heartbeat):
                    if dynamic:devices.append(current_execution_device())
                    profile=seal(root,dict(id='verify',oracle_protocol='necessary_local_v1',calibration_scope={'asset_hashes':['source'],'controller_hash':'controller','scale_intervals':{'asset':[1,1]}},robot_binding={'joint_names':[]},required_checks={'global_checks':['native_model_fidelity','goal_checker_controls'],'seed_checks':['native_state_finite']}))
                    evidence=seal(root,{'source_scope':{'asset_hashes':['source'],'controller_hash':'controller','scales':{'asset':[1]}}})
                    return seal(root,dict(status='input_definitions_prepared',profile=profile,goal_controls=seal(root,{'schema_version':'automatic_goal_controls_v1','profile':profile}),preflight_seed=1001,source_derivation=evidence))
                def collect_calibration(self,job,*,stage,heartbeat,seed=None,fault=None):
                    if dynamic:devices.append(current_execution_device())
                    calls.append((job['task_id'],stage,seed,fault));policy=read_ref(self.policy_ref)
                    cid='native_state_finite' if stage=='seed' else 'native_model_fidelity'
                    evidence=seal(root,{'actual_test_stub':True,'seed':seed});eid=evidence['sha256']
                    status=(transient if isinstance(transient,str) else 'unknown') if transient and job['task_id']=='case0' and stage=='seed' and seed==1002 and fault is None else 'fail' if global_fail and stage=='global' else 'fail' if fault else 'pass'
                    report=seal(root,dict(status=status,checks=[{'check_id':cid,'status':'fail' if fault else 'pass','required':True,'evidence_refs':[eid]}]))
                    return seal(root,{'report':report,'evidence_registry':{eid:evidence}})
            for i in range(2):
                key='case'+str(i);config={'definition':{'task_id':key,'family':'F01'},'verification_profile':'verify'};ref=seal(root,config)
                cases[key]={'config':config,'config_ref':ref,'compiler':Compiler(),'compile_runtime_ref':runtime,'resource':'gpu7'}
                matrix['cases'].append({'case_id':key,'family':'F01','config_ref':ref})
            matrix.update(catalog_ref=catalog,annotations_ref=annotations)
            from contextlib import ExitStack
            with ExitStack() as stack:
                stack.enter_context(patch('task_generator.calibration_driver.NativeVerifierCallbacks',Callbacks))
                if complete:
                    stack.enter_context(patch('task_generator.calibration_driver.negative_control_plan',return_value={'controls':[{'check_id':'native_state_finite','expected_status':'fail','fault':{'kind':'nonfinite_state'}}],'missing_checks':[],'missing_search_controls':[]}))
                    assembler=stack.enter_context(patch('task_generator.calibration.assemble_calibration',return_value={'status':'pass','offline_stub':True}))
                    production=seal(root,{'offline_promotion_stub':True})
                    promoter=stack.enter_context(patch('task_generator.promotion.promote_calibrated_catalog',return_value={'catalog_ref':production,'annotations_ref':production,'promotion_receipt_ref':production}))
                options=dict(execution_devices={'gpu7':dict(gpu='7'),'gpu0':dict(gpu='0')}) if dynamic else {}
                capacities={'gpu7':1,'gpu0':1} if dynamic else {'gpu7':1}
                result=run_calibration_matrix(matrix,cases,root,store=None,slots=2 if dynamic else 1,resources=capacities,resume=True,**options)
                before=len(calls)
                replay=run_calibration_matrix(matrix,cases,root,store=None,slots=2 if dynamic else 1,resources=capacities,resume=True,**options)
                if dynamic:self.assertTrue(devices);self.assertTrue(all(d and d['gpu'] in ('0','7') for d in devices))
            good=[c for c in calls if c[1]=='seed' and c[3] is None]
            self.assertEqual(len(good),60 if transient and not global_fail and complete else 40)
            if not global_fail:self.assertEqual(len(calls),before)
            self.assertEqual(len(good),len({(row[0],row[2]) for row in good}))
            self.assertEqual(result['status'],'fail' if global_fail else 'pass' if complete else 'pending');self.assertEqual(replay['status'],result['status'])
            if complete and not global_fail:
                self.assertEqual(len(result['promotions']),1);assembler.assert_called_once();promoter.assert_called_once()
                args=assembler.call_args.args;self.assertEqual(len(args[1]),40);self.assertEqual(len(args[2]),2);self.assertEqual(len(args[3]),2)
                history=next(read_ref(ref) for ref in args[4].values() if read_ref(ref).get('schema_version')=='native_calibration_sampling_history_v1')
                self.assertEqual(len(history['samples']),len(good))
                if transient:
                    self.assertTrue(any(row['status']==(transient if isinstance(transient,str) else 'unknown') for row in history['samples']))
                    self.assertNotIn(('case0',1002),{(row['task_id'],row['seed']) for row in args[1]})
            else:
                self.assertFalse(result['promotions'])
                if not global_fail:self.assertTrue(any('negative' in r.get('reason','') for r in result['results']))

    def test_scheduler_preserves_task_case_for_failed_dependencies(self):
        from task_generator.acceptance import run_job_graph
        jobs=[dict(case_id='opaque-parent',task_case='actual-case',dependencies=[]),dict(case_id='opaque-child',task_case='actual-case',dependencies=['opaque-parent'])]
        rows=run_job_graph(jobs,lambda job:{'status':'fail'},slots=1)
        self.assertTrue(all(row.get('task_case')=='actual-case' for row in rows))

    def test_runtime_binding_requires_calibration_same_code_and_explicit_gpu(self):
        from task_generator.calibration_driver import validate_calibration_bindings
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);code=seal(root,{'code_sha256':'one'})
            lock=seal(root,{'mode':'calibration','gpu':'7','code_manifest':code})
            binding={'x':{'compile_runtime_ref':lock,'resource':'gpu7'}}
            self.assertEqual(validate_calibration_bindings(binding,{'gpu7':{'gpu':'7','slots':1}}),'one')
            with self.assertRaisesRegex(ValueError,'GPU'):
                validate_calibration_bindings(binding,{'gpu7':{'gpu':'4','slots':1}})
            binding['x']['compile_runtime_ref']=seal(root,{'mode':'production','gpu':'7','code_manifest':code})
            with self.assertRaisesRegex(ValueError,'calibration runtime'):
                validate_calibration_bindings(binding,{'gpu7':{'gpu':'7','slots':1}})

    def test_premeasurement_profile_merge_unions_only_measured_source_scope(self):
        from task_generator.calibration_driver import merge_input_profiles
        base={'id':'v','robot_binding':{'joint_names':['j']},'required_checks':{'global_checks':['g'],'seed_checks':['s']},'calibration_scope':{'controller_hash':'c','asset_hashes':['a'],'scale_intervals':{'asset-a':[1,1]}}}
        import copy
        other=copy.deepcopy(base);other['calibration_scope'].update(asset_hashes=['b'],scale_intervals={'asset-b':[.9,1.1]})
        merged=merge_input_profiles([base,other])
        self.assertEqual(merged['calibration_scope']['asset_hashes'],['a','b'])
        self.assertEqual(set(merged['calibration_scope']['scale_intervals']),{'asset-a','asset-b'})
        other['robot_binding']['joint_names']=['different']
        with self.assertRaisesRegex(ValueError,'protocol/controller'):
            merge_input_profiles([base,other])

    def test_negative_coverage_is_shared_across_actual_calibration_cases(self):
        from task_generator.calibration_driver import missing_negative_coverage
        profile={'required_checks':{'global_checks':['native_model_fidelity'],'seed_checks':['penetration','oracle.key_poses']}}
        plans=[{'missing_checks':['oracle.key_poses'],'missing_search_controls':['ik_search_miss','path_search_miss']}, {'missing_checks':['penetration'],'missing_search_controls':[]}]
        self.assertEqual(missing_negative_coverage(profile,plans),[])

    def test_calibration_seeds_skip_reserved_evaluation_seeds(self):
        from task_generator.calibration_driver import calibration_seeds
        seeds=calibration_seeds({'preflight_seed':1001},[1002,1003,1010])
        self.assertEqual(len(seeds),20);self.assertFalse(set(seeds)&{1002,1003,1010})
        self.assertEqual(seeds[0],1004)

    def test_scheduler_hydrates_task_case_from_older_checkpoint_rows(self):
        from task_generator.acceptance import run_job_graph
        import json
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint=Path(tmp)/'jobs.json';jobs=[dict(case_id='opaque',task_case='source-case',dependencies=[])]
            run_job_graph(jobs,lambda job:{'status':'pass'},slots=1,checkpoint=checkpoint)
            saved=json.loads(checkpoint.read_text());saved['results']['opaque'].pop('task_case');checkpoint.write_text(json.dumps(saved))
            result=run_job_graph(jobs,lambda job:self.fail('completed job repeated'),slots=1,checkpoint=checkpoint,resume=True)
            self.assertEqual(result[0]['task_case'],'source-case')

    def test_global_negative_controls_use_global_collection_and_unreserved_seed(self):
        from task_generator.calibration_driver import CalibrationStageDriver
        driver=object.__new__(CalibrationStageDriver);driver.cases={'a':{'resource':'gpu7'}}
        node={'stage':'scope','group':'scope','case_id':'scope:calibration_scope','resource':'gpu7','input_versions':{}}
        result={'status':'pass','keys':['a'],'seeds':list(range(1004,1024)),'negative_plans':{'a':{'controls':[{'stage':'global','check_id':'runtime_reopen','expected_status':'fail','fault':{'kind':'reopen_seed_changed'}}]}}}
        rows=driver.expand(node,result);control=next(row for row in rows if 'control' in row)
        self.assertEqual(control['collection_stage'],'global');self.assertNotIn('seed',control)
        self.assertEqual(control['control']['fault']['seed'],1004)

    def test_incomplete_positive_block_collects_new_distinct_seeds_and_resumes(self):
        self._pipeline(True,transient=True)

    def test_global_failure_does_not_hide_behind_endless_seed_replacement(self):
        self._pipeline(True,transient=True,global_fail=True)

    def test_missing_native_controls_blocks_positive_replacement(self):
        self._pipeline(False,transient=True)

    def test_dynamic_runtime_inventory_reaches_entire_calibration_graph(self):
        self._pipeline(True,dynamic=True)

    def test_physical_seed_failure_is_retained_and_replaced_not_called_positive(self):
        self._pipeline(True,transient='fail')

class CalibrationLeaseHeartbeatTests(unittest.TestCase):
    def test_cancellation_reaches_compile_before_any_native_work(self):
        from task_generator.calibration_driver import CalibrationStageDriver
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def cancelled():raise ValueError('outer lease expired')
            driver=CalibrationStageDriver({'catalog_ref':seal(root,{}),'annotations_ref':seal(root,{}),'cases':[]},{},root,None,seal(root,{}),heartbeat=cancelled)
            with self.assertRaisesRegex(ValueError,'outer lease expired'):driver.execute({'case_id':'case:compile','task_case':'case','stage':'compile'})
