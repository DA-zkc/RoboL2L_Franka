"""Standalone recovery/release regressions; fake devices only."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from robol2l_deploy.platforms.franka.cap.common import config
from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.operator import OperatorConsole
from robol2l_deploy.runtime import OutcomeUnknown, StationRuntime
from robol2l_deploy.web import hardware_handler
from test_execution_only_harness import FakeDriver


def wait_job(runtime, key):
    deadline = time.monotonic() + 5
    while runtime.jobs[key]['status'] in ('accepted', 'running') and time.monotonic() < deadline:
        time.sleep(.01)
    job = runtime.jobs[key]
    if job['status'] in ('accepted', 'running'):
        raise AssertionError('Job did not finish')
    with runtime._gate: pass  # Wait for terminal receipt persistence and lease release.
    return job


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.driver = FakeDriver()
        sdk = SimpleNamespace(cfg=config(), run_dir=Path(self.tmp.name), close=lambda: None)
        self.adapter = FR3Adapter(sdk, cameras={}, driver=self.driver)
        self.runtime = StationRuntime(self.adapter, Path(self.tmp.name)/'runtime')
        self.operator = OperatorConsole(self.runtime, SimpleNamespace(thread=None), providers={})
        self.runtime.faulted = True
        self.camera = patch.object(self.adapter, 'get_observation', side_effect=AssertionError('Camera must not be used'))
        self.camera.start()

    def tearDown(self):
        self.camera.stop()
        self.runtime.close()
        self.tmp.cleanup()

    def release(self, key='release', **kwargs):
        self.operator.manual_action(key, 'gripper', {'position':1.}, **kwargs)
        return wait_job(self.runtime, key)

    def test_arm_fault_stays_latched_and_each_width_dispatches_once(self):
        self.driver.raw.update(mode_name='reflex',has_errors=True)
        for i,width in enumerate((1.,0.,.375)):
            key=str(i); record=Mock()
            for _ in range(2):
                self.operator.manual_action(key,'gripper',{'position':width},record_result=record)
                self.assertTrue(wait_job(self.runtime,key)['result']['ok'])
            record.assert_called_once()
            self.assertTrue(self.runtime.faulted)
            self.assertFalse(self.runtime.allow_motion)
            self.assertFalse(self.driver.allow_motion)
        self.assertEqual(self.driver.commands,[('gripper',.08),('gripper',0.),('gripper',.03)])

    def test_unsafe_modes_and_moving_or_unmeasured_arm_do_not_dispatch(self):
        for i,mode in enumerate(('user_stopped','move','guiding','automatic_error_recovery','unknown','idle','reflex')):
            self.driver.raw.update(mode_name=mode,dq=([.1]*7 if mode=='idle' else [] if mode=='reflex' else [0.]*7))
            job=self.release(str(i))
            self.assertEqual(job['dispatch'],'not_sent')
            self.assertTrue(self.runtime.faulted)
        self.assertEqual(self.driver.commands,[])

    def test_stale_socket_reconnects_before_one_dispatch(self):
        with patch.object(self.driver,'read',side_effect=[RuntimeError('Net Exception'),self.driver.raw]), patch.object(self.driver,'close') as close:
            self.assertTrue(self.release()['result']['ok'])
            close.assert_called_once()
        self.assertEqual(self.driver.commands,[('gripper',.08)])

    def test_connection_failure_is_recorded_without_dispatch_or_acknowledgement(self):
        record = Mock()
        with patch.object(self.driver, 'read', side_effect=RuntimeError('Connection to FCI refused')):
            job = self.release(record_result=record)
        self.assertEqual(job['dispatch'], 'not_sent')
        self.assertTrue(self.runtime.faulted)
        self.assertEqual(record.call_args.args[0]['stage'], 'verification')
        self.assertEqual(self.driver.commands, [])

    def test_unknown_execution_result_latches_again_and_is_never_retried(self):
        self.driver.next_error = OutcomeUnknown('lost receipt', diagnostics={'cause_type':'NetworkException'})
        job = self.release()
        self.assertEqual(job['status'],'outcome_unknown',job)
        self.assertTrue(self.runtime.faulted)
        self.assertFalse(self.runtime.allow_motion)
        self.assertEqual(self.driver.commands, [('gripper', .08)])
        self.release()
        self.assertEqual(self.driver.commands, [('gripper', .08)])
        replay = StationRuntime(MockAdapter(), self.runtime.directory)
        self.assertTrue(replay.faulted)
        replay.close()

    def test_busy_and_unconfirmed_calls_never_dispatch(self):
        for position in (None, True, -1, 1.1):
            with self.assertRaises(ValueError): self.operator.manual_action('bad','gripper',{'position':position})
        self.runtime.paused=True
        self.assertEqual(self.release('pause')['dispatch'],'not_sent')
        with self.runtime.program_lease():
            with self.assertRaises(Exception): self.release('busy')
        self.operator.cap.thread=SimpleNamespace(is_alive=lambda:True)
        with self.assertRaises(ValueError): self.release('cap-busy')
        self.assertEqual(self.driver.commands, [])


class ReleaseHttpTests(unittest.TestCase):
    def test_waiting_experiment_is_not_resumed_or_returned_and_intervention_is_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runtime = StationRuntime(MockAdapter(), root/'runtime')
            model = SimpleNamespace(label='test', decide=Mock(side_effect=AssertionError('No agent calls')))
            exp = ExperimentController(runtime, lambda: model)
            exp.start('test task', 'test criteria', True)
            exp.thread.join(5)
            exp.save('waiting_operator', reason='controller_fault', attempts=1)
            runtime.faulted = True
            before = {k:exp.state[k] for k in ('status','attempts','reason','session_id')}
            console = Console(root/'console')
            with patch('robol2l_deploy.cap.experiment.ExperimentController', return_value=exp):
                server = Server(('127.0.0.1', 0), hardware_handler(handler(console), runtime))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = requests.Session();client.trust_env = False
            url = f'http://127.0.0.1:{server.server_port}/api/hardware/manual/action'
            body = {'request_id':'release', 'action':'gripper','arguments':{'position':1.}}
            headers = {'X-Console-Request':'1'}
            try:
                self.assertEqual(client.post(url,json=body,timeout=5).status_code,403)
                with patch.object(exp, 'busy', return_value=True):
                    self.assertEqual(client.post(url,json=body,headers=headers,timeout=5).status_code,409)
                response = client.post(url,json=body,headers=headers,timeout=5)
                self.assertEqual(response.status_code,202,response.text)
                self.assertTrue(wait_job(runtime,'release')['result']['ok'])
                self.assertEqual({k:exp.state[k] for k in before},before)
                self.assertEqual(runtime.adapter.executions,1)
                self.assertFalse(exp.busy())
                model.decide.assert_not_called()
                self.assertTrue(exp.state['interventions'][-1]['receipt']['ok'])
                saved = json.loads((exp.folder/'experiment.json').read_text())
                self.assertEqual(saved['history'][-1]['human_intervention']['request_id'],'release')
                self.assertEqual(client.post(url,json=body,headers=headers,timeout=5).status_code,202)
                self.assertEqual(runtime.adapter.executions,1)
                self.assertEqual(sum(i['kind']=='human_gripper_width' for i in exp.state['interventions']),1)
            finally:
                client.close();server.shutdown();server.server_close();thread.join(5)
                runtime.close();console.shutdown()
