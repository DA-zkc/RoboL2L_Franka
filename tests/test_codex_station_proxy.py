import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from robol2l_deploy.cap.experiment_models import ModelProfiles, ModelConfigurationError
from robol2l_deploy.cap.official_agent import CodexPlanAgent

class PlanProxyTests(unittest.TestCase):
    def test_service_without_proxy_env_uses_station_port_only_for_child(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ, {}, clear=True):
            profiles = ModelProfiles(Path(t)/'settings.json')
            agent = CodexPlanAgent.__new__(CodexPlanAgent)
            self.assertNotIn('HTTPS_PROXY', profiles.with_station_proxy(agent).environment(t))
            Path(t,'openai-proxy-port').write_text('7897\n')
            env = profiles.with_station_proxy(agent).environment(t)
            self.assertEqual(env['HTTPS_PROXY'], 'http://127.0.0.1:7897')
            self.assertEqual(env['https_proxy'], env['HTTPS_PROXY'])
            self.assertNotIn('HTTPS_PROXY', os.environ)

    def test_invalid_port_never_falls_back_to_direct(self):
        with tempfile.TemporaryDirectory() as t:
            profiles = ModelProfiles(Path(t)/'settings.json')
            Path(t,'openai-proxy-port').write_text('65536')
            with self.assertRaisesRegex(ModelConfigurationError,'model_proxy_failed'):
                profiles.with_station_proxy(CodexPlanAgent.__new__(CodexPlanAgent))
