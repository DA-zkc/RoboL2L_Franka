"""Queue/resource contracts; stubs never constitute native calibration proof."""
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from task_proposer.artifacts import seal,read_ref
from task_proposer.store import OuterStore
from task_generator.business_calibration_service import BusinessCalibrationService

class CalibrationServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.store=OuterStore(self.root/'outer.sqlite')
        self.store.reserve_batch('b',[dict(task_id=str(i),family=f,purpose='coverage',gap_id=f,semantic_fingerprint=f) for i,f in enumerate(['F01','F02','F03'])])
        with self.store.transaction(write=True) as db:
            db.execute('CREATE TABLE worker_jobs(task_id TEXT PRIMARY KEY,input_ref TEXT,payload TEXT)')
            db.execute('INSERT INTO worker_jobs VALUES(?,?,?)',('0','{}',json.dumps(dict(status='awaiting_calibration'))))
        lock=seal(self.root,dict(catalog=seal(self.root,{}),gpu='0',egl_device_id='0',mode='production',python_sha256='a',code_manifest=seal(self.root,{}),sdk_lock=seal(self.root,{}),helper_script=seal(self.root,{}),child_script=seal(self.root,{})))
        self.row=dict(worker_id='worker',compile_runtime_ref=lock)
        spec=dict(workers=[self.row],protocol_ref=seal(self.root,{}),on_demand_calibration=dict(registration_closure=seal(self.root,{}),evaluation_campaign=seal(self.root,{}),selection_rng_seed=3))
        self.runtime=SimpleNamespace(root=self.root,store=self.store,spec=spec,catalog={},annotations={})
        self.service=BusinessCalibrationService(self.runtime);self.worker=Mock()
        self.request=self.service.enqueue(dict(definition=dict(task_id='0')))

    def test_calibration_shares_outer_capacity_and_never_claims_fourth_scene(self):
        for i in range(3):self.store.take_worker('busy'+str(i),eligible_task_ids=[str(i)])
        self.assertEqual(self.service.consume_once('fourth',self.worker,self.row),{'status':'idle'})
        self.assertEqual(self.service.ledger.requests()[0]['status'],'pending')

    def test_terminal_measurement_failure_skips_generation_without_domain_rejection(self):
        # A real consumer is independently tested; this test observes allocation.
        def measured(**kwargs):
            self.assertEqual(self.store.snapshot()['active_worker_count'],1)
            self.assertEqual(read_ref(kwargs['compile_runtime_ref'])['mode'],'calibration')
            self.assertEqual(kwargs['config_ref'],self.request['input_refs']['config_ref'])
            kwargs['heartbeat']()
            return dict(status='unavailable',reason='no_source_backed_variant',product_unsupported=False)
        import sys
        module=SimpleNamespace(run_business_calibration=measured)
        with patch.dict(sys.modules,{'task_generator.business_calibration':module}):
            result=self.service.consume_once('worker',self.worker,self.row)
        self.assertEqual(result['status'],'calibration_unavailable')
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        self.assertEqual(self.service.ledger.requests()[0]['status'],'failed')
        self.worker.resume_after_calibration.assert_not_called()
        self.worker._defer.assert_called_once()
        self.assertEqual(self.worker._defer.call_args.args[0].reason,'scope_calibration_unresolved')
        self.assertEqual(self.service.consume_once('worker',self.worker,self.row),{'status':'idle'})

    def test_wake_does_not_interrupt_live_native_owner(self):
        self.store.take_worker('owner',eligible_task_ids=['0'])
        wake=dict(request_id='scope',dependency=dict(task_id='0'),promoted_refs={})
        with patch.object(self.service.ledger,'pending_wakes',return_value=[wake]):
            self.service._wake(self.worker)
        self.worker.resume_after_calibration.assert_not_called()

    def _complete_fixture(self):
        claimed=self.service.ledger.claim('calibrator')
        config=self.request['input_refs']['config_ref'];catalog=seal(self.root,{'catalog':'test-only'});annotations=seal(self.root,{})
        receipt=seal(self.root,dict(schema_version='source_scoped_catalog_promotion_v1',catalog=catalog,annotations=annotations,source_catalog=catalog,source_annotations=annotations,profile=seal(self.root,{}),calibration=seal(self.root,{}),runtime=seal(self.root,{}),covered_configurations=[config]))
        promoted=dict(catalog_ref=catalog,annotations_ref=annotations,promotion_receipt_ref=receipt,policy_refs=[])
        self.service.ledger.complete(claimed['request_id'],claimed['lease_token'],promoted)
        return promoted

    def test_completed_ledger_cannot_wake_without_reassembled_native_evidence(self):
        self._complete_fixture()
        with patch('task_generator.promotion.promote_calibrated_catalog',side_effect=ValueError('actual calibration evidence invalid')):
            with self.assertRaisesRegex(ValueError,'evidence invalid'):self.service._wake(self.worker)
        self.worker.resume_after_calibration.assert_not_called()
        self.assertEqual(len(self.service.ledger.pending_wakes()),1)

    def test_validated_promotion_wakes_exact_dependency_and_retains_original_config(self):
        promoted=self._complete_fixture()
        with patch('task_generator.promotion.promote_calibrated_catalog',return_value={'catalog_ref':promoted['catalog_ref']}),patch('task_generator.config.resolve_bindings') as resolve:
            self.service._wake(self.worker)
        self.worker.resume_after_calibration.assert_called_once()
        task,binding=self.worker.resume_after_calibration.call_args.args
        self.assertEqual(task,'0');self.assertEqual(read_ref(binding),promoted)
        self.assertEqual(resolve.call_args.args[0],read_ref(self.request['input_refs']['config_ref']))
        self.assertEqual(resolve.call_args.kwargs,dict(mode='production'))
        self.assertEqual(self.service.ledger.pending_wakes(),[])

    def test_recoverable_pending_releases_scene_and_resumes_same_checkpoint_after_delay(self):
        import sys
        now=[1000.];self.store.clock=lambda:now[0]
        producer=Mock(return_value=dict(status='pending',reason='native_producer_awaiting_completion'))
        with patch.dict(sys.modules,{'task_generator.business_calibration':SimpleNamespace(run_business_calibration=producer)}):
            self.assertEqual(self.service.consume_once('worker',self.worker,self.row)['status'],'calibration_pending')
            saved=self.service.ledger.requests()[0]
            self.assertEqual(saved['status'],'pending');self.assertGreater(saved['not_before'],now[0])
            self.assertEqual(self.store.snapshot()['active_worker_count'],0)
            self.assertEqual(self.service.consume_once('worker',self.worker,self.row),{'status':'idle'})
            self.assertEqual(producer.call_count,1)
            now[0]=saved['not_before']
            self.service.consume_once('worker',self.worker,self.row)
        self.assertEqual(producer.call_count,2)
        self.assertEqual(producer.call_args_list[0].kwargs['output'],producer.call_args_list[1].kwargs['output'])
        self.assertEqual(self.service.ledger.requests()[0]['input_refs'],saved['input_refs'])
        self.worker._defer.assert_not_called()

    def test_terminal_failure_releases_real_unhanded_reservation(self):
        import sys
        from task_generator.worker import GeneratorWorker,WorkerCallbacks
        worker=GeneratorWorker(self.store,self.root,WorkerCallbacks(None,None,None,None))
        producer=Mock(return_value=dict(status='unavailable',reason='actual_scope_generation_failure',product_unsupported=False))
        before=self.store.snapshot()['unhanded_count']
        with patch.dict(sys.modules,{'task_generator.business_calibration':SimpleNamespace(run_business_calibration=producer)}):
            result=self.service.consume_once('worker',worker,self.row)
        self.assertFalse(result['product_unsupported'])
        self.assertEqual(self.store.snapshot()['unhanded_count'],before-1)
        with self.store.transaction() as db:
            task=db.execute('SELECT state,reason FROM tasks WHERE task_id=?',('0',)).fetchone()
            saved=json.loads(db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',('0',)).fetchone()[0])
        self.assertEqual(task['state'],'skipped');self.assertEqual(task['reason'],'scope_calibration_unresolved')
        self.assertTrue(saved['failure_evidence']);self.assertEqual(saved['status'],'skipped')

    def test_transient_execution_exception_defers_without_permanent_capacity_deadlock(self):
        import sys
        producer=Mock(side_effect=OSError('transient collector transport failure'))
        with patch.dict(sys.modules,{'task_generator.business_calibration':SimpleNamespace(run_business_calibration=producer)}):
            with self.assertRaisesRegex(OSError,'transport'):self.service.consume_once('worker',self.worker,self.row)
        saved=self.service.ledger.requests()[0]
        self.assertEqual(saved['status'],'pending')
        self.assertGreater(saved['not_before'],self.store.clock())
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
        self.worker._defer.assert_not_called()

    def test_failed_ledger_crash_window_reconciles_atomically_without_scene_lease(self):
        evidence=seal(self.root,{'actual_failure':'missing necessary witness'})
        claimed=self.service.ledger.claim('calibrator')
        self.service.ledger.fail(claimed['request_id'],claimed['lease_token'],'actual_calibration_fail',evidence_ref=evidence)
        with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='generating' WHERE task_id='0'")
        live=self.store.take_worker('still-running',eligible_task_ids=['0'])
        self.service._wake(self.worker)
        with self.store.transaction() as db:self.assertEqual(json.loads(db.execute("SELECT payload FROM worker_jobs WHERE task_id='0'").fetchone()[0])['status'],'awaiting_calibration')
        with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET lease_until=0 WHERE task_id='0'")
        with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='ready' WHERE task_id='0'")
        self.service._wake(self.worker)
        with self.store.transaction() as db:self.assertEqual(db.execute("SELECT state FROM tasks WHERE task_id='0'").fetchone()[0],'ready')
        with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='generating' WHERE task_id='0'")
        self.service._wake(self.worker)
        with self.store.transaction() as db:
            task=db.execute("SELECT * FROM tasks WHERE task_id='0'").fetchone();job=json.loads(db.execute("SELECT payload FROM worker_jobs WHERE task_id='0'").fetchone()[0])
            self.assertEqual(task['state'],'skipped');self.assertIsNone(task['lease_token']);self.assertEqual(job['status'],'skipped');self.assertEqual(job['failure_evidence'],evidence)
            count=db.execute("SELECT count(*) FROM events WHERE kind='business.calibration_failure_reconciled'").fetchone()[0]
        self.service._wake(self.worker)
        with self.store.transaction() as db:self.assertEqual(db.execute("SELECT count(*) FROM events WHERE kind='business.calibration_failure_reconciled'").fetchone()[0],count)
        self.assertEqual(self.store.snapshot()['active_worker_count'],0)
