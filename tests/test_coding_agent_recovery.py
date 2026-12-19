"""Offline tests for the Franka agent and original-scene recovery."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_measured_experiments as fixtures
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.official_agent import OfficialCodingAgent
from robol2l_deploy.cap.request_evidence import request_digest
from robol2l_deploy.cap.review_input import review_request
from robol2l_deploy.cap.experiment import ExperimentController


class Recovery(unittest.TestCase):
    setUp = fixtures.MeasuredExperiments.setUp
    tearDown = fixtures.MeasuredExperiments.tearDown
    start = fixtures.MeasuredExperiments.start
    wait = fixtures.MeasuredExperiments.wait

    def retry(self, state):
        self.c.retry_model(state['session_id'], state['attempts'], state['model_failure']['request_id'])
        return self.wait()

    def test_original_generation_retry_same_observation_no_reset(self):
        state = self.start([RuntimeError('model_transport_failed'), fixtures.code('result=set_gripper(0.4)'), fixtures.finish()])
        self.assertTrue(state['model_retry_supported'])
        with self.assertRaisesRegex(ValueError, 'resolve_failed_model'):
            self.c.confirm_reset(state['session_id'], True, expected_attempt=0, return_authorized=True)
        with self.assertRaisesRegex(ValueError, 'stale_model'):
            self.c.retry_model(state['session_id'], 0, 'wrong')
        state = self.retry(state)
        self.assertEqual(state['attempts'],1)
        self.assertEqual(state['model_failure']['status'],'resolved')
        self.assertEqual(self.model.requests[0],self.model.requests[1])
        self.assertEqual(len(list(self.c.folder.glob('before-*.json'))),1)
        self.assertEqual(len(state['versions'][0]['programs']),1)
        records = [json.loads(p.read_text()) for p in (self.c.folder/'model-requests').glob('*.json')]
        self.assertEqual(sum(r.get('timeout_s')==300 for r in records),2)
        self.assertEqual(len({r['messages_sha256'] for r in records if r['phase']=='generate'}),1)

    def test_original_review_no_camera_or_dispatch(self):
        state=self.start([fixtures.code('result=set_gripper(0.4)'),RuntimeError('model_transport_failed'),fixtures.finish()])
        n=self.runtime.motion_dispatch_count
        with patch.object(self.c,'observe',side_effect=AssertionError('review retry took new images')):
            state=self.retry(state)
        self.assertEqual(self.model.requests[1],self.model.requests[2])
        self.assertEqual(state['status'],'completed')
        self.assertEqual(self.runtime.motion_dispatch_count,n)
        self.assertEqual(state['versions'][0]['programs'][0]['post'],'test review')
        records = [json.loads(p.read_text()) for p in (self.c.folder/'model-requests').glob('*.json')]
        self.assertTrue(all(r.get('timeout_s')==300 for r in records if r['phase']=='review'))

    def test_motion_before_retry_prevents_model_and_dispatch(self):
        state=self.start([RuntimeError('model_transport_failed'),fixtures.finish()])
        self.runtime.adapter.q[0]+=.1
        state=self.retry(state)
        self.assertEqual(state['status'],'waiting_operator')
        self.assertEqual(len(self.model.requests),1)
        self.assertFalse(state['model_retry_supported'])
        self.assertEqual(self.runtime.motion_dispatch_count,0)

    def test_pause_resume_does_not_restore_original_request(self):
        state=self.start([RuntimeError('model_request_timeout')])
        self.runtime.pause(True); self.runtime.pause(False)
        self.assertFalse(self.c.snapshot()['model_retry_supported'])
        with self.assertRaisesRegex(ValueError,'scene_or_state_changed'):
            self.retry(state)

    def test_intervention_and_restart_invalidate_retry(self):
        state=self.start([RuntimeError('model_request_timeout')])
        self.c.operator_note(state['session_id'],'changed scene')
        self.assertFalse(self.c.snapshot()['model_retry_supported'])
        restored=ExperimentController(self.runtime,lambda:self.model,self.c.directory)
        self.assertFalse(restored.snapshot()['model_retry_supported'])

    def test_initialization_retry_is_guarded_and_does_not_clear_fault(self):
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
        self.runtime.initial_position_store=InitialPositionStore(self.root/'initial.json','test',True)
        self.runtime.initial_position_store.save(self.runtime.get_robot_state())
        self.model=fixtures.Model([fixtures.finish()])
        with patch.object(self.c,'_reset_receipt',return_value={'ok':False,'error':{'message':'fixture'}}):
            self.c.start('task','criteria',True);state=self.wait()
        self.assertTrue(state['initialization_retry_available'])
        self.runtime.faulted=True
        with self.assertRaisesRegex(ValueError,'unavailable'):
            self.c.retry_initialization(state['session_id'],True,0)
        self.assertTrue(self.runtime.faulted)
        self.runtime.faulted=False
        self.c.retry_initialization(state['session_id'],True,0);state=self.wait()
        self.assertIsNotNone(state['initial'])
        self.assertEqual(state['initialization_retry_count'],1)
        with self.assertRaisesRegex(ValueError,'stale'):
            self.c.retry_initialization(state['session_id'],True,0)

    def test_v2_requires_both_pre_fields_and_review_only_allows_post(self):
        with patch.dict(os.environ,{'MOCK_API_KEY':'fixture'}), tempfile.TemporaryDirectory() as tmp:
            m=OfficialCodingAgent(dict(provider='openai',reasoning='low',profiles={'openai':dict(
                base_url='http://localhost/v1',model='fixture',api_key_env='MOCK_API_KEY')}))
            m.decision_phase='generate'
            w=CodingWorkspace(m.prepare(Path(tmp),[]))
            w.call('write_file',dict(path='source.py',content='result = 4'))
            for fields in ({'pre_a':'only a'},{'pre_b':'only b'}):
                self.assertTrue(w.call('submit_decision',dict(kind='program',reason='test',**fields))['isError'])
            self.assertFalse(w.call('submit_decision',dict(kind='program',reason='test',pre_a='a',pre_b='b')).get('isError'))
            m.decision_phase='review'
            self.assertEqual([t['name'] for t in m.coding_tools],['submit_decision'])

    def test_review_preserves_assignment_and_frozen_receipt(self):
        self.start([fixtures.finish()])
        obs=self.runtime.get_observation()
        request,context=self.c.build_request(obs,'review')
        direct, reduced=review_request(request,context)
        self.assertEqual(direct[1],request[1])
        self.assertEqual(direct[-1]['content'][1:],request[-1]['content'][1:])
        self.assertEqual(reduced['experiment'],context['experiment'])
        self.assertNotIn('tools',reduced['api'])

class ProcessBoundary(unittest.TestCase):
    def agent(self):
        with patch.dict(os.environ,{'TEST_API_KEY':'fixture-only'}), patch('robol2l_deploy.cap.official_agent.executable',return_value='/bin/true'):
            return OfficialCodingAgent(dict(provider='openai',reasoning='low',profiles={'openai':dict(
                base_url='http://localhost/v1',model='fixture',api_key_env='TEST_API_KEY')}))

    def test_review_absolute_deadline_overrides_large_process_budget(self):
        import sys,time
        model=self.agent(); model.timeout_s=900; model.phase_deadline=time.monotonic()+.15
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(RuntimeError,'agent_request_timeout'):
            model.run([sys.executable,'-c','import time;time.sleep(12)'],'',Path(tmp),{},lambda:False)
        self.assertTrue(model.agent_trace['cli']['host_deadline_reached'])

    def test_cancel_stops_cli_and_term_ignoring_child(self):
        import sys,time
        model=self.agent()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            child="import os,signal,time,pathlib;signal.signal(signal.SIGTERM,signal.SIG_IGN);pathlib.Path('child').write_text(str(os.getpid()));time.sleep(10)"
            parent="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',sys.argv[1]]);time.sleep(10)"
            with self.assertRaisesRegex(RuntimeError,'agent_cancelled'):
                model.run([sys.executable,'-c',parent,child],'',folder,{},lambda:(folder/'child').exists())
            pid=int((folder/'child').read_text())
            proc=Path('/proc')/str(pid)/'stat'
            for _ in range(50):
                if not proc.exists() or proc.read_text().split()[2]=='Z': break
                time.sleep(.02)
            else: self.fail('MCP subprocess survived cancellation')
