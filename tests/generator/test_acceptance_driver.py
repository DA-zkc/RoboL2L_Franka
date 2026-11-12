import unittest
from task_generator import acceptance_driver

class AcceptanceDriverTests(unittest.TestCase):
    def test_pending_native_setup_is_not_a_success(self):
        from task_generator.worker import AwaitingNative,NativeSkip
        self.assertEqual(acceptance_driver.native_wait_result(AwaitingNative('awaiting_calibration','missing'))['status'],'pending')
        self.assertEqual(acceptance_driver.native_wait_result(NativeSkip('bad',{'path':'x','sha256':'0'*64}))['status'],'skip')
        self.assertIsNone(acceptance_driver.native_wait_result({'path':'x'}))

    def test_initial_jobs_preserve_all_cases_and_resource_assignments(self):
        cases=[dict(case_id='a',family='F03'),dict(case_id='b',family='F03')]
        bindings={'a':{'resource':'gpu4'},'b':{'resource':'gpu7'}}
        jobs=acceptance_driver.initial_jobs(cases,bindings)
        self.assertEqual([j['task_case'] for j in jobs],['a','b'])
        self.assertEqual([j['resource'] for j in jobs],['gpu4','gpu7'])
        self.assertTrue(all(j['stage']=='compile' for j in jobs))
        with self.assertRaises(ValueError):acceptance_driver.initial_jobs(cases,{'a':bindings['a']})

    def test_stage_expansion_waits_for_own_seed_block_only(self):
        base=dict(case_id='case:prepare',task_case='case',resource='gpu4',stage='prepare')
        rows=acceptance_driver.expand_stage(base,{'status':'pass','seeds':[1001,1002]})
        self.assertEqual([r['stage'] for r in rows],['seed','seed','finish_block'])
        self.assertEqual(set(rows[-1]['dependencies']),{rows[0]['case_id'],rows[1]['case_id']})
        self.assertTrue(all(r['task_case']=='case' for r in rows))
        self.assertEqual(acceptance_driver.expand_stage(base,{'status':'pending'}),[])

    def test_native_compile_failure_does_not_advance_to_verification(self):
        import tempfile
        from pathlib import Path
        from task_generator.worker import NativeSkip
        from task_generator.acceptance import run_job_graph
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def compile(config,folder,heartbeat):
                calls.append('compile');return NativeSkip('source failed',{})
            driver=acceptance_driver.NativeStageDriver(Path(tmp),
                {'case':{'config':{'definition':{'task_id':'task'}},'config_ref':{},'compiler':compile,'verifier':object()}},
                store=None)
            rows=run_job_graph(initial:=acceptance_driver.initial_jobs([{'case_id':'case'}],{'case':{'resource':'default'}}),
                               driver.execute,slots=1,expand=acceptance_driver.expand_stage)
            self.assertEqual([r['status'] for r in rows],['skip'])
            self.assertEqual(calls,['compile'])

    def test_common_stages_use_full_seed_block_and_parallel_capture_contract(self):
        from types import SimpleNamespace
        from tests.outer.test_worker import GeneratorWorkerTests
        from task_generator.acceptance import run_job_graph
        fixture=GeneratorWorkerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        callbacks=fixture.service().callbacks;captures=[]
        def capture(job,seed,role,heartbeat):
            captures.append((seed,role));return {'seed':seed,'role':role}
        def assemble(job,seeds,refs,heartbeat):
            self.assertEqual(len(refs),30)
            self.assertEqual({(r['seed'],r['role']) for r in refs},{(s,r) for s in seeds for r in ('initial','reopen')})
            return {'result_ref':{'unit_fixture':True}}
        verifier=SimpleNamespace(prepare_verification=callbacks.prepare_verification,
            verify_seed=callbacks.verify_seed,capture_entry=capture,assemble_registration=assemble,
            freeze=lambda job,seeds,hb,**kw:callbacks.freeze(job,seeds,hb))
        cases={'case':dict(config=fixture.config,config_ref=fixture.build['config'],compiler=callbacks.compile,verifier=verifier)}
        driver=acceptance_driver.NativeStageDriver(fixture.root,cases,store=fixture.store)
        jobs=acceptance_driver.initial_jobs([{'case_id':'case'}],{'case':{'resource':'default'}})
        rows=run_job_graph(jobs,driver.execute,slots=4,expand=acceptance_driver.expand_stage)
        self.assertTrue(all(row['status']=='pass' for row in rows),rows)
        self.assertEqual(len([row for row in rows if ':seed:' in row['case_id']]),20)
        self.assertEqual(len(captures),30)
        self.assertTrue(rows[-1]['qualified'])

    def test_compile_binds_canonical_build_config_not_source_json_bytes(self):
        from tests.outer.test_worker import GeneratorWorkerTests
        from task_proposer.artifacts import file_ref
        import json
        fixture=GeneratorWorkerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        path=fixture.root/'pretty-source.json';path.write_text(json.dumps(fixture.config,indent=4))
        source=file_ref(path)
        callbacks=fixture.service().callbacks
        driver=acceptance_driver.NativeStageDriver(fixture.root,{'case':dict(config=fixture.config,config_ref=source,compiler=callbacks.compile,verifier=object())},store=fixture.store)
        driver.execute(dict(task_case='case',stage='compile'))
        self.assertEqual(driver.contexts['case']['config_ref'],fixture.build['config'])
        self.assertEqual(driver.contexts['case']['source_config_ref'],source)

    def test_interrupted_graph_restores_native_stage_state_without_duplicate_captures(self):
        from types import SimpleNamespace
        from tests.outer.test_worker import GeneratorWorkerTests
        from task_generator.acceptance import run_job_graph
        from task_proposer.artifacts import seal
        fixture=GeneratorWorkerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        callbacks=fixture.service().callbacks;calls=[];interrupted=[False]
        def capture(job,seed,role,heartbeat):
            key=(seed,role)
            if len(calls)==3 and not interrupted[0]:interrupted[0]=True;raise KeyboardInterrupt('interrupted before next capture')
            calls.append(key);return seal(fixture.root/'capture-receipts',dict(seed=seed,role=role))
        verifier=SimpleNamespace(prepare_verification=callbacks.prepare_verification,verify_seed=callbacks.verify_seed,capture_entry=capture,assemble_registration=lambda job,seeds,refs,hb:dict(result_ref=seal(fixture.root/'registration-receipts',dict(captures=refs))),freeze=lambda job,seeds,hb,**kw:callbacks.freeze(job,seeds,hb))
        spec=dict(config=fixture.config,config_ref=fixture.build['config'],compiler=callbacks.compile,verifier=verifier,compile_runtime_ref=seal(fixture.root/'test-inputs',{'runtime_version':1}),verification_policy_ref=seal(fixture.root/'test-inputs',{'policy_version':1}))
        jobs=acceptance_driver.initial_jobs([{'case_id':'case'}],{'case':{'resource':'default'}});checkpoint=fixture.root/'acceptance-checkpoint.json'
        driver=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=fixture.store)
        with self.assertRaises(KeyboardInterrupt):run_job_graph(jobs,driver.execute,slots=1,checkpoint=checkpoint,expand=acceptance_driver.expand_stage)
        resumed=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=fixture.store)
        rows=run_job_graph(jobs,resumed.execute,slots=1,checkpoint=checkpoint,resume=True,restore_workers=4,expand=acceptance_driver.expand_stage)
        self.assertTrue(rows[-1].get('qualified'),rows)
        self.assertEqual(len(calls),30);self.assertEqual(len(set(calls)),30)
        self.assertEqual(fixture.calls.count('compile'),1)
        for seed in range(1001,1021):self.assertEqual(fixture.calls.count(seed),1)
        third=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=fixture.store)
        again=run_job_graph(jobs,third.execute,slots=1,checkpoint=checkpoint,resume=True,expand=acceptance_driver.expand_stage)
        self.assertTrue(again[-1]['qualified']);self.assertEqual(len(calls),30)

    def test_changed_runtime_gets_new_compile_attempt_namespace(self):
        import tempfile
        from pathlib import Path
        from task_proposer.artifacts import seal
        from task_generator.worker import AwaitingNative
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();folders=[];config={'definition':{'task_id':'task'}}
            def compile(config,folder,hb):folders.append(folder);return AwaitingNative('awaiting_compile','unit reversible work')
            spec=dict(config=config,config_ref=seal(root/'inputs',config),compiler=compile,verifier=object(),compile_runtime_ref=seal(root/'inputs',{'runtime':1}),verification_policy_ref=seal(root/'inputs',{'policy':1}))
            first=acceptance_driver.NativeStageDriver(root,{'case':spec},store=None);first.execute({'task_case':'case','stage':'compile'})
            spec=dict(spec,compile_runtime_ref=seal(root/'inputs',{'runtime':2}))
            second=acceptance_driver.NativeStageDriver(root,{'case':spec},store=None);second.execute({'task_case':'case','stage':'compile'})
            self.assertNotEqual(folders[0],folders[1])

    def test_two_completed_blocks_restore_into_new_sampler_store_without_remeasurement(self):
        import copy,json
        from types import SimpleNamespace
        from tests.outer.test_worker import GeneratorWorkerTests
        from task_generator.acceptance import run_job_graph
        from task_proposer.artifacts import seal,read_ref
        from task_proposer.store import OuterStore
        fixture=GeneratorWorkerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        callbacks=fixture.service().callbacks;calls=[];base=read_ref(fixture.q['seed_reports'][0]['report'])
        def verify(job,seed,heartbeat):
            calls.append(seed);report=copy.deepcopy(base);report['seed']=seed
            if seed<1021:
                report['status']='fail';report['checks'][0]['status']='fail'
            return seal(fixture.root/'two-block-reports',report)
        def capture(*args):raise KeyboardInterrupt('stop after selected stage')
        verifier=SimpleNamespace(prepare_verification=callbacks.prepare_verification,verify_seed=verify,capture_entry=capture)
        spec=dict(config=fixture.config,config_ref=fixture.build['config'],compiler=callbacks.compile,verifier=verifier,compile_runtime_ref=seal(fixture.root,{'runtime':1}),verification_policy_ref=seal(fixture.root,{'policy':1}))
        jobs=acceptance_driver.initial_jobs([{'case_id':'case'}],{'case':{'resource':'default'}});checkpoint=fixture.root/'two-block-checkpoint.json'
        first=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=fixture.store)
        with self.assertRaises(KeyboardInterrupt):run_job_graph(jobs,first.execute,slots=1,checkpoint=checkpoint,expand=acceptance_driver.expand_stage)
        with fixture.store.transaction() as db:original=json.loads(db.execute('SELECT selected FROM seed_samplers').fetchone()[0])
        fresh=OuterStore(fixture.root/'new-campaign.sqlite')
        for _ in range(2):
            resumed=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=fresh)
            with self.assertRaises(KeyboardInterrupt):run_job_graph(jobs,resumed.execute,slots=1,checkpoint=checkpoint,resume=True,restore_workers=4,expand=acceptance_driver.expand_stage)
            with fresh.transaction() as db:
                self.assertEqual(json.loads(db.execute('SELECT selected FROM seed_samplers').fetchone()[0]),original)
                self.assertEqual(db.execute('SELECT count(*) FROM seed_checks').fetchone()[0],40)
        another=OuterStore(fixture.root/'another-campaign.sqlite')
        journal_only=acceptance_driver.NativeStageDriver(fixture.root,{'case':spec},store=another)
        with self.assertRaises(KeyboardInterrupt):
            run_job_graph(jobs,journal_only.execute,slots=1,checkpoint=fixture.root/'new-campaign-checkpoint.json',resume=True,expand=acceptance_driver.expand_stage)
        with another.transaction() as db:self.assertEqual(json.loads(db.execute('SELECT selected FROM seed_samplers').fetchone()[0]),original)
        self.assertEqual(len(calls),40)
