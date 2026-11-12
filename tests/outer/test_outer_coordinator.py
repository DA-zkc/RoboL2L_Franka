"""Coordinator persistence tests; no native or model outputs are fabricated as ready."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from task_proposer.store import OuterStore
from task_proposer.pipeline import ProposalPipeline


class EmptyLoop:
    def library(self):return []


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.store=OuterStore(self.root/'outer.sqlite')
        self.template=json.loads((Path(__file__).parents[1]/'fixtures/outer/01-inputs.json').read_text())
        self.template['task_history']['tasks']=[]
        self.model=self.root/'model.json';self.model.write_text('{"model":"offline-test"}')
        self.pipeline=ProposalPipeline(self.root/'pipeline',self.model,allow_examples=True)

    def test_snapshot_and_pre_model_slots_are_atomic_and_not_claimable(self):
        from task_proposer.coordinator import OuterCoordinator
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private')
        snapshot=c.snapshot(EmptyLoop(),self.template,{}, {})
        start=c.begin(snapshot,'batch-1')
        self.assertEqual(start['status'],'awaiting_model')
        self.assertEqual(self.store.snapshot()['unhanded_count'],3)
        self.assertIsNone(self.store.take_worker('no-definition-yet'))
        self.assertEqual(c.begin(snapshot,'batch-1'),start)
        # New reservations require a new consistent snapshot.
        with self.assertRaisesRegex(ValueError,'stale'):c.begin(snapshot,'batch-stale')
        newer=c.snapshot(EmptyLoop(),self.template,{}, {})
        c.begin(newer,'batch-2')
        full=c.snapshot(EmptyLoop(),self.template,{}, {})
        self.assertEqual(c.begin(full,'batch-3')['status'],'waiting_for_capacity')
        self.assertEqual(self.store.snapshot()['unhanded_count'],6)

    def test_ready_delivery_precedes_new_model_requests(self):
        from task_proposer.coordinator import OuterCoordinator
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private')
        from tests.generator.test_frozen_delivery import bundle
        from task_generator.freeze import freeze_task
        from task_proposer.queue import DeliveryQueue
        store,k=bundle(self.root/'bundle');frozen=freeze_task(store,**k)
        runner=dict(campaign_path=str(self.root/'campaign.json'),run_root=str(self.root/'runs'),aspire_root=str(self.root/'aspire'),gpu='0',model='offline',effort='high')
        Path(runner['campaign_path']).write_text(json.dumps(dict(dev_seeds=[1],unseen_seeds=[7],heldout_count=50)))
        c=OuterCoordinator(store,self.pipeline,self.root/'private2');DeliveryQueue(store).mark_ready(frozen,runner)
        result=c.tick(dict(snapshot_id='capacity',expires_at=store.clock()+10,available_slots=1))
        self.assertEqual(result['status'],'awaiting_runner')
        self.assertEqual(len(result['deliveries']),1)

    def reviewed_one(self):
        from task_proposer.coordinator import OuterCoordinator
        def fixture(name):return json.loads((Path(__file__).parents[1]/'fixtures/outer'/name).read_text())
        snapshot=fixture('01-inputs.json');self.store.save_gaps(snapshot['feedback_summaries']['gap_candidates'])
        snapshot['task_history']['snapshot_seq']=self.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private');c.begin(snapshot,'example-batch-001')
        def execute(value):return lambda request:self.pipeline.accept(request['request_id'],json.dumps(value))
        c.advance('example-batch-001',execute_request=execute(fixture('02-coverage.json')))
        c.advance('example-batch-001',execute_request=execute(fixture('03-proposals.json')))
        review=fixture('04-review.json')
        for row in review['task_results']:
            if row['slot_id']!='slot-2':row.update(decision='reject',reason_codes=['offline-test-rejection'])
        state=c.advance('example-batch-001',execute_request=execute(review))
        self.assertEqual(len(state['approved_tasks']),1)
        self.assertEqual(sum(t['state']=='skipped' for t in self.store.snapshot()['tasks']),2)
        self.assertIsNone(self.store.take_worker('definition-not-resolved'))
        return c,fixture,execute

    def test_accepted_pipeline_response_binds_slot_then_resolution_unlocks_worker(self):
        c,fixture,execute=self.reviewed_one()
        state=c.advance('example-batch-001',generator_inputs=lambda task:fixture('11-generator-input.json'))
        self.assertEqual(state['requests'][0]['stage'],'resolve')
        state=c.advance('example-batch-001',execute_request=execute(fixture('05-generator-resolved.json')))
        self.assertEqual(state['resolved_tasks'][0]['status'],'awaiting_compile')
        self.assertEqual(self.store.take_worker('actual-config-ready')['task_id'],'example-task-F03')

    def test_generator_skip_releases_only_its_slot_and_does_not_reask(self):
        c,fixture,execute=self.reviewed_one()
        c.advance('example-batch-001',generator_inputs=lambda task:fixture('11-generator-input.json'))
        skipped=fixture('06-generator-skip.json');skipped['task_id']='example-task-F03'
        c.advance('example-batch-001',execute_request=execute(skipped))
        state=c.advance('example-batch-001')
        self.assertEqual(self.store.snapshot()['unhanded_count'],0)
        self.assertEqual(state['status'],'skipped')

    def test_native_global_skip_releases_capacity_without_claiming_ready(self):
        from task_proposer.coordinator import OuterCoordinator
        from tests.generator.test_frozen_delivery import bundle
        store,k=bundle(self.root/'bundle');c=OuterCoordinator(store,self.pipeline,self.root/'private')
        result=c.qualify(k['task_id'],lambda task:dict(status='skipped',reason='unsupported_native_checker'),{})
        self.assertEqual(result['status'],'skipped')
        row=next(t for t in store.snapshot()['tasks'] if t['task_id']==k['task_id'])
        self.assertEqual(row['state'],'skipped')

    def test_external_api_runs_outside_coordinator_flock_and_persisted_reply_replays(self):
        import fcntl
        from task_proposer.coordinator import OuterCoordinator
        def fixture(name):return json.loads((Path(__file__).parents[1]/'fixtures/outer'/name).read_text())
        snap=fixture('01-inputs.json');self.store.save_gaps(snap['feedback_summaries']['gap_candidates']);snap['task_history']['snapshot_seq']=self.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private');c.begin(snap,'example-batch-001')
        calls=[]
        def call(request):
            with (c.root/'outer-coordinator.lock').open('a') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:self.fail('external API executes while coordinator flock held')
                finally:fcntl.flock(lock,fcntl.LOCK_UN)
            calls.append(request['request_id']);self.pipeline.accept(request['request_id'],json.dumps(fixture('02-coverage.json')))
            raise RuntimeError('crash after persisted reply')
        with self.assertRaisesRegex(RuntimeError,'persisted reply'):c.advance('example-batch-001',execute_request=call)
        state=c.advance('example-batch-001',execute_request=lambda request:self.fail('persisted reply must not call API again'))
        self.assertEqual(state['requests'][0]['stage'],'propose');self.assertEqual(len(calls),1)

    def test_concurrent_advance_does_not_duplicate_provider_call_or_hold_flock(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from task_proposer.coordinator import OuterCoordinator
        def fixture(name):return json.loads((Path(__file__).parents[1]/'fixtures/outer'/name).read_text())
        snap=fixture('01-inputs.json');self.store.save_gaps(snap['feedback_summaries']['gap_candidates']);snap['task_history']['snapshot_seq']=self.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private');c.begin(snap,'example-batch-001')
        entered=threading.Event();resume=threading.Event();calls=[]
        def execute(request):
            calls.append(request['request_id']);entered.set()
            if not resume.wait(3):raise RuntimeError('test callback timeout')
            self.pipeline.accept(request['request_id'],json.dumps(fixture('02-coverage.json')))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(c.advance,'example-batch-001',execute_request=execute)
            self.assertTrue(entered.wait(2))
            second=pool.submit(c.advance,'example-batch-001',execute_request=execute)
            try:self.assertEqual(second.result(timeout=1)['status'],'awaiting_external')
            finally:resume.set()
            self.assertEqual(first.result(timeout=3)['requests'][0]['stage'],'propose')
        self.assertEqual(len(calls),1)

    def test_unknown_provider_outcome_never_resends_on_expiry(self):
        from task_proposer.coordinator import OuterCoordinator
        def fixture(name):return json.loads((Path(__file__).parents[1]/'fixtures/outer'/name).read_text())
        snap=fixture('01-inputs.json');self.store.save_gaps(snap['feedback_summaries']['gap_candidates']);snap['task_history']['snapshot_seq']=self.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(self.store,self.pipeline,self.root/'private');c.begin(snap,'example-batch-001')
        def unknown(request):raise RuntimeError('provider transport outcome unknown')
        with self.assertRaises(RuntimeError):c.advance('example-batch-001',execute_request=unknown)
        self.store.clock=lambda:10**12
        result=c.advance('example-batch-001',execute_request=lambda request:self.fail('expiry is not retry authorization'))
        self.assertEqual(result['status'],'awaiting_provider_reconciliation')
        self.assertEqual(c.advance('example-batch-001')['status'],'awaiting_provider_reconciliation')

    def test_resolved_layout_history_reaches_next_public_snapshot(self):
        c,fixture,execute=self.reviewed_one()
        c.advance('example-batch-001',generator_inputs=lambda task:fixture('11-generator-input.json'))
        c.advance('example-batch-001',execute_request=execute(fixture('05-generator-resolved.json')))
        for evidence in fixture('01-inputs.json')['feedback_summaries']['evidence_registry']:
            self.store.record_evidence({k:v for k,v in evidence.items() if k!='seq'})
        snapshot=c.snapshot(EmptyLoop(),self.template,{}, {})
        row=next(t for t in snapshot['task_history']['tasks'] if t['task_id']=='example-task-F03')
        summary=json.loads(row['condition_summary'])
        self.assertEqual(summary['layout']['initialization_parameters'],fixture('05-generator-resolved.json')['config']['initialization_parameters'])
        self.assertEqual(summary['scene']['relations'],fixture('05-generator-resolved.json')['config']['definition']['scene']['relations'])
        self.assertEqual(summary['learning_intent']['question_code'],'L2')

    def test_concurrent_exact_layout_conflict_is_durable_skip_without_model_retry(self):
        from task_proposer.artifacts import read_ref
        c,fixture,execute=self.reviewed_one()
        state=c.advance('example-batch-001',generator_inputs=lambda task:fixture('11-generator-input.json'))
        request=state['requests'][0]
        # The immutable resolve request predates the other batch's exact layout.
        prior=copy.deepcopy(fixture('05-generator-resolved.json')['config'])
        prior['definition']['task_id']='concurrent-prior'
        task=prior['definition']
        with self.store.transaction(write=True) as db:
            db.execute('INSERT INTO tasks(task_id,batch_id,family,purpose,gap_id,semantic_fingerprint,state,proposal_seq,updated_seq) VALUES(?,?,?,?,?,?,?,?,?)',
                (task['task_id'],'concurrent-batch',task['family'],task['purpose'],task['gap_id'],'concurrent','delivered',0,0))
        self.store.record_layout(prior)
        # Provider response is preserved before coordinator sees the DB conflict.
        self.pipeline.accept(request['request_id'],json.dumps(fixture('05-generator-resolved.json')))
        response_path=self.pipeline.root/(request['request_id']+'.response.json')
        original=response_path.read_bytes()
        from unittest.mock import patch
        with patch.object(c,'_save',side_effect=RuntimeError('crash before batch save')):
            with self.assertRaisesRegex(RuntimeError,'crash before batch save'):
                c.advance('example-batch-001',execute_request=lambda request:self.fail('persisted response must not be resent'))
        self.assertEqual(next(t for t in self.store.snapshot()['tasks'] if t['task_id']=='example-task-F03')['state'],'skipped')
        state=c.advance('example-batch-001',execute_request=lambda request:self.fail('persisted response must not be resent'))
        self.assertEqual(state['status'],'skipped')
        self.assertEqual(state['requests'],[])
        row=state['resolved_tasks'][0]
        self.assertEqual(row['status'],'skipped')
        self.assertEqual(row['reason_codes'],['exact_duplicate_resolved_task'])
        self.assertEqual(read_ref(row['result'])['status'],'resolved')
        task=next(t for t in self.store.snapshot()['tasks'] if t['task_id']=='example-task-F03')
        self.assertEqual(task['state'],'skipped');self.assertEqual(task['reason'],'exact_duplicate_resolved_task')
        self.assertEqual(self.store.snapshot()['unhanded_count'],0)
        self.assertIsNone(self.store.take_worker('cannot-compile-duplicate'))
        self.assertEqual(response_path.read_bytes(),original)
        self.assertEqual(c.advance('example-batch-001',execute_request=lambda request:self.fail('terminal skip must not call provider')),state)
        # A process reopen sees the terminal state and the original raw artifact.
        from task_proposer.coordinator import OuterCoordinator
        reopened=OuterCoordinator(OuterStore(self.store.path),self.pipeline,c.root)
        self.assertEqual(reopened.status('example-batch-001'),state)
        self.assertEqual(response_path.read_bytes(),original)

    def test_unrelated_layout_value_error_is_not_converted_to_duplicate_skip(self):
        from unittest.mock import patch
        c,fixture,execute=self.reviewed_one()
        c.advance('example-batch-001',generator_inputs=lambda task:fixture('11-generator-input.json'))
        with patch.object(self.store,'record_layout',side_effect=ValueError('resolved layout changed')):
            with self.assertRaisesRegex(ValueError,'resolved layout changed'):
                c.advance('example-batch-001',execute_request=execute(fixture('05-generator-resolved.json')))
        self.assertEqual(c.status('example-batch-001')['resolved_tasks'],[])
        self.assertEqual(next(t for t in self.store.snapshot()['tasks'] if t['task_id']=='example-task-F03')['state'],'awaiting_model')
