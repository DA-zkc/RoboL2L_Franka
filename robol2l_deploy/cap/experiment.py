"""Single-task physical experiments: reset confirmation before each of eight versions.

This is orchestration only. Every motion, including human-requested return, uses
the installed Runtime and public API. Loading records never launches anything.
"""
import ast
import copy
import json
import threading
import time
from pathlib import Path
from uuid import uuid4

from ..contracts import TaskContext
from .program import ProgramExecutor, compact
from .model import messages
from .session import decision
from .storage import write_json

TERMINAL = {'completed', 'exhausted', 'stopped'}
WAITING = {'waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'}
POLICY = '''\nEXPERIMENT PROTOCOL (overrides the general continuation/revision policy):
One fixed physical task, at most eight executed programs v00..v07. No seed sweeps,
training, ablations or unseen evaluation. Each program is a complete attempt from
the recorded initial scene. Never reset/Home/restore the scene yourself.

ORDER OF EVENTS, every attempt: a human restores the physical scene and confirms
it, THEN the host reads a fresh observation, THEN you write that attempt's program
against that fresh observation. So the scene you are shown is the confirmed
starting scene, not the scene a previous attempt left behind.

AUTHORIZATION ORDER: generate program -> host AST validation and compilation ->
host enables this execution segment through the installed Runtime -> execute ->
host revokes motion authorization before review. The human's task authorization
was recorded at Start; reset confirmation concerns physical readiness, NOT code
approval. There is no additional human code-approval step.
During generation and review, motion_enabled=false, an inactive physical_session,
and physical_motion_for_generated_programs=false are expected current-state
snapshots, NOT evidence that the experiment lacks task authorization. Do not ask
the operator to enable motion solely because of those flags; write the program
using the available public tools. Prior history may contain an assist request
based only on these disabled flags; that is not an unresolved permission blocker.
Do not enable authorization in generated code or assume it is currently active.
The host enables it only after a valid program and fresh dispatch checks. Real
faults, disconnection, unknown outcomes, pauses, missing capabilities and genuine
task ambiguity still require appropriate handling; never bypass them.
ASSIST CONTRACT: kind=assist must include assist_type and assist_evidence strings.
assist_type must be physical_intervention (a concrete unsafe/blocked scene or
hardware problem), task_clarification (an unresolved goal/target ambiguity),
capability_unavailable (a required tool/service is actually unavailable), or
model_configuration (a concrete model service/configuration error).
assist_evidence must identify the actual observation, failed call or missing input.
Never use assist to request motion authorization, code approval or code repair.
Normal inactive authorization flags are not external-intervention evidence.
AttributeError/TypeError and other program errors belong to agent code repair:
in review, record POST and return kind=program to request the next version after
scene reset. Do not ask a human to fix code. For non-assist decisions, omit the
assist fields (or use empty strings if the transport schema requires them).
During review, authorization has been revoked again. Analyse the result without
requesting re-enablement; another version must first pass a fresh reset confirmation.

The human confirms physical device and prop reset only. The human does NOT review,
approve or correct your program, and there is no human code gate: once you return a
program it is checked by machine and dispatched. Whether the code is correct is
your responsibility. Invalid or unparseable programs are rejected by a static
check and returned to you WITHOUT consuming an attempt; after three rejections in
a row the host stops and waits for a human. A program that reaches the executor
counts as an attempt even if planning fails or nothing moves.

Record your reasoning in these optional string fields, which the console shows to
the operator as the experiment record:
  pre_a - the root cause you identified and what you changed for this version.
  pre_b - what you predict will happen, and the risks you accept.
  post  - at review time, what the feedback and fresh images actually show.
Keep `reason` as a short summary; put the detail in these fields.

Programs may have multiple public calls. After an execution, inspect the fresh
feedback and images: return finish only if they support completion, assist if
blocked, otherwise return a program to request one more attempt. At review time
`source` is still required by the response schema but is NOT dispatched: the host
discards it and asks you again after the next human reset confirmation, so every
dispatched program is written against a confirmed scene. Keep it short there and
put your findings in `post`. At eight attempts you may only assess the outcome;
a ninth program is never dispatched.
An AI finish is an AI-reported outcome, not independent physical verification.
'''
RECORDS = ('pre_a', 'pre_b', 'post')
DECISION_FIELDS = RECORDS + ('assist_type', 'assist_evidence')
EXTERNAL_ASSISTANCE = {'physical_intervention', 'task_clarification', 'capability_unavailable', 'model_configuration'}


class AssistanceProtocolError(ValueError):
    pass


class ExperimentController:
    def __init__(self, runtime, model_factory, directory=None):
        self.runtime = runtime
        self.model_factory = model_factory
        self.directory = Path(directory) if directory else runtime.directory / 'experiments'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.thread = None
        self.stop = threading.Event()
        self.state = None
        self.folder = None
        paths = list(self.directory.glob('*/experiment.json'))
        if paths:
            path = max(paths, key=lambda p: p.stat().st_mtime_ns)
            self.folder = path.parent
            self.state = json.loads(path.read_text())
            if self.state['status'] not in TERMINAL:
                self.state['history'].append({'restart_interruption': {
                    'previous_status': self.state['status'], 'attempts_reserved': self.state['attempts'],
                    'unfinished_versions': [v for v in self.state['versions'] if v['status'] != 'finished'],
                    'instruction': 'Do not replay. Human must inspect device and restore scene before continuing.'}})
                self.state.update(status='interrupted', reason='process_restarted_no_replay', pending=None)
                self.save()

    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def active(self):
        return bool(self.state and self.state['status'] not in TERMINAL)

    def save(self, status=None, **changes):
        with self.lock:
            if status:
                self.state['status'] = status
                self.state['events'].append(dict(time=time.time(), status=status, attempt=self.state['attempts']))
            self.state.update(changes)
            write_json(self.folder / 'experiment.json', self.state)

    def snapshot(self):
        with self.lock:
            result = copy.deepcopy(self.state) if self.state else {'status': 'idle', 'attempts': 0}
            result['busy'] = self.busy()
            result['maximum_attempts'] = 8
            return result

    def _launch(self, fn):
        if self.busy(): raise ValueError('experiment_busy')
        self.stop.clear()
        def work():
            try:
                fn()
            except Exception as error:
                # Do not persist provider response bodies, URLs with secrets or headers.
                # These prefixes are fixed internal codes, safe to surface: without
                # them a timeout reaches the operator as a bare "RuntimeError".
                reason = str(error) if str(error).startswith(
                    ('model_configuration_error_', 'model_request_failed_http_', 'model_request_timeout', 'model_transport_failed',
                     'api_key_missing', 'model_name_missing', 'codex_', 'model_assistance_protocol_error')
                ) else type(error).__name__
                self.save('waiting_operator' if self.runtime.faulted else 'error', reason=reason,
                          error_category='model_configuration' if reason.startswith('model_configuration_error_') else 'model_protocol' if reason == 'model_assistance_protocol_error' else 'execution_or_service')
            finally:
                self._revoke()
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        return {'accepted': True, 'session_id': self.state['session_id']}

    def _revoke(self):
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = False
        else:
            from ..physical import revoke
            revoke(self.runtime)

    def _authorize(self):
        if self.stop.is_set() or self.runtime.faulted or self.runtime.paused or self.runtime.closed:
            raise ValueError('station_faulted_or_paused')
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = True
        else:
            from ..physical import authorize
            authorize(self.runtime, self.context().task_name, self.state['authorization'])

    def context(self):
        return TaskContext('physical-experiment', 0, 'experiment-' + self.state['session_id'],
            self.state['goal'] + '\nCompletion criteria: ' + self.state['criteria'],
            'single-task', {'maximum_attempts': 8, **self.state.get('task_metadata', {})})

    def observe(self, name):
        observation = self.runtime.get_observation()
        value = dict(observation=compact(observation), observation_id=next(reversed(self.runtime.observations)),
                     device_binding=self.runtime.adapter.device_binding(), time=time.time())
        # Retain visible initial/after images independent of the live observation cache.
        import cv2
        value['images'] = []
        for index, (camera, frame) in enumerate(observation.cameras.items()):
            filename = name + '-' + str(index) + '.jpg'
            cv2.imwrite(str(self.folder / filename), cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR))
            value['images'].append(dict(camera=camera, file=filename))
        write_json(self.folder / (name + '.json'), value)
        return observation, value

    def start(self, goal, criteria, confirmed, authorization='', task_metadata=None):
        with self.lock:
            if self.busy() or self.active(): raise ValueError('experiment_already_active')
            if confirmed is not True: raise ValueError('experiment_confirmation_required')
            if not all(isinstance(x, str) and x.strip() for x in (goal, criteria)):
                raise ValueError('task_and_completion_criteria_required')
            if self.runtime.faulted or self.runtime.paused or self.runtime.closed: raise ValueError('station_unavailable')
            model = self.model_factory()  # Validate settings before capturing an experiment.
            if getattr(model, 'label', '') == 'feedback_fixture_not_llm' and self.runtime.adapter.synthetic:
                task_metadata = {'target_position_m': [0, 0, .31], 'gripper_position': .5}
            session = uuid4().hex
            self.folder = self.directory / session
            self.folder.mkdir()
            self.state = dict(session_id=session, status='capturing', goal=goal, criteria=criteria,
                authorization=authorization or 'Human started and confirmed this experiment: ' + goal,
                synthetic=self.runtime.adapter.synthetic, physical_task_success=False,
                attempts=0, versions=[], history=[], interventions=[], events=[], pending=None,
                model=getattr(model, 'settings', {'model': model.label}), task_metadata=task_metadata or {})
            self.save('capturing')
            def capture():
                _, initial = self.observe('initial')
                self.save('paused' if self.stop.is_set() else 'waiting_reset', initial=initial, reason='confirm_initial_scene_before_first_attempt')
            return self._launch(capture)

    def check_session(self, session_id):
        if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
        if self.state['synthetic'] != self.runtime.adapter.synthetic: raise ValueError('experiment_device_changed')
        initial = self.state.get('initial')
        if not initial: raise ValueError('initial_capture_missing_start_new_experiment')
        if initial['device_binding'] != self.runtime.adapter.device_binding(): raise ValueError('experiment_device_changed')

    def confirm_reset(self, session_id, confirmed, note='', expected_attempt=None):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True or not isinstance(note, str): raise ValueError('human_reset_confirmation_required')
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_reset_confirmation_refresh_panel')
            if self.runtime.faulted or self.runtime.paused: raise ValueError('station_faulted_or_paused')
            intervention = dict(time=time.time(), kind='human_reset_confirmed', before_attempt=self.state['attempts'], note=note)
            self.state['interventions'].append(intervention)
            self.state['history'].append({'human_intervention': intervention})
            self.save('observing', reason='reset_confirmed', error_category=None)
            return self._launch(self._cycle)

    def _decide(self, model, observation, phase):
        executor = ProgramExecutor(self.runtime, self.context())
        request = messages(executor.api, observation, self.state['history'], {})
        request[0]['content'] += POLICY
        context = json.loads(request[1]['content'][0]['text'])
        context['experiment'] = dict(phase=phase, attempts=self.state['attempts'], remaining=8-self.state['attempts'],
                                     initial=self.state['initial'], reset_confirmed=phase == 'generate',
                                     execution_authorization=dict(
                                         task_authorization_recorded=bool(self.state.get('authorization')),
                                         motion_enabled_now=bool(self.runtime.allow_motion),
                                         enable_at='after_static_validation_and_compilation_before_execution',
                                         revoke_at='after_execution_before_review',
                                         owner='host_installed_runtime',
                                         human_code_approval_required=False,
                                         disabled_during_model_decision_is_expected=True))
        request[1]['content'][0]['text'] = json.dumps(context, ensure_ascii=False)
        # The machine owns program correctness: a static check rejects invalid
        # programs and returns them to the model without consuming an attempt.
        self.save('reviewing' if phase == 'review' else 'generating',
                  gate=dict(phase=phase, rejected=0, last_error=None),
                  assistance_validation=dict(rejected=0, last_error=None))
        for retry in range(3):
            try:
                value = decision(model.decide(request), extra=DECISION_FIELDS)
                if value['kind'] == 'assist':
                    if value.get('assist_type') not in EXTERNAL_ASSISTANCE or not value.get('assist_evidence', '').strip():
                        raise AssistanceProtocolError(
                            'assist_requires_external_problem_type_and_evidence; '
                            'normal_motion_authorization_is_host_managed; '
                            'for_program_errors_return_program_after_POST_for_next_reset')
                if value['kind'] == 'program':
                    from cap_harness.runtime import _ProgramValidator
                    tree = ast.parse(value['source'])
                    _ProgramValidator().visit(tree)
                    compile(tree, '<experiment-program>', 'exec')
                self.state['history'].append({'phase': phase, 'decision': value})
                self.save()
                return value
            except AssistanceProtocolError as error:
                feedback = {'assistance_validation_error': str(error), 'phase': phase, 'rejected_decision': value}
                self.state['history'].append(feedback)
                request[-1]['content'].append({'type': 'text', 'text': json.dumps(feedback)})
                self.save(assistance_validation=dict(
                    rejected=self.state['assistance_validation']['rejected'] + 1, last_error=str(error)))
                if self.stop.is_set(): return {'kind': 'assist', 'reason': 'paused'}
                if retry == 2:
                    raise RuntimeError('model_assistance_protocol_error') from None
            except (ValueError, SyntaxError) as error:
                feedback = {'validation_error': str(error), 'phase': phase}
                self.state['history'].append(feedback)
                request[-1]['content'].append({'type': 'text', 'text': json.dumps(feedback)})
                self.save(gate=dict(phase=phase, rejected=self.state['gate']['rejected'] + 1, last_error=str(error)[:400]))
                if self.stop.is_set(): return {'kind': 'assist', 'reason': 'paused'}
        return {'kind': 'assist', 'reason': 'three_invalid_model_responses'}

    def _records(self, value, names=RECORDS):
        # Experiment records are prompted for but optional; absent stays absent.
        return {name: value[name].strip() for name in names
                if isinstance(value.get(name), str) and value[name].strip()}

    def _handle(self, value, phase):
        if self.runtime.faulted or self.runtime.closed:
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome', pending=None)
            return
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused', pending=None)
            return
        if phase == 'review' and self.state['versions']:
            self.state['versions'][-1].update(self._records(value, ('post',)))
        if value['kind'] == 'finish':
            self.save('completed', reason=value['reason'], outcome='ai_reported_complete', pending=None)
        elif self.state['attempts'] >= 8:
            self.save('exhausted', reason=value['reason'], pending=None)
        elif value['kind'] == 'assist':
            self.save('waiting_operator', reason=value['reason'], pending=None)
        else:
            # Requesting another attempt only moves us back to the human reset gate.
            # The next program is written after that confirmation, against a fresh
            # observation, so a program proposed at review time is never dispatched.
            self.save('waiting_reset', reason=value['reason'], pending=None)

    def _cycle(self):
        # Generation never inherits motion permission from an operator action.
        # A valid program is required before _authorize enables this segment.
        self._revoke()
        observation, before = self.observe('before-' + str(self.state['attempts']))
        model = self.model_factory()
        if self.state['attempts'] >= 8:
            self._handle(self._decide(model, observation, 'review'), 'review')
            return
        value = self._decide(model, observation, 'generate')
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        if value['kind'] != 'program': self._handle(value, 'generate'); return
        self._authorize()
        version = 'v%02d' % self.state['attempts']
        entry = dict(version=version, reason=value['reason'], source=value['source'], before=before,
                     status='dispatched', rejected=self.state.get('gate', {}).get('rejected', 0),
                     **self._records(value, ('pre_a', 'pre_b')))
        self.state['versions'].append(entry)
        self.save('executing', attempts=self.state['attempts']+1, pending=None)
        feedback = ProgramExecutor(self.runtime, self.context()).execute(value['source'], self.folder/version,
                                                                          should_stop=self.stop.is_set)
        self._revoke()
        entry.update(status='finished', feedback=feedback)
        self.state['history'].append(dict(version=version, source=value['source'], reason=value['reason'], feedback=feedback))
        self.save('feedback')
        if self.runtime.faulted or (feedback.get('error') or {}).get('code') == 'outcome_unknown':
            self.save('waiting_operator', reason='runtime_fault_or_unknown_outcome'); return
        observation, after = self.observe('after-' + version)
        entry['after'] = after
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        value = self._decide(model, observation, 'review')
        # Keep the POST record even if a pause lands before dispatch resumes.
        entry.update(self._records(value, ('post',)))
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        self._handle(value, 'review')

    def return_to_initial(self, session_id, confirmed):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True: raise ValueError('explicit_return_confirmation_required')
            if self.runtime.faulted or self.runtime.paused: raise ValueError('station_faulted_or_paused')
            self.state['interventions'].append(dict(time=time.time(), kind='human_requested_arm_return'))
            self.save('returning')
            def move():
                self._authorize()
                executor = ProgramExecutor(self.runtime, self.context())
                tools = executor.api.tools()
                target = self.state['initial']['observation']['robot_state']['joint_positions']['primary']
                with self.runtime.program_lease():
                    plan = tools['plan_motion'](target)
                    result = tools['execute_trajectory'](plan.trajectory) if plan.ok and not self.stop.is_set() else plan
                self.state['interventions'].append(dict(time=time.time(), kind='arm_return_result', result=compact(result)))
                self.save('paused' if self.stop.is_set() else 'waiting_operator' if self.runtime.faulted or not result.ok else 'waiting_reset',
                          reason='restore_gripper_and_objects_manually_then_confirm')
            return self._launch(move)

    def pause(self, session_id):
        with self.lock:
            self.check_session(session_id)
            if self.state['status'] in TERMINAL: raise ValueError('experiment_finished')
            self.stop.set()
            if not self.busy(): self.save('paused', pending=None)
            self.state['interventions'].append(dict(time=time.time(), kind='pause_requested'))
            self.save()

    def end(self, session_id):
        with self.lock:
            if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
            if self.state['status'] in TERMINAL: raise ValueError('experiment_finished')
            if self.busy(): raise ValueError('pause_and_wait_before_ending')
            self.state['interventions'].append(dict(time=time.time(), kind='human_ended_experiment'))
            self.save('stopped', pending=None)
            self._revoke()
