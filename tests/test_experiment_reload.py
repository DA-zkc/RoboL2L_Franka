"""Two actual HTTP server processes, mock adapter only, disposable archive."""
from pathlib import Path
import socket
import tempfile
import time
import unittest

from robol2l_deploy.launcher import HarnessLauncher


class ExperimentReloadTests(unittest.TestCase):
    def test_reload_preserves_archive_and_rejects_previous_session(self):
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            launcher = HarnessLauncher(folder, Path('config/reference/station.json'), runtime_port=port)
            base = f'http://127.0.0.1:{port}/api/hardware/'
            def get(route):
                reply = launcher.client.get(base + route, timeout=5)
                reply.raise_for_status()
                return reply.json()
            def post(route, body, runtime, status):
                reply = launcher.client.post(base + route, json=body, timeout=5,
                    headers={'X-Console-Request':'1', 'X-Session-Id':runtime, 'X-Runtime-Id':runtime})
                self.assertEqual(reply.status_code, status, reply.text)
                return reply.json()
            def settle():
                for _ in range(200):
                    row = get('experiment/state')
                    if not row['busy']: return row
                    time.sleep(.025)
                self.fail('mock experiment did not settle')
            body = dict(goal='mock only',criteria='test observation',confirmed=True)
            try:
                old = launcher.start('mock')['session']['session_id']
                post('experiment/settings', {'mode':'fixture'}, old, 200)
                first = post('experiment/start', body, old, 202)['session_id']
                settle()
                post('experiment/end', {'session_id':first}, old, 200)
                post('operator/call', dict(request_id='old-read', operation='get_robot_state',arguments={}), old, 202)
                for _ in range(200):
                    if not get('state')['capabilities']['busy']: break
                    time.sleep(.025)
                new = launcher.restart()['session']['session_id']
                self.assertNotEqual(old, new)
                self.assertEqual(get('experiment/state')['status'], 'idle')
                self.assertEqual(get('experiment/record?id='+first)['status'], 'stopped')
                self.assertNotIn('old-read', get('state')['jobs'])
                post('experiment/start', body, old, 409)
                self.assertEqual(get('experiment/state')['status'], 'idle')
                second = post('experiment/start', body, new, 202)['session_id']
                self.assertNotEqual(first, second)
                current = settle()
                self.assertEqual((current['attempts'],current['status']), (0,'waiting_reset'))
                self.assertNotIn('model_failure',current)
                post('experiment/end', {'session_id':second}, new, 200)
            finally:
                if launcher.process and launcher.process.poll() is None:
                    current = settle()
                    if current['status'] == 'waiting_reset':
                        post('experiment/end', {'session_id':current['session_id']},get('session')['session_id'],200)
                    launcher.stop()
