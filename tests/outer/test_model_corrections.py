"""Regression tests for real request -> provider audit -> pipeline consumption."""
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator
from task_proposer.artifacts import read_ref
from task_proposer.pipeline import ProposalPipeline
from task_proposer.api_driver import execute_request
from .test_contracts import fixture


class ModelCorrectionsTests(unittest.TestCase):
    def setup_request(self, root, stage='review'):
        env=root/'provider.env';env.write_text('RATS_ISAAC_API_KEY=test\nRATS_ISAAC_BASE_URL=https://test.invalid/v1\n')
        cfg=root/'config.json';cfg.write_text(json.dumps(dict(model='test',reasoning_effort='high',provider_env_file=str(env))))
        p=ProposalPipeline(root/'pipeline',cfg,allow_examples=True)
        s=fixture('01-inputs.json')
        if stage=='review':
            r=p._prepare('review',dict(snapshot=s,batch=fixture('03-proposals.json'),findings={}))
        else:
            r=p._prepare('propose',dict(snapshot=s,batch_id='example-batch-001',coverage=fixture('02-coverage.json')))
        return p,r,p.root/(r['request_id']+'.request.json')

    def transport(self, replies, seen):
        def send(request, timeout):
            seen.append(json.loads(request.data))
            value=replies[len(seen)-1]
            if isinstance(value,Exception):raise value
            raw=dict(model='test',status='completed',id='test-response',output=[dict(type='message',content=[dict(type='output_text',text=json.dumps(value))])])
            return io.BytesIO(json.dumps(raw).encode())
        return send

    def test_schema_rejects_catalog_ids_as_feedback_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,_=self.setup_request(Path(d));s=read_ref(r['output_schema_ref'])
            bad=fixture('04-review.json');bad['task_results'][0]['evidence_refs']=['asset:unregistered']
            self.assertTrue(list(Draft202012Validator(s).iter_errors(bad)))

    def test_review_correction_preserves_semantic_rejection_and_replays_without_network(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));good=fixture('04-review.json')
            for row in good['task_results']:row.update(decision='reject',reason_codes=['unsupported_semantics'])
            bad=copy.deepcopy(good);bad['task_results'][0]['evidence_refs']=['asset:catalog-entry']
            seen=[];send=self.transport([bad,good],seen)
            result=execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(result['approved_tasks'],[])
            self.assertEqual(len(seen),2)
            self.assertIn('asset:catalog-entry',seen[1]['input'][0]['content'])
            self.assertEqual(len(list((p.root/'provider-audit').glob('*/result.json'))),2)
            self.assertEqual(execute_request(path,allow_examples=True,transport=send),result)
            self.assertEqual(len(seen),2)

    def test_affordance_repair_happens_before_review(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d),'propose');good=fixture('03-proposals.json');bad=copy.deepcopy(good)
            bad['proposals'][0]['task']['entities'][0]['affordance_refs']=['grasp_surface']
            seen=[];result=execute_request(path,allow_examples=True,transport=self.transport([bad,good],seen))
            self.assertEqual(len(seen),2)
            self.assertEqual(result['deterministic_rejections'],[])
            self.assertEqual(result['requests'][0]['stage'],'review')
            self.assertIn('grasp_surface',seen[1]['input'][0]['content'])

    def test_invalid_completed_replies_stop_after_two_corrections_and_persist_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));bad=fixture('04-review.json');bad['task_results'][0]['evidence_refs']=['asset:bad']
            seen=[];send=self.transport([bad,bad,bad],seen)
            result=execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(result['status'],'model_corrections_exhausted')
            self.assertEqual(len(seen),3)
            self.assertFalse((p.root/(r['request_id']+'.response.json')).exists())
            self.assertTrue((p.root/(r['request_id']+'.failure.json')).exists())
            self.assertEqual(execute_request(path,allow_examples=True,transport=send),result)
            self.assertEqual(len(seen),3)

    def test_unknown_transport_outcome_does_not_trigger_correction_or_resend(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));seen=[];send=self.transport([OSError('disconnect')],seen)
            with self.assertRaisesRegex(RuntimeError,'transport'):execute_request(path,allow_examples=True,transport=send)
            with self.assertRaisesRegex(ValueError,'outcome_unknown'):execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(len(seen),1)

    def test_repair_cannot_turn_a_semantic_rejection_into_acceptance(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));reject=fixture('04-review.json')
            for row in reject['task_results']:row.update(decision='reject',reason_codes=['unsupported_semantics'])
            bad=copy.deepcopy(reject);bad['task_results'][0]['evidence_refs']=['asset:bad']
            accept=fixture('04-review.json');seen=[]
            result=execute_request(path,allow_examples=True,transport=self.transport([bad,accept,reject],seen))
            self.assertEqual(len(seen),3)
            self.assertEqual(result['approved_tasks'],[])

    def test_exhausted_review_releases_slots_and_does_not_call_again(self):
        from .test_outer_coordinator import CoordinatorTests
        from task_proposer.coordinator import OuterCoordinator
        helper=CoordinatorTests();helper.setUp();self.addCleanup(helper.doCleanups)
        s=fixture('01-inputs.json');helper.store.save_gaps(s['feedback_summaries']['gap_candidates']);s['task_history']['snapshot_seq']=helper.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(helper.store,helper.pipeline,helper.root/'coordinator');c.begin(s,'example-batch-001')
        for name in ['02-coverage.json','03-proposals.json']:
            c.advance('example-batch-001',execute_request=lambda r:helper.pipeline.accept(r['request_id'],json.dumps(fixture(name))))
        def exhaust(r):
            helper.pipeline._named(helper.pipeline.root/(r['request_id']+'.failure.json'),dict(status='model_corrections_exhausted',request_id=r['request_id'],stage='review',attempts=[],issues=[]))
        result=c.advance('example-batch-001',execute_request=exhaust)
        self.assertEqual(result['status'],'skipped')
        self.assertEqual(helper.store.snapshot()['unhanded_count'],0)
        self.assertEqual({row['reason'] for row in helper.store.snapshot()['tasks']},{'model_corrections_exhausted'})
        self.assertEqual(c.advance('example-batch-001',execute_request=lambda _:self.fail('unexpected new call')),result)

    def test_empty_evidence_schema_allows_only_empty_list(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,_=self.setup_request(Path(d));_,payload=p._request(r['request_id'])
            payload['snapshot']['feedback_summaries']['evidence_registry']=[]
            r=p._prepare('review',payload);schema=read_ref(r['output_schema_ref']);value=fixture('04-review.json')
            for row in value['task_results']:row['evidence_refs']=[]
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(value)))
            value['task_results'][0]['evidence_refs']=['asset:robosuite/lift_cube']
            self.assertTrue(list(Draft202012Validator(schema).iter_errors(value)))

    def test_restart_reuses_bad_reply_and_blocks_unknown_correction(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));bad=fixture('04-review.json');bad['task_results'][0]['evidence_refs']=['asset:bad']
            seen=[];send=self.transport([bad,OSError('interrupted correction')],seen)
            with self.assertRaisesRegex(RuntimeError,'transport'):execute_request(path,allow_examples=True,transport=send)
            with self.assertRaisesRegex(ValueError,'outcome_unknown'):execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(len(seen),2)
            self.assertFalse((p.root/(r['request_id']+'.failure.json')).exists())

    def test_restart_consumes_cached_corrected_reply_after_accept_interruption(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));good=fixture('04-review.json');bad=copy.deepcopy(good);bad['task_results'][0]['evidence_refs']=['asset:bad']
            seen=[];send=self.transport([bad,good],seen)
            with patch.object(ProposalPipeline,'accept',side_effect=OSError('interrupted before consume')):
                with self.assertRaises(OSError):execute_request(path,allow_examples=True,transport=send)
            result=execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(len(seen),2)
            self.assertEqual(len(result['approved_tasks']),3)

    def test_missing_review_rows_can_be_corrected(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));seen=[];good=fixture('04-review.json')
            result=execute_request(path,allow_examples=True,transport=self.transport([{},good,good],seen))
            self.assertEqual(result['status'],'awaiting_generator_inputs')
            self.assertEqual(len(seen),2)

    def test_valid_rejection_survives_malformed_sibling(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));bad=fixture('04-review.json')
            bad['task_results'][0].update(decision='reject',reason_codes=['unsupported_semantics'])
            bad['task_results'][2]['decision']='malformed'
            good=fixture('04-review.json');fixed=copy.deepcopy(good)
            fixed['task_results'][0].update(decision='reject',reason_codes=['unsupported_semantics'])
            seen=[];result=execute_request(path,allow_examples=True,transport=self.transport([bad,good,fixed],seen))
            self.assertEqual(len(seen),3)
            self.assertEqual(len(result['approved_tasks']),2)

    def test_coordinator_recovers_known_completed_reply_after_accept_crash(self):
        from .test_outer_coordinator import CoordinatorTests
        from task_proposer.coordinator import OuterCoordinator
        from unittest.mock import patch
        helper=CoordinatorTests();helper.setUp();self.addCleanup(helper.doCleanups)
        # Use a real provider audit and coordinator operation, not a forged ready response.
        env=helper.root/'env';env.write_text('RATS_ISAAC_API_KEY=test\nRATS_ISAAC_BASE_URL=https://test.invalid/v1\n')
        helper.model.write_text(json.dumps(dict(model='test',reasoning_effort='high',provider_env_file=str(env))))
        helper.pipeline=ProposalPipeline(helper.root/'fresh-pipeline',helper.model,allow_examples=True)
        s=fixture('01-inputs.json');helper.store.save_gaps(s['feedback_summaries']['gap_candidates']);s['task_history']['snapshot_seq']=helper.store.snapshot()['snapshot_seq']
        c=OuterCoordinator(helper.store,helper.pipeline,helper.root/'coordinator');c.begin(s,'example-batch-001')
        seen=[];send=self.transport([fixture('02-coverage.json')],seen)
        call=lambda r:execute_request(helper.pipeline.root/(r['request_id']+'.request.json'),allow_examples=True,transport=send)
        with patch.object(ProposalPipeline,'accept',side_effect=OSError('crash after provider result')):
            with self.assertRaises(OSError):c.advance('example-batch-001',execute_request=call)
        result=c.advance('example-batch-001',execute_request=call)
        self.assertEqual(result['requests'][0]['stage'],'propose')
        self.assertEqual(len(seen),1)

    def test_contradictory_accept_reason_can_be_corrected(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));good=fixture('04-review.json');bad=copy.deepcopy(good)
            bad['task_results'][0]['reason_codes']=['contradictory_reason'];seen=[]
            result=execute_request(path,allow_examples=True,transport=self.transport([bad,good],seen))
            self.assertEqual(len(result['approved_tasks']),3)
            self.assertEqual(len(seen),2)

    def test_concurrent_execution_uses_one_call_per_attempt(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));good=fixture('04-review.json');bad=copy.deepcopy(good);bad['task_results'][0]['evidence_refs']=['asset:bad']
            seen=[];entered=threading.Event();release=threading.Event();send=self.transport([bad,good],seen)
            def slow(request,timeout):
                entered.set();release.wait(3);return send(request,timeout)
            with ThreadPoolExecutor(max_workers=2) as pool:
                a=pool.submit(execute_request,path,allow_examples=True,transport=slow)
                self.assertTrue(entered.wait(3))
                b=pool.submit(execute_request,path,allow_examples=True,transport=slow)
                release.set()
                self.assertEqual(a.result(),b.result())
            self.assertEqual(len(seen),2)

    def test_cache_only_recovery_never_starts_a_missing_correction(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            p,r,path=self.setup_request(Path(d));bad=fixture('04-review.json');bad['task_results'][0]['evidence_refs']=['asset:bad']
            seen=[];send=self.transport([bad],seen)
            # Stop after the first completed response, before correction admission.
            import task_proposer.corrections as module
            with patch.object(module,'reply_issues',side_effect=OSError('crash after result')):
                with self.assertRaises(OSError):execute_request(path,allow_examples=True,transport=send)
            with self.assertRaisesRegex(ValueError,'cached_response_unavailable'):
                execute_request(path,allow_examples=True,transport=send,cached_only=True)
            self.assertEqual(len(seen),1)
            self.assertEqual(len(list((p.root/'provider-audit').glob('*/attempt.json'))),1)

    def test_coverage_gap_typo_is_corrected_without_inventing_a_gap(self):
        with tempfile.TemporaryDirectory() as d:
            p,_,_=self.setup_request(Path(d));r=p.start(fixture('01-inputs.json'),'example-batch-001');path=p.root/(r['request_id']+'.request.json')
            good=fixture('02-coverage.json');bad=copy.deepcopy(good);bad['gaps'][0]['gap_id']+='typo'
            seen=[];result=execute_request(path,allow_examples=True,transport=self.transport([bad,good],seen))
            self.assertEqual(result['requests'][0]['stage'],'propose')
            self.assertEqual(len(seen),2)

    def test_coverage_request_schema_constrains_supplied_gap_ids(self):
        with tempfile.TemporaryDirectory() as d:
            p,_,_=self.setup_request(Path(d));r=p.start(fixture('01-inputs.json'),'example-batch-001')
            bad=fixture('02-coverage.json');bad['gaps'][0]['gap_id']+='typo'
            self.assertTrue(list(Draft202012Validator(read_ref(r['output_schema_ref'])).iter_errors(bad)))

class ResolutionCorrectionsTests(unittest.TestCase):
    setup_request=ModelCorrectionsTests.setup_request
    transport=ModelCorrectionsTests.transport
    def test_resolved_pending_diagnostic_and_out_of_domain_values_are_corrected(self):
        with tempfile.TemporaryDirectory() as d:
            pipeline,_,_=self.setup_request(Path(d))
            inputs=fixture('11-generator-input.json')
            request=pipeline._prepare('resolve',dict(generator_inputs=inputs,review_request_id='review',task_history=[],layout_history=[]))
            good=fixture('05-generator-resolved.json');bad=copy.deepcopy(good)
            bad['diagnostics']=[dict(code='NATIVE_VERIFICATION_PENDING',scope='global',evidence_refs=[],message='Native checks have not run.')]
            outside=copy.deepcopy(good)
            outside['config']['initialization_parameters'][0]['position_m'][0]=999
            seen=[];send=self.transport([bad,outside,good],seen)
            path=pipeline.root/(request['request_id']+'.request.json')
            result=execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(result['status'],'awaiting_compile');self.assertEqual(len(seen),3)
            self.assertEqual(execute_request(path,allow_examples=True,transport=send),result);self.assertEqual(len(seen),3)


class ProposalIdentityCorrectionsTests(unittest.TestCase):
    setup_request=ModelCorrectionsTests.setup_request
    transport=ModelCorrectionsTests.transport

    def test_reference_only_corrections_cannot_change_task_identity_or_goal(self):
        for error in ('affordance','feedback'):
            for field in ('task_id','goal'):
                with self.subTest(error=error,field=field),tempfile.TemporaryDirectory() as d:
                    pipeline,request,path=self.setup_request(Path(d),'propose')
                    good=fixture('03-proposals.json');bad=copy.deepcopy(good)
                    task=bad['proposals'][0]['task']
                    if error=='affordance':task['entities'][0]['affordance_refs']=['grasp_surface']
                    else:task['learning_intent']['evidence_refs']=['asset:catalog-entry']
                    changed=copy.deepcopy(good);task=changed['proposals'][0]['task']
                    if field=='task_id':task['task_id']+='-substituted'
                    else:task['goal']['conditions'][0]['id']='substituted-goal'
                    seen=[]
                    result=execute_request(path,allow_examples=True,transport=self.transport([bad,changed,good],seen))
                    self.assertEqual(len(seen),3)
                    self.assertEqual(result['requests'][0]['stage'],'review')
                    self.assertIn('Preserve task identity',seen[2]['input'][0]['content'])
