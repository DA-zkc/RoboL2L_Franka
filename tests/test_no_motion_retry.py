"""Only Mock devices: evidence boundaries and automatic non-actuating retries."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from unittest.mock import patch

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.contracts import RobotState
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.motion_evidence import MotionEvidence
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


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.runtime=StationRuntime(MockAdapter(),Path(self.tmp.name))
        self.source='result = get_robot_state()'
        self.phases=[]
        self.review_hook=None
        class Model:
            label='mock_no_motion'
            def decide(_,messages):
                phase=json.loads(messages[-1]['content'][0]['text'])['experiment']['phase']
                self.phases.append(phase)
                if phase=='review' and self.review_hook:
                    verdict=self.review_hook()
                    if verdict:return verdict
                return dict(kind='program',reason='mock retry',source=self.source if phase=='generate' else 'result = "unused draft"')
        self.controller=ExperimentController(self.runtime,Model)

    def tearDown(self):
        self.controller.stop.set()
        if self.controller.busy():self.controller.thread.join(20)
        self.runtime.close();self.tmp.cleanup()

    def wait(self):
        self.controller.thread.join(25)
        self.assertFalse(self.controller.busy())
        return self.controller.snapshot()

    def start(self):
        self.controller.start('Mock task','Mock incomplete',True)
        self.wait()

    def confirm(self):
        self.controller.confirm_reset(self.controller.state['session_id'],True,expected_attempt=0)
        return self.wait()

    def test_stationary_attempts_retry_with_fresh_generation_and_stop_at_eight(self):
        self.start();state=self.confirm()
        self.assertEqual(state['status'],'exhausted')
        self.assertEqual(state['attempts'],8)
        self.assertEqual(self.phases,['generate','review']*8)
        self.assertEqual(self.runtime.adapter.executions,0)
        self.assertFalse(self.runtime.allow_motion)
        self.assertEqual(sum(i['kind']=='human_reset_confirmed' for i in state['interventions']),1)
        self.assertEqual(sum(i['kind']=='reset_skipped_no_motion' for i in state['interventions']),7)
        self.assertTrue(all(v['source']==self.source for v in state['versions']))
        self.assertEqual(len({v['before']['observation_id'] for v in state['versions']}),8)

    def test_stationary_velocity_noise_still_automatically_retries(self):
        adapter=self.runtime.adapter
        def noisy_state():
            return RobotState(adapter.q,np.full(adapter.dof,.0021),adapter.pose,adapter.gripper,
                              'base',embodiment=adapter.embodiment)
        with patch.object(adapter,'get_robot_state',side_effect=noisy_state):
            self.start();state=self.confirm()
        self.assertEqual(state['status'],'exhausted')
        self.assertEqual(state['attempts'],8)
        self.assertEqual(sum(i['kind']=='reset_skipped_no_motion' for i in state['interventions']),7)
        self.assertEqual(self.runtime.motion_dispatch_count,0)

    def test_ik_failure_before_dispatch_skips_reset_but_still_counts(self):
        self.source='result = plan_motion([0.0]*7)'
        self.start()
        with patch.object(self.runtime.adapter,'plan_motion',side_effect=ValueError('mock IK failure')):
            state=self.confirm()
        self.assertEqual(state['attempts'],8)
        self.assertEqual(state['status'],'exhausted')
        self.assertEqual(self.runtime.motion_dispatch_count,0)

    def test_gripper_dispatch_even_at_same_opening_requires_human_reset(self):
        self.source='result = open_gripper()'
        self.start();state=self.confirm()
        self.assertEqual(state['attempts'],1)
        self.assertEqual(state['status'],'waiting_reset')
        self.assertEqual(state['versions'][0]['motion_evidence']['reason'],'motion_dispatched')

    def test_arm_moving_out_and_back_requires_reset(self):
        self.source='p = plan_motion([0.01]*7)\nexecute_trajectory(p.trajectory)\np = plan_motion([0.0]*7)\nresult = execute_trajectory(p.trajectory)'
        self.start();state=self.confirm()
        self.assertEqual(self.runtime.adapter.q.tolist(),[0.]*7)
        self.assertEqual(state['status'],'waiting_reset')
        self.assertEqual(state['attempts'],1)
        self.assertEqual(state['versions'][0]['motion_evidence']['dispatches'],2)

    def test_pause_and_assist_override_no_motion(self):
        self.start()
        self.review_hook=lambda:self.controller.stop.set()
        state=self.confirm()
        self.assertEqual(state['status'],'paused');self.assertEqual(state['attempts'],1)

    def test_external_assistance_override_no_motion(self):
        self.review_hook=lambda:dict(kind='assist',reason='Mock blocked scene',assist_type='physical_intervention',
                                    assist_evidence='Observation shows mock object outside workspace')
        self.start();state=self.confirm()
        self.assertEqual(state['status'],'waiting_operator');self.assertEqual(state['attempts'],1)

    def test_state_changed_during_review_requires_reset(self):
        def move():self.runtime.adapter.q[:]=.01
        self.review_hook=move
        self.start();state=self.confirm()
        self.assertEqual(state['status'],'waiting_reset');self.assertEqual(state['attempts'],1)

    def test_state_changed_before_next_observation_cancels_automatic_retry(self):
        original=self.controller.observe
        def observe(name):
            if name=='before-1':self.runtime.adapter.gripper=.5
            return original(name)
        self.start()
        with patch.object(self.controller,'observe',side_effect=observe):
            state=self.confirm()
        self.assertEqual(state['status'],'waiting_reset')
        self.assertEqual(state['reason'],'state_changed_before_automatic_retry')
        self.assertEqual(state['attempts'],1)
        self.assertEqual(self.phases,['generate','review'])

    def test_unknown_measurements_and_controller_fault_never_retry(self):
        self.start()
        with patch.object(MotionEvidence,'observe',lambda e,s:setattr(e,'invalid',True)):
            state=self.confirm()
        self.assertEqual(state['status'],'waiting_reset');self.assertEqual(state['attempts'],1)

    def test_controller_fault_overrides_stationary_state(self):
        def fault(*args,**kwargs):
            self.runtime.faulted=True
            return dict(ok=False,error={'code':'outcome_unknown'},calls=[])
        self.start()
        with patch('robol2l_deploy.cap.experiment.ProgramExecutor.execute',side_effect=fault):
            state=self.confirm()
        self.assertEqual(state['status'],'waiting_operator');self.assertEqual(state['attempts'],1)
        self.assertEqual(self.phases,['generate'])

    def test_restart_never_runs_automatic_retry(self):
        self.start()
        self.controller.save('retrying',attempts=1)
        restored=ExperimentController(self.runtime,lambda:None)
        self.assertEqual(restored.state['status'],'interrupted')
        self.assertIsNone(restored.thread)
        self.assertEqual(self.runtime.adapter.executions,0)
