"""Single-task physical experiments with eight measured-motion attempts.

This is orchestration only. Every motion, including human-requested return, uses
the installed Runtime and public API. Loading records never launches anything.
"""
import ast
import copy
import re
import hashlib
import json
import math
import threading
import time
from pathlib import Path
from uuid import uuid4

from robol2l_deploy.cap.request_evidence import ModelCallFailure, MODEL_RETRY_TIMEOUT_S
from robol2l_deploy.common.contracts import TaskContext
from robol2l_deploy.cap.program import ProgramExecutor, compact
from robol2l_deploy.cap.model import messages
from robol2l_deploy.cap.session import decision
from robol2l_deploy.cap.storage import write_json
from robol2l_deploy.cap.attempt_motion import POLICY_NAME
from robol2l_deploy.cap.request_evidence import record_model_call
from robol2l_deploy.cap.model_wait import ModelWaitCancelled

TERMINAL = {'completed', 'exhausted', 'stopped'}
WAITING = {'waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'}
POLICY = '''\nEXPERIMENT PROTOCOL (overrides the general continuation/revision policy):
One fixed physical task, at most eight counted attempts v00..v07. No seed sweeps,
training, ablations or unseen evaluation. Each program is a complete attempt from
the recorded initial scene. Never reset/Home/restore the scene yourself.

ORDER OF EVENTS: when a station fixed initial position is configured, Start
authorizes return of the arm and gripper to that frozen target, then capture of
the actual initial scene and generation of the first program. No second first-round
confirmation is required. Otherwise a mock first attempt starts after scene confirmation. Before
each subsequent attempt with motion or uncertain motion evidence, the human
restores props, clears held objects/contact and authorizes arm and gripper reset;
the host uses Runtime to return to the initial position frozen for this experiment
(or the recorded initial joints for legacy experiments), then restore the
frozen fixed gripper opening (legacy: the experiment's initial opening), and verifies both. Only after
successful reset does the host read a fresh observation and
ask you to write that attempt's program
against that fresh observation. So the scene you are shown is the confirmed
starting scene, not the scene a previous attempt left behind.

MOTION ACCOUNTING: for measured_motion_v1 experiments, one version may contain
many complete programs c001, c002, ... . The host counts a physical attempt when
measured cumulative joint travel or deviation from the fixed initial joint target
reaches 0.02 rad, or measured TCP deviation reaches 0.005 m. A gripper dispatch
also counts, without proving arrival. Planned motion alone does not count.
When experiment.same_scene_retry is present, inspect feedback, explain the
correction in post/pre_a and return a complete revised program for THE SAME
VERSION. The host reuses the original observation, with no reset and no new host
images. It is not a fresh image. Travel accumulates across code revisions.
Missing evidence, failed/unknown actions, fault, pause and external assistance
stop automatic repair. After a counted version, another version always requires
fresh human reset authorization. There is no reset-authorization skip branch.
Legacy experiments retain their recorded executor-based counts, without automatic
reset skipping. Restart never resumes either protocol automatically.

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
For generated task code, the host enables it only after a valid program and fresh
dispatch checks. The separate host-owned arm-and-gripper reset uses explicit human
return authorization and Runtime planning; it does not execute model code. Real
faults, disconnection, unknown outcomes, pauses, missing capabilities and genuine
task ambiguity still require appropriate handling; never bypass them.
ASSIST CONTRACT: kind=assist must include assist_type and assist_evidence strings.
HARDWARE FACTS: use capabilities.gripper_configuration and explicit operator
corrections when identifying installed fingers. Do not assert extensions from
image appearance alone. Configuration identifies the tool; it does not verify
clearance or explain a contact reflex. Distinguish measured faults from hypotheses.
An authorized return confirms arrival, not resolution of a previously requested
scene detail. Use the operator's intervention notes to update your assessment;
do not repeat an assumption contradicted by those notes or hardware configuration.
assist_type must be physical_intervention (a concrete unsafe/blocked scene or
hardware problem), task_clarification (an unresolved goal/target ambiguity),
capability_unavailable (a required tool/service is actually unavailable), or
model_configuration (a concrete model service/configuration error).
assist_evidence must identify the actual observation, failed call or missing input.
Never use assist to request motion authorization, code approval or code repair.
Normal inactive authorization flags are not external-intervention evidence.
AttributeError/TypeError and other program errors belong to agent code repair:
in same_scene_retry, record POST and return a corrected complete program; after
a counted execution request the next version after human-authorized host return. Do not ask a human to fix code. For non-assist decisions, omit the
assist fields (or use empty strings if the transport schema requires them).
During review, authorization has been revoked again. Analyse the result without
requesting re-enablement; another version needs fresh human reset authorization.

The human confirms scene safety and authorizes the host arm-and-gripper reset. The human does NOT review,
approve or correct your program, and there is no human code gate: once you return a
program it is checked by machine and dispatched. Whether the code is correct is
your responsibility. Invalid or unparseable programs are rejected by a static
check and returned to you WITHOUT consuming an attempt; after three rejections in
a row the host stops and waits for a human. Only legacy experiments count every executor entry. New experiments use the
measured-motion accounting above; an uncounted execution stays in the same version.

SPEED: the operator sets a recommended starting speed factor for this run and
it is given to you as experiment.operator_speed_recommendation. Use it as your
default time_dilation_factor for transfers, and go LOWER near contact, during
placement and while holding an object. It is a recommendation, not a host-enforced
cap: the native domain 0<s<=1 still applies and nothing clamps your value, so you
remain responsible for choosing a safe speed and explaining it in your reason.

Record your reasoning in these optional string fields, which the console shows to
the operator as the experiment record:
  pre_a - the root cause you identified and what you changed for this version.
  pre_b - what you predict will happen, and the risks you accept.
  post  - at review time, what the feedback and fresh images actually show.
Keep `reason` as a short summary; put the detail in these fields.

Programs may have multiple public calls. After a counted execution, inspect its fresh
feedback and images (same-scene repairs use the original image): return finish only if they support completion, assist if
blocked, otherwise return a program to request one more attempt. At review time
`source` is still required by the response schema but is NOT dispatched: the host
discards it and asks you again after the next human reset confirmation, so every
dispatched program is written against a confirmed scene. Keep it short there and
put your findings in `post`. At eight attempts you may only assess the outcome;
a ninth program is never dispatched.
FINISH CONTRACT: finish ends the experiment; it does not by itself mean success.
For finish, include task_outcome="success", "failure", or "unknown" and
outcome_evidence describing the observation supporting that assessment.
Use failure when the budget is exhausted and the task remains incomplete.
Success requires nonempty outcome_evidence. Missing outcome is recorded as unknown,
never success. Even explicit success remains AI-reported, not independent physical
verification. For other decision kinds omit these fields or use empty strings.
'''
DEFAULT_SPEED = 0.05
# Reset acceptance only, not a controller fault threshold: 0.5 mm of the
# Franka Hand's 80 mm public stroke. Persist it alongside each reset receipt.
RESET_GRIPPER_TOLERANCE = 0.5 / 80.
RECORDS = ('pre_a', 'pre_b', 'post')
DECISION_FIELDS = RECORDS + ('assist_type', 'assist_evidence', 'task_outcome', 'outcome_evidence')
EXTERNAL_ASSISTANCE = {'physical_intervention', 'task_clarification', 'capability_unavailable', 'model_configuration'}


def completion_report(value):
    outcome = value.get('task_outcome') or 'unknown'
    evidence = value.get('outcome_evidence', '').strip()
    if outcome not in ('success', 'failure', 'unknown'):
        raise ValueError('invalid_task_outcome')
    if outcome == 'success' and not evidence:
        raise ValueError('success_requires_outcome_evidence')
    return dict(outcome=outcome, evidence=evidence, source='model_decision', independently_verified=False)


def review_outcome(value):
    if value['kind'] == 'assist': return 'blocked'
    if value['kind'] != 'finish': return 'task_incomplete'
    return {'success':'task_complete', 'failure':'task_incomplete', 'unknown':'completion_unverified'}[completion_report(value)['outcome']]


def outcome_view(value):
    """Legacy finish never proves success. Preserve original receipts on disk."""
    value = copy.deepcopy(value)
    for version in value.get('versions', []):
        if version.get('outcome') == 'task_complete' and not version.get('completion_report'):
            version.update(recorded_outcome='task_complete', outcome='completion_unverified')
    if value.get('status') == 'completed' and not value.get('completion_report'):
        value.update(recorded_outcome=value.get('outcome'), outcome='ai_ended_unverified',
                     completion_report=dict(outcome='unknown', evidence='', source='legacy_finish', independently_verified=False))
    return value


class AssistanceProtocolError(ValueError):
    pass


class ExperimentController:
    def __init__(self, runtime, model_factory, directory=None, skills=None):
        self.runtime = runtime
        self._agent_activity = None
        self.model_factory = model_factory
        self.directory = Path(directory) if directory else runtime.directory / 'experiments'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.skills = skills
        self.lock = threading.RLock()
        self._failed_call = None
        self._generation_resume = None
        self._worker_drained = True
        self.thread = None
        self.replay = None
        self.stop = threading.Event()
        # Set only after fault handling released Runtime and the worker has no
        # more device/model work. Video finalization must not block Desk recovery.
        self.desk_recovery_ready = threading.Event()
        self.review_token = None
        self._review_action_lock = threading.Lock()
        self.state = None
        self.folder = None
        # A shared archive is evidence, never a selector for live state. Only
        # this Runtime history directory may nominate its interrupted work.
        store = hashlib.sha256(str(self.directory.resolve()).encode()).hexdigest()
        self.owner_file = runtime.directory / ('experiment-owner-' + store + '.json')
        if self.owner_file.exists():
            owner = json.loads(self.owner_file.read_text())
            for key in ('replay', 'current'):
                session = owner.get(key)
                if session is None: continue
                if not isinstance(session, str) or not re.fullmatch(r'[0-9a-f]{32}', session):
                    raise ValueError('invalid_experiment_owner')
                folder = self.directory / session
                path = folder / 'experiment.json'
                if not path.exists(): continue  # Archive explicitly deleted.
                record = json.loads(path.read_text())
                if record['session_id'] != session: raise ValueError('invalid_experiment_owner')
                if key == 'replay':
                    for entry in record.get('versions', []):
                        for replay in entry.get('replays', []):
                            if replay.get('id') == owner.get('replay_id') and replay['status'] in ('returning', 'observing', 'executing'):
                                replay.update(status='interrupted', reason='process_restarted_no_replay')
                                write_json(path, record)
                    continue
                if record['status'] in TERMINAL: continue
                self.folder, self.state = folder, record
                self.state['history'].append({'restart_interruption': {
                    'previous_status': record['status'], 'attempts_reserved': record['attempts'],
                    'unfinished_versions': [v for v in record['versions'] if v['status'] != 'finished'],
                    'instruction': 'Do not replay. Human must inspect device and restore scene before continuing.'}})
                if self.state.pop('end_requested', False):
                    self.save('stopped', reason='operator_end_before_restart_no_replay', pending=None)
                else:
                    self.save('interrupted', reason='process_restarted_no_replay', pending=None)
            self._own(self.state)

    def _own(self, current, replay=None):
        write_json(self.owner_file, dict(current=current['session_id'] if current else None,
                                         replay=self.state['session_id'] if replay else None,
                                         replay_id=replay['id'] if replay else None))

    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def desk_busy(self):
        return self.busy() and not self.desk_recovery_ready.is_set()

    def active(self):
        return self.replay is not None or bool(self.state and self.state['status'] not in TERMINAL)

    def step(self, node):
        """Record passing through one node of the console's flow graph.

        Statuses alone cannot drive that graph: PLAN, GATE, SUCCESS, BUDGET,
        NEXT and DONE have no status of their own, so without this they would
        never light up and the trace would look like it skipped them.
        """
        with self.lock:
            if not self.state: return
            steps = self.state.setdefault('steps', [])
            steps.append({'node': node, 'time': time.time(), 'attempt': self.state['attempts']})
            del steps[:-240]
            write_json(self.folder / 'experiment.json', self.state)

    def save(self, status=None, **changes):
        with self.lock:
            if status:
                if self.state.get('end_requested'): status = 'ending'
                self.state['status'] = status
                self.state['events'].append(dict(time=time.time(), status=status, attempt=self.state['attempts']))
            self.state.update(changes)
            write_json(self.folder / 'experiment.json', self.state)

    def current_agent_activity(self):
        value = self._agent_activity
        state = self.state or {}
        if (not value or value['session_id'] != state.get('session_id') or
                state.get('status') not in ('generating', 'reviewing') or self.stop.is_set()):
            return {}
        return dict(value)

    def snapshot(self):
        with self.lock:
            result = outcome_view(self.state) if self.state else {'status': 'idle', 'attempts': 0}
            if result['status'] in TERMINAL | {'interrupted'}:
                # Preserve evidence in record(), while keeping active controls clean.
                for key in ('error_category', 'camera_failure', 'same_scene_retry'):
                    result.pop(key, None)
                if result['status'] == 'stopped': result.pop('reason', None)
                if (result.get('model_failure') or {}).get('status') == 'failed':
                    result.pop('model_failure')
            result['busy'] = self.busy()
            result['desk_busy'] = self.desk_busy()
            result['review_token'] = None if self.stop.is_set() else self.review_token
            result['initial_position_config'] = self.runtime.initial_position_status()
            queued = self._next_position_store()
            result['next_experiment_initial_position'] = queued.snapshot() if queued else None
            result['idle_reset_supported'] = True
            result['bound_start_supported'] = True
            result['recording_channels'] = ['color', 'depth']
            result['version_replay_supported'] = True
            result['active_replay_id'] = (self.replay or {}).get('id')
            if self.replay is not None:
                result['active_replay_version'] = self.replay['version']
                result['status'] = 'ending' if self.replay.get('end_requested') else self.replay['status']
            result['maximum_attempts'] = 8
            result['authorized_reset_supported'] = True
            result['gripper_reset_supported'] = True
            result['no_motion_retry_supported'] = False
            result['motion_attempts_supported'] = True
            result['start_returns_before_capture'] = True
            result['historical_replay_supported'] = True
            result['operator_summary_supported'] = True
            result['independent_reset_speed_supported'] = True
            result['model_wait_cancellation_supported'] = True
            result['model_retry_supported'] = self._can_retry_model()
            result['model_failure_blocks_reset'] = self._model_blocks_reset()
            result['initialization_retry_available'] = self._can_retry_init()
            result['review_timeout_s'] = 300
            result['review_retry_supported'] = self._can_retry_review()
            result['desk_panel_supported'] = True
            result['execution_fci_supported'] = True
            result['operator_note_supported'] = True
            # Derive from the recorded decision, including older experiments.
            # Never label a hardware/error stop as a model request.
            result['assistance_request'] = None
            if result['status'] == 'waiting_operator' and not result.get('fault_handling'):
                latest = next((h for h in reversed(result.get('history', [])) if 'decision' in h), {})
                decision = latest.get('decision', {})
                if (decision.get('kind') == 'assist' and decision.get('reason') == result.get('reason')
                        and decision.get('assist_type') in EXTERNAL_ASSISTANCE):
                    result['assistance_request'] = dict(type=decision['assist_type'],
                        reason=decision['reason'], evidence=decision.get('assist_evidence', ''),
                        phase=latest.get('phase'), source='model_decision')
            return result

    def _launch(self, fn):
        if self.busy(): raise ValueError('experiment_busy')
        self._worker_drained = False
        self.desk_recovery_ready.clear()
        self.stop = threading.Event()
        def work():
            try:
                with self.runtime.dispatch_boundary(self.stop.is_set):
                    fn()
            except ModelCallFailure as error:
                self.save('error', reason=error.code, error_category=('model_configuration' if error.code.startswith('model_configuration_error_') else 'model_request'), pending=None)
            except ModelWaitCancelled:
                self.save('paused', reason='model_wait_cancelled', pending=None, error_category=None)
            except Exception as error:
                from robol2l_deploy.cameras import CameraUnavailable
                if isinstance(error,CameraUnavailable):
                    self.save('error',reason=error.code,error_category='camera',
                              camera_failure=dict(camera=error.camera,reason=error.reason,diagnostics=error.diagnostics))
                    return
                # Do not persist provider response bodies, URLs with secrets or headers.
                # These prefixes are fixed internal codes, safe to surface: without
                # them a timeout reaches the operator as a bare "RuntimeError".
                reason = str(error) if str(error).startswith(
                    ('model_configuration_error_', 'model_request_failed_http_', 'model_request_timeout', 'model_transport_failed',
                     'model_requests_still_finishing', 'api_key_missing', 'model_name_missing', 'codex_', 'model_assistance_protocol_error', 'model_response_validation_failed')
                ) else type(error).__name__
                self.save('waiting_operator' if self.runtime.faulted else 'error', reason=reason,
                          error_category='model_configuration' if reason.startswith('model_configuration_error_') else 'model_protocol' if reason in ('model_assistance_protocol_error','model_response_validation_failed') else 'execution_or_service')
            finally:
                try:
                    self._revoke()
                finally:
                    with self.lock:
                        self._worker_drained = True
                        if self.state and self.state.get('end_requested'):
                            self._finish_end()
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        return {'accepted': True, 'session_id': self.state['session_id']}

    def _revoke(self):
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = False
        else:
            from robol2l_deploy.physical import revoke
            revoke(self.runtime)

    def _authorize(self):
        if self.stop.is_set() or self.runtime.faulted or self.runtime.paused or self.runtime.closed:
            raise ValueError('station_faulted_or_paused')
        if self.runtime.adapter.synthetic:
            self.runtime.allow_motion = True
        else:
            from robol2l_deploy.physical import authorize
            authorize(self.runtime, self.context().task_name, self.state['authorization'])

    def _executor(self):
        executor = ProgramExecutor(self.runtime, self.context())
        reference = self.state.get('initial_position') or {}
        if reference and self.state.get('record_schema') == 2:
            executor.api.environment.experiment_home = reference
        return executor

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
            if not cv2.imwrite(str(self.folder / filename), cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR)):
                raise OSError('experiment_snapshot_write_failed')
            value['images'].append(dict(camera=camera, file=filename))
        write_json(self.folder / (name + '.json'), value)
        return observation, value

    def _next_position_store(self):
        from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
        station = self.runtime.initial_position_store
        if station is None:
            return None
        return InitialPositionStore(station.path.with_name(station.path.stem + '-next-experiment.json'),
                                    station.identity, station.synthetic)

    def capture_next_position(self, confirmed, *, use_current_gripper=False):
        from robol2l_deploy.platforms.franka.initial_position import digest, valid_gripper
        with self.lock, self.runtime.lease():
            if confirmed is not True:
                raise ValueError('initial_position_confirmation_required')
            if type(use_current_gripper) is not bool:
                raise ValueError('invalid_gripper_reference_selection')
            if self.active() or self.busy() or self.runtime.allow_motion or self.runtime.faulted:
                raise ValueError('initial_position_requires_idle_read_only_station')
            fixed = self.runtime.fixed_initial_position()
            if not fixed or not valid_gripper(fixed.get('gripper_positions')):
                raise ValueError('fixed_initial_gripper_missing_save_position_again')
            store = self._next_position_store()
            state = self.runtime.get_robot_state()
            reference = store.measurement(state)
            reference.pop('sha256')
            reference.update(scope='next_experiment', station_reference_sha256=fixed['sha256'],
                             measured_gripper_positions=reference['gripper_positions'],
                             gripper_positions=reference['gripper_positions'] if use_current_gripper else fixed['gripper_positions'],
                             gripper_target_source='current_measurement' if use_current_gripper else 'station_reference')
            reference['sha256'] = digest(reference)
            write_json(store.path, reference)
            self.runtime.event('human_next_experiment_position_saved', reference=reference, motion_sent=False)
            return dict(reference=reference, motion_sent=False)

    def start(self, goal, criteria, confirmed, authorization='', task_metadata=None, speed_factor=None,
              record_cameras=None, reset_speed_factor=0.3, reference_library=None, expected_target_sha256=None):
        with self.lock:
            if self.busy() or self.active(): raise ValueError('experiment_already_active')
            if confirmed is not True: raise ValueError('experiment_confirmation_required')
            if not all(isinstance(x, str) and x.strip() for x in (goal, criteria)):
                raise ValueError('task_and_completion_criteria_required')
            cameras = list(record_cameras or [])
            from robol2l_deploy.cap.recording import recording_streams
            recording_streams(cameras, self.runtime.adapter.cameras)
            speed = DEFAULT_SPEED if speed_factor is None else speed_factor
            if not isinstance(speed, (int, float)) or isinstance(speed, bool) or not 0 < speed <= 1:
                raise ValueError('speed_factor_must_be_above_0_and_at_most_1')
            if (isinstance(reset_speed_factor, bool) or not isinstance(reset_speed_factor, (int, float))
                    or not math.isfinite(reset_speed_factor) or not 0 < reset_speed_factor <= 1):
                raise ValueError('reset_speed_factor_must_be_above_0_and_at_most_1')
            initial_position = self.runtime.fixed_initial_position()
            queued = self._next_position_store()
            override = queued.load() if queued else None
            if override:
                if (override.get('scope') != 'next_experiment'
                        or override.get('station_reference_sha256') != initial_position['sha256']):
                    raise ValueError('next_experiment_position_station_reference_changed')
                initial_position = override
            if expected_target_sha256 is not None and expected_target_sha256 != ((initial_position or {}).get('sha256') or ''):
                raise ValueError('Starting pose changed. Inspect the saved pose and confirm again.')
            if initial_position:
                opening = initial_position.get('gripper_positions', {}).get('primary')
                if type(opening) not in (int, float) or not math.isfinite(opening) or not 0 <= opening <= 1:
                    raise ValueError('fixed_initial_gripper_missing_save_position_again')
            model = self.model_factory()  # Validate settings before capturing an experiment.
            if getattr(model, 'label', '') == 'feedback_fixture_not_llm' and self.runtime.adapter.synthetic:
                task_metadata = {'target_position_m': [0, 0, .31], 'gripper_position': .5}
            # Last, so a rejected model or form leaves the station exactly as it was.
            if initial_position:
                self._validate_frozen_reference(initial_position, start_read=True)
            if reference_library is not None and not isinstance(reference_library, str):
                raise ValueError('skill_library_name_required')
            if reference_library and not self.skills:
                raise ValueError('skill_library_not_found')
            frozen = self.skills.prompt_block(reference_library) if self.skills else None
            acknowledged = self._acknowledge('human_started_experiment')
            session = uuid4().hex
            self.folder = self.directory / session
            self.folder.mkdir()
            if override:
                # Claim before any worker can run. A crash cannot apply this to a second run.
                queued.path.rename(self.folder / 'one-time-initial-position.json')
            self._failed_call = self._generation_resume = None
            self.state = dict(session_id=session, status='capturing', goal=goal, criteria=criteria,
                authorization=authorization or 'Human started and confirmed this experiment: ' + goal,
                synthetic=self.runtime.adapter.synthetic, physical_task_success=False,
                attempts=0, versions=[], history=[], events=[], pending=None, steps=[],
                initial=None, initial_position=initial_position, record_schema=2, attempt_policy=POLICY_NAME,
                start_policy='return_then_capture' if initial_position else 'legacy_capture_only',
                reset_speed_factor=float(reset_speed_factor),
                reference_material=self._freeze_reference(frozen),
                interventions=[dict(time=time.time(), kind='human_started_experiment', fault_acknowledged=True,
                                    acknowledged_robot_state=acknowledged)] if acknowledged else [],
                speed_factor=float(speed), record_cameras=cameras, tags=[],
                model=getattr(model, 'settings', {'model': model.label}), task_metadata=task_metadata or {})
            if getattr(model,'label','') in ('official_api_coding_agent','codex_chatgpt_coding_agent'):
                self.state['player_protocol'] = 'franka_player_prompt_v2'
            self.save('capturing')
            self._own(self.state)
            self.runtime.begin_experiment_scope(session)
            for node in ('START', 'SETUP', 'CLICK'): self.step(node)
            def capture():
                if initial_position:
                    self.step('RESET')
                    self.save('returning')
                    if not self._return_robot():
                        return
                if self.stop.is_set() or self.runtime.paused:
                    self.save('paused'); return
                self.step('SNAP')
                _, initial = self.observe('initial')
                if initial_position:
                    self.save('observing', initial=initial, fixed_initial_observed=True)
                    self._cycle()
                else:
                    self.save('waiting_reset', initial=initial, reason='confirm_initial_scene_before_first_attempt')
            return self._launch(capture)

    def check_session(self, session_id):
        if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
        if self.state['synthetic'] != self.runtime.adapter.synthetic: raise ValueError('experiment_device_changed')
        reference = self.state.get('initial_position')
        if self.runtime.initial_position_store is not None and self.state.get('record_schema') != 2:
            current = self.runtime.fixed_initial_position()
            if not reference or reference['sha256'] != current['sha256']:
                raise ValueError('experiment_initial_position_changed_start_new')
        if reference and self.state.get('record_schema') == 2:
            self._validate_frozen_reference(reference)
        initial = self.state.get('initial')
        if not initial:
            if reference and self.state.get('record_schema') == 2: return
            raise ValueError('initial_capture_missing_start_new_experiment')
        if initial['device_binding'] != self.runtime.adapter.device_binding(): raise ValueError('experiment_device_changed')

    def _validate_frozen_reference(self, reference, *, start_read=False):
        from robol2l_deploy.platforms.franka.initial_position import digest
        data = {k: v for k, v in reference.items() if k != 'sha256'}
        store = self.runtime.initial_position_store
        if reference.get('sha256') != digest(data) or (store and reference.get('identity') != store.identity):
            raise ValueError('initial_position_invalid_or_station_changed')
        state = self.runtime.read_experiment_start_state() if start_read else self.runtime.get_robot_state()
        self.runtime.validate_initial_position(reference, state)

    def record_unlock(self, receipt):
        """Keep the actual Desk brake result, including failures, in the live run."""
        with self.lock:
            if not self.state or self.state['status'] in TERMINAL: return
            self.state['interventions'].append(dict(time=time.time(), kind='human_joint_unlock_result',
                                                    receipt=compact(receipt)))
            self.save()

    def record_desk_action(self, action, receipt):
        with self.lock:
            if not self.state or self.state['status'] in TERMINAL: return
            self.state['interventions'].append(dict(time=time.time(), kind='human_desk_action',
                                                   action=action, receipt=compact(receipt)))
            self.save()

    def record_manual_gripper(self, session_id, request_id, receipt):
        """Record manual intervention without advancing or resuming an experiment."""
        with self.lock:
            if not self.state or self.state['session_id'] != session_id or self.state['status'] in TERMINAL:return
            entry=dict(time=time.time(),kind='human_gripper_width',request_id=request_id,
                       receipt=compact(receipt))
            self.state['interventions'].append(entry)
            self.state['history'].append({'human_intervention':entry})
            self.save()

    def _acknowledge(self, kind):
        """The human's own click clears what a reflex latched.

        Both human gates — confirming the reset and asking for the arm return —
        are pressed after the operator inspected the station and cleared the
        controller, so they acknowledge the latch instead of being refused. The
        device must still read idle and error free, and a station paused for
        dispatch is resumed for the motion they just asked for. Returns the
        measured state to record when something actually had to be cleared.
        """
        if self.runtime.closed: raise ValueError('station_closed')
        latched = self.runtime.faulted or self.runtime.paused
        state = self.runtime.acknowledge_fault(kind)
        if self.runtime.paused: self.runtime.pause(False)
        return compact(state) if latched else None

    def confirm_reset(self, session_id, confirmed, note='', expected_attempt=None, return_authorized=False):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True or not isinstance(note, str): raise ValueError('human_reset_confirmation_required')
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_reset_confirmation_refresh_panel')
            if self._model_blocks_reset(): raise ValueError('resolve_failed_model_request_before_reset')
            needs_return = self.state['attempts'] < 8 and (self.state['attempts'] > 0 or bool(self.state.get('initial_position')))
            # Older pages only asserted that reset had already happened. Never
            # turn their old request into a motion authorization implicitly.
            if needs_return and return_authorized is not True:
                raise ValueError('explicit_return_confirmation_required')
            acknowledged = self._acknowledge('human_confirmed_reset')
            # The agent is told a latched fault was cleared by hand; the measured
            # state behind that acknowledgement stays in the record, out of the prompt.
            intervention = dict(time=time.time(), kind='human_reset_authorized' if needs_return else 'human_reset_confirmed',
                                before_attempt=self.state['attempts'], note=note,
                                **({'fault_acknowledged': True} if acknowledged else {}))
            self.state['interventions'].append(dict(intervention, acknowledged_robot_state=acknowledged)
                                               if acknowledged else intervention)
            self.state['history'].append({'human_intervention': intervention})
            self.save('returning' if needs_return else 'observing',
                      reason='reset_authorized' if needs_return else 'reset_confirmed', error_category=None,
                      fault_handling=None,camera_failure=None)
            self.step('RESET'); self.step('CONFIRM')
            def resume():
                if needs_return and not self._return_robot():
                    return
                if self.stop.is_set() or self.runtime.paused:
                    self.save('paused'); return
                self.save('observing', reason='robot_reset_verified' if needs_return else 'reset_confirmed')
                self._cycle()
            return self._launch(resume)

    def replay_version(self, session_id, version, confirmed, expected_attempt, expected_replays, record_global=False, record_global_depth=False):
        """A human-authorized single execution, independent of the learning budget."""
        with self.lock:
            if self.busy(): raise ValueError('experiment_busy')
            candidate = self.state
            if not candidate or candidate['session_id'] != session_id:
                if self.active(): raise ValueError('end_current_experiment_before_replay')
                self._known([session_id])
                candidate = json.loads((self.directory / session_id / 'experiment.json').read_text())
            if type(record_global) is not bool or type(record_global_depth) is not bool or confirmed is not True:
                raise ValueError('explicit_replay_confirmation_required')
            if (record_global or record_global_depth) and 'global' not in self.runtime.adapter.cameras:
                raise ValueError('global_camera_unavailable')
            # Validate candidate without selecting a different record on a rejected request.
            previous_state, previous_folder = self.state, self.folder
            self.state, self.folder = candidate, self.directory / session_id
            try:
                return self._replay_current(session_id, version, expected_attempt, expected_replays, record_global, record_global_depth, previous_state, previous_folder)
            except Exception:
                self.state, self.folder = previous_state, previous_folder
                raise

    def _replay_current(self, session_id, version, expected_attempt, expected_replays, record_global, record_global_depth, previous_state, previous_folder):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING | TERMINAL:
                raise ValueError('experiment_busy')
            entry = next((v for v in self.state['versions'] if v['version'] == version), None)
            if not entry or entry['status'] != 'finished':
                raise ValueError('archived_version_unavailable')
            if (type(expected_attempt) is not int or expected_attempt != self.state['attempts']
                    or type(expected_replays) is not int or expected_replays != len(entry.get('replays', []))):
                raise ValueError('stale_replay_request_refresh_panel')
            if not isinstance(version, str) or len(version) != 3 or version[0] != 'v' or not version[1:].isdigit():
                raise ValueError('invalid_version')
            archive = self.folder / version
            if entry.get('programs'):
                archive = archive / entry['programs'][-1]['program_id']
            if not archive.resolve().is_relative_to(self.folder.resolve()):
                raise ValueError('invalid_archived_source_path')
            try:
                source = (archive / 'source.py').read_bytes().decode('utf-8')
                receipt = json.loads((archive / 'result.json').read_text())
            except (OSError, UnicodeError, ValueError):
                raise ValueError('archived_version_unavailable') from None
            digest = hashlib.sha256(source.encode()).hexdigest()
            if source != entry.get('source') or digest != receipt.get('source_sha256'):
                raise ValueError('archived_version_source_mismatch')
            # Validate the stored source against today's public API before even resetting.
            from cap_harness.runtime import _ProgramValidator
            tree = ast.parse(source)
            _ProgramValidator().visit(tree)
            compile(tree, '<archived-version>', 'exec')
            acknowledged = self._acknowledge('human_confirmed_version_replay')
            replay = dict(id=uuid4().hex, version=version, source_sha256=digest, status='returning',
                          requested_s=time.time(), synthetic=self.runtime.adapter.synthetic,
                          program_id=entry.get('program_id'), record_global=record_global, record_global_depth=record_global_depth)
            entry.setdefault('replays', []).append(replay)
            self.state['interventions'].append(dict(time=replay['requested_s'], kind='human_authorized_version_replay',
                version=version, replay_id=replay['id'], acknowledged_robot_state=acknowledged))
            self._own(previous_state, replay)
            self.save()
            self.replay = replay
            def run():
                try:
                    self._run_replay(replay, source)
                finally:
                    with self.lock:
                        self.state, self.folder = previous_state, previous_folder
                        self._own(previous_state)
            return self._launch(run)

    def _run_replay(self, replay, source):
        name = 'replay-' + replay['id']
        def update(**changes):
            with self.lock:
                replay.update(changes)
                self.save()
        try:
            reset = self._reset_receipt()
            update(reset=reset)
            if self.stop.is_set() or self.runtime.paused:
                update(status='paused')
                return
            if not reset['ok'] or self.runtime.faulted:
                update(status='reset_failed', reason=(reset.get('error') or {}).get('message', 'robot_reset_failed'))
                return
            update(status='observing')
            _, before = self.observe(name + '-before')
            update(before=before['observation_id'])
            if self.stop.is_set() or self.runtime.paused:
                update(status='paused')
                return
            self._authorize()
            update(status='executing')
            from robol2l_deploy.cap.recording import AttemptRecording
            directory = self.folder / 'replays' / replay['id']
            with AttemptRecording(self.runtime, self.folder, (['global'] if replay['record_global'] else []) + (['global:depth'] if replay.get('record_global_depth') else []), name) as recording:
                feedback = self._executor().execute(source, directory,
                    should_stop=self.stop.is_set)
            self._revoke()
            update(result_file='replays/' + replay['id'] + '/result.json', program_ok=feedback['ok'])
            if self.runtime.faulted or (feedback.get('error') or {}).get('code') == 'outcome_unknown':
                failure = self.runtime.handle_execution_fault() if self.runtime.faulted else {'kind':'unknown'}
                update(status='execution_failed', failure=failure)
                self.desk_recovery_ready.set()
            elif self.stop.is_set() or self.runtime.paused:
                update(status='paused')
            else:
                _, after = self.observe(name + '-after')
                update(status='finished' if feedback['ok'] else 'execution_failed', after=after['observation_id'])
            self._finish_recording(recording, replay)
        except Exception as error:
            from robol2l_deploy.cameras import CameraUnavailable
            update(status='error', reason=error.code if isinstance(error, CameraUnavailable) else type(error).__name__)
        finally:
            with self.lock:
                if replay.get('end_requested') and replay['status'] not in ('execution_failed','error','reset_failed'):
                    replay.update(status='stopped', reason='operator_ended_replay')
                self.replay = None
                update(finished_s=time.time())

    def build_request(self, observation, phase, history=None):
        """The exact payload sent to the model, so the console can show it."""
        executor = self._executor()
        request = messages(executor.api, observation, self.state['history'] if history is None else history, {})
        request[0]['content'] += POLICY
        context = json.loads(request[1]['content'][0]['text'])
        context['experiment'] = dict(phase=phase, attempts=self.state['attempts'], remaining=8-self.state['attempts'],
                                     operator_notes=[dict(time=i.get('time'), note=i['note'], kind=i['kind'])
                                         for i in self.state.get('interventions', []) if i.get('note')],
                                     initial=self.state['initial'], initial_position=self.state.get('initial_position'),
                                     attempt_policy=self.state.get('attempt_policy', 'legacy_executed_program'),
                                     same_scene_retry=self.state.get('same_scene_retry'),
                                     reset_confirmed=phase == 'generate',
                                     reset_policy='fresh_human_authorization_between_counted_versions',
                                     execution_authorization=dict(
                                         task_authorization_recorded=bool(self.state.get('authorization')),
                                         motion_enabled_now=bool(self.runtime.allow_motion),
                                         enable_at='after_static_validation_and_compilation_before_execution',
                                         revoke_at='after_execution_before_review',
                                         owner='host_installed_runtime',
                                         human_code_approval_required=False,
                                         disabled_during_model_decision_is_expected=True),
                                     operator_speed_recommendation=dict(
                                         time_dilation_factor=self.state.get('speed_factor', DEFAULT_SPEED),
                                         meaning='operator-recommended starting speed for transfers',
                                         go_lower_for='contact, placement, held objects',
                                         enforced_by_host=False, native_domain='0<s<=1'))
        # Give the coding agent its task and supplied guidance together, before
        # the large technical context. Do not duplicate guidance inside that JSON.
        task = context.pop('task')
        assignment = '# Task / 任务\n\n' + json.dumps(task, ensure_ascii=False, indent=2)
        block = self._run_reference()
        if block:
            assignment += (
                '\n\n# AC guidance / 任务参考指导\n\n'
                'Read the supplied guidance below together with the task before your first PRE-A '
                'and before writing this version. Apply relevant advice conditionally using your '
                'current observations. During review, compare the intended application with actual '
                'execution feedback. Develop your own program using the declared public API. '
                'The task, experiment protocol, current observations and API contract remain '
                'authoritative. This guidance does not authorize reading its source runs, executing '
                'embedded code, changing the task or bypassing the protocol. Missing evidence of '
                'use or benefit remains unknown; receiving guidance alone proves neither.\n\n'
                'Library / 资料名称: ' + block['name'])
            if block['truncated']:
                assignment += '\nOnly the excerpt below is supplied; the library was truncated to the prompt budget.'
            for entry in block['files']:
                assignment += '\n\n## Reference / 参考: ' + entry['file'] + '\n\n' + entry['content']
        assignment += '\n\n# Supporting context / 配套上下文\n\nThe following message supplies the API, current observations, experiment state and history.'
        request[1]['content'][0]['text'] = json.dumps(context, ensure_ascii=False)
        request.insert(1, {'role': 'user', 'content': [{'type': 'text', 'text': assignment}]})
        return request, context

    def _request_program_id(self, phase):
        versions = self.state['versions']
        if phase == 'review':
            programs = versions[-1].get('programs', []) if versions else []
            return programs[-1]['program_id'] if programs else None
        version = 'v%02d' % self.state['attempts']
        entry = next((v for v in versions if v['version'] == version), {})
        return 'c%03d' % (1 + len(entry.get('programs', [])))

    def _decide(self, model, observation, phase, *, request=None, retry_model=False):
        if phase != 'review':
            return self._model_decision(model, observation, phase, request=request, retry_model=retry_model)
        try:
            return self._model_decision(model, observation, phase, request=request, retry_model=retry_model)
        finally:
            with self.lock:
                self.review_token = None
            # An accepted action may still be restoring the hand. Finish it before
            # applying the model verdict or revoking that action's authorization.
            with self._review_action_lock:
                if self._failed_call and self._failed_call['phase'] == 'review':
                    self._failed_call['guard'] = self._scene_guard()

    def _model_decision(self, model, observation, phase, *, request, retry_model):
        from robol2l_deploy.cap.official_agent import OfficialCodingAgent
        from robol2l_deploy.cap.review_input import review_request
        deadline = time.monotonic() + MODEL_RETRY_TIMEOUT_S if phase == 'review' or retry_model else None
        if isinstance(model, OfficialCodingAgent):
            model.decision_phase = phase
            model.phase_deadline = deadline if deadline is not None else float('inf')
        if request is None:
            request, context = self.build_request(observation, phase)
            if phase == 'review' and isinstance(model, OfficialCodingAgent):
                request, _ = review_request(request, context)
        else:
            request = copy.deepcopy(request)
        owner, stop = self.state, self.stop
        def cancelled():
            return self.state is not owner or stop.is_set() or self.runtime.closed or self.runtime.paused
        call_guard = self._scene_guard()
        # The machine owns program correctness: a static check rejects invalid
        # programs and returns them to the model without consuming an attempt.
        if not retry_model and (self.state.get('model_failure') or {}).get('status') == 'failed':
            self.state.pop('model_failure')
            self._failed_call = None
        self.save('reviewing' if phase == 'review' else 'generating',
                  gate=dict(phase=phase, rejected=0, last_error=None),
                  assistance_validation=dict(rejected=0, last_error=None))
        if phase == 'review':
            # Request construction and observation capture are complete.
            with self.lock:
                self.review_token = uuid4().hex
        if phase == 'generate':
            self.step('PLAN'); self.step('CODE')
        for retry in range(3):
            if isinstance(model, OfficialCodingAgent):
                turn = dict(session_id=owner['session_id'], phase=phase, call_id=uuid4().hex,
                            version=self.state['attempts'], started_s=time.time(), tool=None)
                self._agent_activity = turn
                def activity(tool, stamp, turn=turn):
                    if not cancelled() and (self._agent_activity or {}).get('call_id') == turn['call_id']:
                        self._agent_activity = dict(turn, tool=tool, time=stamp)
                model.activity_callback = activity
            try:
                value = decision(record_model_call(self.folder, model, request,
                    phase=phase, attempts=self.state['attempts'], retry=retry,
                    version=('v%02d' % self.state['attempts']) if phase == 'generate' else
                        (self.state['versions'][-1]['version'] if self.state['versions'] else None),
                    program_id=self._request_program_id(phase),
                    timeout_s=MODEL_RETRY_TIMEOUT_S if deadline is not None else None,
                    cancel=cancelled), extra=DECISION_FIELDS)
                if cancelled(): raise ModelWaitCancelled()
                if value['kind'] == 'finish': completion_report(value)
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
                if phase == 'generate' and value['kind'] == 'program': self.step('GATE')
                if retry_model and phase != 'review' and call_guard != self._scene_guard():
                    raise RuntimeError('retry_scene_changed')
                if retry_model and self.state.get('model_failure'):
                    self.state['model_failure'].update(status='resolved', resolved_s=time.time())
                self._failed_call = None
                self.state['history'].append({'phase': phase, 'decision': value})
                self.save()
                return value
            except ModelCallFailure as error:
                if cancelled(): raise ModelWaitCancelled() from None
                failure = dict(error.details, status='failed', time=time.time(), version='v%02d' %
                               (self.state['attempts'] if phase == 'generate' else max(0,self.state['attempts']-1)))
                self.state['model_failure'] = failure
                self.state.setdefault('model_failures', []).append(failure)
                self._failed_call = dict(request=copy.deepcopy(request), observation=observation, model=model,
                                         guard=call_guard, phase=phase, request_id=error.details['request_id'])
                raise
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
                if phase == 'generate': self.step('CODE')  # bounced by the gate, back to writing
                if self.stop.is_set(): return {'kind': 'assist', 'reason': 'paused'}
            finally:
                if isinstance(model, OfficialCodingAgent):
                    model.activity_callback = None
                    self._agent_activity = None
        raise RuntimeError('model_response_validation_failed')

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
            # The review verdict is the only task-level signal we have. A program
            # that merely ran without raising is NOT a successful attempt, so the
            # console must not colour it as one.
            self.state['versions'][-1].update(self._records(value, ('post',)),
                outcome=review_outcome(value))
            if value['kind'] == 'finish': self.state['versions'][-1]['completion_report'] = completion_report(value)
            entry = self.state['versions'][-1]
            if entry.get('programs'):
                entry['programs'][-1].update({k: entry[k] for k in ('post', 'outcome', 'completion_report') if k in entry})
            self.step('SUCCESS')
        if value['kind'] == 'finish':
            self.step('DONE'); self.step('END')
            report = completion_report(value)
            status = 'exhausted' if self.state['attempts'] >= 8 and report['outcome'] != 'success' else 'completed'
            self.save(status, reason=value['reason'], completion_report=report,
                      outcome={'success':'ai_reported_complete', 'failure':'ai_reported_failure', 'unknown':'ai_ended_unverified'}[report['outcome']], pending=None)
        elif self.state['attempts'] >= 8:
            if phase == 'review': self.step('BUDGET')
            self.step('DONE'); self.step('END')
            self.save('exhausted', reason=value['reason'], pending=None)
        elif value['kind'] == 'assist':
            self.save('waiting_operator', reason=value['reason'], pending=None)
        else:
            # A retry needs the human reset gate unless host evidence proves the
            # conservative no-dispatch/stationary exception.
            # The next program is written after that confirmation, against a fresh
            # observation, so a program proposed at review time is never dispatched.
            if phase == 'review': self.step('BUDGET'); self.step('NEXT')
            self.save('waiting_reset', reason=value['reason'], pending=None)

    def _cycle(self):
        if self.state.get('attempt_policy') == POLICY_NAME:
            from robol2l_deploy.cap.motion_attempts import run_cycle
            return run_cycle(self)
        # Historical counts stay unchanged. Each next version requires a new
        # explicit reset; the old zero-dispatch skip branch has been removed.
        with self.runtime.monitor_attempt_motion() as evidence:
            self._attempt(evidence)

    def _stationary_evidence(self, evidence):
        return dict(evidence.report(self.runtime.motion_dispatch_count),
                    synthetic=self.runtime.adapter.synthetic,
                    measurement_source='mock' if self.runtime.adapter.synthetic else 'runtime_device_state')

    def _attempt(self, evidence, baseline=None):
        # Generation never inherits motion permission from an operator action.
        # A valid program is required before _authorize enables this segment.
        self._revoke()
        if baseline is not None:
            evidence.observe(baseline)
        self.step('OBSERVE')
        observation, before = self.observe('before-' + str(self.state['attempts']))
        if baseline is not None and not self._stationary_evidence(evidence)['verified_no_motion']:
            self.save('waiting_reset', reason='state_changed_before_automatic_retry', pending=None)
            return
        if self.state.get('initial_position') and self.state['attempts'] == 0 and not self.state.get('fixed_initial_observed'):
            # Preserve registration images, and use the post-return scene as the task's actual start.
            self.save(registration_initial=self.state['initial'], initial=before, fixed_initial_observed=True)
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
        self.step('RUN')
        from robol2l_deploy.cap.recording import AttemptRecording
        with AttemptRecording(self.runtime, self.folder,
                              self.state.get('record_cameras'), version) as recording:
            feedback = self._executor().execute(value['source'], self.folder/version,
                                                                              should_stop=self.stop.is_set)
        self._revoke()
        entry.update(status='finished', feedback=feedback)
        self.state['history'].append(dict(version=version, source=value['source'], reason=value['reason'], feedback=feedback))
        self.step('RESULT')
        if self.runtime.faulted or (feedback.get('error') or {}).get('code') == 'outcome_unknown':
            self._execution_fault(entry, recording)
            return
        self.save('feedback')
        self._finish_recording(recording, entry)
        observation, after = self.observe('after-' + version)
        entry['after'] = after
        entry['motion_evidence'] = self._stationary_evidence(evidence)
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        self.step('POST')
        value = self._decide(model, observation, 'review')
        # Keep the POST record and the task-level verdict even if a pause lands
        # before dispatch resumes.
        entry.update(self._records(value, ('post',)),
                     outcome=review_outcome(value))
        if value['kind'] == 'finish': entry['completion_report'] = completion_report(value)
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return
        # Re-read after model review. A changed pose/gripper invalidates the
        # no-reset continuation; a read failure remains an operator-visible stop.
        if entry['motion_evidence']['verified_no_motion']:
            self.runtime.get_robot_state()
            entry['motion_evidence'] = self._stationary_evidence(evidence)
        return self._handle(value, 'review')

    def _execution_fault(self, entry, recording):
        version = entry['version']
        # Reserve the failed attempt before any Desk request. A mode switch
        # or its timeout cannot turn this into a pending/successful version.
        entry.update(outcome='execution_failed')
        self.save('handling_fault', reason='execution_failed_inspecting_stop')
        failure = self.runtime.handle_execution_fault() if self.runtime.faulted else dict(kind='unknown')
        entry['failure'] = failure
        self.state['history'].append(dict(version=version, execution_failure=failure))
        self.state['interventions'].append(dict(time=time.time(), kind='execution_fault_handled', result=failure))
        reason = {'controller_fault': 'controller_fault_manual_reset_required',
                  'user_safety_stop': 'user_safety_stop_manual_confirmation_required'}.get(
                      failure.get('kind'), 'runtime_fault_or_unknown_outcome')
        self.save('waiting_operator', reason=reason, error_category='hardware', fault_handling=failure)
        self.desk_recovery_ready.set()
        # Only evidence cleanup remains. Desk may now be used, but starting
        # or resuming an experiment still waits for the worker to finish.
        self._finish_recording(recording, entry)
        return

    def _finish_recording(self, recording, entry):
        try:
            videos = recording.receipts()
        except Exception as error:
            videos = {'finalization': {'error': type(error).__name__, 'written': False}}
        if videos:
            with self.lock:
                entry['videos'] = videos
                self.save()

    def records(self):
        """Summaries of every stored experiment, newest first, for the console list."""
        rows = []
        for path in self.directory.glob('*/experiment.json'):
            try:
                value = outcome_view(json.loads(path.read_text()))
            except (ValueError, OSError):
                continue
            versions = value.get('versions', [])
            rows.append(dict(
                session_id=value.get('session_id', path.parent.name), status=value.get('status'),
                goal=value.get('goal', ''), criteria=value.get('criteria', ''),
                attempts=value.get('attempts', 0), versions=len(versions),
                synthetic=value.get('synthetic'), outcome=value.get('outcome'),
                completion_report=value.get('completion_report'),
                operator_summary=value.get('operator_summary', ''),
                record_summary=self._archive_summary(value, path.parent),
                physical_task_success=value.get('physical_task_success', False),
                succeeded=any(v.get('outcome') == 'task_complete' for v in versions),
                model=(value.get('model') or {}).get('model'), tags=value.get('tags', []),
                videos=sorted({name for v in versions for name in (v.get('videos') or {})}),
                started_s=(value.get('events') or [{}])[0].get('time'),
                updated_s=path.stat().st_mtime, directory=str(path.parent),
                active=bool(self.state and value.get('session_id') == self.state.get('session_id')),
                # A run still in progress owns its evidence: it cannot be deleted.
                locked=bool(self.state and value.get('session_id') == self.state.get('session_id')
                            and self.active())))
        return sorted(rows, key=lambda r: r['updated_s'], reverse=True)

    def _freeze_reference(self, block):
        import hashlib
        if block is None:
            return dict(status='absent', names=[], source='frozen_run', condition='without')
        data = json.dumps(block, ensure_ascii=False, sort_keys=True).encode()
        filename = 'meta-reference.json'
        (self.folder / filename).write_bytes(data)
        return dict(status='present', names=[block['name']], source='frozen_run',
                    condition='with', file=filename, sha256=hashlib.sha256(data).hexdigest())

    def _run_reference(self):
        import hashlib
        meta = self.state.get('reference_material') or {}
        if meta.get('source') != 'frozen_run':
            # A pre-run preview or a legacy record retains its original behavior.
            return self.skills.prompt_block() if self.skills else None
        if meta['status'] == 'absent':
            return None
        data = (self.folder / 'meta-reference.json').read_bytes()
        if hashlib.sha256(data).hexdigest() != meta['sha256']:
            raise ValueError('frozen_reference_digest_mismatch')
        return json.loads(data)

    def _archive_summary(self, value, folder):
        from robol2l_deploy.cap.record_summary import summarize_record
        return summarize_record(value, folder)

    def set_operator_summary(self, session_id, summary):
        """Human archive metadata; editing never changes execution or chronology."""
        import os
        if not isinstance(summary, str):
            raise ValueError('invalid_operator_summary')
        with self.lock:
            self._known([session_id])
            current = bool(self.state and self.state['session_id'] == session_id)
            if self.replay is not None or (current and self.busy()):
                raise ValueError('experiment_busy')
            path = self.directory / session_id / 'experiment.json'
            value = json.loads(path.read_text())
            if value['status'] not in TERMINAL:
                raise ValueError('end_experiment_before_summary')
            changes = dict(operator_summary=summary.strip(), operator_summary_updated_s=time.time())
            value.update(changes)
            stamp = path.stat()
            write_json(path, value)
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            if current:
                self.state.update(changes)
            return dict(session_id=session_id, **changes)

    def _scene_guard(self):
        return (self.state['session_id'], self.state['attempts'], len(self.state['interventions']),
                self.runtime.motion_dispatch_count, self.runtime.pause_epoch, id(self.runtime.last_execution))

    def _model_blocks_reset(self):
        return bool(self.state and self.state['status'] == 'error'
                    and self.state.get('error_category') in ('model_request', 'model_configuration')
                    and self.state.get('model_failure', {}).get('status') == 'failed'
                    and (self.state['model_failure']['phase'] == 'review' or self.state.get('attempt_policy') == POLICY_NAME))

    def _can_retry_model(self):
        return bool(self._model_blocks_reset() and self._failed_call and self._failed_call['guard'] == self._scene_guard()
                    and self.replay is None and not self.busy()
                    and (self._failed_call['phase'] == 'review' or self._generation_resume is not None)
                    and not self.stop.is_set() and not (self.runtime.paused or self.runtime.closed or self.runtime.faulted))

    def retry_model(self, session_id, expected_attempt, request_id):
        with self.lock:
            self.check_session(session_id)
            failed = self._failed_call
            if (type(expected_attempt) is not int or self.state['attempts'] != expected_attempt
                    or not failed or failed['request_id'] != request_id):
                raise ValueError('stale_model_retry_refresh_panel')
            if not self._can_retry_model() or self.runtime.describe()['busy']:
                raise ValueError('model_retry_unavailable_scene_or_state_changed')
            self.state['interventions'].append(dict(time=time.time(), kind='human_retried_model',
                    request_id=request_id, phase=failed['phase'], before_attempt=expected_attempt))
            self.state['model_failure'].update(status='retrying', retried_s=time.time())
            def retry():
                self._revoke()
                if failed['phase'] == 'review':
                    self._handle(self._decide(failed['model'],failed['observation'],'review',
                                              request=failed['request'], retry_model=True), 'review')
                else:
                    from robol2l_deploy.cap.motion_attempts import run_cycle
                    run_cycle(self, resume=self._generation_resume, request=failed['request'], model=failed['model'])
            return self._launch(retry)

    def _can_retry_init(self):
        s = self.state or {}
        return bool(s.get('status') in ('error','waiting_operator','waiting_reset')
                    and s.get('initial_position') and s.get('attempts') == 0 and not s.get('versions')
                    and not s.get('initial') and not self.busy() and self.replay is None
                    and not (self.runtime.paused or self.runtime.closed or self.runtime.faulted))

    def retry_initialization(self, session_id, confirmed, expected_retries):
        with self.lock:
            self.check_session(session_id)
            count = self.state.get('initialization_retry_count',0)
            if type(expected_retries) is not int or expected_retries != count:
                raise ValueError('stale_initialization_retry_refresh_panel')
            if confirmed is not True or not self._can_retry_init() or self.runtime.describe()['busy']:
                raise ValueError('initialization_retry_unavailable')
            self.model_factory()
            self.state['interventions'].append(dict(time=time.time(),kind='human_retried_initialization',
                    previous_status=self.state['status'], previous_reason=self.state.get('reason'),
                    previous_camera_failure=copy.deepcopy(self.state.get('camera_failure'))))
            self.save('returning', initialization_retry_count=count+1)
            def initialize():
                # Verify all cameras can deliver an observation before moving.
                self.runtime.get_observation()
                if self.stop.is_set() or self.runtime.paused: self.save('paused'); return
                if not self._return_robot(): return
                if self.stop.is_set() or self.runtime.paused: self.save('paused'); return
                _, initial = self.observe('initial')
                self.save('observing', initial=initial, fixed_initial_observed=True)
                self._cycle()
            return self._launch(initialize)

    def _can_retry_review(self):
        return bool(self.state and self.state['status'] in ('error', 'interrupted')
                    and self.state.get('gate', {}).get('phase') == 'review'
                    and self.state.get('versions') and self.state['versions'][-1]['status'] == 'finished'
                    and not self.busy() and not self.runtime.closed and not self.runtime.faulted
                    and not self.runtime.paused)

    def retry_review(self, session_id, expected_attempt):
        with self.lock:
            self.check_session(session_id)
            if type(expected_attempt) is not int or expected_attempt != self.state['attempts']:
                raise ValueError('stale_review_retry_refresh_panel')
            if not self._can_retry_review():
                raise ValueError('review_retry_unavailable')
            self.state['interventions'].append(dict(time=time.time(), kind='human_retried_review',
                                                    before_attempt=self.state['attempts']))
            def review():
                self._revoke()
                self._failed_call = None
                observation, after = self.observe('review-retry-' + str(time.time_ns()))
                self.state['versions'][-1]['review_observation'] = after
                self.step('POST')
                self._handle(self._decide(self.model_factory(), observation, 'review', retry_model=True), 'review')
            return self._launch(review)

    def record(self, session_id):
        """One stored experiment in full. Reading never resumes anything."""
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        path = self.directory / session_id / 'experiment.json'
        if not path.is_file(): raise ValueError('experiment_record_not_found')
        return outcome_view(json.loads(path.read_text()))

    def operator_note(self, session_id, note):
        """Persist scene facts without acknowledging faults, returning or dispatching."""
        with self.lock:
            self.check_session(session_id)
            if self.busy(): raise ValueError('experiment_busy')
            if not isinstance(note, str) or not note.strip() or len(note) > 4000:
                raise ValueError('operator_note_required_max_4000')
            entry = dict(time=time.time(), kind='operator_note', note=note.strip(),
                         motion_authorized=False, fault_acknowledged=False)
            self.state['interventions'].append(entry)
            self.state['history'].append(entry)
            self.save()
            return self.snapshot()

    def archive(self, session_id, output=None):
        """Zip one experiment directory for download; built fresh, never cached."""
        import io, zipfile
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        folder = self.directory / session_id
        if not (folder / 'experiment.json').is_file(): raise ValueError('experiment_record_not_found')
        buffer = io.BytesIO() if output is None else output
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as bundle:
            for item in sorted(folder.rglob('*')):
                if item.is_file() and not item.is_symlink():
                    bundle.write(item, str(Path(session_id) / item.relative_to(folder)),
                                 compress_type=zipfile.ZIP_STORED if item.suffix in ('.zip', '.mp4') else zipfile.ZIP_DEFLATED)
        if output is None:
            return buffer.getvalue()

    def tag_records(self, session_ids, tags, confirmed=True):
        """Replace the operator tags on one or more stored experiments."""
        if confirmed is not True: raise ValueError('explicit_tag_confirmation_required')
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError('invalid_tags')
        clean = []
        for tag in tags:
            tag = tag.strip()[:40]
            if tag and tag not in clean: clean.append(tag)
        if len(clean) > 12: raise ValueError('too_many_tags')
        import os
        for session_id in self._known(session_ids):
            path = self.directory / session_id / 'experiment.json'
            value = json.loads(path.read_text())
            value['tags'] = clean
            stamp = path.stat()
            write_json(path, value)
            # Restoring on startup picks the most recently touched record, so a
            # tag must not make an old experiment look like the newest one.
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with self.lock:
                if self.state and self.state.get('session_id') == session_id:
                    self.state['tags'] = clean
        return {'records': self.records()}

    def _known(self, session_ids):
        """Validate a batch of record ids before touching any of them."""
        if not isinstance(session_ids, list) or not session_ids:
            raise ValueError('select_at_least_one_record')
        if len(session_ids) > 100: raise ValueError('too_many_records_selected')
        for session_id in session_ids:
            if not isinstance(session_id, str) or Path(session_id).name != session_id:
                raise ValueError('invalid_experiment_id')
            if not (self.directory / session_id / 'experiment.json').is_file():
                raise ValueError('experiment_record_not_found')
        return session_ids

    def delete_records(self, session_ids, confirmed):
        """Delete several stored experiments. Refuses if the live one is among them."""
        if confirmed is not True: raise ValueError('explicit_record_delete_confirmation_required')
        wanted = self._known(session_ids)
        with self.lock:
            if self.state and self.active() and self.state.get('session_id') in wanted:
                raise ValueError('end_the_experiment_before_deleting_its_record')
        for session_id in wanted:
            self.delete_record(session_id, True)
        return {'records': self.records()}

    def delete_record(self, session_id, confirmed):
        """Remove one stored experiment and its evidence. Never the live one."""
        import shutil
        if confirmed is not True: raise ValueError('explicit_record_delete_confirmation_required')
        if Path(session_id).name != session_id: raise ValueError('invalid_experiment_id')
        folder = self.directory / session_id
        if not (folder / 'experiment.json').is_file(): raise ValueError('experiment_record_not_found')
        with self.lock:
            if self.state and self.state.get('session_id') == session_id and self.active():
                raise ValueError('end_the_experiment_before_deleting_its_record')
            if self.busy(): raise ValueError('experiment_busy')
            shutil.rmtree(folder)
            # Forget an in-memory snapshot whose evidence has just been removed.
            if self.state and self.state.get('session_id') == session_id:
                self.state, self.folder = None, None
        return {'records': self.records()}

    def preview(self, phase='generate', goal=None, criteria=None):
        """Render the payload the agent would receive, without sending it.

        Works before an experiment exists: pass the goal and criteria from the
        form and this shows the very first message that clicking start would
        produce. Images are replaced by their size so the console can show text.
        """
        with self.lock:
            if self.busy(): raise ValueError('experiment_busy')
            restore = self.state
            try:
                if self.state is None or goal is not None:
                    if not (isinstance(goal, str) and goal.strip()):
                        raise ValueError('fill_in_the_task_goal_to_preview_the_first_message')
                    # Resolve the preview target without claiming the one-time position.
                    store = self._next_position_store()
                    override = store.load() if store else None
                    fixed = self.runtime.initial_position_status().get('reference')
                    if override and (not fixed or override.get('station_reference_sha256') != fixed['sha256']):
                        raise ValueError('next_experiment_position_station_reference_changed')
                    # A throwaway state, so previewing never touches a stored run.
                    self.state = dict(session_id='preview', status='idle', goal=goal,
                                      criteria=criteria if isinstance(criteria, str) else '',
                                      authorization='', attempts=0, versions=[], history=[],
                                      interventions=[], events=[], steps=[], pending=None,
                                      initial=None, record_schema=2, initial_position=override or fixed, task_metadata={})
                observation = self.runtime.get_observation()
                request, context = self.build_request(observation, phase)
            finally:
                self.state = restore
        blocks = []
        for block in request[-1]['content']:
            if block['type'] == 'text':
                blocks.append({'type': 'text', 'chars': len(block['text'])})
            else:
                blocks.append({'type': 'image', 'chars': len(block['image_url']['url'])})
        return {'system': request[0]['content'], 'context': context, 'blocks': blocks,
                'task_message': request[1]['content'][0]['text'],
                'task_message_chars': len(request[1]['content'][0]['text']),
                'phase': phase, 'system_chars': len(request[0]['content']),
                'context_chars': len(json.dumps(context, ensure_ascii=False))}

    def review_action(self, session_id, review_token, action, request_id, confirmed, arguments=None, *, operator=None):
        """An explicit operator action while the model reads a frozen review request."""
        from robol2l_deploy.platforms.franka.calibration_lock import calibration_or_return
        if confirmed is not True or action not in ('open-gripper', 'gripper', 'move', 'reset'):
            raise ValueError('invalid_review_action')
        arguments = {} if arguments is None else arguments
        if not isinstance(arguments,dict): raise ValueError('invalid_review_action')
        if action in ('reset','open-gripper') and arguments: raise ValueError('invalid_review_action')
        if action == 'gripper':
            if not isinstance(arguments, dict) or set(arguments) != {'position'} or type(arguments['position']) not in (int,float) or not 0 <= arguments['position'] <= 1:
                raise ValueError('invalid_gripper_position')
        move = operator.manual_invocation('move', arguments) if action == 'move' else None
        def check():
            if not self.state or self.state['session_id'] != session_id:
                raise ValueError('experiment_session_changed')
            if (not review_token or self.review_token != review_token or
                    self.state['status'] != 'reviewing' or self.stop.is_set() or self.runtime.paused):
                raise ValueError('review_ended_or_paused')
        def invoke(_):
            with self._review_action_lock, self.runtime.dispatch_boundary(self.stop.is_set):
                with self.lock:
                    check()
                    entry = dict(kind='human_review_action', action=action, arguments=arguments, time=time.time(),
                                 request_id=request_id, attempt=self.state['attempts'])
                    self.state['interventions'].append(entry)
                    self.save()
                try:
                    if action in ('open-gripper','gripper'):
                        if not self.runtime.adapter.synthetic:
                            desk = self.runtime.desk_operation('status')
                            if not desk.get('ok') or (desk.get('state') or {}).get('operating_mode') != 'Execution':
                                raise ValueError('Remote hand control requires Execution mode in Manual control.')
                        if self.stop.is_set(): raise ValueError('review_ended_or_paused')
                        movement = self.runtime.manual_hand_width(arguments.get('position', 1.0))
                        result = dict(ok=movement.ok, execution=compact(movement), error=compact(movement.error))
                    else:
                        with calibration_or_return():
                            if not self.runtime.adapter.synthetic:
                                desk = self.runtime.desk_operation('status')
                                state = desk.get('state') or {}
                                if not desk.get('ok') or state.get('has_control') is not True or state.get('start_blocker', True):
                                    raise ValueError('Check Studio control, Execution, brakes and FCI in Safety & recovery.')
                            if self.stop.is_set(): raise ValueError('review_ended_or_paused')
                            if move:
                                result = move(arguments)
                            else:
                                self.check_session(session_id)
                                result = self._reset_receipt(job_owned=True)
                    return result
                except Exception as error:
                    result = dict(ok=False, error=str(error))
                    raise
                finally:
                    with self.lock:
                        entry['receipt'] = result
                        self.save()
        with self.lock:
            check()
            return self.runtime._submit(request_id, 'manual:review-'+action,
                dict(session_id=session_id, review_token=review_token, arguments=arguments), invoke=invoke)

    def idle_reset(self, operator, request_id, confirmed, target_sha256, reset_speed_factor):
        from robol2l_deploy.platforms.franka.calibration_lock import calibration_or_return
        with self.lock:
            if self.active() or self.busy(): raise ValueError('Finish the current experiment before a standalone reset.')
            operator.idle()
            if confirmed is not True: raise ValueError('Explicit reset confirmation required.')
            if type(reset_speed_factor) not in (float,int) or not 0 < reset_speed_factor <= 1:
                raise ValueError('Set a reset speed factor above zero and at most one.')
            def reference():
                target = self.runtime.fixed_initial_position()
                if not target or target['sha256'] != target_sha256:
                    raise ValueError('The saved target changed. Inspect Hardware and confirm the new target.')
                return target
            reference()
            def invoke(args):
                with calibration_or_return():
                    if self.runtime.paused or self.runtime.faulted or self.runtime.closed:
                        raise ValueError('Reset blocked. Inspect Safety & recovery.')
                    if not self.runtime.adapter.synthetic:
                        desk = self.runtime.desk_operation('status')
                        d = desk.get('state') or {}
                        if not desk.get('ok') or d.get('has_control') is not True or 'start_blocker' not in d or d['start_blocker']:
                            raise ValueError('Check Studio control, Execution, brakes and FCI in Safety & recovery.')
                    station = dict(initial_position=reference(), reset_speed_factor=reset_speed_factor, record_schema=2)
                    return self._reset_receipt(standalone=station, operator=operator)
            return self.runtime._submit(request_id, 'manual:fixed-position-reset',
                dict(target_sha256=target_sha256, reset_speed_factor=reset_speed_factor), invoke=invoke)

    def _reset_receipt(self, *, standalone=None, operator=None, job_owned=False):
        """Authorized arm return, then gripper restore through the same Runtime."""
        receipt = dict(ok=False, error={'message': 'arm_return_not_completed'})
        stage = 'arm'
        try:
            state = self.state if standalone is None else standalone
            reference = state.get('initial_position')
            if reference and state.get('record_schema') == 2:
                initial = reference
            else:
                initial = state.get('registration_initial', state.get('initial'))['observation']['robot_state']
            if reference is not None:
                if state.get('record_schema') != 2:
                    current = self.runtime.fixed_initial_position()
                    if not current or current['sha256'] != reference['sha256']:
                        raise ValueError('experiment_initial_position_changed_start_new')
                self._validate_frozen_reference(reference)
            target = list((reference or initial)['joint_positions']['primary'])
            openings = initial.get('gripper_positions')
            opening = openings.get('primary') if isinstance(openings, dict) else None
            # Never substitute the current opening or a default for a missing
            # baseline, including legacy records. Validate before any motion.
            if (type(opening) not in (int, float) or not math.isfinite(opening)
                    or not 0 <= opening <= 1):
                raise ValueError('initial_gripper_position_invalid')
            receipt.update(target_joints=target, gripper_return=dict(
                target_position=opening, position_tolerance=RESET_GRIPPER_TOLERANCE))
            if standalone is None:
                self._authorize()
                tools = self._executor().api.tools()
                lease = self.runtime.lease if job_owned else self.runtime.program_lease
            else:
                # The standalone job already owns the same Runtime lease as manual operations.
                from robol2l_deploy.operator import MANUAL_TASK
                if self.runtime.adapter.synthetic:
                    self.runtime.allow_motion = True
                else:
                    from robol2l_deploy.physical import authorize
                    authorize(self.runtime, MANUAL_TASK.task_name, 'Human confirmed a standalone return to the saved station pose')
                operator.api.environment.invalidate()
                tools = operator.tools
                lease = self.runtime.lease
            def stopped():
                return self.runtime.paused or self.runtime.closed or self.runtime.faulted or (standalone is None and self.stop.is_set())
            with lease():
                options = {}
                if 'reset_speed_factor' in state:
                    from cap_harness.contracts import MotionStrategy
                    options['strategy'] = MotionStrategy(ik_solver='station', pose_planner='station',
                                                        time_dilation_factor=state['reset_speed_factor'])
                plan = tools['plan_motion'](target, **options)
                receipt['reset_speed_factor'] = state.get('reset_speed_factor')
                if stopped():
                    receipt.update(ok=False, error={'message': 'arm_return_paused'})
                else:
                    result = tools['execute_trajectory'](plan.trajectory) if plan.ok else plan
                    receipt.update(ok=result.ok, error=compact(result.error), arm_return=compact(result))
                    if result.ok:
                        actual = list(self.runtime.get_robot_state().joint_positions['primary'])
                        arrived = not result.terminated and not result.truncated and len(actual) == len(target) and all(
                            math.isfinite(float(a)) and abs(float(a)-float(b)) <= 0.01
                            for a, b in zip(actual, target))
                        receipt.update(ok=arrived, initial_position_sha256=reference['sha256'] if reference else None,
                                       target_joints=target, actual_joints=actual,
                                       arrival_tolerance_rad=0.01)
                        if not arrived:
                            receipt['error'] = {'message': 'arm_return_position_not_reached'}
                        elif stopped():
                            receipt.update(ok=False, error={'message': 'arm_return_paused'})
                        else:
                            stage = 'gripper'
                            receipt['ok'] = False
                            gripper = tools['set_gripper'](opening)
                            receipt['gripper_return']['execution'] = compact(gripper)
                            if not gripper.ok or gripper.terminated or gripper.truncated:
                                receipt['error'] = {'message': 'gripper_return_failed'}
                            else:
                                final = self.runtime.get_robot_state()
                                actual_opening = float(final.gripper_positions['primary'])
                                actual = list(final.joint_positions['primary'])
                                receipt['gripper_return'].update(actual_position=compact(actual_opening))
                                receipt['actual_joints'] = compact(actual)
                                if (not math.isfinite(actual_opening) or not 0 <= actual_opening <= 1
                                        or abs(actual_opening - opening) > RESET_GRIPPER_TOLERANCE):
                                    receipt['error'] = {'message': 'gripper_return_position_not_reached'}
                                elif len(actual) != len(target) or not all(
                                        math.isfinite(float(a)) and abs(float(a)-float(b)) <= 0.01
                                        for a, b in zip(actual, target)):
                                    receipt['error'] = {'message': 'arm_return_position_not_reached'}
                                elif stopped():
                                    receipt['error'] = {'message': 'arm_return_paused'}
                                else:
                                    receipt.update(ok=True, error=None)
        except Exception as error:
            message = ('initial_gripper_position_invalid' if str(error) == 'initial_gripper_position_invalid'
                       else 'gripper_return_failed' if stage == 'gripper' else 'arm_return_failed')
            receipt.update(ok=False, error={'message': message, 'type': type(error).__name__})
        finally:
            self._revoke()
        return receipt

    def _return_robot(self):
        self.step('RETURN')
        receipt = self._reset_receipt()
        self.state['interventions'].append(dict(time=time.time(), kind='arm_return_result', result=receipt))
        self.state['history'].append({'arm_return_result': receipt})
        if self.stop.is_set() or self.runtime.paused:
            self.save('paused'); return False
        if self.runtime.faulted or not receipt['ok']:
            self.save('waiting_operator', reason='robot_reset_failed', error_category='reset'); return False
        self.save(reason='robot_reset_verified', error_category=None)
        return True

    def return_to_initial(self, session_id, confirmed):
        with self.lock:
            self.check_session(session_id)
            if self.busy() or self.state['status'] not in WAITING: raise ValueError('experiment_not_waiting_for_reset')
            if confirmed is not True: raise ValueError('explicit_return_confirmation_required')
            acknowledged = self._acknowledge('human_requested_arm_return')
            entry = dict(time=time.time(), kind='human_requested_arm_return')
            if acknowledged: entry['acknowledged_robot_state'] = acknowledged
            self.state['interventions'].append(entry)
            self.save('returning')
            self.step('RESET')
            def move():
                if self._return_robot():
                    self.save('waiting_reset', reason='robot_reset_verified_confirm_scene')
            return self._launch(move)

    def pause(self, session_id):
        with self.lock:
            self.check_session(session_id)
            if self.state['status'] in TERMINAL and self.replay is None: raise ValueError('experiment_finished')
            self.stop.set()
            if not self.busy(): self.save('paused', pending=None)
            self.state['interventions'].append(dict(time=time.time(), kind='pause_requested'))
            self.save()

    def _finish_end(self):
        self._failed_call = self._generation_resume = None
        self.state.pop('end_requested', None)
        self.step('END')
        self.save('stopped', reason='operator_ended_experiment', pending=None)

    def end(self, session_id, expected_replay_id=...):
        with self.lock:
            if not self.state or session_id != self.state['session_id']: raise ValueError('experiment_session_changed')
            if expected_replay_id is not ... and expected_replay_id != (self.replay or {}).get('id'):
                raise ValueError('experiment_session_changed')
            if self.replay is not None:
                self.stop.set()
                if not self.replay.get('end_requested'):
                    self.replay['end_requested'] = True
                    self.state['interventions'].append(dict(time=time.time(), kind='human_ended_replay', replay_id=self.replay['id']))
                    self.save()
                return
            if self.state.get('end_requested') or self.state['status']=='stopped': return
            if self.state['status'] in TERMINAL: raise ValueError('experiment_finished')
            self.stop.set()
            self.state['interventions'].append(dict(time=time.time(), kind='human_ended_experiment',
                                                    phase=self.state['status']))
            if self.busy() and not self._worker_drained:
                self.state['end_requested'] = True
                self.save('ending', pending=None)
            else:
                self._revoke()
                self._finish_end()
