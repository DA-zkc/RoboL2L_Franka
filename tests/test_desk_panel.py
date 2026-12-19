"""Fake Desk only: explicit operator requests, fresh confirmations and retained control."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from robol2l_deploy.platforms.franka.adapters.desk import DeskControl
from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime


class FakeDesk:
    def __init__(self):
        self.has_control = True
        self.mode = 'Programming'
        self.fci = 'Inactive'
        self.recovery = {'type':'SafetyError','safetyErrors':['EmergencyStopError']}
        self.brakes = 'Locked'
        self.posts = []
        self.close = Mock()
        self.take_control = Mock(side_effect=lambda **_:setattr(self,'has_control',True))

    def send_api_request(self, path, method='GET'):
        assert method == 'GET'
        return copy.deepcopy({
            '/api/system/operating-mode': {'status':self.mode},
            '/api/fci': {'status':self.fci},
            '/api/safety/recovery': {'recovery':self.recovery},
            '/api/arm/joints': [{'joint':i,'brakeStatus':self.brakes} for i in range(1,8)]
        }[path])

    def send_control_api_request(self, path, content=None):
        self.posts.append((path,copy.deepcopy(content)))
        if path == '/api/safety/recovery:confirm':self.recovery = None
        elif path == '/api/system/operating-mode:change':self.mode = content['desiredOperatingMode']
        else:raise AssertionError(path)

    def enable_fci(self):
        self.posts.append(('/api/fci:activate',None));self.fci = 'Active'


class DeskPanelTests(unittest.TestCase):
    def setUp(self):
        self.owner = DeskControl('robot.test')
        self.desk = FakeDesk()
        self.env = patch.dict('os.environ',{'FRANKA_DESK_USERNAME':'fake','FRANKA_DESK_PASSWORD':'secret'})
        self.env.start();self.addCleanup(self.env.stop)
        self.connection = patch.object(self.owner,'connection',return_value=self.desk)
        self.connection.start();self.addCleanup(self.connection.stop)

    def snapshot(self):
        result=self.owner.operate('status')
        self.assertTrue(result['ok'])
        return result['state']

    def test_external_fci_change_updates_start_gate_without_any_control_action(self):
        self.desk.mode='Execution'; self.desk.brakes='Unlocked'; self.desk.recovery=None
        self.assertEqual(self.snapshot()['start_blocker'],'desk_fci_inactive')
        self.desk.fci='Active'
        self.assertIsNone(self.snapshot()['start_blocker'])
        self.assertFalse(self.desk.posts)
        self.desk.take_control.assert_not_called()

    def test_status_is_read_only_and_exposes_specific_recovery(self):
        state=self.snapshot()
        self.assertTrue(state['confirmable'])
        self.assertEqual(state['recovery'],self.desk.recovery)
        self.assertEqual(state['brake_state'],'Locked')
        self.assertFalse(self.desk.posts)
        self.desk.take_control.assert_not_called()

    def test_confirm_exact_snapshot_is_single_use_and_does_not_unlock_or_enable_fci(self):
        state=self.snapshot()
        result=self.owner.operate('confirm_recovery',state['recovery_view_id'])
        self.assertTrue(result['ok'])
        self.assertEqual(self.desk.posts,[('/api/safety/recovery:confirm',state['recovery'])])
        self.assertEqual(self.desk.brakes,'Locked');self.assertEqual(self.desk.fci,'Inactive')
        self.assertEqual(self.owner.operate('confirm_recovery',state['recovery_view_id'])['error'],'desk_recovery_view_expired')
        self.assertEqual(len(self.desk.posts),1)
        self.desk.close.assert_not_called()

    def test_changed_expired_or_unknown_snapshot_cannot_confirm(self):
        state=self.snapshot()
        self.desk.recovery={'type':'SafeInputUnacknowledged','safeInputs':['SafeInputX32']}
        self.assertEqual(self.owner.operate('confirm_recovery',state['recovery_view_id'])['error'],'desk_recovery_changed_refresh')
        state=self.snapshot()
        view=self.owner.recovery_view
        self.owner.recovery_view=(view[0],view[1]-61,view[2])
        self.assertEqual(self.owner.operate('confirm_recovery',state['recovery_view_id'])['error'],'desk_recovery_view_expired')
        self.assertEqual(self.owner.operate('confirm_recovery','fake')['error'],'desk_recovery_view_expired')
        self.assertFalse(self.desk.posts)

    def test_joint_recovery_and_self_test_cannot_be_confirmed_as_generic_errors(self):
        for kind in ('JointPositionError','JointLimitViolation','SafetyRuleViolation','GenericJointError','SelfTestsElapsed'):
            self.desk.recovery={'type':kind}
            state=self.snapshot()
            self.assertFalse(state['confirmable'])
            result=self.owner.operate('confirm_recovery',state['recovery_view_id'])
            self.assertEqual(result['error'],'desk_recovery_requires_special_procedure')
        self.assertFalse(self.desk.posts)

    def test_unchanged_recovery_after_accepted_request_is_not_success(self):
        state=self.snapshot()
        with patch.object(self.desk,'send_control_api_request') as post:
            result=self.owner.operate('confirm_recovery',state['recovery_view_id'])
        self.assertFalse(result['ok']);self.assertEqual(result['error'],'desk_recovery_still_required')
        post.assert_called_once()

    def test_rejection_retains_control_redacts_secrets_and_does_not_retry(self):
        state=self.snapshot()
        error=RuntimeError('private-secret');error.http_code=424
        error.message=json.dumps({'details':['EmergencyStopPressed','private-secret']})
        with patch.object(self.desk,'send_control_api_request',side_effect=error) as post:
            result=self.owner.operate('confirm_recovery',state['recovery_view_id'])
        self.assertEqual(result['error'],'desk_action_rejected')
        self.assertEqual(result['rejection_details'],['EmergencyStopPressed'])
        self.assertNotIn('private-secret',json.dumps(result))
        post.assert_called_once();self.desk.close.assert_not_called()

    def test_execution_enables_fci_after_verified_mode_and_programming_does_not(self):
        self.desk.recovery=None;self.desk.brakes='Unlocked'
        self.assertTrue(self.owner.operate('execution')['ok'])
        self.assertEqual(self.desk.mode,'Execution')
        self.assertEqual(self.desk.fci,'Active')
        self.assertEqual(self.desk.posts, [('/api/system/operating-mode:change',{'desiredOperatingMode':'Execution'}),
                                          ('/api/fci:activate',None)])
        self.desk.fci='Inactive'
        self.assertTrue(self.owner.operate('programming')['ok'])
        self.assertEqual(self.desk.mode,'Programming')
        self.assertEqual(self.desk.fci,'Inactive')
        self.desk.close.assert_not_called()
        self.desk.take_control.assert_not_called()

    def test_execution_failure_does_not_activate_fci(self):
        with patch.object(self.desk,'send_control_api_request',side_effect=RuntimeError('private')):
            result=self.owner.operate('execution')
        self.assertFalse(result['ok']);self.assertEqual(result['failed_stage'],'execution')
        self.assertNotIn('fci_result',result);self.assertEqual(self.desk.fci,'Inactive')
        self.assertFalse(self.desk.posts)

    def test_execution_partial_success_reports_fci_gate_and_never_unlocks_or_confirms(self):
        for recovery,brakes in ((self.desk.recovery,'Unlocked'),(None,'Locked')):
            self.desk.mode='Programming';self.desk.recovery=recovery;self.desk.brakes=brakes;self.desk.posts=[]
            result=self.owner.operate('execution')
            self.assertFalse(result['ok']);self.assertTrue(result['mode_result']['ok'])
            self.assertEqual(result['failed_stage'],'fci')
            self.assertEqual(result['error'],'desk_execution_not_ready')
            self.assertEqual(self.desk.posts,[('/api/system/operating-mode:change',{'desiredOperatingMode':'Execution'})])
            self.assertEqual(self.desk.fci,'Inactive')

    def test_execution_fci_requires_verified_active_result(self):
        self.desk.recovery=None;self.desk.brakes='Unlocked'
        from itertools import count
        clock = count(0, 6)
        with patch.object(self.desk,'enable_fci') as enable, patch('robol2l_deploy.platforms.franka.adapters.desk.time.monotonic', side_effect=lambda: next(clock)):
            result=self.owner.operate('execution')
        enable.assert_called_once()
        self.assertFalse(result['ok']);self.assertEqual(result['error'],'desk_fci_not_confirmed')
        self.assertTrue(result['mode_result']['ok']);self.assertFalse(result['fci_result']['ok'])

    def test_activation_waits_for_a_later_get_without_sending_another_activation(self):
        self.desk.mode = 'Execution'; self.desk.brakes = 'Unlocked'; self.desk.recovery = None
        with patch.object(self.desk, 'enable_fci') as activate, patch(
                'robol2l_deploy.platforms.franka.adapters.desk.time.sleep',
                side_effect=lambda _: setattr(self.desk, 'fci', 'Active')) as wait:
            receipt = self.owner.operate('enable_fci')
        activate.assert_called_once()
        wait.assert_called_once()
        self.assertTrue(receipt['ok']); self.assertEqual(receipt['verification_reads'], 2)
        self.assertEqual(receipt['fci'], 'Active')

    def test_desk_result_cannot_resurrect_old_data_channel_state(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = StationRuntime(MockAdapter(), directory)
            try:
                runtime.get_robot_state()
                with patch.object(runtime.adapter, 'get_robot_state', side_effect=RuntimeError('Net Exception')):
                    with self.assertRaises(RuntimeError): runtime.get_robot_state()
                self.assertIsNone(runtime.connection['robot_state'])
                self.assertTrue(runtime.desk_operation('programming', True)['ok'])
                self.assertEqual(runtime.connection['status'], 'awaiting_read')
                self.assertIsNone(runtime.connection['robot_state'])
                self.assertFalse(runtime.allow_motion)
                runtime.get_robot_state()
                self.assertEqual(runtime.connection['status'], 'state_read')
            finally: runtime.close()

    def test_fci_requires_execution_unlocked_and_no_recovery(self):
        self.assertFalse(self.owner.operate('enable_fci')['ok'])
        self.desk.mode='Execution';self.desk.recovery=None
        self.assertFalse(self.owner.operate('enable_fci')['ok'])
        self.assertFalse(self.desk.posts)
        self.desk.brakes='Unlocked'
        result=self.owner.operate('enable_fci')
        self.assertTrue(result['ok']);self.assertEqual(result['fci'],'Active')
        self.assertEqual(self.desk.posts,[('/api/fci:activate',None)])

    def test_enable_fci_never_requests_control_for_blocked_or_completed_action(self):
        self.desk.has_control=False
        for mode,brakes,recovery,fci,ok in [
            ('Programming','Unlocked',None,'Inactive',False),
            ('Execution','Locked',None,'Inactive',False),
            ('Execution','Unlocked',{'type':'SafetyError','safetyErrors':['EmergencyStopError']},'Inactive',False),
            ('Execution','Unlocked',None,'Active',True)]:
            with self.subTest(mode=mode,brakes=brakes,recovery=recovery,fci=fci):
                self.desk.mode,self.desk.brakes,self.desk.recovery,self.desk.fci=mode,brakes,recovery,fci
                result=self.owner.operate('enable_fci')
                self.assertEqual(result['ok'],ok)
                self.assertFalse(result['command_sent'])
                self.desk.take_control.assert_not_called()
                self.assertEqual(self.desk.posts,[])

    def test_fci_rechecks_after_desk_grant(self):
        for changed in ('mode','fci','brakes'):
            with self.subTest(changed=changed):
                self.desk.mode,self.desk.brakes,self.desk.recovery,self.desk.fci='Execution','Unlocked',None,'Inactive'
                self.desk.has_control=False
                def grant(**_):
                    self.desk.has_control=True
                    setattr(self.desk,changed,{'mode':'Programming','fci':'Active','brakes':'Locked'}[changed])
                self.desk.take_control=Mock(side_effect=grant)
                result=self.owner.operate('enable_fci')
                self.assertEqual(result['ok'],changed=='fci')
                self.desk.take_control.assert_called_once()
                self.assertEqual(self.desk.posts,[])

    def test_acquire_does_not_force_or_perform_other_actions(self):
        self.desk.has_control=False
        self.assertTrue(self.owner.operate('acquire')['ok'])
        self.desk.take_control.assert_called_once_with(wait_timeout=30,force=False)
        self.assertFalse(self.desk.posts)


class RuntimePanelTests(unittest.TestCase):
    def test_mock_control_button_tracks_acquisition_and_release(self):
        adapter=MockAdapter()
        for action, owned in [('status',False),('acquire',True),('status',True),('release',False)]:
            if action=='release': adapter.release_desk_control()
            else: adapter.desk_operation(action)
            state=adapter.desk_operation('status')['state']
            self.assertIs(state['has_control'],owned)
            self.assertEqual(state['control_status'],'this_session' if owned else 'unowned')

    def test_confirmation_exclusive_lease_and_disabled_motion_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime=StationRuntime(MockAdapter(),Path(directory))
            try:
                with patch.object(runtime.adapter,'desk_operation',wraps=runtime.adapter.desk_operation) as call:
                    for value in (False,1,None,'true'):
                        with self.assertRaises(ValueError):runtime.desk_operation('programming',value)
                    runtime.allow_motion=True
                    with self.assertRaises(ValueError):runtime.desk_operation('programming',True)
                    runtime.allow_motion=False
                    runtime._gate.acquire()
                    try:
                        with self.assertRaises(Exception):runtime.desk_operation('programming',True)
                    finally:runtime._gate.release()
                    call.assert_not_called()
                    runtime.faulted=True
                    self.assertTrue(runtime.desk_operation('programming',True)['ok'])
                    self.assertTrue(runtime.faulted);self.assertFalse(runtime.allow_motion)
                    self.assertEqual(runtime.adapter.executions,0)
                    text=(Path(directory)/'events.jsonl').read_text()
                    self.assertIn('human_desk_action_requested',text)
                    self.assertIn('human_desk_action_result',text)
            finally:runtime.close()

    def test_controller_recovery_does_not_acknowledge_user_stop(self):
        adapter=FR3Adapter.__new__(FR3Adapter);adapter.driver=Mock()
        for mode in ('user_stopped','move','guiding'):
            adapter.driver.read.return_value=dict(mode_name=mode,has_errors=True)
            self.assertFalse(adapter.desk_operation('controller_recover')['ok'])
        adapter.driver.recover.assert_not_called()
        adapter.driver.read.return_value=dict(mode_name='idle',has_errors=False)
        clean=adapter.desk_operation('controller_recover')
        self.assertTrue(clean['ok'])
        self.assertFalse(clean['command_sent'])
        adapter.driver.recover.assert_not_called()
        adapter.driver.read.side_effect=[dict(mode_name='reflex',has_errors=True),dict(mode_name='idle',has_errors=False)]
        self.assertTrue(adapter.desk_operation('controller_recover')['ok'])
        adapter.driver.recover.assert_called_once()
