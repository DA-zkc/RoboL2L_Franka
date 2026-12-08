"""Software-only model probe checks; all provider requests are mocked."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from robol2l_deploy.cap.experiment_models import ModelProfiles


class APIConnectivityTests(unittest.TestCase):
    def setUp(self):
        binary=patch('robol2l_deploy.cap.official_agent.executable',return_value='/fixture/cli')
        binary.start();self.addCleanup(binary.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'settings.json'
        self.profiles = ModelProfiles(self.path, lambda: {
            'base_url': 'https://example.test/v1', 'model': 'test-model',
            'api_key_env': 'TEST_PROBE_API_KEY'})
        self.profiles.save({'mode': 'api'})
        self.before = self.path.read_bytes()
        env = patch.dict(os.environ, {'TEST_PROBE_API_KEY': 'probe-secret'})
        env.start()
        self.addCleanup(env.stop)

    def cli(self, lines):
        # The installed transport is an official CLI. Intercept before process launch.
        return patch('robol2l_deploy.cap.official_agent.OfficialCodingAgent.run',
                     return_value='\n'.join(json.dumps(x) for x in lines))

    def test_openai_probe_uses_saved_model_without_persisting_credentials(self):
        lines=[{'type':'item.completed','item':{'type':'agent_message','text':'OK'}},{'type':'turn.completed'}]
        with self.cli(lines) as run:
            result=self.profiles.test_api({'profile_id':'openai'})
        self.assertTrue(result['ok'],result)
        cmd,prompt,workspace,environment,_=run.call_args.args
        self.assertIn('test-model',cmd)
        self.assertIn('ROBOL2L_AGENT_API_KEY',environment)
        self.assertEqual(run.call_args.kwargs['timeout_s'],30)
        self.assertNotIn('probe-secret',json.dumps(result))
        self.assertEqual(self.path.read_bytes(),self.before)

    def test_cli_transport_and_http_diagnostics_are_sanitized(self):
        from robol2l_deploy.cap.official_agent import failure_code
        for diagnostic,code in [('request timeout','model_request_timeout'),('connection error','model_connection_failed'),
                                ('HTTP 401','agent_auth_failed'),('HTTP 403','agent_auth_failed'),('HTTP 404','agent_endpoint_incompatible'),
                                ('HTTP 429','agent_rate_limited'),('HTTP 500','agent_request_failed')]:
            with self.subTest(diagnostic=diagnostic), self.cli([{'type':'turn.failed','error':{'message':diagnostic+' probe-secret'}}]):
                self.assertEqual(failure_code(diagnostic),code)
                result=self.profiles.test_api({'profile_id':'openai'})
                self.assertEqual(result['code'],code)
                self.assertNotIn('probe-secret',json.dumps(result))

    def test_station_proxy_only_for_official_origin_in_proxy_mode(self):
        self.path.with_name('openai-proxy-port').write_text('7897')
        self.assertFalse(hasattr(self.profiles.model(False),'station_proxy'))
        self.profiles.save({'profile':{'base_url':'https://api.openai.com/v1'}})
        model=self.profiles.model(False)
        self.assertEqual(model.environment(self.path.parent)['HTTPS_PROXY'],'http://127.0.0.1:7897')
        cfg=self.profiles.read()
        cfg['profiles'][cfg['profile_id']]['connection_mode']='direct'
        self.assertNotIn('HTTPS_PROXY',self.profiles._api_model(cfg).environment(self.path.parent))

    def test_missing_key_and_incomplete_cli_response_are_not_success(self):
        with patch.dict(os.environ, {'TEST_PROBE_API_KEY':''}):
            self.assertEqual(self.profiles.test_api({'profile_id':'openai'})['code'],'model_configuration_error_key_missing')
        with self.cli([]):
            self.assertEqual(self.profiles.test_api({'profile_id':'openai'})['code'],'agent_incomplete')

    def test_claude_probe_uses_saved_endpoint_and_messages_backend(self):
        self.profiles.save({'profile_id':'claude','profile':{'model':'claude-test'}})
        with patch.dict(os.environ,{'ANTHROPIC_API_KEY':'probe-secret'}),self.cli([{'type':'result','subtype':'success','result':'OK'}]) as run:
            result=self.profiles.test_api({'profile_id':'claude'})
            self.assertTrue(result['ok'],result)
            self.assertIn('claude-test',run.call_args.args[0])
            self.assertTrue(run.call_args.args[3]['ANTHROPIC_BASE_URL'].startswith('https://'))

if __name__ == '__main__': unittest.main()
