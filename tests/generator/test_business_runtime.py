"""Outer orchestration contracts; policy fixtures are not native calibration proof."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from task_proposer.artifacts import seal,read_ref,file_ref
ROOT=Path(__file__).resolve().parents[2]

class BusinessSnapshotTests(unittest.TestCase):
    def test_real_empty_store_snapshot_has_no_invented_feedback_or_example_input(self):
        from task_generator.business_runtime import build_business_snapshot
        from task_proposer.store import OuterStore
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.coordinator import OuterCoordinator
        from acv.loop import BranchStore
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();original=BranchStore(root/'original')
            with original.transaction(create=True):pass
            model=seal(root,{'model':'offline-test-no-api'});outer=OuterStore(root/'outer.sqlite')
            coordinator=OuterCoordinator(outer,ProposalPipeline(root/'pipeline',model['path']),root)
            native=json.loads((ROOT/'catalogs/unified/native-catalog-v1.json').read_text());annotations=json.loads((ROOT/'catalogs/unified/annotations-v1.json').read_text())
            research=dict(robot='fixed_base_franka_panda',gripper='panda_parallel_jaw',simulator='mujoco',batch_size=3,family_ids=sorted(__import__('task_proposer.contracts',fromlist=['FAMILIES']).FAMILIES),learning_question_codes=['L'+str(i) for i in range(1,8)],constraints=['Use original AC-Player-V; no invented learning evidence.'])
            capacity=dict(snapshot_id='measured-empty-runner',available_slots=0,expires_at=outer.clock()+60)
            result=build_business_snapshot(coordinator,original,native,annotations,research_contract=research,branches={},task_conditions={},capacity=capacity)
            self.assertFalse(result['example_only']);self.assertEqual(result['ac_experiences'],[])
            self.assertEqual(result['feedback_summaries']['task_results'],[]);self.assertEqual(len(result['task_space']['families']),13)
            self.assertTrue(all(not r['covered'] for r in result['task_space']['families']))
            self.assertTrue(all(r['n']==0 and r['mean_success'] is None for r in result['feedback_summaries']['family_metrics']))
            self.assertEqual(result['task_history']['runner_available_slots'],0)
            self.assertEqual(coordinator.begin(result,'pending-capabilities')['status'],'awaiting_model')

class BusinessPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.profile=dict(id='verify:v',enabled=True,oracle_protocol='necessary_local_v1',physics={'threshold':.003},required_checks={'global_checks':['native_model_fidelity'],'seed_checks':['penetration']},calibration_scope=dict(asset_hashes=['a','b'],controller_hash='c',scale_intervals={'asset:a':[1,1]}))
        self.cal_profile=seal(self.root,self.profile);self.record=dict(status='pass',profile_ref='verify:v',profile_sha256=self.cal_profile['sha256'],good_cases=[{'seed':1002}],global_cases=[{'build_manifest':seal(self.root,{})}],bad_cases=[],evidence_registry={})
        self.calibration=seal(self.root,self.record);self.evaluation=seal(self.root,{'unseen_seeds':[90]});self.closure=seal(self.root,{'source':'closure'})
        self.policy=seal(self.root,dict(profile=self.cal_profile,calibration=self.calibration,evaluation_campaign=self.evaluation,selection_rng_seed=7,registration_closure=self.closure,excluded_seeds=[1010],goal_controls=seal(self.root,{'config_hash':'OLD'}),global_report=seal(self.root,{'task_id':'OLD'})))
        config=seal(self.root,{'definition':{'task_id':'new-task'},'verification_profile':'verify:v'});self.build=seal(self.root,{'task_id':'new-task','config':config})
        self.draft=copy.deepcopy(self.profile);self.draft['calibration_scope']['asset_hashes']=['a'];self.draft_ref=seal(self.root,self.draft)
        facts=dict(asset_hashes=['a'],controller_hash='c',scales={'asset:a':[1.]})
        self.prepared=dict(profile=self.draft_ref,goal_controls=seal(self.root,dict(schema_version='automatic_goal_controls_v1',config_hash=config['sha256'],profile=self.draft_ref)),source_derivation=seal(self.root,dict(build_manifest=self.build,source_scope=facts)),preflight_seed=1001)
    def bind(self,prepared=None):
        from task_generator.business_runtime import bind_proposed_policy
        with patch('task_generator.calibration.assemble_calibration',return_value=self.record) as assembled,patch('task_generator.business_runtime._build_runtime_identity',return_value={'code':'same'}),patch('task_generator.business_runtime._verify_prepared_origin'):
            result=bind_proposed_policy(self.build,seal(self.root,prepared or self.prepared),[self.policy],self.root)
            return result,assembled.call_count
    def test_new_task_uses_prepared_evidence_without_development_calibration(self):
        result,calls=self.bind();self.assertEqual(calls,0);self.assertEqual(result['status'],'bound')
        policy=read_ref(result['policy_ref']);controls=read_ref(policy['goal_controls'])
        self.assertEqual(controls['config_hash'],read_ref(self.build)['config']['sha256']);self.assertEqual(controls['profile'],self.draft_ref)
        self.assertNotIn('global_report',policy);self.assertNotEqual(policy['goal_controls'],read_ref(self.policy)['goal_controls'])
        self.assertEqual(policy['excluded_seeds'],[1001]);self.assertNotIn('calibration',policy);self.assertEqual(policy['excluded_eval_seeds'],[90])
    def test_new_actual_source_and_protocol_do_not_require_development_campaign(self):
        p=copy.deepcopy(self.prepared);source=read_ref(p['source_derivation']);source['source_scope']['asset_hashes']=['new-source'];p['source_derivation']=seal(self.root,source)
        result,_=self.bind(p);self.assertEqual(result['status'],'bound')
        p=copy.deepcopy(self.prepared);draft=copy.deepcopy(self.draft);draft['physics']['threshold']=.004;p['profile']=seal(self.root,draft)
        controls=read_ref(p['goal_controls']);controls['profile']=p['profile'];p['goal_controls']=seal(self.root,controls)
        result,_=self.bind(p);self.assertEqual(result['status'],'bound')
    def test_foreign_task_controls_are_rejected_before_scope_reuse(self):
        p=copy.deepcopy(self.prepared);controls=read_ref(p['goal_controls']);controls['config_hash']='OLD';p['goal_controls']=seal(self.root,controls)
        with self.assertRaisesRegex(ValueError,'control.*config'):self.bind(p)

class BusinessDispatchTests(unittest.TestCase):
    def test_model_step_is_read_only_unless_explicitly_requested(self):
        from types import SimpleNamespace
        from task_generator.business_runtime import BusinessRuntime
        runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.pipeline=SimpleNamespace(root=Path('/not-dispatched'))
        state=dict(requests=[dict(request_id='a'*64)],approved_tasks=[],resolved_tasks=[])
        calls=[]
        def advance(batch_id,**kwargs):calls.append(kwargs);return state
        runtime.coordinator=SimpleNamespace(status=lambda b:state,advance=advance)
        with patch('task_proposer.api_driver.execute_request') as provider:
            self.assertEqual(runtime.model_step('batch'),state)
            self.assertIsNone(calls[0]['execute_request']);provider.assert_not_called()

    def test_worker_prepares_current_task_and_preserves_bound_policy_on_resume(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from task_generator.business_runtime import BusinessNativeCallbacks
        from task_proposer.store import OuterStore
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
            native.root=root;native.store=OuterStore(root/'outer.sqlite');native.bootstrap=seal(root,{});native.protocol=seal(root,{'native_protocol':'test'});native.policies=[]
            prepared=seal(root,{'actual_dispatch':'mocked-for-orchestration-test'});policy=seal(root,{'new_task':'policy'});job=dict(task_id='new',build_manifest=seal(root,{'actual_build':'mocked'}))
            source=Mock();source.prepare_production_inputs.return_value=prepared
            verifier=Mock();verifier.prepare_verification.return_value='actual-setup-placeholder'
            with patch('task_generator.native_verifier.NativeVerifierCallbacks',side_effect=[source,verifier]) as factory,patch('task_generator.business_runtime.bind_proposed_policy',return_value=dict(status='bound',policy_ref=policy)):
                heartbeat=lambda:None
                self.assertEqual(native.prepare_verification(job,heartbeat),'actual-setup-placeholder')
                source.prepare_production_inputs.assert_called_once_with(job,native.protocol,heartbeat)
                self.assertEqual(factory.call_args_list[1].args[2],policy)
            with native.store.transaction() as db:
                record=json.loads(db.execute('SELECT binding_ref FROM business_policy_bindings').fetchone()[0])
            self.assertEqual(read_ref(record)['policy_ref'],policy)
            job['verification']={'native_context':{'policy':policy}}
            native.policies=[seal(root,{'later_scope':'must-not-replace-running-policy'})]
            with patch('task_generator.native_verifier.NativeVerifierCallbacks') as factory:
                native._verifier(job)
                self.assertEqual(factory.call_args.args[2],policy)

class BusinessCalibrationDispatchTests(unittest.TestCase):
    def test_uncalibrated_valid_config_compiles_without_a_calibration_request(self):
        from task_generator.business_runtime import BusinessNativeCallbacks
        from tests.generator.test_config import fixture
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
            config,catalog=fixture('F01')
            for row in catalog['assets'].values():row.update(status='candidate_only',calibration_status='pending',calibration_refs=[])
            native.root=root;native.compile_runtime=seal(root,dict(catalog=seal(root,catalog)))
            native.native_compile=lambda config,workdir,heartbeat:dict(compiled_task=config['definition']['task_id'])
            native.request_calibration=lambda *args: self.fail('normal admission cannot enqueue development calibration')
            result=native.compile(config,root/'out',lambda:None)
            self.assertEqual(result['compiled_task'],config['definition']['task_id'])

    def test_unsupported_fixed_source_attachment_skips_only_that_task(self):
        from task_generator.business_runtime import BusinessNativeCallbacks
        from task_generator.worker import NativeSkip
        from tests.generator.test_config import fixture
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
            config,catalog=fixture('F01')
            config['definition']['scene']['relations'][0]['kind']='fixed_to'
            config_ref=seal(root/'worker-inputs',config)
            native.root=root;native.compile_runtime=seal(root,dict(catalog=seal(root,catalog)))
            native.native_compile=lambda *args:self.fail('unsupported attachment must not reach native compile')
            result=native.compile(config,root/'out',lambda:None)
            self.assertIsInstance(result,NativeSkip)
            self.assertEqual(result.reason,'unsupported_initial_relation_requires_generator_revision')
            evidence=read_ref(result.evidence,root)
            self.assertEqual(evidence['config_ref'],config_ref)
            self.assertEqual(evidence['relation']['kind'],'fixed_to')
            # A malformed binding remains an error, even after a legitimate skip.
            bad=copy.deepcopy(catalog);next(iter(bad['assets'].values()))['asset_ref']='different-source'
            native.compile_runtime=seal(root,dict(catalog=seal(root,bad)))
            with self.assertRaisesRegex(ValueError,'provenance'):native.compile(config,root/'other',lambda:None)
            catalog_ref=read_ref(native.compile_runtime)['catalog']
            Path(catalog_ref['path']).write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash'):native.compile(config,root/'tampered',lambda:None)

    def test_semantically_invalid_candidate_is_not_sent_to_calibration(self):
        from unittest.mock import Mock
        from task_generator.business_runtime import BusinessNativeCallbacks
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
            native.root=root;native.compile_runtime=seal(root,dict(catalog=seal(root,{})))
            native.native_compile=Mock();native.request_calibration=Mock()
            with patch('task_generator.config.resolve_bindings',side_effect=ValueError('source role graph mismatch')):
                with self.assertRaisesRegex(ValueError,'role graph'):native.compile({},root/'out',lambda:None)
            native.request_calibration.assert_not_called();native.native_compile.assert_not_called()

class BusinessPublicEntryTests(unittest.TestCase):
    def test_frozen_cli_snapshot_and_actual_request_files_without_api(self):
        import os,subprocess,sys,time
        from runtime_plugins.freeze_code import freeze_code
        from acv.loop import BranchStore
        from task_proposer.store import OuterStore
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.coordinator import OuterCoordinator
        from task_generator.business_runtime import BusinessRuntime
        from task_proposer.contracts import FAMILIES
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();original=BranchStore(root/'original')
            with original.transaction(create=True):pass
            frozen=freeze_code(ROOT,root/'code')
            (root/'native.json').write_bytes((ROOT/'catalogs/unified/native-catalog-v1.json').read_bytes())
            (root/'annotations.json').write_bytes((ROOT/'catalogs/unified/annotations-v1.json').read_bytes())
            research=dict(robot='fixed_base_franka_panda',gripper='panda_parallel_jaw',simulator='mujoco',batch_size=3,family_ids=sorted(FAMILIES),learning_question_codes=['L'+str(i) for i in range(1,8)],constraints=['Original loop evidence only.'])
            spec=dict(artifact_root=str(root),outer_code_root=frozen['root'],outer_store=str(root/'outer.sqlite'),pipeline_root=str(root/'pipeline'),original_store=str(original.root),model_config=seal(root,{'model':'offline-contract-test-no-api'})['path'],catalog_ref=file_ref(root/'native.json'),annotations_ref=file_ref(root/'annotations.json'),research_contract_ref=seal(root,research),branch_bindings_ref=seal(root,{}),task_conditions_ref=seal(root,{}))
            spec_ref=seal(root,spec);capacity=seal(root,dict(snapshot_id='actual-empty-test-store',available_slots=0,expires_at=time.time()+60))
            result=subprocess.run([sys.executable,'-m','task_generator.business_runtime','--spec',spec_ref['path'],'snapshot','--capacity',capacity['path']],cwd=frozen['root'],env=dict(os.environ,PYTHONPATH=str(ROOT),PYTHONDONTWRITEBYTECODE='1'),text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr);document=json.loads(result.stdout);snapshot=read_ref(document['snapshot_ref'])
            self.assertFalse(snapshot['example_only']);self.assertTrue(Path(spec['outer_store']).is_file())
            store=OuterStore(spec['outer_store']);pipeline=ProposalPipeline(spec['pipeline_root'],spec['model_config']);coordinator=OuterCoordinator(store,pipeline,root)
            request=pipeline.start(snapshot,'offline-request-contract')
            state=dict(status='awaiting_model',requests=[request],approved_tasks=[],resolved_tasks=[])
            with store.transaction(write=True) as db:db.execute('INSERT INTO coordinator_batches VALUES(?,?,?)',('offline-request-contract',json.dumps(snapshot),json.dumps(state)))
            runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.coordinator=coordinator;runtime.pipeline=pipeline
            def accept_offline_response(path):
                self.assertEqual(path,pipeline.root/(request['request_id']+'.request.json'));self.assertTrue(path.is_file())
                return pipeline.accept(request['request_id'],json.dumps(dict(schema_version='coverage_v1',example_only=False,snapshot_id=snapshot['snapshot_id'],gaps=[],unsupported_claims=[])),seal(root,{'unit_test_provider_stub':True}))
            with patch('task_proposer.api_driver.execute_request',side_effect=accept_offline_response) as provider:
                output=runtime.model_step('offline-request-contract',execute_model=True)
                self.assertEqual(output['status'],'awaiting_model');provider.assert_called_once()
            self.assertTrue((pipeline.root/(request['request_id']+'.response.json')).is_file())

    def test_original_dispatch_uses_actual_delivery_sql_and_exact_stored_bundle(self):
        from types import SimpleNamespace
        from task_generator.business_runtime import BusinessRuntime
        from task_proposer.store import OuterStore
        from task_proposer.queue import DeliveryQueue
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.root=root;runtime.store=OuterStore(root/'outer.sqlite');runtime.original=object();runtime.spec=dict(host_lock_ref=seal(root,{'host':'unit-test-no-process'}));runtime.coordinator=SimpleNamespace(queue=DeliveryQueue(runtime.store))
            record=dict(document=dict(delivery_id='delivery',task_id='task'),artifact_root=str(root),frozen_task={},runner_ref={});ref=seal(root,record)
            with runtime.store.transaction(write=True) as db:
                db.execute("INSERT INTO tasks(task_id,batch_id,family,purpose,gap_id,semantic_fingerprint,state,proposal_seq,updated_seq) VALUES('task','batch','F01','coverage','gap','semantic','ready',1,1)")
                db.execute('INSERT INTO deliveries VALUES(?,?)',('delivery',json.dumps(dict(bundle=record,handoff=None,runner_ack=None))))
            with patch('task_proposer.queue.DeliveryQueue._envelope',return_value=SimpleNamespace(document=record['document'])),patch('task_generator.training_runner.ExistingCodexHost'),patch('task_generator.training_runner.OriginalMainRunner') as runner:
                with self.assertRaisesRegex(ValueError,'actual taken'):runtime.run_original(ref)
                runner.assert_not_called()
                with runtime.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='delivering'")
                runner.return_value.run.return_value={'phase':'original-runner-test-stub'}
                self.assertEqual(runtime.run_original(ref),{'phase':'original-runner-test-stub'})
                self.assertIs(runner.call_args.kwargs['queue'],runtime.coordinator.queue)
                changed=dict(record,runner_ref={'different':'bundle'})
                with self.assertRaisesRegex(ValueError,'actual taken'):runtime.run_original(seal(root,changed))

class ExplicitAcceptanceGateTests(unittest.TestCase):
    def test_development_campaign_audit_is_explicit_and_does_not_gate_model_step(self):
        from types import SimpleNamespace
        from task_generator.business_runtime import BusinessRuntime
        with tempfile.TemporaryDirectory() as tmp:
            runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.root=Path(tmp);runtime.spec={}
            runtime.require_acceptance()
            runtime.spec['require_acceptance_ref']=seal(runtime.root,dict(schema_version='unified_acceptance_report_v1',phase='qualification',status='incomplete',cases=[]))
            with self.assertRaisesRegex(ValueError,'acceptance'):runtime.require_acceptance()
            state=dict(requests=[],approved_tasks=[],resolved_tasks=[])
            runtime.coordinator=SimpleNamespace(status=lambda b:state,advance=lambda *args,**kwargs:state)
            self.assertEqual(runtime.model_step('batch',execute_model=True),state)
    def test_gate_revalidates_every_frozen_case_and_native_version(self):
        from task_generator.business_runtime import BusinessRuntime
        from task_proposer.contracts import FAMILIES
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.root=root
            config=seal(root,{'real_input_binding':'unit-contract-only'})
            code=seal(root,dict(code_sha256='a'*64));lock=seal(root,dict(code_manifest=code))
            build=dict(config=config,runtime_lock=seal(root,dict(proof_native_compile_runtime=lock)))
            cases=[dict(case_id=f,family=f,config_ref=config) for f in sorted(FAMILIES)]
            rows=[dict(c,status='pass',qualified=True,frozen_index=seal(root,dict(case=c['case_id']))) for c in cases]
            runtime.spec=dict(require_acceptance_ref=seal(root,dict(schema_version='unified_acceptance_report_v1',phase='qualification',status='pass',matrix=seal(root,dict(cases=cases)),cases=rows,code_sha256='a'*64)),workers=[dict(compile_runtime_ref=lock)])
            with patch('task_generator.freeze.FrozenTask.revalidate',return_value={'build':build}) as frozen:
                runtime.require_acceptance();self.assertEqual(frozen.call_count,13)
                runtime.spec['workers']=[dict(compile_runtime_ref=seal(root,dict(code_manifest=seal(root,dict(code_sha256='b'*64)))))]
                with self.assertRaisesRegex(ValueError,'native version'):runtime.require_acceptance()

class BusinessFeedbackBindingTests(unittest.TestCase):
    def test_only_actual_handoff_is_mapped_from_real_journals(self):
        from types import SimpleNamespace
        from task_generator.business_runtime import business_feedback_bindings
        from task_proposer.store import OuterStore
        from task_proposer.identity import task_identity
        from acv.loop import BranchStore
        from tests.generator.test_config import fixture
        config,_=fixture('F03');definition=config['definition'];tid=definition['task_id'];family=definition['family']
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();store=OuterStore(root/'outer.sqlite');original=BranchStore(root/'original')
            registered={'id':'native-family','source_task_id':tid};context={'benchmark':'unit-contract'}
            doc=dict(task_id=tid,semantic_family=family,branch_id='branch',delivery_id='branch',context=seal(root,context))
            index=seal(root,{'native_boundary':'unit-only'});record=dict(document=doc,artifact_root=str(root),frozen_task=index,runner_ref={})
            handoff=dict(delivery_id='branch',branch_id='branch',frozen_task=index)
            payload=dict(bundle=record,handoff=None,runner_ack=None)
            with original.transaction(create=True) as db:
                state=dict(scheme='A2A',branch='branch',family='native-family',source_task_id=tid,phase='baseline',rounds=[])
                db.execute('INSERT INTO branches VALUES(?,?,?)',('branch',json.dumps(dict(family=registered,context=context)),json.dumps(state)))
                db.execute('INSERT INTO branches VALUES(?,?,?)',('unrelated-history',json.dumps({}),json.dumps(dict(scheme='A2A',branch='unrelated-history',phase='baseline',rounds=[]))))
            with store.transaction(write=True) as db:
                db.execute('INSERT INTO tasks(task_id,batch_id,family,purpose,gap_id,semantic_fingerprint,state,proposal_seq,updated_seq) VALUES(?,?,?,?,?,?,?,?,?)',(tid,'batch',family,'coverage','gap',task_identity(definition)['proposal_fingerprint'],'delivering',1,1))
                db.execute('INSERT INTO deliveries VALUES(?,?)',('branch',json.dumps(payload)))
            fake=SimpleNamespace(document=doc,revalidate=lambda:doc,frozen=SimpleNamespace(index_ref=index,revalidate=lambda:dict(task_id=tid,config=config,family=registered)))
            with patch('task_proposer.queue.DeliveryQueue._envelope',return_value=fake):
                self.assertEqual(business_feedback_bindings(store,original,root,{},{}),({}, {}, {}))
                payload['handoff']=dict(status='awaiting_runner',delivery_id='branch',branch_id='branch',receipt=seal(root,handoff))
                with store.transaction(write=True) as db:db.execute('UPDATE deliveries SET payload=?',(json.dumps(payload),))
                branches,conditions,summaries=business_feedback_bindings(store,original,root,{}, {})
                self.assertEqual(branches,{'branch':dict(task_id=tid,family=family)})
                self.assertEqual(conditions[tid],['semantic-condition-v1:'+task_identity(definition)['proposal_fingerprint']])
                self.assertIn('goal',summaries[tid]);self.assertNotIn('unrelated-history',branches)
                public=json.loads(summaries[tid])
                self.assertEqual(public['layout']['initialization_parameters'],config['initialization_parameters'])
                self.assertEqual(public['learning_intent']['question_code'],definition['learning_intent']['question_code'])
                self.assertEqual((branches,conditions,summaries),business_feedback_bindings(store,original,root,{},{}))
                from task_generator.business_runtime import build_business_snapshot
                from task_proposer.pipeline import ProposalPipeline
                from task_proposer.coordinator import OuterCoordinator
                from task_proposer.contracts import FAMILIES
                coordinator=OuterCoordinator(store,ProposalPipeline(root/'pipeline',seal(root,{'model':'no-api-test'})['path']),root)
                native=json.loads((ROOT/'catalogs/unified/native-catalog-v1.json').read_text());annotations=json.loads((ROOT/'catalogs/unified/annotations-v1.json').read_text())
                research=dict(robot='fixed_base_franka_panda',gripper='panda_parallel_jaw',simulator='mujoco',batch_size=3,family_ids=sorted(FAMILIES),learning_question_codes=['L'+str(i) for i in range(1,8)],constraints=[])
                snapshot=build_business_snapshot(coordinator,original,native,annotations,research_contract=research,branches=branches,task_conditions=conditions,task_summaries=summaries,capacity=dict(snapshot_id='real-empty-capacity',available_slots=0,expires_at=store.clock()+60))
                self.assertEqual(snapshot['task_history']['active_branch_ids'],['branch'])
                self.assertEqual(next(f['pending_count'] for f in snapshot['task_space']['families'] if f['family']==family),1)
                self.assertEqual(snapshot['feedback_summaries']['task_results'][0]['task_id'],tid)
                self.assertFalse(snapshot['feedback_summaries']['task_results'][0]['ended'])
                self.assertEqual(snapshot['task_history']['tasks'][0]['condition_summary'],summaries[tid])
                with self.assertRaisesRegex(ValueError,'mapping conflict'):business_feedback_bindings(store,original,root,{'branch':dict(task_id='different',family=family)}, {})

class IndependentBusinessWorkerCliTests(unittest.TestCase):
    def test_one_worker_returns_without_starting_or_waiting_for_peer_workers(self):
        import io
        from contextlib import redirect_stdout
        from task_generator.business_runtime import main
        with tempfile.TemporaryDirectory() as tmp:
            spec=seal(Path(tmp),{'workers':[{'worker_id':'worker-a'},{'worker_id':'worker-b'}]})
            with patch('task_generator.business_runtime.BusinessRuntime') as runtime,patch('task_generator.parallel.run_jobs',side_effect=AssertionError('independent worker must not join peers')):
                runtime.return_value.worker_once.return_value={'status':'idle'}
                output=io.StringIO()
                with redirect_stdout(output):
                    result=main(['--spec',spec['path'],'native-once','--batch-id','batch','--worker-id','worker-a'])
                self.assertEqual(result,0)
                runtime.return_value.worker_once.assert_called_once_with('batch','worker-a')
                self.assertEqual(json.loads(output.getvalue()),{'status':'idle'})

class DeferredCapacityTests(unittest.TestCase):
    def test_capacity_is_sampled_after_slow_feedback_verification(self):
        from task_generator.business_runtime import BusinessRuntime
        from task_proposer.store import OuterStore
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.coordinator import OuterCoordinator
        from acv.loop import BranchStore
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();original=BranchStore(root/'original')
            with original.transaction(create=True):pass
            model=seal(root,{'model':'offline-test-no-api'});outer=OuterStore(root/'outer.sqlite')
            clock=[1000.];outer.clock=lambda:clock[0]
            runtime=BusinessRuntime.__new__(BusinessRuntime);runtime.root=root;runtime.store=outer;runtime.original=original
            runtime.coordinator=OuterCoordinator(outer,ProposalPipeline(root/'pipeline',model['path']),root)
            runtime.catalog=json.loads((ROOT/'catalogs/unified/native-catalog-v1.json').read_text());runtime.annotations=json.loads((ROOT/'catalogs/unified/annotations-v1.json').read_text())
            research=dict(robot='fixed_base_franka_panda',gripper='panda_parallel_jaw',simulator='mujoco',batch_size=3,family_ids=sorted(__import__('task_proposer.contracts',fromlist=['FAMILIES']).FAMILIES),learning_question_codes=['L'+str(i) for i in range(1,8)],constraints=['Original AC-Player-V; no invented evidence.'])
            empty=seal(root,{})
            runtime.spec=dict(branch_bindings_ref=empty,task_conditions_ref=empty,research_contract_ref=seal(root,research))
            def feedback(*args):clock[0]+=120;return {},{},{}
            def capacity():return dict(snapshot_id='fresh-after-io',available_slots=2,expires_at=clock[0]+60)
            with patch('task_generator.business_runtime.business_feedback_bindings',side_effect=feedback):
                result=read_ref(runtime.snapshot(capacity))
            self.assertEqual(result['task_history']['runner_available_slots'],2)
