import copy
import json
from pathlib import Path
import tempfile
import unittest
from .test_contracts import fixture
from task_proposer.pipeline import ProposalPipeline


class PipelineTest(unittest.TestCase):
    def setup_pipeline(self,d):
        config=Path(d)/'model-config.json';config.write_text('{"model":"runner-owned"}')
        p=ProposalPipeline(Path(d)/'requests',config,allow_examples=True)
        return p,p.start(fixture('01-inputs.json'),batch_id='example-batch-001')

    def advance(self,p,request,value):return p.accept(request['request_id'],json.dumps(value))

    def through_proposal(self,d,batch=None):
        p,r=self.setup_pipeline(d)
        r=self.advance(p,r,fixture('02-coverage.json'))['requests'][0]
        return p,self.advance(p,r,batch or fixture('03-proposals.json'))

    def test_recorded_responses_progress_without_claiming_ready(self):
        with tempfile.TemporaryDirectory() as d:
            p,result=self.through_proposal(d)
            review=result['requests'][0];self.assertEqual(review['stage'],'review')
            result=self.advance(p,review,fixture('04-review.json'))
            self.assertEqual(result['status'],'awaiting_generator_inputs')
            self.assertEqual(len(result['approved_tasks']),3)
            inputs=fixture('11-generator-input.json')
            r=p.resolve(review['request_id'],inputs)
            result=self.advance(p,r,fixture('05-generator-resolved.json'))
            self.assertEqual(result['status'],'awaiting_compile')
            self.assertNotIn('ready',json.dumps(result))

    def test_schema_wrong_snapshot_and_duplicate_consumption(self):
        with tempfile.TemporaryDirectory() as d:
            p,r=self.setup_pipeline(d);bad=fixture('02-coverage.json');bad['snapshot_id']='stale'
            with self.assertRaisesRegex(ValueError,'snapshot'):self.advance(p,r,bad)
            with self.assertRaises(ValueError):p.accept(r['request_id'],'{"schema_version":"coverage_v1"}')
            value=fixture('02-coverage.json');a=self.advance(p,r,value);b=self.advance(p,r,value)
            self.assertEqual(a,b)
            value['unsupported_claims'].append('different payload')
            with self.assertRaisesRegex(ValueError,'already'):self.advance(p,r,value)

    def test_binding_hallucinations_cannot_be_overruled_by_review(self):
        for mutation in ('asset','part','slot','source','family','mode'):
            with tempfile.TemporaryDirectory() as d, self.subTest(mutation=mutation):
                b=fixture('03-proposals.json');task=b['proposals'][1]['task']
                if mutation=='asset':task['entities'][0]['asset_ref']='invented'
                if mutation=='part':task['goal']['conditions'][0]['target']='basket.invented_interior'
                if mutation=='slot':task['gap_id']='invented'
                if mutation=='source':task['references'][0]['source_refs']=['https://invented.invalid']
                if mutation=='family':task['family']='Mix'
                if mutation=='mode':task['goal']['mode']='achievement_set'
                p,result=self.through_proposal(d,b)
                self.assertIn('slot-2',result['deterministic_rejections'])
                result=self.advance(p,result['requests'][0],fixture('04-review.json'))
                self.assertEqual(len(result['approved_tasks']),2)

    def test_generator_cannot_change_definition_or_exceed_profile_bounds(self):
        for mutation in ('definition','range','manifest','source'):
            with tempfile.TemporaryDirectory() as d,self.subTest(mutation=mutation):
                p,result=self.through_proposal(d)
                review=result['requests'][0];self.advance(p,review,fixture('04-review.json'))
                r=p.resolve(review['request_id'],fixture('11-generator-input.json'))
                value=fixture('05-generator-resolved.json')
                if mutation=='definition':value['config']['definition']['instruction']='Changed goal'
                if mutation=='range':value['config']['initialization_parameters'][0]['position_m'][0]=0.9
                if mutation=='manifest':value['config']['asset_bindings'][0]['manifest_id']='invented'
                if mutation=='source':value['config']['parameter_sources']=[]
                with self.assertRaises(ValueError):self.advance(p,r,value)

    def test_rejected_task_and_generator_skip_remain_independent(self):
        with tempfile.TemporaryDirectory() as d:
            p,result=self.through_proposal(d);review=result['requests'][0]
            value=fixture('04-review.json');value['task_results'][0].update(decision='reject',reason_codes=['unsupported'])
            result=self.advance(p,review,value);self.assertEqual(len(result['approved_tasks']),2)
            inputs=fixture('11-generator-input.json');r=p.resolve(review['request_id'],inputs)
            skip=fixture('06-generator-skip.json');skip['task_id']=inputs['approved_task']['task_id']
            result=self.advance(p,r,skip);self.assertEqual(result['status'],'skipped')

    def test_production_rejects_fixture_and_tampered_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            config=Path(d)/'model.json';config.write_text('{}')
            with self.assertRaises(ValueError):ProposalPipeline(Path(d)/'prod',config).start(fixture('01-inputs.json'),'b')
            p,r=self.setup_pipeline(d);Path(r['prompt']['path']).write_text('tampered')
            with self.assertRaisesRegex(ValueError,'hash'):self.advance(p,r,fixture('02-coverage.json'))

    def test_request_envelope_is_bound_to_the_original_payload(self):
        with tempfile.TemporaryDirectory() as d:
            p,r=self.setup_pipeline(d)
            path=p.root/(r['request_id']+'.request.json');changed=json.loads(path.read_text())
            changed['stage']='review';path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError,'request identity'):self.advance(p,r,fixture('02-coverage.json'))

    def test_cli_creates_request_and_consumes_explicit_response(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);snapshot=root/'snapshot.json';snapshot.write_text(json.dumps(fixture('01-inputs.json')))
            config=root/'model.json';config.write_text('{}')
            result=subprocess.run([sys.executable,'-m','task_proposer','propose','--snapshot',str(snapshot),
                '--out',str(root/'requests'),'--model-config',str(config),'--batch-id','example-batch-001','--allow-examples'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            request=json.loads(result.stdout)['requests'][0]
            response=root/'response.json';response.write_text(json.dumps(fixture('02-coverage.json')))
            result=subprocess.run([sys.executable,'-m','task_proposer','consume-response','--request',
                str(root/'requests'/(request['request_id']+'.request.json')),'--response',str(response),'--allow-examples'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['requests'][0]['stage'],'propose')

    def test_resolve_history_preserves_new_pose_and_rejects_exact_layout(self):
        from task_proposer.artifacts import read_ref
        with tempfile.TemporaryDirectory() as d:
            p,result=self.through_proposal(d);review=result['requests'][0]
            self.advance(p,review,fixture('04-review.json'))
            historical=fixture('05-generator-resolved.json')['config']
            history=[dict(task_id='previous',config=historical)]
            r=p.resolve(review['request_id'],fixture('11-generator-input.json'),layout_history=history)
            prompt=read_ref(r['prompt'],json_value=False).decode()
            self.assertIn('previous',prompt)
            value=fixture('05-generator-resolved.json')
            with self.assertRaisesRegex(ValueError,'exact duplicate resolved task'):self.advance(p,r,value)
            value['config']['initialization_parameters'][0]['position_m'][0]+=.001
            result=self.advance(p,r,value)
            saved=read_ref(result['result'])['config']
            self.assertEqual(saved['initialization_parameters'],value['config']['initialization_parameters'])
            self.assertEqual(saved['definition']['scene']['relations'],historical['definition']['scene']['relations'])
