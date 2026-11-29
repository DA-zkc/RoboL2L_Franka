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

    def test_probe_uses_saved_model_and_protocol_without_writing_settings(self):
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.json.return_value = {'choices': [{'message': {'content': '{"ok":true}'}}]}
        with patch('requests.post', return_value=response) as post:
            result = self.profiles.test_api({'profile_id': 'openai'})
        self.assertTrue(result['ok'])
        self.assertEqual(post.call_args.args[0], 'https://example.test/v1/chat/completions')
        kw = post.call_args.kwargs
        self.assertEqual(kw['json']['model'], 'test-model')
        self.assertEqual(kw['timeout'], (5, 20))
        self.assertFalse(kw['allow_redirects'])
        self.assertEqual(len(kw['json']['messages']), 1)
        self.assertNotIn('probe-secret', json.dumps(result))
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_safe_transport_and_http_diagnostics(self):
        for exception, code in [
            (requests.Timeout, 'model_request_timeout'),
            (requests.exceptions.ProxyError, 'model_proxy_failed'),
            (requests.exceptions.SSLError, 'model_tls_failed'),
            (requests.ConnectionError, 'model_connection_failed')]:
            with self.subTest(code=code), patch('requests.post', side_effect=exception('probe-secret')):
                result = self.profiles.test_api({'profile_id': 'openai'})
                self.assertEqual(result['code'], code)
                self.assertNotIn('probe-secret', json.dumps(result))
        for status in (401, 403, 404, 429, 500):
            with self.subTest(status=status), patch('requests.post', return_value=Mock(
                    status_code=status, ok=False, is_redirect=False, text='probe-secret')):
                result = self.profiles.test_api({'profile_id': 'openai'})
                self.assertFalse(result['ok'])
                self.assertTrue(result['code'].endswith(str(status)))
                self.assertNotIn('probe-secret', json.dumps(result))

    def test_local_proxy_used_for_official_model_and_probe(self):
        port_file = self.path.with_name('openai-proxy-port')
        port_file.write_text('7897\n')
        self.assertIsNone(self.profiles.model(False).proxies)
        self.profiles.save({'profile': {'base_url': 'https://api.openai.com/v1'}})
        expected = {'https': 'http://127.0.0.1:7897'}
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.json.return_value = {'choices': [{'message': {'content': '{"ok":true}'}}]}
        with patch('requests.post', return_value=response) as post:
            self.assertTrue(self.profiles.test_api({'profile_id': 'openai'})['ok'])
            self.assertEqual(post.call_args.kwargs['proxies'], expected)
            self.profiles.model(False).decide([{'role': 'user', 'content': 'Test'}])
            self.assertEqual(post.call_args.kwargs['proxies'], expected)
        port_file.write_text('65536')
        with patch('requests.post') as post:
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'], 'model_proxy_failed')
            post.assert_not_called()

    def test_missing_key_and_invalid_response_are_not_success(self):
        with patch.dict(os.environ, {}, clear=True), patch('requests.post') as post:
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'],
                             'model_configuration_error_key_missing')
            post.assert_not_called()
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.json.return_value = {'choices': [{'message': {'content': 'not JSON'}}]}
        with patch('requests.post', return_value=response):
            self.assertEqual(self.profiles.test_api({'profile_id': 'openai'})['code'], 'invalid_model_json')

    def test_claude_uses_messages_protocol(self):
        self.profiles.save({'profile_id': 'claude', 'profile': {'model': 'claude-test'}})
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.json.return_value = {'content': [{'type': 'text', 'text': '{"ok":true}'}]}
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'probe-secret'}), patch('requests.post', return_value=response) as post:
            self.assertTrue(self.profiles.test_api({'profile_id': 'claude'})['ok'])
            self.assertTrue(post.call_args.args[0].endswith('/v1/messages'))


if __name__ == '__main__':
    unittest.main()
