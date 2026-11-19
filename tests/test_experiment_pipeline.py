"""Software-only experiment lifecycle, reset boundaries and model transports."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.cap.experiment_models import ModelProfiles, ExperimentAPIModel, ModelConfigurationError
from robol2l_deploy.cap.model import FeedbackFixture


class RepeatModel:
    label = 'mock_repeat_model'
    def __init__(self): self.requests = []
    def decide(self, messages):
        self.requests.append(messages)
        return {'kind':'program','reason':'Test revised program with feedback', 'source':'result = get_robot_state()'}


class PhaseModel:
    """Answers differently per phase, so a review draft is distinguishable from
    the program actually written after the human confirmed the reset."""
    label = 'mock_phase_model'
    def __init__(self): self.phases = []
    def decide(self, messages):
        phase = json.loads(messages[-1]['content'][0]['text'])['experiment']['phase']
        self.phases.append(phase)
        if phase == 'review':
            return {'kind':'program','reason':'Ask for another attempt',
                    'source':'result = "REVIEW_DRAFT"','post':'Mock arm did not reach the target.'}
        return {'kind':'program','reason':'Written against the confirmed scene',
                'source':'result = "GENERATED"','pre_a':'Root cause: stale pose assumption.',
                'pre_b':'Expect the TCP to reach the target; risk is a blocked path.'}


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runtime = StationRuntime(MockAdapter(), Path(self.tmp.name)/'runtime')
        self.model = RepeatModel()
        self.controller = ExperimentController(self.runtime, lambda:self.model)

    def tearDown(self):
        if self.controller.busy():
            self.controller.stop.set(); self.controller.thread.join(10)
        self.runtime.close();self.tmp.cleanup()

    def wait(self):
        self.controller.thread.join(15)
        self.assertFalse(self.controller.busy())
        return self.controller.snapshot()

    def start(self):
        self.controller.start('Move mock object','Object reaches target', True)
        return self.wait()

    def confirm(self):
        self.controller.confirm_reset(self.controller.state['session_id'], True, 'Objects and gripper restored', self.controller.state['attempts'])
        return self.wait()

    def test_start_captures_initial_without_motion_and_requires_confirmation(self):
        state=self.start()
        self.assertEqual(state['status'],'waiting_reset')
        self.assertEqual(state['attempts'],0)
        self.assertEqual(self.runtime.adapter.executions,0)
        self.assertTrue((self.controller.folder/'initial-0.jpg').is_file())
        self.assertEqual(state['initial']['observation']['robot_state']['joint_positions']['primary'],[0]*7)
        with self.assertRaises(ValueError):self.controller.confirm_reset(state['session_id'],False)
        with self.assertRaises(ValueError):self.controller.confirm_reset('stale-session',True)
        with self.assertRaises(ValueError):self.controller.start('Other','Other',True)

    def test_eight_attempts_no_ninth_and_reset_between_every_program(self):
        self.start()
        for n in range(1,9):
            state=self.confirm()
            self.assertEqual(state['attempts'],n)
            self.assertEqual(state['status'],'exhausted' if n==8 else 'waiting_reset',state)
        self.assertEqual([v['version'] for v in state['versions']],[f'v{i:02d}' for i in range(8)])
        self.assertEqual(len(state['interventions']),8)
        with self.assertRaises(ValueError):self.confirm()
        self.assertFalse(self.runtime.allow_motion)
        context=json.loads(self.model.requests[-1][-1]['content'][0]['text'])
        self.assertEqual(context['experiment']['remaining'],0)
        self.assertTrue(any('feedback' in h for h in context['history']))

    def test_fixture_repairs_actual_executor_error_then_finishes(self):
        self.model=FeedbackFixture();self.start()
        first=self.confirm()
        self.assertEqual(first['status'],'waiting_reset',first)
        self.assertEqual(first['versions'][0]['feedback']['error']['type'],'TypeError')
        self.assertEqual(self.runtime.adapter.executions,0)
        second=self.confirm()
        self.assertEqual(second['status'],'completed',second)
        self.assertEqual(second['attempts'],2)
        self.assertTrue(second['synthetic'])
        self.assertFalse(second['physical_task_success'])
        self.assertGreater(self.runtime.adapter.executions,0)

    def test_restart_preserves_budget_but_never_executes(self):
        self.start();self.confirm()
        before=self.runtime.adapter.executions
        restored=ExperimentController(self.runtime,lambda:self.model)
        self.assertEqual(restored.snapshot()['attempts'],1)
        self.assertEqual(restored.snapshot()['status'],'interrupted')
        self.assertIsNone(restored.state['pending'])
        self.assertIsNone(restored.thread)
        self.assertEqual(self.runtime.adapter.executions,before)
        self.controller=restored
        self.assertEqual(self.confirm()['attempts'],2)

    def test_human_return_uses_runtime_and_does_not_restore_gripper_or_spend_attempt(self):
        state=self.start()
        self.runtime.adapter.q[:]=.01;self.runtime.adapter.gripper=.4
        self.controller.return_to_initial(state['session_id'],True)
        state=self.wait()
        self.assertEqual(state['status'],'waiting_reset',state)
        self.assertEqual(self.runtime.adapter.q.tolist(),[0]*7)
        self.assertEqual(self.runtime.adapter.gripper,.4)
        self.assertEqual(state['attempts'],0)
        self.assertEqual(self.runtime.adapter.executions,1)
        self.runtime.faulted=True
        with self.assertRaises(ValueError):self.controller.return_to_initial(state['session_id'],True)

    def test_pause_during_model_generation_never_dispatches(self):
        self.start()
        entered=threading.Event();release=threading.Event()
        def decide(messages):
            entered.set();release.wait(5)
            return {'kind':'program','reason':'mock','source':'result=set_gripper(.2)'}
        self.model.decide=decide
        self.controller.confirm_reset(self.controller.state['session_id'],True,expected_attempt=0)
        self.assertTrue(entered.wait(5))
        self.controller.pause(self.controller.state['session_id']);release.set()
        state=self.wait()
        self.assertEqual(state['status'],'paused')
        self.assertEqual(state['attempts'],0)
        self.assertEqual(self.runtime.adapter.executions,0)

    def test_invalid_programs_are_bounded_without_spending_attempt(self):
        self.model.decide=lambda _:dict(kind='program',reason='bad',source='import os')
        self.start();state=self.confirm()
        self.assertEqual(state['attempts'],0)
        self.assertEqual(state['status'],'waiting_operator')
        self.assertEqual(state['reason'],'three_invalid_model_responses')

    def test_authorization_only_after_valid_program_and_revoked_before_review(self):
        self.start()
        # Simulate a preceding operator action leaving mock motion enabled.
        self.runtime.allow_motion = True
        events = []
        def decide(request):
            context = json.loads(request[1]['content'][0]['text'])
            experiment = context['experiment']
            policy = experiment['execution_authorization']
            self.assertTrue(policy['task_authorization_recorded'])
            self.assertFalse(policy['human_code_approval_required'])
            self.assertTrue(policy['disabled_during_model_decision_is_expected'])
            self.assertFalse(policy['motion_enabled_now'])
            self.assertFalse(self.runtime.allow_motion)
            self.assertFalse(context['api']['physical_motion_for_generated_programs'])
            self.assertIn('host AST validation and compilation', request[0]['content'])
            events.append(experiment['phase'])
            if experiment['phase'] == 'review':
                return dict(kind='finish', reason='Mock done')
            # First rejected code must never reach authorization or execution.
            return dict(kind='program', reason='mock',
                        source='import os' if events.count('generate') == 1 else 'result = 1')
        original_authorize = self.controller._authorize
        def authorize():
            self.assertEqual(events, ['generate', 'generate'])
            self.assertEqual(self.controller.state['gate']['rejected'], 1)
            self.assertEqual(self.controller.state['history'][-1]['decision']['source'], 'result = 1')
            events.append('authorize')
            original_authorize()
        def execute(source, *args, **kwargs):
            self.assertEqual(source, 'result = 1')
            self.assertTrue(self.runtime.allow_motion)
            events.append('execute')
            return dict(ok=True, calls=[])
        self.model.decide = decide
        with patch.object(self.controller, '_authorize', side_effect=authorize), patch(
                'robol2l_deploy.cap.experiment.ProgramExecutor.execute', side_effect=execute):
            state = self.confirm()
        self.assertEqual(events, ['generate', 'generate', 'authorize', 'execute', 'review'])
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        self.assertFalse(self.runtime.allow_motion)

    def test_three_rejections_never_authorize(self):
        self.start()
        self.model.decide = lambda _: dict(kind='program', reason='bad', source='import os')
        with patch.object(self.controller, '_authorize') as authorize:
            state = self.confirm()
            authorize.assert_not_called()
        self.assertEqual(state['attempts'], 0)
        self.assertFalse(self.runtime.allow_motion)

    def test_review_permission_misdiagnosis_is_returned_to_agent_not_operator(self):
        reviews = []
        def decide(request):
            phase = json.loads(request[1]['content'][0]['text'])['experiment']['phase']
            if phase == 'generate':
                return dict(kind='program', reason='mock attribute error', source='result = get_robot_state().missing_pose')
            reviews.append(request)
            if len(reviews) == 1:
                return dict(kind='assist', reason='当前物理运动未启用，需要操作人员启用',
                            post='AttributeError; fix the program.')
            self.assertTrue(any('assistance_validation_error' in b.get('text', '')
                                for b in request[-1]['content']))
            return dict(kind='program', reason='Repair attribute access after reset',
                        source='result = get_robot_state()', post='Fix attribute access, no hardware fault.')
        self.model.decide = decide
        self.start()
        with patch.object(self.controller, '_authorize', wraps=self.controller._authorize) as authorize:
            state = self.confirm()
            self.assertEqual(authorize.call_count, 1)
        self.assertEqual(state['status'], 'waiting_reset')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(state['gate']['rejected'], 0)
        self.assertEqual(state['assistance_validation']['rejected'], 1)
        self.assertEqual(state['versions'][0]['feedback']['error']['type'], 'AttributeError')
        self.assertIn('Fix attribute', state['versions'][0]['post'])
        self.assertFalse(self.runtime.allow_motion)
        self.assertIsNone(state['pending'])

    def test_repeated_authorization_assist_is_model_protocol_error(self):
        self.start()
        self.model.decide = lambda _: dict(kind='assist', reason='Enable motion',
                                           assist_type='motion_authorization', assist_evidence='active=false')
        with patch.object(self.controller, '_authorize') as authorize:
            state = self.confirm()
            authorize.assert_not_called()
        self.assertEqual(state['status'], 'error')
        self.assertEqual(state['reason'], 'model_assistance_protocol_error')
        self.assertEqual(state['error_category'], 'model_protocol')
        self.assertEqual(state['gate']['rejected'], 0)
        self.assertEqual(state['attempts'], 0)

    def test_evidenced_external_assistance_remains_blocked(self):
        self.start()
        self.model.decide = lambda _: dict(kind='assist', reason='Object is trapped; inspect the scene',
            assist_type='physical_intervention', assist_evidence='Mock image shows trapped object against fixture')
        with patch.object(self.controller, '_authorize') as authorize:
            state = self.confirm()
            authorize.assert_not_called()
        self.assertEqual(state['status'], 'waiting_operator')
        self.assertEqual(state['attempts'], 0)

    def test_fault_or_pause_arriving_during_review_cannot_be_overridden(self):
        for fault in (True, False):
            self.runtime.faulted = False
            self.runtime.paused = False
            self.controller.stop.clear()
            self.start()
            if fault: self.runtime.faulted = True
            else: self.runtime.paused = True
            self.controller._handle(dict(kind='finish', reason='done'), 'review')
            self.assertEqual(self.controller.state['status'], 'waiting_operator' if fault else 'paused')
            self.controller.save('stopped')
        self.runtime.paused = False

    def test_duplicate_confirmation_cannot_start_next_version(self):
        self.start();self.confirm()
        with self.assertRaisesRegex(ValueError,'stale_reset_confirmation'):
            self.controller.confirm_reset(self.controller.state['session_id'],True,expected_attempt=0)
        self.assertEqual(self.controller.state['attempts'],1)

    def test_controller_fault_stops_review_and_cannot_be_cleared_by_confirmation(self):
        self.start()
        def failed(*args,**kwargs):
            self.runtime.faulted=True
            return dict(ok=False,error=dict(code='outcome_unknown',message='mock unknown outcome'),calls=[])
        with patch('robol2l_deploy.cap.experiment.ProgramExecutor.execute',side_effect=failed):
            state=self.confirm()
        self.assertEqual(state['status'],'waiting_operator')
        self.assertEqual(state['attempts'],1)
        self.assertEqual(len(self.model.requests),1)
        with self.assertRaises(ValueError):self.confirm()

    def test_review_draft_is_never_dispatched_and_records_are_kept(self):
        # The human gate is physical reset only: every dispatched program is written
        # after that confirmation, against the fresh observation, never before it.
        self.model=PhaseModel();self.start()
        first=self.confirm()
        entry=first['versions'][0]
        self.assertEqual(entry['source'],'result = "GENERATED"')
        self.assertEqual(entry['pre_a'],'Root cause: stale pose assumption.')
        self.assertEqual(entry['pre_b'],'Expect the TCP to reach the target; risk is a blocked path.')
        self.assertEqual(entry['post'],'Mock arm did not reach the target.')
        self.assertIsNone(first['pending'])
        self.assertEqual(first['status'],'waiting_reset')
        second=self.confirm()
        self.assertEqual([v['source'] for v in second['versions']],['result = "GENERATED"']*2)
        self.assertEqual(self.model.phases,['generate','review','generate','review'])

    def test_experiment_records_are_optional(self):
        # A model that omits PRE/POST must not stall the run or fake a record.
        state=self.start();state=self.confirm()
        self.assertEqual(state['attempts'],1)
        for name in ('pre_a','pre_b','post'):
            self.assertNotIn(name,state['versions'][0])

    def test_rejected_programs_are_counted_on_the_version(self):
        answers=[dict(kind='program',reason='rejected by the machine check',source='import os')]
        def flaky(messages):
            return answers.pop(0) if answers else dict(kind='program',reason='clean',source='result = get_robot_state()')
        self.model.decide=flaky
        self.start();state=self.confirm()
        self.assertEqual(state['attempts'],1)
        self.assertEqual(state['versions'][0]['rejected'],1)
        self.assertEqual(state['versions'][0]['source'],'result = get_robot_state()')

    def test_eighth_attempt_can_finish_without_ninth_execution(self):
        original=self.model.decide
        def final(messages):
            context=json.loads(messages[-1]['content'][0]['text'])
            if context['experiment']['attempts']==8:
                return dict(kind='finish',reason='Mock final assessment')
            return original(messages)
        self.model.decide=final
        self.start()
        for _ in range(8):state=self.confirm()
        self.assertEqual(state['status'],'completed')
        self.assertEqual(len(state['versions']),8)


class ModelSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'experiment-model-settings.json'
        self.profiles=ModelProfiles(self.path,lambda:dict(base_url='https://example.test/v1',model='existing-model'))
    def tearDown(self):self.tmp.cleanup()

    def configure(self,provider='openai'):
        return self.profiles.save(dict(mode='api',provider=provider,reasoning='none',
            profile=dict(base_url='https://example.test/v1',model='test-model',api_key='private-test-key')))

    def test_persist_and_redact_separate_profiles(self):
        self.assertEqual(self.profiles.public()['profiles']['openai']['model'],'existing-model')
        visible=self.configure()
        self.assertNotIn('private-test-key',json.dumps(visible))
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        restored=ModelProfiles(self.path)
        self.assertEqual(restored.read()['profiles']['openai']['api_key'],'private-test-key')
        restored.save(dict(profile={'api_key':''}))
        self.assertTrue(restored.public()['profiles']['openai']['key_saved'])
        self.assertFalse(restored.public()['profiles']['claude']['key_saved'])
        restored.save(dict(clear_key=True))
        self.assertFalse(restored.public()['profiles']['openai']['key_saved'])

    def test_key_round_trip_and_rejected_input_preserves_saved_key(self):
        self.configure()
        token = 'sk-test_AZaz09-._+/='  # synthetic credential, never sent
        body = json.loads(json.dumps({'profile': {'api_key': token}}))
        self.profiles.save(body)
        model = ExperimentAPIModel(ModelProfiles(self.path).read())
        self.assertEqual(model.key, token)
        for bad in ('中文测试凭据', 'sk-test\nheader', 'sk-test space', 'sk-test\x7f'):
            with self.assertRaisesRegex(ModelConfigurationError, '^model_configuration_error_key_format$'):
                self.profiles.save({'profile': {'api_key': bad}})
            self.assertEqual(self.profiles.read()['profiles']['openai']['api_key'], token)
        # Older saved configurations are validated before any request too.
        cfg = self.profiles.read()
        cfg['profiles']['openai']['api_key'] = '中文测试凭据'
        with patch('requests.post') as post:
            with self.assertRaisesRegex(ModelConfigurationError, 'key_format'):
                ExperimentAPIModel(cfg)
            post.assert_not_called()

    def test_request_header_error_is_configuration_error_without_secret(self):
        import requests
        self.configure()
        model = ExperimentAPIModel(self.profiles.read())
        for error in (UnicodeEncodeError('latin-1', '秘密', 0, 2, 'bad'),
                      requests.exceptions.InvalidHeader('private-test-key')):
            with patch('requests.post', side_effect=error), self.assertRaisesRegex(
                    ModelConfigurationError, '^model_configuration_error_request_header$'):
                model.decide([])

    def test_protocols_and_no_secret_in_settings(self):
        messages=[{'role':'system','content':'system'},{'role':'user','content':[
            {'type':'text','text':'task'}, {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,YWJj'}}]}]
        for provider in ('openai','claude'):
            self.configure(provider)
            model=ExperimentAPIModel(self.profiles.read())
            self.assertNotIn('private-test-key',json.dumps(model.settings))
            answer=json.dumps({'kind':'assist','reason':'mock'})
            raw={'choices':[{'message':{'content':answer}}]} if provider=='openai' else {'content':[{'type':'text','text':answer}]}
            response=Mock(ok=True,is_redirect=False);response.json.return_value=raw
            with patch('requests.post',return_value=response) as post:
                self.assertEqual(model.decide(messages)['kind'],'assist')
            sent=post.call_args.kwargs
            self.assertFalse(sent['allow_redirects'])
            if provider=='claude':
                self.assertEqual(sent['json']['messages'][0]['content'][1]['source']['data'],'YWJj')
                self.assertEqual(sent['headers']['x-api-key'],'private-test-key')
            else:self.assertEqual(sent['headers']['Authorization'],'Bearer private-test-key')

    def test_provider_errors_never_echo_key(self):
        self.configure();model=ExperimentAPIModel(self.profiles.read())
        response=Mock(ok=False,is_redirect=False,status_code=401,text='private-test-key')
        with patch('requests.post',return_value=response), self.assertRaisesRegex(RuntimeError,'http_401') as error:
            model.decide([])
        self.assertNotIn('private-test-key',str(error.exception))

    def test_api_timeout_is_a_named_error_and_configurable(self):
        import requests
        self.configure();model=ExperimentAPIModel(self.profiles.read())
        self.assertEqual(model.timeout_s,600)
        with patch('requests.post',side_effect=requests.Timeout()) as post, self.assertRaisesRegex(RuntimeError,'^model_request_timeout$'):
            model.decide([])
        self.assertEqual(post.call_args.kwargs['timeout'],600)
        with patch.dict(os.environ,{'ROBOL2L_MODEL_TIMEOUT_S':'1200'}):
            self.assertEqual(ExperimentAPIModel(self.profiles.read()).timeout_s,1200)

    def test_api_reply_parsing_tolerates_fences_and_prose_but_not_garbage(self):
        from robol2l_deploy.cap.experiment_models import decision_json
        want={'kind':'finish','reason':'done'}
        for text in ('{"kind":"finish","reason":"done"}',
                     '```json\n{"kind":"finish","reason":"done"}\n```',
                     'Here is my decision:\n{"kind":"finish","reason":"done"}\nThanks.'):
            self.assertEqual(decision_json(text),want,text)
        for text in ('no json here','[1, 2]','{broken'):
            with self.assertRaises(ValueError):decision_json(text)

    def test_api_profile_reasoning_is_saved_per_profile(self):
        self.configure()
        made=self.profiles.save(dict(create_profile=True,provider='claude',profile_name='Claude 深度',
            profile_reasoning='high',profile=dict(model='m',api_key='k')))
        self.assertEqual(made['profiles'][made['profile_id']]['reasoning'],'high')
        self.assertEqual(made['profiles']['openai']['reasoning'],'none')
        self.assertEqual(made['reasoning'],'none')  # the Codex/global value is untouched
        with self.assertRaisesRegex(ValueError,'invalid_model_settings'):
            self.profiles.save(dict(profile_id=made['profile_id'],profile_reasoning='extreme'))

    def test_experiment_surfaces_model_failure_codes_not_bare_exception_names(self):
        for error,expected in ((ModelConfigurationError('model_configuration_error_key_format'),'model_configuration_error_key_format'),
                               (RuntimeError('model_request_timeout'),'model_request_timeout'),
                               (RuntimeError('codex_request_timeout'),'codex_request_timeout'),
                               (RuntimeError('model_request_failed_http_429'),'model_request_failed_http_429'),
                               (RuntimeError('provider said: secret-token-123'),'RuntimeError')):
            with tempfile.TemporaryDirectory() as tmp:
                runtime=StationRuntime(MockAdapter(),Path(tmp)/'runtime')
                class Failing:
                    label='failing'
                    def decide(self,messages,error=error):raise error
                model=Failing()
                controller=ExperimentController(runtime,lambda:model)
                try:
                    controller.start('Move mock object','Object reaches target',True);controller.thread.join(15)
                    controller.confirm_reset(controller.state['session_id'],True,'',0);controller.thread.join(15)
                    state=controller.snapshot()
                    self.assertEqual(state['reason'],expected)
                    if isinstance(error, ModelConfigurationError):
                        self.assertEqual(state['error_category'], 'model_configuration')
                        self.assertEqual(state['status'], 'error')
                        self.assertEqual(state['gate']['rejected'], 0)
                        self.assertFalse(any('validation_error' in h for h in state['history']))
                    self.assertEqual(state['attempts'],0)
                    self.assertNotIn('secret-token-123',json.dumps(state))
                finally:runtime.close()

    def test_named_profiles_keep_multiple_accounts_and_selected_name_after_restart(self):
        self.configure()
        first=self.profiles.save(dict(create_profile=True,provider='openai',profile_name='OpenAI 备用',
            profile=dict(base_url='https://backup.example.test/v1',model='backup-model',api_key='backup-key')))
        key=first['profile_id']
        second=self.profiles.save(dict(create_profile=True,provider='claude',profile_name='Claude 实验账号',
            profile=dict(model='claude-test',api_key='claude-key')))
        self.assertEqual(len(second['profiles']),4)
        self.assertNotIn('backup-key',json.dumps(second))
        self.profiles.save(dict(profile_id=key,profile_name='OpenAI 备用重命名'))
        restored=ModelProfiles(self.path)
        self.assertEqual(restored.public()['profile_id'],key)
        self.assertEqual(restored.read()['profiles'][key]['api_key'],'backup-key')
        self.assertEqual(restored.read()['profiles']['openai']['api_key'],'private-test-key')
        model=restored.model(synthetic=True)
        self.assertEqual(model.settings['profile_name'],'OpenAI 备用重命名')
        self.assertEqual(model.key,'backup-key')
        self.assertEqual(model.profile['model'],'backup-model')
        with self.assertRaisesRegex(ValueError,'already_exists'):
            restored.save(dict(create_profile=True,profile_name='Claude 实验账号'))
        with self.assertRaisesRegex(ValueError,'not_found'):
            restored.save(dict(profile_id='missing'))

    def test_delete_profile_needs_confirmation_and_never_strands_the_active_one(self):
        self.configure()
        created=self.profiles.save(dict(create_profile=True,provider='claude',profile_name='要删除的 / Scratch',
            profile=dict(model='scratch-model',api_key='scratch-key')))
        key=created['profile_id']
        self.assertEqual(created['profile_id'],key)
        for body in (dict(delete_profile_id=key),
                     dict(delete_profile_id=key,confirmed=False),
                     dict(delete_profile_id=key,confirmed=True,unexpected='x')):
            with self.assertRaisesRegex(ValueError,'explicit_profile_delete_confirmation_required'):
                self.profiles.delete(body)
        with self.assertRaisesRegex(ValueError,'not_found'):
            self.profiles.delete(dict(delete_profile_id='missing',confirmed=True))
        # `key` is the active profile, so deleting it must name a replacement.
        with self.assertRaisesRegex(ValueError,'select_another_profile'):
            self.profiles.delete(dict(delete_profile_id=key,confirmed=True))
        with self.assertRaisesRegex(ValueError,'select_another_profile'):
            self.profiles.delete(dict(delete_profile_id=key,profile_id=key,confirmed=True))
        visible=self.profiles.delete(dict(delete_profile_id=key,profile_id='openai',confirmed=True))
        self.assertNotIn(key,visible['profiles'])
        self.assertEqual(visible['profile_id'],'openai')
        self.assertNotIn('scratch-key',json.dumps(visible))
        restored=ModelProfiles(self.path)
        self.assertNotIn('scratch-key',self.path.read_text())
        self.assertEqual(restored.read()['profiles']['openai']['api_key'],'private-test-key')

    def test_cannot_delete_the_last_remaining_profile(self):
        self.configure()
        value=self.profiles.read()
        for name in [k for k in value['profiles'] if k!='openai']: del value['profiles'][name]
        value['profile_id']='openai'
        self.profiles._write(value)
        with self.assertRaisesRegex(ValueError,'cannot_delete_last_model_profile'):
            self.profiles.delete(dict(delete_profile_id='openai',profile_id='openai',confirmed=True))

    def test_legacy_two_profile_migration_preserves_credentials(self):
        self.configure('claude')
        value=self.profiles.read()
        value.pop('profile_id');value.pop('schema_version')
        for p in value['profiles'].values():
            for name in ('name','provider','reasoning'):p.pop(name)
        self.path.write_text(json.dumps(value))
        migrated=ModelProfiles(self.path)
        self.assertEqual(migrated.read()['profile_id'],'claude')
        self.assertEqual(migrated.read()['profiles']['claude']['api_key'],'private-test-key')
        self.assertEqual(migrated.public()['profiles']['claude']['name'],'Claude 默认 / Default')


class ExperimentHTTPTests(unittest.TestCase):
    def setUp(self):
        import requests
        from franka_player.core import Console
        from franka_player.server import Server, handler
        from robol2l_deploy.web import hardware_handler
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.runtime=StationRuntime(MockAdapter(),root/'runtime')
        self.console=Console(root/'console')
        self.server=Server(('127.0.0.1',0),hardware_handler(handler(self.console),self.runtime,experiment_root=root/'shared'))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.client=requests.Session();self.client.trust_env=False
        self.url='http://127.0.0.1:'+str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.runtime.close();self.console.shutdown();self.client.close();self.tmp.cleanup()

    def post(self,action,body,expected=200):
        response=self.client.post(self.url+'/api/hardware/experiment/'+action,json=body,headers={'X-Console-Request':'1'},timeout=10)
        self.assertEqual(response.status_code,expected,response.text)
        return response.json()

    def wait(self):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            state=self.client.get(self.url+'/api/hardware/experiment/state',timeout=5).json()
            if not state['busy']:return state
            time.sleep(.02)
        self.fail('experiment HTTP lifecycle did not settle')

    def test_browser_routes_fixture_flow_and_access_checks(self):
        page=self.client.get(self.url+'/hardware').text
        self.assertLess(page.index('data-panel="cap-panel"'),page.index('data-panel="experiment-panel"'))
        self.assertLess(page.index('data-panel="experiment-panel"'),page.index('class="tools-menu"'))
        self.assertEqual(self.client.get(self.url+'/experiment.js').status_code,200)
        response=self.client.post(self.url+'/api/hardware/experiment/start',json={})
        self.assertEqual(response.status_code,403)
        self.post('settings',{'mode':'fixture'})
        self.post('start',{'goal':'Mock reach','criteria':'Mock pose and gripper target','confirmed':True},202)
        state=self.wait();session=state['session_id']
        self.assertEqual(state['status'],'waiting_reset')
        image=self.client.get(self.url+'/api/hardware/experiment/image',params={'session':session,'file':'initial-0.jpg'})
        self.assertEqual(image.status_code,200)
        self.post('settings',{'mode':'codex'},409)
        response=self.client.post(self.url+'/api/hardware/cap/start',json={'model_mode':'fixture'},headers={'X-Console-Request':'1'})
        self.assertEqual(response.status_code,409)
        for expected in ('waiting_reset','completed'):
            current=self.wait()
            self.post('confirm-reset',{'session_id':session,'confirmed':True,'note':'mock reset','expected_attempt':current['attempts']},202)
            self.assertEqual(self.wait()['status'],expected)
        self.assertEqual(self.wait()['attempts'],2)

    def test_settings_dont_return_secret_or_leak_through_images(self):
        result=self.post('settings',dict(mode='api',profile=dict(api_key='test-persistent-secret',model='test')))
        self.assertNotIn('test-persistent-secret',json.dumps(result))
        self.assertNotIn('test-persistent-secret',(self.runtime.directory/'events.jsonl').read_text())
        response=self.client.get(self.url+'/api/hardware/experiment/image',params={'session':'../shared','file':'experiment-model-settings.json'})
        self.assertEqual(response.status_code,409)

    def test_delete_profile_route_is_guarded_and_locked_during_an_experiment(self):
        created=self.post('settings',dict(create_profile=True,provider='claude',profile_name='要删除的 / Scratch',
            profile=dict(model='scratch',api_key='delete-route-secret')))
        key=created['profile_id']
        self.post('delete-profile',{'delete_profile_id':key},409)
        self.post('delete-profile',{'delete_profile_id':key,'profile_id':key,'confirmed':True},409)
        self.post('settings',{'mode':'fixture'})
        self.post('start',{'goal':'Mock reach','criteria':'Mock pose target','confirmed':True},202)
        self.wait()
        # Model settings are locked while an experiment is live.
        self.post('delete-profile',{'delete_profile_id':key,'profile_id':'openai','confirmed':True},409)
        self.post('end',{'session_id':self.wait()['session_id']})
        visible=self.post('delete-profile',{'delete_profile_id':key,'profile_id':'openai','confirmed':True})
        self.assertNotIn(key,visible['profiles'])
        self.assertNotIn('delete-route-secret',json.dumps(visible))
        self.assertNotIn('delete-route-secret',(self.runtime.directory/'events.jsonl').read_text())


if __name__=='__main__':unittest.main()
