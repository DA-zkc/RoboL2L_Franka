"""Software-only coverage for measured attempts and experiment evidence."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.operator import OperatorConsole
from robol2l_deploy.runtime import StationRuntime, public
from robol2l_deploy.cap.attempt_motion import AttemptMotion
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.request_evidence import record_model_call
from robol2l_deploy.cap.storage import write_json


def code(source='result = get_robot_state()'):
    return dict(kind='program', source=source, reason='software test', pre_a='test cause', pre_b='test prediction')


def finish(outcome='success'):
    return dict(kind='finish', reason='test done', task_outcome=outcome,
                outcome_evidence='synthetic evidence', post='test review')


class Model:
    label = 'synthetic-test'
    settings = {}
    def __init__(self, values):
        self.values = iter(values)
        self.requests = []

    def decide(self, messages):
        self.requests.append(copy.deepcopy(messages))
        value = next(self.values)
        if isinstance(value, Exception): raise value
        return value


class MeasuredExperiments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.runtime = StationRuntime(MockAdapter(), self.root / 'runtime')
        self.model = Model([])
        self.c = ExperimentController(self.runtime, lambda: self.model, self.root / 'experiments')

    def tearDown(self):
        self.c.stop.set()
        if self.c.thread: self.c.thread.join(5)
        self.runtime.close()
        self.tmp.cleanup()

    def wait(self):
        self.c.thread.join(10)
        self.assertFalse(self.c.busy())
        return self.c.snapshot()

    def start(self, values):
        self.model = Model(values)
        self.c.start('test task', 'test criterion', True)
        self.wait()
        self.c.confirm_reset(self.c.state['session_id'], True, expected_attempt=0, return_authorized=True)
        return self.wait()

    def test_repair_keeps_version_observation_and_every_program(self):
        state = self.start([code('result = missing_name'), code('result = set_gripper(0.4)'), finish()])
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        programs = state['versions'][0]['programs']
        self.assertEqual([p['program_id'] for p in programs], ['c001', 'c002'])
        self.assertEqual([p['counted'] for p in programs], [False, True])
        self.assertEqual(programs[0]['before'], programs[1]['before'])
        for p in programs:
            self.assertEqual((self.c.folder / p['source_file']).read_text(), p['source'])
            self.assertTrue((self.c.folder / p['result_file']).is_file())
        context = json.loads(self.model.requests[1][-1]['content'][0]['text'])
        self.assertTrue(context['experiment']['same_scene_retry']['observation_reused'])
        self.assertEqual(len(list(self.c.folder.glob('before-*.json'))), 1)
        self.assertFalse(any(i.get('kind') == 'reset_skipped_no_motion' for i in state['interventions']))
        self.assertEqual(len(list((self.c.folder/'model-requests').glob('*.json'))), 3)

    def test_small_movements_accumulate_across_programs(self):
        def move(x): return code(f'result = execute_trajectory(plan_motion([0,0,0,{x},0,0,0]).trajectory)')
        state = self.start([move(.011), move(0), finish()])
        self.assertEqual(state['attempts'], 1)
        ps = state['versions'][0]['programs']
        self.assertFalse(ps[0]['counted'])
        self.assertTrue(ps[1]['counted'])
        self.assertAlmostEqual(ps[1]['motion']['max_joint_travel_rad'], .022)

    def test_frozen_review_manual_controls_preserve_evidence_and_drain_before_verdict(self):
        reviewing, verdict, returning, restored = (threading.Event() for _ in range(4))
        self.model = Model([code('result = set_gripper(0.3)'), code()])
        decide = self.model.decide
        def held(messages):
            if self.model.requests:
                reviewing.set()
                if not verdict.wait(10): raise RuntimeError('fixture did not release review')
            return decide(messages)
        def job(key):
            for _ in range(500):
                j = self.runtime.jobs[key]
                if j['status'] not in ('accepted','running'): return j
                time.sleep(.01)
            self.fail('missing manual action receipt')
        self.model.decide = held
        try:
            self.c.start('fixture', 'criterion', True)
            self.wait()
            sid = self.c.state['session_id']
            self.c.confirm_reset(sid, True, expected_attempt=0, return_authorized=True)
            self.assertTrue(reviewing.wait(5))
            token = self.c.snapshot()['review_token']
            self.assertTrue(token)
            after = copy.deepcopy(self.c.state['versions'][0]['after'])
            operator = OperatorConsole(self.runtime,SimpleNamespace(thread=None))
            def act(action, key, **overrides):
                args = dict(session_id=sid, review_token=token, action=action, request_id=key, confirmed=True)
                return self.c.review_action(operator=operator, **(args | overrides))
            for overrides in [dict(confirmed=False), dict(review_token='stale'), dict(session_id='stale')]:
                with self.assertRaises(ValueError): act('reset','rejected',**overrides)
            for value in (True, -1, 1.01):
                with self.assertRaises(ValueError): act('gripper','bad-width',arguments={'position':value})
            with self.assertRaises(ValueError): act('move','bad-delta',arguments={'delta_m':[1,0]})
            with self.assertRaises(ValueError): act('confirm-reset','continue')
            with self.assertRaises(ValueError): self.c.confirm_reset(sid,True,expected_attempt=1,return_authorized=True)
            with patch.object(self.runtime.adapter,'synthetic',False), patch.object(
                    self.runtime,'desk_operation',return_value={'ok':True,'state':{
                    'operating_mode':'Programming','has_control':False,'start_blocker':'desk_execution_required'}}):
                for action in ('open-gripper','reset'):
                    key = 'blocked-' + action
                    act(action,key)
                    rejected = job(key)
                    self.assertEqual((rejected['status'],rejected['dispatch']),('failed','not_sent'))
            act('open-gripper','open')
            self.assertTrue(job('open')['result']['ok'])
            self.assertEqual(self.runtime.adapter.gripper,1.0)
            self.assertEqual(act('open-gripper','open')['status'],'completed')
            for i, position in enumerate((0, .375)):
                key = f'width-{i}'
                act('gripper', key, arguments={'position':position})
                self.assertTrue(job(key)['result']['ok'])
                self.assertAlmostEqual(self.runtime.adapter.gripper, position)
            act('move','offset',arguments={'delta_m':[.002,0,0]})
            moved=job('offset')
            self.assertTrue(moved['result']['ok'],moved)
            with self.assertRaisesRegex(ValueError,'request_id_conflict'):
                act('move','offset',arguments={'delta_m':[.003,0,0]})
            plan = self.runtime.adapter.plan_motion
            def slow_plan(*args, **kwargs):
                returning.set()
                if not restored.wait(5): raise RuntimeError('fixture did not release reset')
                return plan(*args, **kwargs)
            self.runtime.adapter.q[:] = .15
            with patch.object(self.runtime.adapter,'plan_motion',side_effect=slow_plan):
                act('reset','reset')
                self.assertTrue(returning.wait(3))
                with self.assertRaisesRegex(Exception,'station_busy'): act('open-gripper','overlap')
                verdict.set()
                for _ in range(200):
                    if self.c.review_token is None: break
                    time.sleep(.01)
                self.assertIsNone(self.c.review_token)
                self.assertTrue(self.c.busy())
                self.assertTrue(self.runtime.allow_motion)
                restored.set()
                result = job('reset')['result']
            self.assertTrue(result['ok'],result)
            self.assertEqual(result['reset_speed_factor'],self.c.state['reset_speed_factor'])
            np.testing.assert_allclose(self.runtime.adapter.q,result['target_joints'])
            self.assertAlmostEqual(self.runtime.adapter.gripper,result['gripper_return']['target_position'])
            state = self.wait()
            self.assertEqual(state['status'],'waiting_reset')
            self.assertEqual(state['attempts'],1)
            self.assertEqual(state['versions'][0]['after'],after)
            self.assertFalse(self.runtime.allow_motion)
            rows = [r for r in state['interventions'] if r['kind']=='human_review_action']
            self.assertEqual([(r['action'],r['receipt']['ok']) for r in rows],[
                ('open-gripper',False),('reset',False),('open-gripper',True),('gripper',True),('gripper',True),('move',True),('reset',True)])
            with self.assertRaises(ValueError): act('reset','late')
        finally:
            verdict.set()
            restored.set()

    def test_end_during_review_move_planning_prevents_manual_dispatch(self):
        reviewing, planning, release, late = (threading.Event() for _ in range(4))
        model = self.model = Model([code('result=set_gripper(0.3)'), finish()])
        decide = model.decide
        def wait_for_verdict(messages):
            if model.requests:
                reviewing.set()
                if not late.wait(6): raise RuntimeError('fixture did not release verdict')
            return decide(messages)
        model.decide = wait_for_verdict
        self.c.start('fixture','criterion',True)
        sid=self.wait()['session_id']
        self.c.confirm_reset(sid,True,expected_attempt=0)
        try:
            self.assertTrue(reviewing.wait(5))
            token=self.c.snapshot()['review_token']
            previous=self.runtime.motion_dispatch_count
            plan=self.runtime.adapter.plan_motion
            def slow_plan(*args,**kwargs):
                planning.set()
                if not release.wait(5): raise RuntimeError('fixture did not release plan')
                return plan(*args,**kwargs)
            with patch.object(self.runtime.adapter,'plan_motion',side_effect=slow_plan):
                self.c.review_action(sid,token,'move','moving',True,{'delta_m':[.002,0,0]},
                    operator=OperatorConsole(self.runtime,SimpleNamespace(thread=None)))
                self.assertTrue(planning.wait(3))
                self.c.end(sid)
                self.assertIsNone(self.c.snapshot()['review_token'])
                with self.assertRaises(ValueError): self.c.review_action(sid,token,'reset','late',True)
                release.set()
                state=self.wait()
            self.assertEqual(state['status'],'stopped')
            self.assertEqual(self.runtime.motion_dispatch_count,previous)
            receipt=next(row['receipt'] for row in state['interventions'] if row.get('request_id')=='moving')
            self.assertFalse(receipt['ok'])
            self.assertEqual(state['attempts'],1)
            self.assertFalse(self.runtime.allow_motion)
        finally:
            release.set(); late.set()

    def test_end_during_execution_keeps_receipt_and_stops_subsequent_commands(self):
        entered, release = threading.Event(), threading.Event()
        move = self.runtime.adapter.set_gripper
        widths = []
        def held(position):
            widths.append(position)
            entered.set()
            if not release.wait(5): raise RuntimeError('fixture did not release execution')
            return move(position)
        self.model = Model([code('a=set_gripper(0.3)\nb=set_gripper(0.7)')])
        self.c.start('fixture','criterion',True)
        sid = self.wait()['session_id']
        with patch.object(self.runtime.adapter,'set_gripper',side_effect=held):
            try:
                self.c.confirm_reset(sid,True,expected_attempt=0)
                self.assertTrue(entered.wait(5))
                self.c.end(sid)
                self.c.end(sid)
                self.assertEqual(self.c.snapshot()['status'],'ending')
                with self.assertRaises(ValueError): self.c.start('next','criterion',True)
            finally:
                release.set()
            state = self.wait()
        self.assertEqual(state['status'],'stopped')
        self.assertEqual(widths,[.3])
        self.assertEqual(len(self.model.requests),1)
        self.assertIsNotNone(state['versions'][0]['programs'][0]['feedback'])
        self.assertEqual(sum(i['kind']=='human_ended_experiment' for i in state['interventions']),1)
        self.assertFalse(self.runtime.allow_motion)

    def test_counted_attempt_waits_for_new_reset_no_review_draft_dispatch(self):
        state = self.start([code('result = set_gripper(0.3)'), code('result = set_gripper(0.7)')])
        self.assertEqual(state['status'], 'waiting_reset')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(self.runtime.adapter.gripper, .3)
        self.assertEqual(len(state['versions'][0]['programs']), 1)

    def test_no_motion_finish_unknown_is_not_success(self):
        state = self.start([code(), finish('unknown')])
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(state['versions'][0]['outcome'], 'completion_unverified')
        self.assertEqual(self.c.records()[0]['record_summary']['success_versions'], [])

    def test_eight_counted_versions_no_ninth(self):
        values = [v for _ in range(8) for v in (code('result = set_gripper(0.3)'), code())]
        state = self.start(values)
        for expected in range(1, 8):
            self.assertEqual(state['attempts'], expected)
            self.c.confirm_reset(state['session_id'], True, expected_attempt=expected, return_authorized=True)
            state = self.wait()
        self.assertEqual(state['status'], 'exhausted')
        self.assertEqual(state['attempts'], 8)
        self.assertEqual(len(state['versions']), 8)

    def test_review_retry_does_not_reset_or_execute(self):
        state = self.start([code('result = set_gripper(0.4)'), RuntimeError('model_request_timeout')])
        self.assertEqual(state['status'], 'error')
        self.assertTrue(state['review_retry_supported'])
        executions = self.runtime.adapter.executions
        self.model = Model([finish()])
        self.c.retry_review(state['session_id'], 1)
        state = self.wait()
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(self.runtime.adapter.executions, executions)
        self.assertEqual(state['attempts'], 1)

    def test_summary_changes_only_metadata_and_preserves_mtime(self):
        state = self.start([code(), finish()])
        path = self.c.folder/'experiment.json'
        stamp = path.stat().st_mtime_ns
        versions = copy.deepcopy(state['versions'])
        self.c.set_operator_summary(state['session_id'], 'operator searchable note')
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertEqual(self.c.state['versions'], versions)
        row = self.c.records()[0]
        self.assertEqual(row['operator_summary'], 'operator searchable note')
        self.assertEqual(row['record_summary']['references']['status'], 'absent')

    def test_historical_replay_does_not_use_model_or_spend_budget(self):
        first = self.start([code('result = set_gripper(0.4)'), finish()])
        folder = self.c.folder
        self.c.start('second', 'criterion', True)
        second = self.wait()
        with self.assertRaisesRegex(ValueError, 'end_current'):
            self.c.replay_version(first['session_id'], 'v00', True, 1, 0)
        self.c.end(second['session_id'])
        self.model = Model([])
        self.c.replay_version(first['session_id'], 'v00', True, 1, 0)
        state = self.wait()
        self.assertEqual(state['session_id'], second['session_id'])
        state = self.c.record(first['session_id'])
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(state['versions'][0]['replays'][0]['status'], 'finished')
        self.assertEqual(self.model.requests, [])
        self.assertTrue((folder/'replays'/state['versions'][0]['replays'][0]['id']/'result.json').is_file())

    def test_restart_never_runs_unfinished_program(self):
        state = self.start([code(), RuntimeError('model_request_timeout')])
        count = self.runtime.adapter.executions
        recovered = ExperimentController(self.runtime, lambda: self.model, self.c.directory)
        self.assertEqual(recovered.state['status'], 'interrupted')
        self.assertEqual(recovered.state['attempts'], 0)
        self.assertEqual(self.runtime.adapter.executions, count)
        self.assertIsNone(recovered.thread)

    def test_fixed_start_returns_then_captures_with_frozen_gripper_and_speed(self):
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
        self.runtime.initial_position_store = InitialPositionStore(self.root/'initial.json', 'test', True)
        self.runtime.adapter.gripper = .7
        ref = self.runtime.initial_position_store.save(self.runtime.get_robot_state())
        self.runtime.adapter.q[:] = .1
        self.runtime.adapter.gripper = .2
        self.model = Model([finish()])
        with patch.object(self.runtime.adapter, 'plan_motion', wraps=self.runtime.adapter.plan_motion) as plan:
            self.c.start('task', 'criterion', True, reset_speed_factor=.4)
            state = self.wait()
        self.assertEqual(state['status'], 'completed', state.get('reason'))
        self.assertEqual(state['initial']['observation']['robot_state']['gripper_positions']['primary'], .7)
        self.assertEqual(state['initial_position']['sha256'], ref['sha256'])
        self.assertAlmostEqual(state['reset_speed_factor'], .4)
        self.assertAlmostEqual(plan.call_args.kwargs['speed_factor'], .4)
        # Re-saving the station does not retarget this experiment.
        self.runtime.adapter.q[:] = .4
        self.runtime.capture_initial_position(True)
        self.assertTrue(self.c._reset_receipt()['ok'])
        np.testing.assert_allclose(self.runtime.adapter.q, 0.)

    def test_old_fixed_record_needs_explicit_gripper_capture(self):
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore, digest
        self.runtime.initial_position_store = InitialPositionStore(self.root/'initial.json', 'test', True)
        ref = self.runtime.initial_position_store.save(self.runtime.get_robot_state())
        ref.pop('gripper_positions'); ref.pop('sha256'); ref['sha256'] = digest(ref)
        self.runtime.initial_position_store.path.write_text(json.dumps(ref))
        with self.assertRaisesRegex(ValueError, 'fixed_initial_gripper_missing'):
            self.c.start('task', 'criterion', True)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_unknown_telemetry_stops_same_version_repair(self):
        from robol2l_deploy.cap.program import ProgramExecutor
        execute = ProgramExecutor.execute
        def incomplete(executor, *args, **kwargs):
            result = execute(executor, *args, **kwargs)
            self.runtime._local.attempt_audit.observe(None)
            return result
        with patch.object(ProgramExecutor, 'execute', incomplete):
            state = self.start([code(), code('result = set_gripper(0.4)')])
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(len(self.model.requests), 1)
        self.assertEqual(len(state['versions'][0]['programs']), 1)

    def test_pause_during_generation_never_dispatches_returned_code(self):
        self.c.start('task', 'criterion', True); self.wait()
        model = Model([code('result = set_gripper(0.4)')])
        decide = model.decide
        def paused(messages):
            value = decide(messages)
            self.c.stop.set()
            return value
        model.decide = paused; self.model = model
        self.c.confirm_reset(self.c.state['session_id'], True, expected_attempt=0)
        state = self.wait()
        self.assertEqual(state['status'], 'paused')
        self.assertEqual(state['versions'], [])
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(self.runtime.adapter.executions, 0)

    def test_static_correction_archives_each_actual_request(self):
        state = self.start([code('import os'), code(), finish()])
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(len(state['versions'][0]['programs']), 1)
        records = sorted((json.loads(p.read_text()) for p in (self.c.folder/'model-requests').glob('*.json')),
                         key=lambda r:r['started_s'])
        self.assertEqual(len(records), 3)
        self.assertEqual(records[1]['retry'], 1)
        self.assertNotEqual(records[0]['messages_sha256'], records[1]['messages_sha256'])
        self.assertIn('validation', json.dumps(records[1]['messages']))

    def test_failed_initial_return_can_be_explicitly_retried(self):
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
        self.runtime.initial_position_store = InitialPositionStore(self.root/'initial.json', 'test', True)
        self.runtime.initial_position_store.save(self.runtime.get_robot_state())
        self.model = Model([finish()])
        with patch.object(self.c, '_reset_receipt', return_value={'ok':False, 'error':{'message':'test'}}):
            self.c.start('task', 'criterion', True)
            state = self.wait()
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertIsNone(state['initial'])
        self.assertEqual(self.model.requests, [])
        self.c.confirm_reset(state['session_id'], True, expected_attempt=0, return_authorized=True)
        state = self.wait()
        self.assertEqual(state['status'], 'completed')
        self.assertIsNotNone(state['initial'])

    def test_replay_rejects_stale_or_modified_archive_before_motion(self):
        state = self.start([code('result = set_gripper(0.4)'), finish()])
        count = self.runtime.adapter.executions
        with self.assertRaisesRegex(ValueError, 'stale_replay'):
            self.c.replay_version(state['session_id'], 'v00', True, 0, 0)
        (self.c.folder/'v00'/'c001'/'source.py').write_text('result = 123')
        with self.assertRaisesRegex(ValueError, 'source_mismatch'):
            self.c.replay_version(state['session_id'], 'v00', True, 1, 0)
        self.assertEqual(self.runtime.adapter.executions, count)



class AuditEvidence(unittest.TestCase):
    def setUp(self):
        self.adapter = MockAdapter()
        self.state = self.adapter.get_robot_state()
        self.audit = AttemptMotion(public(self.state), self.state, synthetic=True)

    def test_joint_roundtrip_is_counted(self):
        self.audit.positions([[0,0,0,.011,0,0,0], [0]*7])
        self.assertTrue(self.audit.report()['counted'])

    def test_tcp_boundary_counts(self):
        self.audit.positions([[0]*7], [[0,0,.3051]])
        self.assertTrue(self.audit.report()['counted'])

    def test_missing_state_blocks_without_claiming_motion(self):
        self.audit.observe(None)
        self.assertFalse(self.audit.report()['eligible'])
        self.assertFalse(self.audit.report()['counted'])

    def test_plan_is_not_measurement(self):
        self.audit.event('trajectory_reference', {'trajectory': 'large planned move'})
        self.audit.observe(self.state)
        self.assertTrue(self.audit.report()['eligible'])

    def test_gripper_dispatch_counts_without_arrival_claim(self):
        self.audit.event('dispatch', {'operation':'set_gripper'})
        report = self.audit.report()
        self.assertTrue(report['counted'])
        self.assertEqual(report['classification'], 'unknown')

    def test_native_trace_reads_q_not_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'trace.npz'
            np.savez(path, q=[[0]*7, [0,0,0,.02,0,0,0], [0]*7],
                     reference_q=np.zeros((3,7)), reference_time_s=[0,.001,.002])
            receipt = dict(control_trace=dict(path=str(path)), controller_report=dict(control_duration_s=.002))
            with patch('robol2l_deploy.platforms.franka.cap.planning.Kinematics') as kin:
                kin.return_value.forward.return_value = np.eye(4)
                self.audit.native_trace(receipt)
            self.assertAlmostEqual(self.audit.report()['max_joint_travel_rad'], .04)
            self.assertEqual(self.audit.report()['traces'][0]['samples'], 3)

    def test_partial_fault_trace_counts_known_motion_but_blocks_repair(self):
        from robol2l_deploy.common.contracts import ExecutionResult
        from robol2l_deploy.common.errors import ApiError, ErrorCode
        self.audit.synthetic = False
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'partial.npz'
            np.savez(path, q=[[0]*7,[0,0,0,.03,0,0,0]], reference_time_s=[0,.001])
            with patch('robol2l_deploy.platforms.franka.cap.planning.Kinematics') as kin:
                kin.return_value.forward.return_value = np.eye(4)
                self.audit.event('dispatch', {'operation':'execute_trajectory'})
                self.audit.event('execution', {'operation':'execute_trajectory',
                    'result':ExecutionResult(False, 0, error=ApiError(ErrorCode.CONTROLLER_FAILED, 'test fault'), diagnostics={'outcome':'aborted','control_trace':{'path':str(path)}})})
            report = self.audit.report()
            self.assertTrue(report['counted'])
            self.assertFalse(report['eligible'])
            self.assertIn('incomplete_native_trace', report['blockers'])
            self.assertIn('unsuccessful_motion_receipt', report['blockers'])

    def test_model_input_evidence_redacts_images_and_error_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Model([RuntimeError('secret transport details')])
            model.settings = dict(model='test', api_key='secret-key')
            messages = [dict(role='user', content=[dict(type='text', text='exact content'),
                        dict(type='image_url', image_url=dict(url='data:private-image'))])]
            with self.assertRaises(RuntimeError):
                record_model_call(tmp, model, messages, phase='generate', attempts=0, retry=0)
            record = json.loads(next((Path(tmp)/'model-requests').glob('*.json')).read_text())
            encoded = json.dumps(record)
            self.assertNotIn('secret', encoded)
            self.assertNotIn('data:private-image', encoded)
            self.assertIn('exact content', encoded)
            self.assertEqual(record['status'], 'error')
            self.assertEqual(messages[0]['content'][1]['image_url']['url'], 'data:private-image')


if __name__ == '__main__':
    unittest.main()
