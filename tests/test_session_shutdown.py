"""Shutdown regressions use fake Desk objects and a disposable subprocess only."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from robol2l_deploy.platforms.franka.adapters.desk import DeskControl
from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime


class FakeDesk:
    def __init__(self):
        self.is_open = True
        self.control_token_id = 'private-id'
        self.username = 'same-user'
        self.remote_id = self.control_token_id
        self.release_error = False
        self.lose_release_reply = False
        self.release_calls = 0
        self.close_calls = 0
    @property
    def has_control(self):
        return self.control_token_id is not None and self.remote_id == self.control_token_id
    def open(self, **kwargs):
        self.is_open = True
    def send_api_request(self, path, method):
        assert path == '/api/system/control-token' and method == 'GET'
        return dict(tokenId=self.remote_id, owner=self.username if self.remote_id else None)
    def release_control(self):
        self.release_calls += 1
        if self.release_error:
            raise TimeoutError('private-secret')
        self.remote_id = None
        if self.lose_release_reply:
            raise TimeoutError('private-secret')
        self.control_token_id = None
    def close(self):
        self.close_calls += 1
        self.is_open = False


class SessionShutdownTests(unittest.TestCase):
    def owner(self, desk):
        owner = DeskControl('robot.test')
        owner.desk, owner.credentials = desk, ('same-user', 'private-secret')
        return owner

    def test_failed_login_without_any_token_needs_no_network_cleanup(self):
        desk = FakeDesk()
        desk.is_open = False
        desk.control_token_id = None
        desk.open = Mock(side_effect=AssertionError('must not reconnect'))
        owner = self.owner(desk)
        self.assertTrue(owner.close()['ok'])
        self.assertIsNone(owner.desk)
        desk.open.assert_not_called()

    def test_failed_release_retains_owner_and_can_retry(self):
        desk = FakeDesk()
        owner = self.owner(desk)
        desk.release_error = True
        first = owner.close()
        self.assertFalse(first['ok'])
        self.assertIs(owner.desk, desk)
        self.assertIsNotNone(owner.credentials)
        self.assertEqual(desk.close_calls, 0)
        self.assertNotIn('private-', json.dumps(first))
        desk.release_error = False
        self.assertTrue(owner.close()['control_release_confirmed'])
        self.assertEqual(desk.release_calls, 2)
        self.assertIsNone(owner.desk)
        self.assertIsNone(owner.credentials)

    def test_lost_release_reply_is_verified_without_repeating_release(self):
        desk = FakeDesk()
        desk.lose_release_reply = True
        self.assertTrue(self.owner(desk).close()['ok'])
        self.assertEqual(desk.release_calls, 1)

    def test_another_same_name_owner_is_not_released(self):
        desk = FakeDesk()
        desk.remote_id = 'another-id'
        owner = self.owner(desk)
        status = owner.control_status(desk)
        self.assertEqual(status['control_status'], 'other_session')
        self.assertEqual(status['control_owner'], 'same-user')
        self.assertNotIn('another-id', json.dumps(status))
        self.assertTrue(owner.close()['ok'])
        self.assertEqual(desk.release_calls, 0)
        self.assertEqual(desk.remote_id, 'another-id')

    def test_malformed_remote_status_never_counts_as_release_confirmation(self):
        desk = FakeDesk()
        desk.send_api_request = Mock(return_value={'unexpected': True})
        owner = self.owner(desk)
        self.assertEqual(owner.control_status(desk)['control_status'], 'unknown')
        self.assertFalse(owner.close()['ok'])
        self.assertIs(owner.desk, desk)
        self.assertEqual(desk.release_calls, 0)

    def test_empty_remote_status_means_unowned(self):
        desk = FakeDesk()
        desk.remote_id = None
        desk.send_api_request = Mock(return_value={})
        owner = self.owner(desk)
        self.assertEqual(owner.control_status(desk)['control_status'], 'unowned')
        self.assertTrue(owner.close()['control_release_confirmed'])
        self.assertEqual(desk.release_calls, 0)

    def test_release_confirmation_accepts_empty_status_after_release(self):
        desk = FakeDesk()
        desk.send_api_request = Mock(side_effect=lambda *args, **kwargs:
            {'tokenId': desk.remote_id, 'owner': desk.username} if desk.remote_id else {})
        self.assertEqual(self.owner(desk).close()['ownership_after'], 'unowned')
        self.assertEqual(desk.release_calls, 1)

    def test_missing_remote_id_with_registered_owner_blocks_exit(self):
        desk = FakeDesk()
        owner = self.owner(desk)
        desk.send_api_request = Mock(return_value={'owner':desk.username})
        self.assertFalse(owner.close()['ok'])
        self.assertIs(owner.desk, desk)
        self.assertEqual((desk.release_calls, desk.close_calls), (0, 0))

    def test_lost_grant_response_blocks_exit_even_without_local_token(self):
        desk = FakeDesk()
        desk.control_token_id = None
        desk.take_control = Mock(side_effect=TimeoutError('no reply'))
        owner = self.owner(desk)
        with self.assertRaises(TimeoutError):
            owner.request_control(desk)
        self.assertFalse(owner.close()['ok'])
        self.assertEqual((desk.release_calls, desk.close_calls), (0, 0))
        desk.remote_id = None
        self.assertEqual(owner.close()['ownership_after'], 'unowned')
        desk.take_control.assert_called_once_with(wait_timeout=30, force=False)

    def test_fr3_cleanup_failure_is_not_ignored(self):
        adapter = FR3Adapter.__new__(FR3Adapter)
        adapter.release_desk_control = Mock(return_value={'ok':False})
        adapter.driver = Mock()
        adapter.cameras = {}
        adapter.sdk = Mock()
        with self.assertRaisesRegex(RuntimeError, 'desk_control_release_failed'):
            adapter.close()
        adapter.driver.close.assert_not_called()

    def test_runtime_does_not_report_closed_when_release_failed(self):
        with tempfile.TemporaryDirectory() as folder:
            adapter = MockAdapter()
            runtime = StationRuntime(adapter, folder, allow_motion=True)
            original = adapter.close
            adapter.close = Mock(side_effect=RuntimeError('cleanup failed'))
            with self.assertRaises(RuntimeError):
                runtime.close()
            self.assertFalse(runtime.closed)
            self.assertFalse(runtime.allow_motion)
            self.assertTrue(runtime.paused)
            adapter.close = original
            runtime.close()
            self.assertTrue(runtime.closed)

    def test_sigterm_runs_cleanup_before_process_exit(self):
        source = """
import sys, threading
from pathlib import Path
from robol2l_deploy.lifecycle import install_shutdown_handlers
folder = Path(sys.argv[1])
done = threading.Event()
class Server:
    def shutdown(self):
        (folder/'shutdown').write_text('done')
        done.set()
def cleanup():
    (folder/'released').write_text('confirmed')
restore = install_shutdown_handlers(Server(), cleanup)
(folder/'ready').write_text('ready')
done.wait(15)
restore()
"""
        with tempfile.TemporaryDirectory() as folder:
            child = subprocess.Popen([sys.executable, '-c', source, folder], env=dict(os.environ))
            try:
                deadline = time.monotonic()+5
                while not (Path(folder)/'ready').exists() and child.poll() is None and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertTrue((Path(folder)/'ready').exists())
                child.send_signal(signal.SIGTERM)
                self.assertEqual(child.wait(timeout=5), 0)
                self.assertEqual((Path(folder)/'released').read_text(), 'confirmed')
                self.assertEqual((Path(folder)/'shutdown').read_text(), 'done')
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()



class ShutdownHTTPTests(unittest.TestCase):
    def test_failed_disconnect_keeps_http_session_available_for_retry(self):
        import threading
        import requests
        from experiment_player.server import Server, handler
        from experiment_player.core import Console
        from robol2l_deploy.web import hardware_handler
        with tempfile.TemporaryDirectory() as folder:
            runtime = StationRuntime(MockAdapter(), Path(folder)/'runtime')
            console = Console(Path(folder)/'console')
            server = Server(('127.0.0.1', 0), hardware_handler(handler(console), runtime))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = requests.Session()
            client.trust_env = False
            url = f'http://127.0.0.1:{server.server_port}/api/hardware/'
            close = runtime.adapter.close
            try:
                runtime.adapter.close = Mock(side_effect=RuntimeError('desk_control_release_failed'))
                reply = client.post(url+'session/end', json={'confirmed':True},
                                    headers={'X-Console-Request':'1'}, timeout=3)
                self.assertEqual(reply.status_code, 409)
                self.assertEqual(reply.json()['error'], 'desk_control_release_failed')
                self.assertFalse(client.get(url+'session', timeout=3).json()['closed'])
                self.assertTrue(thread.is_alive())
                runtime.adapter.close = close
                reply = client.post(url+'session/end', json={'confirmed':True},
                                    headers={'X-Console-Request':'1'}, timeout=3)
                self.assertEqual(reply.status_code, 200)
                self.assertTrue(reply.json()['device_cleanup_confirmed'])
                thread.join(3)
                self.assertFalse(thread.is_alive())
            finally:
                runtime.adapter.close = close
                server.shutdown()
                server.server_close()
                thread.join(3)
                runtime.close()
                console.shutdown()
                client.close()

if __name__ == '__main__':
    unittest.main()
