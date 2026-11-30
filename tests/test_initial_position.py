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
        self.controller = ExperimentController(self.runtime, lambda:model, self.root/'experiments')
        return self.controller

    def wait(self):
        self.controller.thread.join(10)
        self.assertFalse(self.controller.busy())

    def test_fixed_reference_keeps_registered_gripper_target_after_first_observation(self):
        self.runtime.adapter.q[:] = .13
        self.runtime.capture_initial_position(True)
        self.runtime.adapter.gripper = .7
        controller = self.make_controller()
        controller.start('mock task', 'mock criterion', True)
        self.wait()
        controller.state['registration_initial'] = copy.deepcopy(controller.state['initial'])
        controller.state['initial']['observation']['robot_state']['gripper_positions']['primary'] = .699
        self.runtime.adapter.gripper = .2
        self.assertTrue(controller._return_robot())
        result = controller.state['history'][-1]['arm_return_result']
        self.assertEqual(result['gripper_return']['target_position'], .7)
        self.assertAlmostEqual(self.runtime.adapter.gripper, .7)
        np.testing.assert_allclose(self.runtime.adapter.q, [.13]*7)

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

    def test_first_and_next_task_return_to_shared_reference_only_after_authorization(self):
        self.runtime.adapter.q[:] = .13
        ref = self.runtime.capture_initial_position(True)['reference']
        controller = self.make_controller()
        for q in (.4, .6):
            self.runtime.adapter.q[:] = q
            controller.start('mock task', 'mock criterion', True)
            self.wait()
            self.assertEqual(controller.state['initial_position']['sha256'], ref['sha256'])
            self.assertEqual(controller.state['initial']['observation']['robot_state']['joint_positions']['primary'], [q]*7)
            before = self.runtime.adapter.executions
            with self.assertRaisesRegex(ValueError, 'explicit_return_confirmation_required'):
                controller.confirm_reset(controller.state['session_id'], True, expected_attempt=0)
            self.assertEqual(self.runtime.adapter.executions, before)
            with patch.object(controller, '_cycle') as cycle:
                controller.confirm_reset(controller.state['session_id'], True,
                                         expected_attempt=0, return_authorized=True)
                self.wait()
                cycle.assert_called_once()
            np.testing.assert_allclose(self.runtime.adapter.q, [.13]*7)
            self.assertEqual(controller.state['attempts'], 0)
            self.assertEqual(controller.state['history'][-1]['arm_return_result']['initial_position_sha256'], ref['sha256'])
            self.assertFalse(self.runtime.allow_motion)
            controller.end(controller.state['session_id'])

    def test_changed_or_corrupt_reference_cannot_silently_retarget_an_experiment(self):
        self.runtime.capture_initial_position(True)
        controller = self.make_controller()
        controller.start('mock task', 'mock criterion', True)
        self.wait()
        self.runtime.adapter.q[:] = .23
        self.runtime.capture_initial_position(True)  # Direct host call, simulating an external edit.
        with self.assertRaisesRegex(ValueError, 'experiment_initial_position_changed'):
            controller.confirm_reset(controller.state['session_id'], True, expected_attempt=0, return_authorized=True)
        self.assertEqual(self.runtime.adapter.executions, 0)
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
        from franka_player.server import Server, handler
        from franka_player.core import Console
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
