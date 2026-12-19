"""Only synthetic models/devices; held replies model slow provider requests."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from robol2l_deploy.cap.model_wait import cancellable_decision, ModelWaitCancelled
from robol2l_deploy.cap.request_evidence import record_model_call
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.session import CapController
from robol2l_deploy.cap.task_presets import TaskPresets
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
from robol2l_deploy.cap.tasks import MockReachTask


class HeldModel:
    label = 'held_synthetic_model'
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.finished = threading.Event()
    def decide(self, messages):
        self.entered.set()
        try:
            if not self.release.wait(5): raise RuntimeError('test_reply_not_released')
            return dict(kind='program', reason='late test reply', source='result = set_gripper(0.4)')
        finally:
            self.finished.set()


class ModelWaitTests(unittest.TestCase):
    def setUp(self):
        self.slots = threading.BoundedSemaphore(2)
        self.guard = patch('robol2l_deploy.cap.model_wait._pending', self.slots)
        self.guard.start()
        self.models = []
        self.threads = []
    def tearDown(self):
        for model in self.models: model.release.set()
        for thread in self.threads: thread.join(2)
        for model in self.models:
            if model.entered.is_set(): self.assertTrue(model.finished.wait(2))
        self.guard.stop()
    def held(self):
        model = HeldModel(); self.models.append(model); return model
    def launch(self, fn):
        result = {}
        def work():
            try: result['value'] = fn()
            except BaseException as error: result['error'] = error
        thread = threading.Thread(target=work);self.threads.append(thread);thread.start()
        return thread, result

    def test_pre_cancel_never_calls_provider(self):
        model = self.held()
        with self.assertRaises(ModelWaitCancelled): cancellable_decision(model, [], lambda: True)
        self.assertFalse(model.entered.is_set())

    def test_cancelled_requests_hold_slots_until_transport_really_finishes(self):
        for _ in range(2):
            model = self.held(); stop = threading.Event()
            thread, result = self.launch(lambda m=model,s=stop: cancellable_decision(m, [], s.is_set))
            self.assertTrue(model.entered.wait(1));stop.set();thread.join(1)
            self.assertIsInstance(result.get('error'), ModelWaitCancelled)
            self.assertFalse(model.finished.is_set())
        third = self.held()
        with self.assertRaisesRegex(RuntimeError, 'model_requests_still_finishing'):
            cancellable_decision(third, [], lambda: False)
        self.assertFalse(third.entered.is_set())
        self.models[0].release.set()
        self.assertTrue(self.slots.acquire(timeout=1));self.slots.release()
        self.assertEqual(cancellable_decision(SimpleNamespace(decide=lambda _: 'new'), [], lambda: False), 'new')

    def test_input_is_detached_and_provider_errors_propagate(self):
        request = [{'content':'original'}]
        def decide(messages):
            messages[0]['content'] = 'mutated'
            raise RuntimeError('provider_error')
        with self.assertRaisesRegex(RuntimeError, 'provider_error'):
            cancellable_decision(SimpleNamespace(decide=decide), request, lambda: False)
        self.assertEqual(request[0]['content'], 'original')
        self.assertTrue(self.slots.acquire(blocking=False));self.slots.release()

    def test_cancelled_snapshot_never_gets_late_response(self):
        with TemporaryDirectory() as tmp:
            model = self.held();stop = threading.Event()
            thread, result = self.launch(lambda: record_model_call(tmp, model, [], phase='generate',
                attempts=0, retry=0, cancel=stop.is_set))
            self.assertTrue(model.entered.wait(1));stop.set();thread.join(1)
            self.assertIsInstance(result.get('error'), ModelWaitCancelled)
            path = next((Path(tmp)/'model-requests').glob('*.json')); before=path.read_bytes()
            self.assertEqual(json.loads(before)['status'], 'cancelled_response_discarded')
            self.assertNotIn('response', json.loads(before))
            model.release.set();self.assertTrue(model.finished.wait(1))
            self.assertEqual(path.read_bytes(), before)

    def test_experiment_pause_then_new_session_discards_old_response(self):
        with TemporaryDirectory() as tmp:
            runtime = StationRuntime(MockAdapter(), Path(tmp)/'runtime')
            held = self.held(); selected = [held]
            c = ExperimentController(runtime, lambda:selected[0])
            try:
                c.start('first', 'test', True);c.thread.join(2)
                c.confirm_reset(c.state['session_id'], True, expected_attempt=0)
                self.assertTrue(held.entered.wait(2))
                c.pause(c.state['session_id']);c.thread.join(1)
                self.assertFalse(c.busy());self.assertEqual(c.state['status'], 'paused')
                self.assertFalse(held.finished.is_set());self.assertEqual(runtime.adapter.executions,0)
                c.end(c.state['session_id'])
                selected[0] = SimpleNamespace(label='new_synthetic', decide=lambda _: dict(kind='finish',reason='new done'))
                c.start('second', 'test', True);c.thread.join(2)
                c.confirm_reset(c.state['session_id'], True, expected_attempt=0);c.thread.join(2)
                before=copy.deepcopy(c.state);stored=(c.folder/'experiment.json').read_bytes()
                held.release.set();self.assertTrue(held.finished.wait(1))
                self.assertEqual(c.state,before);self.assertEqual((c.folder/'experiment.json').read_bytes(),stored)
                self.assertEqual(c.state['goal'],'second');self.assertEqual(runtime.adapter.executions,0)
            finally:
                held.release.set();c.stop.set();c.thread.join(2);runtime.close()

    def test_end_while_model_waits_discards_late_reply_without_pause(self):
        with TemporaryDirectory() as tmp:
            runtime = StationRuntime(MockAdapter(), Path(tmp))
            held = self.held()
            c = ExperimentController(runtime,lambda:held)
            try:
                c.start('test','criterion',True); c.thread.join(2)
                sid = c.state['session_id']
                c.confirm_reset(sid,True,expected_attempt=0)
                self.assertTrue(held.entered.wait(2))
                c.end(sid); c.thread.join(2)
                self.assertEqual(c.state['status'],'stopped')
                saved = (c.folder/'experiment.json').read_bytes()
                held.release.set(); self.assertTrue(held.finished.wait(2))
                self.assertEqual(saved,(c.folder/'experiment.json').read_bytes())
                self.assertEqual(runtime.adapter.executions,0)
            finally:
                held.release.set(); runtime.close()

    def test_cap_pause_leaves_no_program_and_can_finish_while_provider_waits(self):
        with TemporaryDirectory() as tmp:
            runtime=StationRuntime(MockAdapter(),Path(tmp));c=CapController(runtime);held=self.held()
            try:
                c.start(held,MockReachTask());self.assertTrue(held.entered.wait(2))
                c.pause();c.thread.join(1)
                self.assertFalse(c.thread.is_alive());self.assertFalse(held.finished.is_set())
                self.assertEqual(c.snapshot()['status'],'paused')
                self.assertEqual(c.snapshot()['versions'],[])
                self.assertEqual(runtime.adapter.executions,0)
            finally:
                held.release.set();c.thread.join(2);runtime.close()


class ResetSpeedTests(unittest.TestCase):
    def test_default_is_point_three_direct_and_existing_freeze_is_preserved(self):
        with TemporaryDirectory() as tmp:
            runtime=StationRuntime(MockAdapter(),Path(tmp)/'runtime')
            runtime.initial_position_store=InitialPositionStore(Path(tmp)/'initial.json','test',True)
            runtime.initial_position_store.save(runtime.get_robot_state())
            model=SimpleNamespace(label='synthetic',decide=lambda _:dict(kind='finish',reason='test'))
            c=ExperimentController(runtime,lambda:model)
            try:
                with patch.object(runtime.adapter,'plan_motion',wraps=runtime.adapter.plan_motion) as plan:
                    c.start('test','test',True);c.thread.join(2)
                    self.assertFalse(c.busy())
                    self.assertEqual(c.state['reset_speed_factor'],.3)
                    self.assertEqual(plan.call_args.kwargs['speed_factor'],.3)
                    c.state['reset_speed_factor']=.015  # A previously frozen archived experiment.
                    self.assertTrue(c._reset_receipt()['ok'])
                    self.assertEqual(plan.call_args.kwargs['speed_factor'],.015)
            finally:runtime.close()

    def test_preset_stores_direct_factor(self):
        with TemporaryDirectory() as tmp:
            presets=TaskPresets(Path(tmp)/'presets.json')
            body=dict(name='test',goal='test',criteria='test')
            result=presets.save(body)['presets'][0]
            self.assertEqual(result['reset_speed_factor'],.3)
            result=presets.save(dict(body,reset_speed_factor=.4))['presets'][0]
            self.assertEqual(result['reset_speed_factor'],.4)
            with self.assertRaises(ValueError): presets.save(dict(body,reset_speed_factor=float('nan')))
