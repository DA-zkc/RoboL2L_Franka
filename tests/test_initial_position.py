"""Shared initial-position checks; all devices and motion are synthetic."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController


class InitialPositionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root/'station'/'initial-position.json'
        self.runtime = self.make_runtime('first')
        self.controller = None

    def make_runtime(self, name):
        return StationRuntime(MockAdapter(), self.root/name, initial_position_path=self.path)

    def tearDown(self):
        if self.controller and self.controller.busy():
            self.controller.stop.set()
            self.controller.thread.join(5)
        self.runtime.close()
        self.tmp.cleanup()

    def make_controller(self):
        model = Mock(label='synthetic_test', settings={})
        model.decide.return_value = dict(kind='finish', reason='done', task_outcome='unknown', outcome_evidence='')
        self.controller = ExperimentController(self.runtime, lambda:model, self.root/'experiments')
        return self.controller

    def wait(self):
        self.controller.thread.join(10)
        self.assertFalse(self.controller.busy())

    def test_standalone_reset_uses_fixed_reference_and_never_starts_an_experiment(self):
        import time
        from robol2l_deploy.operator import OperatorConsole
        from robol2l_deploy.platforms.franka.calibration_lock import calibration_or_return
        c=self.make_controller()
        operator=OperatorConsole(self.runtime, Mock(thread=None))
        ref=self.runtime.capture_initial_position(True)['reference']
        def reset(key, **kw):
            args=dict(confirmed=True,target_sha256=ref['sha256'],reset_speed_factor=.3)
            args.update(kw)
            c.idle_reset(operator,key,**args)
            for _ in range(500):
                job=self.runtime.jobs[key]
                if job['status'] not in ('accepted','running'):return job
                time.sleep(.01)
            self.fail('reset timed out')
        for kwargs in [dict(confirmed=False),dict(reset_speed_factor=True),dict(reset_speed_factor=0),dict(target_sha256='old')]:
            with self.assertRaises(ValueError):reset('reject',**kwargs)
        with calibration_or_return():
            self.assertIn('busy',reset('capture-busy')['error'])
        self.runtime.faulted=True
        self.assertEqual(reset('faulted')['status'],'failed')
        self.runtime.faulted=False
        self.assertEqual(self.runtime.adapter.executions,0)
        self.runtime.adapter.q[:]=.12
        self.runtime.adapter.gripper=.7
        receipt=reset('return')['result']
        self.assertTrue(receipt['ok'],receipt)
        self.assertEqual(receipt['initial_position_sha256'],ref['sha256'])
        self.assertEqual(receipt['reset_speed_factor'],.3)
        self.assertEqual(receipt['gripper_return']['actual_position'],ref['gripper_positions']['primary'])
        self.assertFalse(self.runtime.allow_motion)
        self.assertIsNone(c.state)
        self.assertFalse(list(c.directory.glob('*/experiment.json')))

    def test_next_position_can_freeze_measured_gripper_without_changing_station(self):
        self.runtime.adapter.gripper = .75
        self.runtime.capture_initial_position(True)
        before = self.path.read_bytes()
        self.runtime.adapter.gripper = .25
        controller = self.make_controller()
        ref = controller.capture_next_position(True, use_current_gripper=True)['reference']
        self.assertEqual(ref['gripper_positions'], {'primary': .25})
        self.assertEqual(ref['gripper_target_source'], 'current_measurement')
        self.assertEqual(controller._next_position_store().load(), ref)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_next_position_is_read_only_and_only_claimed_by_one_new_experiment(self):
        self.runtime.adapter.gripper = .7
        fixed = self.runtime.capture_initial_position(True)['reference']
        before = self.path.read_bytes()
        controller = self.make_controller()
        self.runtime.adapter.q[:] = .21
        self.runtime.adapter.gripper = .2
        queued = controller.capture_next_position(True)
        reference = queued['reference']
        self.assertFalse(queued['motion_sent'])
        self.assertEqual(self.runtime.adapter.executions, 0)
        self.assertEqual(reference['measured_gripper_positions']['primary'], .2)
        with self.assertRaisesRegex(ValueError, 'task_and_completion'):
            controller.start('', 'criterion', True)
        controller = self.make_controller()
        def check_prompt(context):
            caps = context['api']['capabilities']
            self.assertEqual(caps['home'], reference)
            self.assertEqual(caps['initial_position']['reference'], reference)
            self.assertEqual(context['experiment']['initial_position'], reference)
            self.assertEqual(self.runtime.describe()['home'], fixed)
        check_prompt(controller.preview(goal='new', criteria='new criterion')['context'])
        self.assertEqual(controller.snapshot()['next_experiment_initial_position']['reference'], reference)
        self.runtime.adapter.q[:] = .39
        controller.start('mock task', 'mock criterion', True)
        self.wait()
        self.assertEqual(controller.state['initial_position'], reference)
        request, context = controller.build_request(self.runtime.get_observation(), 'generate')
        check_prompt(json.loads(request[-1]['content'][0]['text']))
        np.testing.assert_allclose(self.runtime.adapter.q, [.21]*7)
        self.assertAlmostEqual(self.runtime.adapter.gripper, .7)
        self.assertFalse(controller.snapshot()['next_experiment_initial_position']['configured'])
        self.runtime.allow_motion = True
        self.runtime.adapter.q[:] = .44
        self.assertTrue(controller._executor().api.tools()['go_home']().ok)
        np.testing.assert_allclose(self.runtime.adapter.q, [.21]*7)
        self.assertTrue(self.runtime.go_home().ok)
        np.testing.assert_allclose(self.runtime.adapter.q, [0]*7)
        self.runtime.allow_motion = False
        controller.start('another mock task', 'mock criterion', True)
        self.wait()
        self.assertEqual(controller.state['initial_position'], fixed)
        self.assertEqual(before, self.path.read_bytes())

    def test_fixed_reference_freezes_saved_gripper_before_start(self):
        self.runtime.adapter.q[:] = .13
        self.runtime.adapter.gripper = .7
        self.runtime.capture_initial_position(True)
        self.runtime.adapter.gripper = .2
        controller = self.make_controller()
        controller.start('mock task', 'mock criterion', True)
        self.wait()
        self.assertEqual(controller.state['initial']['observation']['robot_state']['gripper_positions']['primary'], .7)
        self.assertAlmostEqual(self.runtime.adapter.gripper, .7)
        np.testing.assert_allclose(self.runtime.adapter.q, [.13]*7)

    def test_start_repairs_only_stale_read_before_claiming_one_time_reference(self):
        self.runtime.capture_initial_position(True)
        controller = self.make_controller()
        reference = controller.capture_next_position(True)['reference']
        read = self.runtime.adapter.get_robot_state
        driver = self.runtime.adapter.driver = Mock()
        with patch.object(self.runtime.adapter, 'get_robot_state', side_effect=RuntimeError('Net Exception')) as failed:
            with self.assertRaisesRegex(RuntimeError, 'Net Exception'):
                controller.start('mock', 'criterion', True)
            self.assertEqual(failed.call_count, 2)
            driver.close.assert_called_once()
            self.assertIsNone(controller.state)
            self.assertEqual(self.runtime.adapter.executions, 0)
            self.assertEqual(controller.snapshot()['next_experiment_initial_position']['reference'], reference)
        calls = []
        def stale_once():
            calls.append(True)
            if len(calls) == 1: raise RuntimeError('Net Exception')
            return read()
        with patch.object(self.runtime.adapter, 'get_robot_state', side_effect=stale_once):
            controller.start('mock', 'criterion', True)
            self.wait()
        self.assertEqual(driver.close.call_count, 2)
        self.assertEqual(controller.state['status'], 'completed')
        self.assertEqual(controller.state['initial_position'], reference)

    def test_start_read_leaves_interlocks_and_motion_untouched(self):
        driver = self.runtime.adapter.driver = Mock()
        for faulted, enabled, message in [(True, False, 'Net Exception'), (False, True, 'Net Exception'),
                                          (False, False, 'robot_not_idle')]:
            self.runtime.faulted, self.runtime.allow_motion = faulted, enabled
            with patch.object(self.runtime.adapter, 'get_robot_state', side_effect=RuntimeError(message)) as read:
                with self.assertRaisesRegex(RuntimeError, message): self.runtime.read_experiment_start_state()
                self.assertEqual(read.call_count, 2 if message == 'Net Exception' else 1)
                self.assertEqual((self.runtime.faulted,self.runtime.allow_motion),(faulted,enabled))
        self.assertEqual(driver.close.call_count,2)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_pending_never_captures_first_observation_and_blocks_new_task(self):
        self.runtime.get_robot_state()
        self.assertIsNone(self.runtime.home)
        self.assertFalse(self.path.exists())
        controller = self.make_controller()
        with self.assertRaisesRegex(ValueError, 'initial_position_not_configured'):
            controller.start('mock task', 'mock criterion', True)
        self.assertIsNone(controller.state)
        self.assertFalse(self.runtime.go_home().ok)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_capture_is_explicit_read_only_and_survives_a_new_runtime(self):
        with self.assertRaisesRegex(ValueError, 'confirmation_required'):
            self.runtime.capture_initial_position(False)
        self.runtime.adapter.q[:] = .12
        saved = self.runtime.capture_initial_position(True)['reference']
        self.assertEqual(self.runtime.adapter.executions, 0)
        self.assertFalse(self.runtime.allow_motion)
        other = self.make_runtime('second')
        try:
            other.adapter.q[:] = .48
            other.get_robot_state()
            self.assertEqual(other.home['sha256'], saved['sha256'])
            self.assertEqual(other.home['joint_positions']['primary'], [.12]*7)
            self.assertEqual(other.adapter.executions, 0)
        finally:
            other.close()

    def test_first_and_next_task_return_before_initial_capture(self):
        self.runtime.adapter.q[:] = .13
        ref = self.runtime.capture_initial_position(True)['reference']
        controller = self.make_controller()
        for q in (.4, .6):
            self.runtime.adapter.q[:] = q
            controller.start('mock task', 'mock criterion', True)
            self.wait()
            self.assertEqual(controller.state['initial_position']['sha256'], ref['sha256'])
            np.testing.assert_allclose(controller.state['initial']['observation']['robot_state']['joint_positions']['primary'], [.13]*7)
            self.assertEqual(controller.state['status'], 'completed')
            self.assertFalse(self.runtime.allow_motion)

    def test_new_fixed_record_does_not_retarget_frozen_experiment(self):
        self.runtime.capture_initial_position(True)
        controller = self.make_controller()
        controller.start('mock task', 'mock criterion', True)
        self.wait()
        self.runtime.adapter.q[:] = .23
        self.runtime.capture_initial_position(True)
        controller.check_session(controller.state['session_id'])
        self.assertEqual(controller.state['initial_position']['joint_positions']['primary'], [0]*7)
        data = json.loads(self.path.read_text())
        data['joint_positions']['primary'][0] = 123
        self.path.write_text(json.dumps(data))
        self.assertFalse(self.runtime.initial_position_status()['configured'])
        with self.assertRaisesRegex(ValueError, 'invalid_or_station_changed'):
            self.runtime.fixed_initial_position()

    def test_home_uses_fixed_joints_and_rejects_external_retargeting(self):
        self.runtime.adapter.q[:] = .1
        self.runtime.capture_initial_position(True)
        self.runtime.adapter.q[:] = .5
        self.runtime.allow_motion = True
        result = self.runtime.go_home()
        self.assertTrue(result.ok)
        np.testing.assert_allclose(self.runtime.adapter.q, [.1]*7)
        self.runtime.allow_motion = False
        self.runtime.adapter.q[:] = .3
        self.runtime.initial_position_store.save(self.runtime.adapter.get_robot_state())
        before = self.runtime.adapter.executions
        with self.assertRaisesRegex(ValueError, 'initial_position_changed_outside_capture'):
            self.runtime.go_home()
        self.assertEqual(self.runtime.adapter.executions, before)

    def test_resave_preserves_previous_evidence_and_faults_prevent_capture(self):
        self.runtime.capture_initial_position(True)
        before = self.path.read_bytes()
        self.runtime.adapter.q[:] = .2
        self.runtime.capture_initial_position(True)
        self.assertIn(before, [p.read_bytes() for p in (self.path.parent/'initial-position-history').glob('*.json')])
        self.runtime.faulted = True
        with self.assertRaisesRegex(ValueError, 'idle_read_only'):
            self.runtime.capture_initial_position(True)
        self.assertEqual(self.runtime.adapter.executions, 0)



class InitialPositionHTTPTests(unittest.TestCase):
    def test_capture_is_blocked_during_active_experiment(self):
        import threading
        import requests
        from experiment_player.server import Server, handler
        from experiment_player.core import Console
        from robol2l_deploy.web import hardware_handler
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root/'fixed.json'
            runtime = StationRuntime(MockAdapter(), root/'runtime', initial_position_path=path)
            console = Console(root/'console')
            server = Server(('127.0.0.1',0), hardware_handler(handler(console),runtime))
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            client = requests.Session()
            client.trust_env = False
            url = f'http://127.0.0.1:{server.server_port}/api/hardware/'
            try:
                with patch.object(ExperimentController, 'active', return_value=True):
                    response=client.post(url+'initial-position/capture',json={'confirmed':True},
                                         headers={'X-Console-Request':'1'},timeout=3)
                    self.assertEqual(response.status_code,409)
                    self.assertEqual(response.json()['error'],'end_experiment_before_setting_initial_position')
                self.assertFalse(path.exists())
                response=client.post(url+'initial-position/capture',json={'confirmed':True},
                                     headers={'X-Console-Request':'1'},timeout=3)
                self.assertEqual(response.status_code,200)
                self.assertTrue(response.json()['configured'])
                fixed = path.read_bytes()
                capture = lambda: client.post(url+'experiment/capture-next-position', json={'confirmed':True},
                                              headers={'X-Console-Request':'1'}, timeout=3)
                response = capture()
                self.assertEqual(response.status_code, 200)
                receipt = response.json()
                self.assertIs(receipt['motion_sent'], False)
                queued = receipt['reference']
                self.assertEqual(queued['scope'], 'next_experiment')
                with patch.object(ExperimentController, 'active', return_value=True):
                    self.assertEqual(capture().status_code, 409)
                status = client.get(url+'experiment/state', timeout=3).json()
                self.assertEqual(status['next_experiment_initial_position']['reference'], queued)
                self.assertEqual(path.read_bytes(), fixed)
                self.assertEqual(runtime.adapter.executions,0)
                self.assertFalse(runtime.allow_motion)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(3)
                runtime.close()
                console.shutdown()
                client.close()

if __name__ == '__main__':
    unittest.main()
