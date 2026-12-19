"""Multiple archived programs within one measured physical attempt."""
import time
import hashlib

from robol2l_deploy.cap.attempt_motion import AttemptMotion
from robol2l_deploy.cap.recording import AttemptRecording
from robol2l_deploy.cap.storage import write_json


def run_cycle(c, *, resume=None, request=None, model=None):
    c._revoke()
    if resume is None:
        c.state.pop('same_scene_retry', None)
        c.step('OBSERVE')
        observation, before = c.observe('before-' + str(c.state['attempts']) + '-' + str(time.time_ns()))
        if not c.state.get('initial'):
            c.save(initial=before, fixed_initial_observed=True)
        if c.state.get('initial_position') and not c.state.get('fixed_initial_observed'):
            c.save(registration_initial=c.state['initial'], initial=before, fixed_initial_observed=True)
    else:
        observation, before, audit = resume
    model = model or c.model_factory()
    if c.state['attempts'] >= 8:
        c._handle(c._decide(model, observation, 'review'), 'review')
        return
    version = 'v%02d' % c.state['attempts']
    entry = next((v for v in c.state['versions'] if v['version'] == version), None)
    if resume is None:
        initial = dict(c.state['initial']['observation']['robot_state'])
        if c.state.get('initial_position'):
            initial.update({k: c.state['initial_position'][k] for k in ('joint_positions', 'end_effector_poses')})
        audit = AttemptMotion(initial, observation.robot_state, synthetic=c.runtime.adapter.synthetic,
                              prior=entry.get('motion') if entry else None)
    def scene_ok():
        try:
            audit.observe(c.runtime.get_robot_state())
        except Exception:
            audit.observe(None)
        motion = audit.report()
        if not motion['eligible']:
            if entry is not None:
                entry['motion'] = motion
                if motion['counted'] and not entry.get('counted'):
                    entry.update(counted=True, status='finished')
                    c.state['attempts'] += 1
            c.save('waiting_operator', reason='scene_changed_or_motion_evidence_unavailable')
            c._failed_call = c._generation_resume = None
            return False
        return True
    if resume is not None and not scene_ok(): return
    while True:
        c._generation_resume = observation, before, audit
        value = c._decide(model, observation, 'generate', request=request, retry_model=request is not None)
        request = None
        c._generation_resume = None
        if c.state.get('same_scene_retry') and entry:
            entry['programs'][-1].update(c._records(value, ('post',)))
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        if value['kind'] != 'program':
            if entry:
                c._handle(value, 'review')
                if value['kind'] == 'finish':
                    entry['status'] = 'finished'
                    c.save()
            else:
                c._handle(value, 'generate')
            return
        # The camera observation is deliberately unchanged. Check robot state
        # before accepting code repaired against that scene.
        if not scene_ok(): return
        c._authorize()
        if entry is None:
            entry = dict(version=version, counted=False, programs=[], status='awaiting_program', before=before)
            c.state['versions'].append(entry)
        program_id = 'c%03d' % (len(entry['programs']) + 1)
        relative = version + '/' + program_id
        program = dict(program_id=program_id, source=value['source'], source_sha256=hashlib.sha256(value['source'].encode()).hexdigest(), reason=value['reason'],
                       source_file=relative + '/source.py', result_file=relative + '/result.json',
                       status='dispatched', counted=None, before=before,
                       rejected=c.state.get('gate', {}).get('rejected', 0), **c._records(value, ('pre_a','pre_b')))
        entry['programs'].append(program)
        for key in ('feedback', 'after', 'outcome', 'post', 'videos', 'pre_a', 'pre_b', 'completion_report'):
            entry.pop(key, None)
        entry.update({k: v for k, v in program.items() if k not in ('before', 'counted')})
        c.save('executing', pending=None)
        c.step('RUN')
        with c.runtime.audit_attempt(audit), AttemptRecording(c.runtime, c.folder,
                c.state.get('record_cameras'), version + '-' + program_id) as recording:
            feedback = c._executor().execute(value['source'], c.folder / relative,
                                                                       should_stop=c.stop.is_set)
            try:
                c.runtime.get_robot_state()
            except Exception:
                audit.observe(None)
        c._revoke()
        motion = audit.report()
        program.update(status='finished', feedback=feedback, motion=motion, counted=motion['counted'])
        entry.update(feedback=feedback, motion=motion, counted=motion['counted'],
                     status='finished' if motion['counted'] else 'awaiting_program')
        if motion['counted']:
            c.state['attempts'] += 1
        write_json(c.folder / relative / 'motion.json', motion)
        c.state['history'].append(dict(version=version, program_id=program_id, source=value['source'],
            reason=value['reason'], feedback=feedback, motion=motion, counted=motion['counted']))
        c.save()
        c.step('RESULT')
        if c.runtime.faulted or (feedback.get('error') or {}).get('code') == 'outcome_unknown':
            c._execution_fault(entry, recording)
            program.update(failure=entry.get('failure'), outcome='execution_failed', videos=entry.get('videos', {}))
            c.save(); return
        c.save('feedback')
        c._finish_recording(recording, program)
        entry['videos'] = program.get('videos', {})
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        if motion['classification'] == 'unknown':
            c.save('waiting_operator', reason='motion_evidence_unknown_or_execution_fault'); return
        if not motion['counted']:
            c.state['same_scene_retry'] = dict(version=version, previous_program=program_id,
                observation_id=before['observation_id'], observation_reused=True, motion=motion,
                instruction='Repair this version using its feedback and original observation; no reset and no new host images.')
            c.step('REPAIR')
            c.save('generating')
            continue
        c.state.pop('same_scene_retry', None)
        observation, after = c.observe('after-' + version)
        entry['after'] = program['after'] = after
        c.save()
        if c.stop.is_set() or c.runtime.paused:
            c.save('paused'); return
        c.step('POST')
        c._handle(c._decide(model, observation, 'review'), 'review')
        return
