"""Only Mock devices: evidence boundaries and automatic non-actuating retries."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from unittest.mock import patch

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.common.contracts import RobotState
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.platforms.franka.motion_evidence import MotionEvidence
from robol2l_deploy.cap.experiment import ExperimentController


class EvidenceTests(unittest.TestCase):
    def state(self, q=0., dq=0., grip=1.):
        return dict(joint_positions={'primary':[q]*7}, joint_velocities={'primary':[dq]*7},
                    gripper_positions={'primary':grip})

    def test_stationary_with_zero_dispatches_and_multiple_samples(self):
        e=MotionEvidence(2);e.observe(self.state());e.observe(self.state(q=1e-7))
        self.assertTrue(e.report(2)['verified_no_motion'])
        self.assertFalse(e.report(3)['verified_no_motion'])

    def test_recorded_stationary_noise_does_not_require_reset(self):
        # Reproduce physical zero-dispatch summaries; these are offline fixtures.
        for delta, speed, grip_delta in [
            (1.0013580322265625e-5, .0020514572970569134, 6.05359673500061e-6),
            (7.152557373046875e-6, .0024736926425248384, 0.),
            (4.351139068603516e-6, .001120145432651043, 0.),
            (3.859400749206543e-6, .0020556175149977207, 0.),
            (3.814697265625e-6, .001453844946809113, 5.9604644775390625e-6),
        ]:
            e=MotionEvidence(0)
            e.observe(self.state(dq=speed))
            e.observe(self.state(q=delta,dq=-speed,grip=1.-grip_delta))
            self.assertTrue(e.report(0)['verified_no_motion'])
            self.assertFalse(e.report(1)['verified_no_motion'])

    def test_noise_allowance_does_not_mask_position_gripper_or_large_speed_changes(self):
        for changed in (self.state(q=1.1e-4,dq=.0015), self.state(grip=.9998,dq=.0015),
                        self.state(dq=.0031)):
            e=MotionEvidence(0);e.observe(self.state(dq=.0015));e.observe(changed)
            self.assertFalse(e.report(0)['verified_no_motion'])

    def test_joint_tolerance_boundary_and_dispatch_override(self):
        e=MotionEvidence(0);e.observe(self.state());e.observe(self.state(q=1e-4))
        self.assertTrue(e.report(0)['verified_no_motion'])
        self.assertFalse(e.report(1)['verified_no_motion'])
        e.observe(self.state(q=1.0001e-4))
        self.assertFalse(e.report(0)['verified_no_motion'])

    def test_return_to_same_position_does_not_erase_intermediate_motion(self):
        for changed in (self.state(q=.1), self.state(dq=.01), self.state(grip=.5)):
            e=MotionEvidence(0)
            for sample in (self.state(),changed,self.state()):e.observe(sample)
            self.assertFalse(e.report(0)['verified_no_motion'])

    def test_missing_nonfinite_and_incomplete_measurements_cannot_skip(self):
        for invalid in ({},self.state(q=float('nan')),self.state(grip=float('inf'))):
            e=MotionEvidence(0);e.observe(self.state());e.observe(invalid);e.observe(self.state())
            self.assertFalse(e.report(0)['verified_no_motion'])
        e=MotionEvidence(0);e.observe(self.state())
        self.assertFalse(e.report(0)['verified_no_motion'])

    def test_transient_runtime_read_error_invalidates_otherwise_stationary_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime=StationRuntime(MockAdapter(),Path(directory))
            try:
                with runtime.monitor_attempt_motion() as evidence:
                    runtime.get_robot_state()
                    with patch.object(runtime.adapter,'get_robot_state',side_effect=RuntimeError('missing sample')):
                        with self.assertRaises(RuntimeError):runtime.get_robot_state()
                    runtime.get_robot_state()
                    self.assertFalse(evidence.report(runtime.motion_dispatch_count)['verified_no_motion'])
            finally:runtime.close()


class LegacyNoSkipTests(unittest.TestCase):
    def test_legacy_zero_dispatch_still_counts_and_requires_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StationRuntime(MockAdapter(), Path(tmp))
            class Model:
                label = 'mock_legacy'
                def decide(self, messages):
                    return dict(kind='program', reason='legacy', source='result = get_robot_state()')
            c = ExperimentController(runtime, Model)
            try:
                c.start('legacy task', 'criterion', True); c.thread.join(5)
                c.state.pop('attempt_policy'); c.state.pop('record_schema'); c.save()
                c.confirm_reset(c.state['session_id'], True, expected_attempt=0)
                c.thread.join(10)
                self.assertFalse(c.busy())
                self.assertEqual(c.state['attempts'], 1)
                self.assertEqual(c.state['status'], 'waiting_reset')
                self.assertFalse(any(i.get('kind') == 'reset_skipped_no_motion' for i in c.state['interventions']))
            finally:
                c.stop.set()
                if c.thread: c.thread.join(5)
                runtime.close()


if __name__ == '__main__':
    unittest.main()
