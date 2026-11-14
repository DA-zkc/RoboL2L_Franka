"""Offline service contracts; callbacks never execute native/GPU/model work."""
import tempfile
import unittest
from pathlib import Path
from task_proposer.store import OuterStore


class WorkerLeaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.store=OuterStore(self.root/'outer.sqlite')
        self.entries=[dict(task_id=str(i),family=f,purpose='coverage',gap_id=f,semantic_fingerprint=f) for i,f in enumerate(['F01','F02','F03'])]
        self.store.reserve_batch('batch',self.entries)

    def test_eligible_filter_keeps_global_three_slots_with_other_services(self):
        first=self.store.take_worker('other-service',eligible_task_ids=['0'])
        self.assertEqual(first['task_id'],'0')
        self.assertIsNone(self.store.take_worker('none',eligible_task_ids=[]))
        self.assertEqual(self.store.take_worker('ours',eligible_task_ids=['2'])['task_id'],'2')
        self.assertEqual(self.store.take_worker('third',eligible_task_ids=['1'])['task_id'],'1')
        self.assertIsNone(self.store.take_worker('fourth'))


class GeneratorWorkerTests(unittest.TestCase):
    def setUp(self):
        import json
        from tests.generator.test_frozen_delivery import bundle
        from task_proposer.artifacts import read_ref,seal
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.store,self.k=bundle(self.root);self.tid=self.k['task_id'];self.q=read_ref(self.k['qualification'])
        self.build=read_ref(self.k['build_manifest']);self.config=read_ref(self.build['config'])
        self.result=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id=self.tid,status='resolved',config=self.config,diagnostics=[]))
        with self.store.transaction(write=True) as db:
            db.execute('DELETE FROM seed_samplers');db.execute('DELETE FROM seed_checks')
        self.campaign=self.root/'campaign.json';self.campaign.write_text(json.dumps(dict(dev_seeds=[1],unseen_seeds=[7],heldout_count=50,seed_workers=4)))
        self.runner=dict(campaign_path=str(self.campaign),run_root=str(self.root/'runs'),aspire_root=str(self.root/'aspire'),gpu='0',model='offline',effort='high')
        self.calls=[]

    def service(self,*,crash_seed=None,freeze_json=False):
        from task_generator.worker import GeneratorWorker,WorkerCallbacks,VerificationSetup
        from task_generator.freeze import freeze_task
        reports={r['seed']:r['report'] for r in self.q['seed_reports']}
        def compile(config,workdir,heartbeat):
            heartbeat();self.calls.append('compile');return self.k['build_manifest']
        def prepare(context,heartbeat):
            heartbeat();return VerificationSetup(profile=self.q['profile'],global_report=self.q['global_report'],selection_rng_seed=72,calibration=self.q['calibration'])
        def verify(context,seed,heartbeat):
            heartbeat();self.calls.append(seed)
            if seed==crash_seed:raise RuntimeError('simulated native process interruption')
            return reports[seed]
        def freeze(context,seeds,heartbeat):
            heartbeat()
            if freeze_json:return dict(status='ready')
            return freeze_task(self.store,**self.k)
        callbacks=WorkerCallbacks(compile,prepare,verify,freeze)
        return GeneratorWorker(self.store,self.root,callbacks)

    def test_production_constant_initialization_skips_before_compile_with_bound_config_evidence(self):
        from dataclasses import replace
        from task_proposer.artifacts import seal,read_ref
        from task_generator.business_runtime import BusinessNativeCallbacks
        for row in self.config['initialization_parameters']:
            row.update(position_radius_m=0,rotation_radius_rad=0)
            for joint in row['joints']:
                joint['range_rad_or_m']=[joint['range_rad_or_m'][0]]*2
                joint['distribution']='constant'
        result=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id=self.tid,status='resolved',config=self.config,diagnostics=[]))
        native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
        worker=self.service();worker.attach_result(result,self.runner)
        original=worker._job(self.tid)['config_ref'];before=Path(original['path']).read_bytes()
        worker.callbacks=replace(worker.callbacks,initialization_status=native.initialization_status,
            compile=lambda *args:self.fail('constant distribution must be rejected before native compile'))
        outcome=worker.run_once('worker')
        self.assertEqual(outcome,dict(status='skipped',task_id=self.tid,reason='degenerate_initialization_requires_generator_revision'))
        evidence=read_ref(worker._job(self.tid)['failure_evidence'],self.root)
        self.assertEqual(evidence['config_ref'],original)
        self.assertEqual(evidence['reason'],'all_task_entity_initialization_distributions_constant')
        self.assertEqual(Path(original['path']).read_bytes(),before)
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)

    def test_production_initialization_gate_precedes_cached_build_revalidation(self):
        import json
        from dataclasses import replace
        from unittest.mock import patch
        from task_proposer.artifacts import seal
        from task_generator.business_runtime import BusinessNativeCallbacks
        for row in self.config['initialization_parameters']:
            row.update(position_radius_m=0,rotation_radius_rad=0)
        result=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id=self.tid,status='resolved',config=self.config,diagnostics=[]))
        worker=self.service();worker.attach_result(result,self.runner)
        # A previously checkpointed build must not force degenerate input into
        # runtime revalidation or the global verifier before the pure gate.
        with self.store.transaction(write=True) as db:
            payload=json.loads(db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(self.tid,)).fetchone()[0])
            payload.update(status='awaiting_verification',build_manifest=self.k['build_manifest'])
            db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(json.dumps(payload),self.tid))
        native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
        worker.callbacks=replace(worker.callbacks,initialization_status=native.initialization_status)
        with patch('task_generator.worker.verify_build_tree',side_effect=AssertionError('cached native revalidation must not run')):
            self.assertEqual(worker.run_once('worker')['status'],'skipped')

    def test_business_worker_once_wires_the_production_initialization_gate(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_proposer.artifacts import seal
        from task_generator.business_runtime import BusinessRuntime,BusinessNativeCallbacks
        for row in self.config['initialization_parameters']:
            row.update(position_radius_m=0,rotation_radius_rad=0)
        result=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id=self.tid,status='resolved',config=self.config,diagnostics=[]))
        runtime=BusinessRuntime.__new__(BusinessRuntime)
        runtime.root=self.root;runtime.store=self.store;runtime.calibrated_policy_refs=[]
        runtime.catalog_ref=seal(self.root,{})
        runtime.spec=dict(workers=[dict(worker_id='worker',compile_runtime_ref=seal(self.root,{}))],
            protocol_ref=seal(self.root,{}),runner_config_ref=seal(self.root,self.runner))
        runtime.coordinator=SimpleNamespace(status=lambda batch:dict(resolved_tasks=[dict(status='awaiting_compile',result=result)]))
        native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
        with patch('task_generator.business_runtime.BusinessNativeCallbacks',return_value=native),patch('task_generator.native_worker.verify_runtime',return_value=dict(runtime_root=self.runner['aspire_root'])):
            self.assertEqual(runtime.worker_once('batch','worker')['status'],'skipped')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)

    def test_production_variable_initialization_reaches_existing_compile(self):
        from dataclasses import replace
        from task_generator.business_runtime import BusinessNativeCallbacks
        native=BusinessNativeCallbacks.__new__(BusinessNativeCallbacks)
        worker=self.service();worker.attach_result(self.result,self.runner)
        worker.callbacks=replace(worker.callbacks,initialization_status=native.initialization_status)
        self.assertEqual(worker.run_once('worker')['status'],'awaiting_verification')
        self.assertEqual(self.calls,['compile'])

    def test_same_worker_active_lease_is_temporary_and_never_released(self):
        worker=self.service();worker.attach_result(self.result,self.runner)
        lease=self.store.take_worker('worker',eligible_task_ids=[self.tid])
        self.assertEqual(worker.run_once('worker')['status'],'awaiting_worker_lease')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['lease_token'],lease['token']);self.assertEqual(row['lease_until'],lease['expires_at'])
        self.assertEqual(self.calls,[])

    def test_other_lease_acquisition_errors_still_propagate(self):
        from unittest.mock import patch
        worker=self.service();worker.attach_result(self.result,self.runner)
        for message in ('worker already holds an active lease: different failure','store provenance changed'):
            with patch.object(self.store,'take_worker',side_effect=ValueError(message)):
                with self.assertRaisesRegex(ValueError,message):worker.run_once('worker')

    def test_lease_conflict_text_from_a_native_callback_is_not_swallowed(self):
        from dataclasses import replace
        worker=self.service();worker.attach_result(self.result,self.runner)
        def compile(*args):raise ValueError('worker already holds an active lease')
        worker.callbacks=replace(worker.callbacks,compile=compile)
        with self.assertRaisesRegex(ValueError,'worker already holds an active lease'):worker.run_once('worker')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        self.assertEqual(worker._job(self.tid)['status'],'awaiting_compile')

    def test_independent_stores_isolate_same_task_work_and_resume_stably(self):
        import sqlite3
        from dataclasses import replace
        from task_generator.worker import GeneratorWorker,AwaitingNative
        worker=self.service();worker.attach_result(self.result,self.runner)
        other_path=self.root/'other.sqlite'
        with sqlite3.connect(self.store.path) as source,sqlite3.connect(other_path) as target:source.backup(target)
        paths=[]
        def compile(config,workdir,heartbeat):
            heartbeat();paths.append(workdir)
            return AwaitingNative('awaiting_compile','test wait')
        callbacks=replace(worker.callbacks,compile=compile)
        worker.callbacks=callbacks;worker.run_once('one')
        other=GeneratorWorker(OuterStore(other_path),self.root,callbacks);other.run_once('two')
        resumed=GeneratorWorker(self.store,self.root,callbacks);resumed.run_once('resumed')
        self.assertNotEqual(paths[0],paths[1]);self.assertEqual(paths[0],paths[2])

    def test_long_callback_without_internal_heartbeat_keeps_lease_and_stops_keeper(self):
        import time,threading
        from concurrent.futures import ThreadPoolExecutor
        from dataclasses import replace
        from task_generator.worker import AwaitingNative
        worker=self.service();worker.attach_result(self.result,self.runner);worker.lease_seconds=.3
        entered=threading.Event();finish=threading.Event()
        def compile(config,workdir,heartbeat):
            entered.set();finish.wait(3)
            return AwaitingNative('awaiting_compile','test wait')
        worker.callbacks=replace(worker.callbacks,compile=compile)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(worker.run_once,'long-check')
            try:
                self.assertTrue(entered.wait(2));time.sleep(.7)
                self.assertIsNone(self.store.take_worker('other',eligible_task_ids=[self.tid]))
            finally:finish.set()
            self.assertEqual(future.result()['status'],'awaiting_compile')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)

    def test_seed_global_missing_calibration_releases_without_recording_seed(self):
        from dataclasses import replace
        from task_generator.worker import AwaitingNative
        worker=self.service();worker.attach_result(self.result,self.runner);worker.run_once('worker')
        worker.callbacks=replace(worker.callbacks,verify_seed=lambda *args: AwaitingNative('awaiting_calibration','scope mismatch'))
        self.assertEqual(worker.run_once('worker')['status'],'awaiting_calibration')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        with self.store.transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM seed_checks').fetchone()[0],0)

    def test_waiting_scope_is_not_reclaimed_until_versioned_wake(self):
        from dataclasses import replace
        from task_generator.worker import AwaitingNative
        from task_proposer.artifacts import seal
        worker=self.service();worker.attach_result(self.result,self.runner)
        worker.run_once('first')
        calls=[]
        def waiting(*args):
            calls.append('prepare')
            return AwaitingNative('awaiting_calibration','new source scope')
        worker.callbacks=replace(worker.callbacks,prepare_verification=waiting)
        self.assertEqual(worker.run_once('first')['status'],'awaiting_calibration')
        self.assertEqual(worker.run_once('second')['status'],'idle')
        self.assertEqual(calls,['prepare'])
        binding=seal(self.root,dict(calibration_scope='new measured binding; fixture only'))
        self.assertTrue(worker.resume_after_calibration(self.tid,binding))
        self.assertIsNone(worker._job(self.tid)['build_manifest'])
        self.assertEqual(worker._job(self.tid)['status'],'awaiting_compile')
        self.assertFalse(worker.resume_after_calibration(self.tid,binding))
        self.assertEqual(worker.run_once('third')['status'],'awaiting_verification')
        self.assertEqual(self.calls.count('compile'),2)

    def test_durable_twenty_seed_block_then_only_real_frozen_task_becomes_ready(self):
        worker=self.service();worker.attach_result(self.result,self.runner)
        self.assertEqual(worker.run_once('worker')['status'],'awaiting_verification')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        self.assertEqual(worker.run_once('worker')['status'],'ready')
        self.assertEqual([c for c in self.calls if type(c) is int],list(range(1001,1021)))
        self.assertEqual(worker.run_once('worker')['status'],'idle')

    def test_crash_resumes_same_block_and_does_not_recompile_or_recheck_recorded_seeds(self):
        worker=self.service(crash_seed=1004);worker.attach_result(self.result,self.runner);worker.run_once('first')
        with self.assertRaisesRegex(RuntimeError,'native process'):worker.run_once('first')
        resumed=self.service();self.assertEqual(resumed.run_once('second')['status'],'ready')
        self.assertEqual(self.calls.count('compile'),1)
        for seed in (1001,1002,1003):self.assertEqual(self.calls.count(seed),1)

    def test_callback_ready_json_never_bypasses_freeze_validation(self):
        worker=self.service(freeze_json=True);worker.attach_result(self.result,self.runner);worker.run_once('worker')
        with self.assertRaisesRegex(ValueError,'FrozenTask'):worker.run_once('worker')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertNotEqual(row['state'],'ready')

    def test_unknown_seeds_continue_next_block_without_budget_or_false_ready(self):
        from dataclasses import replace
        from task_proposer.artifacts import seal,read_ref
        from task_generator.worker import AwaitingNative
        worker=self.service();worker.attach_result(self.result,self.runner);worker.run_once('worker')
        sample=read_ref(self.q['seed_reports'][0]['report'])
        def verify(context,seed,heartbeat):
            heartbeat();report=dict(sample,seed=seed)
            report['checks']=[dict(c,status='pass' if seed<=1010 or seed>1020 else 'unknown') for c in sample['checks']]
            report['status']='pass' if seed<=1010 or seed>1020 else 'unknown'
            return seal(self.root,report)
        worker.callbacks=replace(worker.callbacks,verify_seed=verify,freeze=lambda ctx,seeds,hb:AwaitingNative('awaiting_verification','offline test does not establish native qualification'))
        self.assertEqual(worker.run_once('worker')['status'],'continue_sampling')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        self.assertEqual(worker.run_once('worker')['status'],'awaiting_verification')
        with self.store.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM seed_checks').fetchone()[0],40)
            selected=__import__('json').loads(db.execute('SELECT selected FROM seed_samplers').fetchone()[0])
        self.assertEqual(len(selected),15);self.assertFalse(set(range(1011,1021))&set(selected))

    def test_stale_sampler_lease_cannot_write_after_successor_claim(self):
        from task_generator.sampling import SeedSampler
        from task_proposer.artifacts import read_ref
        now=[100.0];self.store.clock=lambda:now[0]
        old=self.store.take_worker('old',lease_seconds=1,eligible_task_ids=[self.tid])
        profile=read_ref(self.q['profile'])
        sampler=SeedSampler(self.store,self.tid,self.root,config_hash=self.build['config']['sha256'],profile_ref=profile['id'],required_checks=profile['required_checks'],global_report=self.q['global_report'],selection_rng_seed=72,lease=old)
        sampler.next_block(lease=old);now[0]=102
        new=self.store.take_worker('new',eligible_task_ids=[self.tid])
        for call in (lambda:sampler.record(self.q['seed_reports'][0]['report'],lease=old),lambda:sampler.finish_block(lease=old),lambda:sampler.next_block(lease=old)):
            with self.assertRaisesRegex(ValueError,'stale'):call()
        with self.store.transaction() as db:self.assertEqual(db.execute('SELECT count(*) FROM seed_checks').fetchone()[0],0)
        sampler.record(self.q['seed_reports'][0]['report'],lease=new)

    def test_global_native_failure_skips_one_task_and_other_job_can_continue(self):
        import copy
        from dataclasses import replace
        from task_generator.worker import NativeSkip,AwaitingNative
        from task_proposer.artifacts import seal
        worker=self.service();worker.attach_result(self.result,self.runner)
        another=copy.deepcopy(self.config);another['definition'].update(task_id='other',family='F01')
        result=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id='other',status='resolved',config=another,diagnostics=[]))
        worker.attach_result(result,self.runner)
        def compile(config,workdir,heartbeat):
            heartbeat()
            if config['definition']['task_id']==self.tid:return NativeSkip('observed_global_build_error',self.q['global_report'])
            return AwaitingNative('awaiting_compile','native dependency unavailable in offline test')
        worker.callbacks=replace(worker.callbacks,compile=compile)
        outcomes=[worker.run_once('worker')['status'] for _ in range(2)]
        self.assertEqual(set(outcomes),{'skipped','awaiting_compile'})
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)

    def test_duplicate_final_physical_identity_skips_instead_of_retrying_forever(self):
        worker=self.service();worker.attach_result(self.result,self.runner)
        self.store.record_resolved('other',self.build['task_fingerprint'])
        self.assertEqual(worker.run_once('worker')['status'],'skipped')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['state'],'skipped')

    def test_process_exit_after_pending_delivery_checkpoint_reopens_without_native_rerun(self):
        from unittest.mock import patch
        now=[100.0];self.store.clock=lambda:now[0]
        worker=self.service();worker.attach_result(self.result,self.runner);worker.run_once('old')
        save=worker._save
        def exit_after_checkpoint(lease,**updates):
            save(lease,**updates)
            if updates.get('status')=='pending_delivery':raise SystemExit('process stopped after checkpoint commit')
        with patch.object(worker,'_save',exit_after_checkpoint),patch.object(worker,'_release',lambda *a,**k:None):
            with self.assertRaises(SystemExit):worker.run_once('old')
        native_calls=list(self.calls);now[0]=1000
        self.assertEqual(self.service().run_once('new')['status'],'ready')
        self.assertEqual(self.calls,native_calls)
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)

    def test_process_exit_after_skip_checkpoint_releases_reservation_on_reopen(self):
        from dataclasses import replace
        from unittest.mock import patch
        from task_generator.worker import NativeSkip
        now=[100.0];self.store.clock=lambda:now[0]
        worker=self.service();worker.attach_result(self.result,self.runner)
        worker.callbacks=replace(worker.callbacks,compile=lambda *args:NativeSkip('actual_build_failure',self.q['global_report']))
        save=worker._save
        def exit_after_checkpoint(lease,**updates):
            save(lease,**updates)
            if updates.get('status')=='skipped':raise SystemExit('process stopped after checkpoint commit')
        with patch.object(worker,'_save',exit_after_checkpoint),patch.object(worker,'_release',lambda *a,**k:None):
            with self.assertRaises(SystemExit):worker.run_once('old')
        now[0]=1000;self.service().run_once('new')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['state'],'skipped');self.assertIsNone(row['lease_token'])
        self.assertEqual(self.store.snapshot()['unhanded_count'],2)

    def legacy_pending(self,*,active=False):
        import json
        from unittest.mock import patch
        now=[100.0];self.store.clock=lambda:now[0]
        worker=self.service();worker.attach_result(self.result,self.runner);worker.run_once('before-checkpoint')
        with patch.object(worker,'_deliver',side_effect=SystemExit('process exit before handoff')):
            with self.assertRaises(SystemExit):worker.run_once('before-checkpoint')
        with self.store.transaction(write=True) as db:
            db.execute("UPDATE tasks SET state='verifying',lease_token='old-predecessor',lease_worker='dead',lease_until=? WHERE task_id=?",(500 if active else 90,self.tid))
        return worker,now

    def test_legacy_pending_expired_predecessor_recovers_without_repeating_callbacks(self):
        worker,now=self.legacy_pending();calls=list(self.calls)
        self.assertEqual(self.service().run_once('reopened')['status'],'ready')
        self.assertEqual(self.calls,calls)
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertIsNone(row['lease_token'])

    def test_legacy_skip_expired_predecessor_finalizes_capacity_release(self):
        import json
        from task_proposer.identity import canonical
        now=[100.0];self.store.clock=lambda:now[0]
        worker=self.service();worker.attach_result(self.result,self.runner)
        with self.store.transaction(write=True) as db:
            payload=json.loads(db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(self.tid,)).fetchone()[0])
            payload.update(status='skipped',failure_evidence=self.q['global_report'],reason='observed_native_failure')
            db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(canonical(payload),self.tid))
            db.execute("UPDATE tasks SET state='verifying',lease_token='dead-before-skip',lease_worker='dead',lease_until=90 WHERE task_id=?",(self.tid,))
        self.assertEqual(self.service().run_once('reopened')['status'],'idle')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['state'],'skipped');self.assertIsNone(row['lease_token'])
        self.assertEqual(self.store.snapshot()['unhanded_count'],2);self.assertEqual(self.calls,[])

    def test_active_successor_is_preserved_and_another_attached_job_progresses(self):
        import copy
        from dataclasses import replace
        from task_generator.worker import AwaitingNative
        from task_proposer.artifacts import seal
        worker,now=self.legacy_pending()
        successor=self.store.take_worker('actual-successor',eligible_task_ids=[self.tid])
        self.assertIsNotNone(successor)
        self.assertEqual(self.service().run_once('observer')['status'],'awaiting_worker_lease')
        another=copy.deepcopy(self.config);another['definition'].update(task_id='other',family='F01')
        ref=seal(self.root,dict(schema_version='generator_result_v1',example_only=False,task_id='other',status='resolved',config=another,diagnostics=[]))
        resumed=self.service();resumed.attach_result(ref,self.runner)
        resumed.callbacks=replace(resumed.callbacks,compile=lambda *a:AwaitingNative('awaiting_compile','independent job progresses'))
        self.assertEqual(resumed.run_once('other-worker')['status'],'awaiting_compile')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['lease_token'],successor['token']);self.assertEqual(row['lease_until'],successor['expires_at'])

    def test_terminal_checkpoint_rejects_expired_or_replaced_lease(self):
        now=[100.0];self.store.clock=lambda:now[0]
        worker=self.service();worker.attach_result(self.result,self.runner)
        old=self.store.take_worker('old',lease_seconds=1,eligible_task_ids=[self.tid]);now[0]=102
        successor=self.store.take_worker('successor',lease_seconds=1,eligible_task_ids=[self.tid])
        with self.assertRaisesRegex(ValueError,'stale'):worker._save(old,release_state='skipped',status='skipped')
        row=next(t for t in self.store.snapshot()['tasks'] if t['task_id']==self.tid)
        self.assertEqual(row['lease_token'],successor['token'])
        now[0]=104
        with self.assertRaisesRegex(ValueError,'stale'):worker._save(successor,release_state='skipped',status='skipped')
        self.assertEqual(worker._job(self.tid)['status'],'awaiting_compile')

class NativeImportIsolationTests(unittest.TestCase):
    def test_worker_import_does_not_require_original_loop_packages(self):
        import subprocess,sys
        script="""
import builtins
original=builtins.__import__
def restricted(name,*args,**kwargs):
    if name=='acv' or name.startswith('acv.'):
        raise ImportError('original loop intentionally absent')
    return original(name,*args,**kwargs)
builtins.__import__=restricted
from task_generator.worker import NativeSkip
assert NativeSkip('failure',{}).reason=='failure'
"""
        result=subprocess.run([sys.executable,'-c',script],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
