"""Desk brake tests use only fake HTTP/library sessions; never connect to hardware."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, PropertyMock, patch
import franky
from robol2l_deploy.platforms.franka.adapters.desk import unlock_joints, DeskControl
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime


class DeskUnlockTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict('os.environ', {'FRANKA_DESK_USERNAME':'test-user',
                                            'FRANKA_DESK_PASSWORD':'test-secret'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.desk = Mock(is_open=False, has_control=False)
        self.desk.control_token_id = 'fake-token-id'
        self.desk.username = 'test-user'
        self.desk.send_api_request.side_effect = lambda *a, **k: {
            'tokenId': 'fake-token-id' if self.desk.has_control else None,
            'owner': 'test-user' if self.desk.has_control else None}
        self.desk.release_control.side_effect = lambda: setattr(self.desk, 'has_control', False)
        self.desk.open.side_effect = lambda **_: setattr(self.desk, 'is_open', True)
        self.desk.take_control.side_effect = lambda **_: setattr(self.desk, 'has_control', True)
        self.desk.close.side_effect = lambda: setattr(self.desk, 'is_open', False)
        self.factory = patch('franky.Desk', return_value=self.desk)
        self.constructor = self.factory.start(); self.addCleanup(self.factory.stop)

    def states(self, values):
        type(self.desk).brake_state = PropertyMock(side_effect=values)

    def test_unlock_requires_measured_unlocked_status(self):
        self.states([franky.BrakeState.LOCKED, franky.BrakeState.LOCKED, franky.BrakeState.UNLOCKED])
        with patch('robol2l_deploy.platforms.franka.adapters.desk.time.sleep'):
            result = unlock_joints('robot.test')
        self.assertTrue(result['ok']); self.assertTrue(result['physical_evidence'])
        self.assertEqual(result['brake_state'], 'Unlocked')
        self.constructor.assert_called_once_with('robot.test','test-user','test-secret',token_storage=False)
        self.desk.take_control.assert_called_once_with(wait_timeout=30, force=False)
        self.desk.unlock_brakes.assert_called_once_with()
        self.desk.close.assert_called_once_with()
        self.desk.enable_fci.assert_not_called(); self.desk.lock_brakes.assert_not_called()
        self.assertNotIn('test-secret', json.dumps(result))

    def test_already_unlocked_does_not_take_control_or_send_command(self):
        self.states([franky.BrakeState.UNLOCKED])
        result = unlock_joints('robot.test')
        self.assertTrue(result['ok']); self.assertTrue(result['already_unlocked'])
        self.desk.take_control.assert_not_called(); self.desk.unlock_brakes.assert_not_called()

    def test_successful_request_but_locked_state_is_not_success(self):
        self.states([franky.BrakeState.LOCKED, franky.BrakeState.LOCKED])
        with patch('robol2l_deploy.platforms.franka.adapters.desk.time.monotonic', side_effect=[0,11]):
            result = unlock_joints('robot.test')
        self.assertFalse(result['ok']); self.assertEqual(result['error'], 'desk_unlock_not_confirmed')
        self.assertFalse(result['physical_evidence'])

    def test_unknown_outcome_is_not_retried_or_reported_as_success(self):
        self.states([franky.BrakeState.LOCKED])
        self.desk.unlock_brakes.side_effect = TimeoutError('test-secret')
        result = unlock_joints('robot.test')
        self.assertFalse(result['ok']); self.assertEqual(result['error'], 'desk_unlock_outcome_unknown')
        self.desk.unlock_brakes.assert_called_once_with()
        self.assertNotIn('test-secret', json.dumps(result))

    def test_missing_credentials_and_control_denial_never_send_unlock(self):
        with patch.dict('os.environ', {'FRANKA_DESK_PASSWORD':''}):
            self.assertEqual(unlock_joints('robot.test')['error'], 'desk_credentials_missing')
        self.constructor.assert_not_called()
        self.states([franky.BrakeState.LOCKED])
        self.desk.take_control.side_effect = franky.TakeControlTimeoutError('test-secret')
        result = unlock_joints('robot.test')
        self.assertEqual(result['error'], 'desk_control_unavailable')
        self.desk.unlock_brakes.assert_not_called()

    def test_authentication_failure_and_cleanup_failure_are_redacted(self):
        error = RuntimeError('test-secret'); error.http_code = 401
        self.desk.open.side_effect = error
        self.assertEqual(unlock_joints('robot.test')['error'], 'desk_authentication_failed')
        self.desk.open.side_effect = lambda **_: setattr(self.desk, 'is_open', True)
        self.states([franky.BrakeState.UNLOCKED])
        self.desk.close.side_effect = RuntimeError('test-secret')
        result = unlock_joints('robot.test')
        self.assertTrue(result['ok'])
        self.assertEqual(result['cleanup_warning'], 'desk_control_release_failed')
        self.assertNotIn('test-secret', json.dumps(result))

    def test_persistent_session_reuses_control_until_explicit_release(self):
        self.states([franky.BrakeState.LOCKED, franky.BrakeState.UNLOCKED,
                     franky.BrakeState.LOCKED, franky.BrakeState.UNLOCKED])
        owner = DeskControl('robot.test')
        first=owner.unlock(); second=owner.unlock()
        self.assertTrue(first['ok']); self.assertTrue(second['control_retained'])
        self.constructor.assert_called_once()
        self.desk.open.assert_called_once_with(timeout=35)
        self.desk.take_control.assert_called_once_with(wait_timeout=30, force=False)
        self.assertEqual(self.desk.unlock_brakes.call_count,2)
        self.desk.close.assert_not_called()
        self.assertTrue(owner.close()['ok'])
        self.desk.close.assert_called_once()
        self.assertIsNone(owner.credentials)
        self.assertIsNone(owner.desk)

    def test_lost_control_requires_new_grant_and_never_forces_takeover(self):
        self.states([franky.BrakeState.LOCKED, franky.BrakeState.UNLOCKED, franky.BrakeState.LOCKED])
        owner = DeskControl('robot.test')
        self.assertTrue(owner.unlock()['ok'])
        self.desk.has_control = False
        self.desk.take_control.side_effect = franky.TakeControlTimeoutError('private-token')
        result = owner.unlock()
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'desk_control_unavailable')
        self.assertEqual(self.desk.unlock_brakes.call_count,1)
        self.assertNotIn('private-token', json.dumps(result))
        for call in self.desk.take_control.call_args_list:
            self.assertFalse(call.kwargs['force'])
        self.assertIs(owner.desk, self.desk)

    def test_credential_change_releases_previous_session_before_new_one(self):
        self.states([franky.BrakeState.LOCKED, franky.BrakeState.UNLOCKED,
                     franky.BrakeState.UNLOCKED])
        owner = DeskControl('robot.test')
        owner.unlock()
        with patch.dict('os.environ', {'FRANKA_DESK_PASSWORD':'new-test-secret'}):
            result=owner.unlock()
        self.assertTrue(result['ok'])
        self.desk.close.assert_called_once()
        self.assertEqual(self.constructor.call_count,2)
        self.assertNotIn('new-test-secret', json.dumps(result))

    def test_runtime_requires_confirmation_and_exclusive_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = MockAdapter(); runtime = StationRuntime(adapter, Path(directory))
            try:
                runtime.faulted = True
                with patch.object(adapter, 'unlock_joints', wraps=adapter.unlock_joints) as call:
                    for value in (False, None, 1, 'true'):
                        with self.assertRaises(ValueError): runtime.unlock(value)
                    call.assert_not_called()
                    runtime._gate.acquire()
                    try:
                        with self.assertRaises(Exception): runtime.unlock(True)
                    finally: runtime._gate.release()
                    call.assert_not_called()
                    receipt = runtime.unlock(True)
                self.assertTrue(receipt['synthetic']); self.assertFalse(receipt['physical_evidence'])
                self.assertTrue(runtime.faulted); self.assertFalse(runtime.allow_motion)
                self.assertEqual(adapter.executions, 0)
            finally: runtime.close()

    def test_programming_is_verified_and_control_retained_without_unlock_or_recovery(self):
        type(self.desk).operating_mode = PropertyMock(side_effect=[
            franky.OperatingMode.EXECUTION, franky.OperatingMode.PROGRAMMING])
        result = DeskControl('robot.test').programming()
        self.assertTrue(result['ok'])
        self.assertEqual(result['operating_mode'], 'Programming')
        self.desk.set_mode_programming.assert_called_once_with()
        self.desk.take_control.assert_called_once_with(wait_timeout=30, force=False)
        self.desk.close.assert_not_called()
        for method in ('unlock_brakes', 'recover', 'enable_fci', 'set_mode_execution'):
            getattr(self.desk, method).assert_not_called()

    def test_current_desk_api_uses_documented_programming_request(self):
        # Current franky.Desk lacks the convenience method, unlike DeskWebSession.
        del self.desk.set_mode_programming
        self.desk.send_api_request.side_effect = [{'status':'Undefined'}, {'status':'Programming'}]
        result = DeskControl('robot.test').programming()
        self.assertTrue(result['ok'])
        self.desk.send_control_api_request.assert_called_once_with(
            '/api/system/operating-mode:change', content={'desiredOperatingMode':'Programming'})
        for call in self.desk.send_api_request.call_args_list:
            self.assertEqual(call.args, ('/api/system/operating-mode',))
            self.assertEqual(call.kwargs, {'method':'GET'})
        self.desk.unlock_brakes.assert_not_called()
        self.desk.recover.assert_not_called()

    def test_programming_request_success_without_verified_mode_is_not_success(self):
        type(self.desk).operating_mode = PropertyMock(return_value=franky.OperatingMode.EXECUTION)
        with patch('robol2l_deploy.platforms.franka.adapters.desk.time.monotonic', side_effect=[0,6]):
            result = DeskControl('robot.test').programming()
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'desk_programming_not_confirmed')
        self.desk.close.assert_not_called()

    def test_programming_denial_and_timeout_never_retry_or_leak_secrets(self):
        for code, expected in ((424, 'desk_programming_rejected'), (None, 'desk_programming_outcome_unknown')):
            with self.subTest(code=code):
                self.desk.reset_mock()
                type(self.desk).operating_mode = PropertyMock(return_value=franky.OperatingMode.EXECUTION)
                error = RuntimeError('test-secret'); error.http_code = code
                self.desk.set_mode_programming.side_effect = error
                result = DeskControl('robot.test').programming()
                self.assertFalse(result['ok']); self.assertEqual(result['error'], expected)
                self.desk.set_mode_programming.assert_called_once_with()
                self.desk.unlock_brakes.assert_not_called(); self.desk.recover.assert_not_called()
                self.assertNotIn('test-secret', json.dumps(result))
                self.desk.close.assert_not_called()

    def test_already_programming_does_not_request_control_or_change_mode(self):
        type(self.desk).operating_mode = PropertyMock(return_value=franky.OperatingMode.PROGRAMMING)
        result = DeskControl('robot.test').programming()
        self.assertTrue(result['ok']); self.assertTrue(result['already_programming'])
        self.desk.take_control.assert_not_called(); self.desk.set_mode_programming.assert_not_called()


class FaultHandlingTests(unittest.TestCase):
    def test_fault_classification_is_read_only_in_every_native_mode(self):
        from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
        adapter = FR3Adapter.__new__(FR3Adapter)
        adapter.driver = Mock()
        adapter._desk_control = Mock()
        for mode, expected in [('reflex', 'controller_fault'), ('user_stopped', 'user_safety_stop'),
                               ('idle', 'unknown'), ('other', 'unknown'), ('move', 'unknown')]:
            with self.subTest(mode=mode):
                adapter._desk_control.reset_mock()
                adapter.driver.read.return_value = dict(mode_name=mode, has_errors=True, timestamp_s=123)
                result = adapter.handle_execution_fault()
                self.assertEqual(result['kind'], expected)
                self.assertEqual(adapter._desk_control.mock_calls, [])
                if mode == 'reflex': self.assertIs(result['mode_change_requested'], False)
                adapter._desk_control.unlock.assert_not_called()
                adapter.driver.recover.assert_not_called()

    def test_runtime_failure_handler_preserves_latch_and_does_not_replay_on_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = MockAdapter(); runtime = StationRuntime(adapter, Path(directory))
            adapter.handle_execution_fault = Mock(return_value=dict(kind='user_safety_stop'))
            try:
                with self.assertRaises(ValueError): runtime.handle_execution_fault()
                runtime.faulted = True
                runtime.allow_motion = True
                with self.assertRaises(ValueError): runtime.handle_execution_fault()
                runtime.allow_motion = False
                result = runtime.handle_execution_fault()
                self.assertEqual(result['kind'], 'user_safety_stop')
                self.assertTrue(runtime.faulted); self.assertFalse(runtime.allow_motion)
                self.assertEqual(adapter.executions, 0)
                adapter.handle_execution_fault.assert_called_once_with()
                restored = StationRuntime(MockAdapter(), Path(directory))
                restored.close()
                adapter.handle_execution_fault.assert_called_once_with()
            finally: runtime.close()

    def test_unreadable_status_stays_unknown_and_redacts_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = MockAdapter(); runtime = StationRuntime(adapter, Path(directory))
            adapter.handle_execution_fault = Mock(side_effect=RuntimeError('private-secret'))
            try:
                runtime.faulted = True
                result = runtime.handle_execution_fault()
                self.assertEqual(result['kind'], 'unknown')
                self.assertTrue(runtime.faulted)
                self.assertNotIn('private-secret', (Path(directory)/'events.jsonl').read_text())
            finally: runtime.close()
