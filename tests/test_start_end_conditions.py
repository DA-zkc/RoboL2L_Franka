"""Exercise HTTP lifecycle and persisted records on a disposable MockAdapter only."""
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.experiment_models import ModelProfiles
from robol2l_deploy.cap.model import FeedbackFixture
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler


class ExperimentHTTPConditions(unittest.TestCase):
    def test_start_rechecks_desk_and_end_archives_same_run_when_desk_fails(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            'FRANKA_DESK_USERNAME': 'fixture', 'FRANKA_DESK_PASSWORD': 'fixture',
            'ROBOL2L_MANAGED_SESSION': 'fixture-runtime'
        }), patch.object(ModelProfiles, 'model', return_value=FeedbackFixture()), patch.object(FeedbackFixture, 'decide', return_value=dict(
            kind='assist', reason='Inspect the synthetic scene', assist_type='physical_intervention',
            assist_evidence='Synthetic fixture deliberately waits for manual intervention.')):
            root = Path(tmp)
            adapter = MockAdapter()
            adapter._desk_control = SimpleNamespace(desk=None)
            runtime = StationRuntime(adapter, root/'runtime', initial_position_path=root/'pose.json')
            runtime.capture_initial_position(True)
            console = Console(root/'console')
            server = Server(('127.0.0.1', 0), hardware_handler(handler(console), runtime))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def request(path, body=None, previous=''):
                conn = http.client.HTTPConnection(*server.server_address, timeout=4)
                try:
                    conn.request('GET' if body is None else 'POST', '/api/hardware/experiment/'+path,
                                 None if body is None else json.dumps(body),
                                 {'X-Console-Request': '1', 'X-Session-Id': 'fixture-runtime',
                                  'X-Runtime-Id': 'fixture-runtime', 'X-Experiment-Id': previous})
                    resp = conn.getresponse()
                    return resp.status, json.loads(resp.read())
                finally:
                    conn.close()

            form = dict(confirmed=True, goal='Mock observation', criteria='Receipt saved')
            previous = ''
            try:
                for condition in ('desk_fci_inactive', 'desk_execution_required', 'desk_brakes_locked',
                                  'desk_recovery_pending', 'desk_authentication_failed', 'desk_status_unavailable'):
                    with self.subTest(condition=condition):
                        before=adapter.executions
                        failed = condition in ('desk_authentication_failed', 'desk_status_unavailable')
                        unhealthy = dict(ok=False, error=condition) if failed else dict(ok=True, state={'start_blocker':condition})
                        with patch.object(adapter, 'desk_operation', return_value=unhealthy) as read:
                            status, detail = request('start', form, previous)
                            self.assertEqual((status,detail.get('error')), (409,condition))
                            read.assert_called_once_with('status', None)
                            self.assertEqual(request('state')[1].get('session_id') or '', previous)
                            self.assertEqual(adapter.executions,before)
                        with patch.object(adapter, 'desk_operation', return_value=dict(ok=True,state={'start_blocker':None})):
                            status, detail = request('start', form, previous)
                            self.assertEqual(status,202,detail)
                        deadline = time.monotonic()+5
                        while time.monotonic()<deadline:
                            _, state = request('state')
                            if state['status']=='waiting_operator' and not state['busy']: break
                            time.sleep(.02)
                        self.assertEqual(state['status'],'waiting_operator')
                        current = state['session_id']
                        self.assertNotEqual(current,previous)
                        dispatched=adapter.executions
                        self.assertEqual(state['reason'],'Inspect the synthetic scene')
                        with patch.object(adapter,'desk_operation',side_effect=AssertionError('end contacted Desk')):
                            if previous:
                                code,detail=request('end',dict(session_id=previous),previous)
                                self.assertEqual((code,detail.get('error')), (409,'experiment_session_changed'))
                                self.assertEqual(request('state')[1]['status'],'waiting_operator')
                            for _ in range(2):
                                code,detail=request('end',dict(session_id=current,expected_replay_id=None),current)
                                self.assertEqual((code,detail.get('status')), (200,'stopped'))
                        saved=json.loads((root/'runtime'/'experiments'/current/'experiment.json').read_text())
                        self.assertEqual(saved['status'],'stopped')
                        self.assertEqual(sum(i['kind']=='human_ended_experiment' for i in saved['interventions']),1)
                        self.assertEqual(adapter.executions,dispatched)
                        previous=current
            finally:
                server.shutdown();server.server_close();thread.join(2);runtime.close();console.shutdown()
