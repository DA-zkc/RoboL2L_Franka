import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from task_proposer.api_driver import ResponsesDriver


class DriverTest(unittest.TestCase):
    def config(self,d):
        root=Path(d);env=root/'private.env';env.write_text('RATS_ISAAC_API_KEY=SECRET_SENTINEL\nRATS_ISAAC_BASE_URL=https://provider.test/v1\n')
        return dict(model='gpt-6.1-sol',reasoning_effort='high',provider_env_file=str(env),max_output_tokens=9000)

    def response(self,**changes):
        value=dict(model='gpt-6.1-sol',status='completed',id='response-1',output=[dict(type='message',content=[dict(type='output_text',text='{"ok":true}')])],usage={'output_tokens':5})
        value.update(changes);return io.BytesIO(json.dumps(value).encode())

    def test_existing_endpoint_model_and_secretless_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            config=self.config(d);seen=[]
            def transport(request,timeout):
                seen.append((request,timeout));return self.response()
            out=Path(d)/'audit';driver=ResponsesDriver(config,out,transport=transport)
            result=driver.call('frozen prompt','request-1')
            self.assertEqual(result['text'],'{"ok":true}')
            request=seen[0][0];self.assertEqual(request.full_url,'https://provider.test/v1/responses')
            body=json.loads(request.data);self.assertEqual(body['reasoning']['effort'],'high');self.assertFalse(body['store'])
            self.assertNotIn('SECRET_SENTINEL',''.join(p.read_text() for p in out.rglob('*') if p.is_file()))

    def test_incomplete_or_wrong_model_response_is_not_consumed(self):
        for fields in (dict(status='incomplete'),dict(model='other-model'),dict(output=[])):
            with tempfile.TemporaryDirectory() as d:
                driver=ResponsesDriver(self.config(d),Path(d)/'audit',transport=lambda *a,**k:self.response(**fields))
                with self.assertRaises(ValueError):driver.call('prompt','request-1')

    def test_http_error_is_sanitized_and_does_not_retry_a_billable_request(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def transport(*args,**kwargs):
                calls.append(1);raise HTTPError('https://provider.test',401,'SECRET_SENTINEL',{},None)
            driver=ResponsesDriver(self.config(d),Path(d)/'audit',transport=transport)
            with self.assertRaisesRegex(RuntimeError,'provider_http_401') as error:driver.call('prompt','request-1')
            self.assertNotIn('SECRET_SENTINEL',str(error.exception));self.assertEqual(len(calls),1)

    def test_validated_pipeline_request_is_consumed_and_tamper_stops_before_api(self):
        from .test_proposal_pipeline import PipelineTest
        from .test_contracts import fixture
        from task_proposer.api_driver import execute_request
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            p,r=PipelineTest().setup_pipeline(d)
            path=p.root/(r['request_id']+'.request.json')
            receipt=seal(p.root/'provider-fixture',{'fixture':True})
            with patch('task_proposer.api_driver.ResponsesDriver') as client:
                client.return_value.call.return_value={'text':json.dumps(fixture('02-coverage.json')),'receipt':receipt}
                result=execute_request(path,allow_examples=True)
                self.assertEqual(result['requests'][0]['stage'],'propose')
                self.assertEqual(client.return_value.call.call_count,1)
            Path(r['prompt']['path']).write_text('tampered prompt')
            with patch('task_proposer.api_driver.ResponsesDriver') as client:
                with self.assertRaises(ValueError):execute_request(path,allow_examples=True)
                client.assert_not_called()

    def test_calibration_request_restores_immutable_mode_before_api(self):
        from .test_proposal_pipeline import PipelineTest
        from .test_contracts import fixture
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.api_driver import execute_request
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            original,r=PipelineTest().setup_pipeline(d)
            payload=original._request(r['request_id'])[1]
            p=ProposalPipeline(original.root,original.model_config['path'],allow_examples=True,binding_mode='calibration')
            r=p.start(payload['snapshot'],payload['batch_id'])
            path=p.root/(r['request_id']+'.request.json')
            receipt=seal(p.root/'provider-fixture',{'fixture':True})
            with patch('task_proposer.api_driver.ResponsesDriver') as client:
                client.return_value.call.return_value={'text':json.dumps(fixture('02-coverage.json')),'receipt':receipt}
                result=execute_request(path,allow_examples=True)
            self.assertEqual(p._request(result['requests'][0]['request_id'])[1]['binding_mode'],'calibration')
            Path(r['input_ref']['path']).write_text('{}')
            with patch('task_proposer.api_driver.ResponsesDriver') as client:
                with self.assertRaises(ValueError):execute_request(path,allow_examples=True)
                client.assert_not_called()
