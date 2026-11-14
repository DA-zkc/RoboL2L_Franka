"""External host connection for the versioned Player/AC/V loop.

A staged branch is not model execution. A provider item is dispatch evidence;
an agent return is not a Player success. Only original audits advance the loop.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from task_proposer.artifacts import file_ref, publish, read_ref, seal
from task_proposer.contracts import parse_json, require
from task_proposer.identity import canonical
from .training_host_child import provider_module, validate_import_inventory

PROTECTED_MAIN_FILES = Path(__file__).with_name('original_main_sources.json').resolve()


def protected_main_inventory(root):
    """Cover every Player/AC source and prompt, including newly added modules."""
    return {path.relative_to(root).as_posix()
            for package in ('player', 'acv') for path in (root / package).rglob('*')
            if path.is_file() and path.suffix in ('.py', '.md')
            and '__pycache__' not in path.parts} | {'tools/register_libero_family.py'}


def original_main_binding():
    """Locate protected main through actual original imports, never outer __file__."""
    import acv
    import player
    roots = {Path(module.__file__).resolve().parents[1] for module in (acv, player)}
    require(len(roots) == 1, 'actual original Player and AC module roots differ')
    root = roots.pop()
    hashes = read_ref(file_ref(PROTECTED_MAIN_FILES))
    require(set(hashes) == protected_main_inventory(root),
            'complete protected Player/AC/V source inventory required')
    files = {}
    for relative, digest in hashes.items():
        path = root / relative
        require(path.resolve().is_relative_to(root), 'protected source escapes main')
        ref = dict(path=str(path), sha256=digest)
        read_ref(ref, json_value=False)
        files[relative] = ref
    return dict(root=str(root), files=files, manifest=file_ref(PROTECTED_MAIN_FILES))


def training_import_binding(lock, main):
    code = Path(lock['code_manifest']['path']).parent
    sdk = read_ref(lock['sdk_lock'])
    imports = {}
    for name in ('player', 'acv'):
        imports[name] = main['files'][name + '/__init__.py']
    imports['player.cli'] = main['files']['player/cli.py']
    imports['acv.loop'] = main['files']['acv/loop.py']
    for name in ('task_generator', 'task_proposer', 'runtime_plugins'):
        imports[name] = file_ref(code / name / '__init__.py')
    imports['task_generator.goals'] = file_ref(code / 'task_generator/goals.py')
    imports['task_proposer.contracts'] = file_ref(code / 'task_proposer/contracts.py')
    imports['cap_harness'] = file_ref(Path(sdk['module_roots']['cap_harness']) / '__init__.py')
    return dict(schema_version='original_training_import_binding_v1', python=lock['python'],
                prefix=str(Path(lock['runtime_root']) / '.venv-libero'), imports=imports,
                code_root=str(code), main=main)


def freeze_existing_host(root, *, launch, api_agent, client_env, codex):
    """CPU-only discovery of the configured existing host; no API request."""
    for ref in (launch, api_agent, client_env, codex):
        read_ref(ref, json_value=False)
    require(Path(launch['path']).parent == Path(api_agent['path']).parent == Path(client_env['path']).parent,
            'existing host files must share the original reproduction directory')
    require(os.access(codex['path'], os.X_OK), 'existing Codex executable required')
    configured = provider_module(api_agent).provider()
    model = configured.get('RATS_ISAAC_MODEL')
    require(isinstance(model, str) and model.strip(), 'explicit configured host model required')
    require(configured.get('RATS_ISAAC_API_KEY') and configured.get('RATS_ISAAC_BASE_URL'),
            'existing host provider is not configured')
    return seal(root, dict(schema_version='existing_codex_host_v1', launch=launch,
                          api_agent=api_agent, client_env=client_env, codex=codex,
                          model=model, reasoning_effort='high',
                          credential_source='Existing server provider file; secret not copied'))


@contextmanager
def ownership(path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('existing host session is still owned by another process') from None
        yield stream.fileno()


class ExistingCodexHost:
    def __init__(self, host_lock, artifact_root, *, popen=subprocess.Popen, sleep=time.sleep):
        self.host_lock = host_lock
        self.child_ref = file_ref(Path(__file__).with_name('training_host_child.py').resolve())
        self.root = Path(artifact_root).resolve()
        self.popen = popen; self.sleep = sleep

    def _locked(self, contract):
        lock = read_ref(self.host_lock, self.root)
        require(lock['schema_version'] == 'existing_codex_host_v1', 'existing host lock required')
        for key in ('launch', 'api_agent', 'client_env', 'codex'):
            read_ref(lock[key], json_value=False)
        require(contract.get('id') == lock['model'], 'host model differs from original frozen model')
        require(contract.get('reasoning_effort') == lock['reasoning_effort'] == 'high',
                'existing host effort differs from original frozen effort')
        configured = provider_module(lock['api_agent']).provider()
        require(configured.get('RATS_ISAAC_MODEL') == lock['model'], 'configured provider model changed')
        return lock

    @staticmethod
    def _event(raw, thread):
        try:
            value = parse_json(raw)
        except (ValueError, TypeError):
            return thread, None
        if value.get('type') == 'thread.started':
            return value.get('thread_id'), None
        if (thread and value.get('type') in ('item.started', 'item.completed') and
                value.get('item', {}).get('type') in
                ('agent_message', 'reasoning', 'command_execution', 'mcp_tool_call', 'web_search')):
            return thread, value
        return thread, None

    def _finish(self, audit, request):
        """Recover only a conclusive original host exit, with actual model events."""
        required = ('exit.json', 'launch.json', 'final.txt', 'events.jsonl', 'actual-host-execution.json')
        require(all((audit / name).is_file() for name in required),
                'incomplete/uncertain host session; inspect preserved evidence before recovery')
        exit_ref = file_ref(audit / 'exit.json'); launch_ref = file_ref(audit / 'launch.json')
        require(read_ref(exit_ref).get('exit_code') == 0,
                'incomplete/uncertain host session: original host did not exit successfully')
        require(read_ref(launch_ref).get('model') == request['model_contract']['id'], 'actual launched model changed')
        execution_ref = file_ref(audit / 'actual-host-execution.json')
        execution = read_ref(execution_ref)
        require(all(execution.get(key) == request[key] for key in
                    ('host_lock', 'child', 'model_contract', 'prompt', 'work', 'runtime_root', 'registry')),
                'actual host execution differs from frozen request')
        require(execution.get('resource_admission') == request.get('resource_admission'),
                'actual training resource admission differs from frozen request')
        if request.get('resource_admission') is not None:
            from .scene_budget import ENV
            require(parse_json(execution['environment'][ENV]) == request['resource_admission']['budget'],
                    'actual training shared budget environment changed')
        require(execution.get('evidence_access') == request.get('evidence_access'),
                'actual host evidence access differs from frozen request')
        require(execution['environment']['TG_BUNDLE_REGISTRY'] == request['registry']['path'] and
                execution['environment']['LIBERO_CONFIG_PATH'] == str(Path(request['runtime_root']) / '.libero') and
                execution['environment']['CUDA_VISIBLE_DEVICES'] == execution['environment']['MUJOCO_EGL_DEVICE_ID'] == request['gpu'],
                'actual host execution runtime environment changed')
        if request['import_binding'] is not None:
            require(execution.get('python_imports'), 'actual native import preflight evidence missing')
            validate_import_inventory(request['import_binding'], read_ref(execution['python_imports']))
        thread = None; first = None; first_thread = None
        for raw in (audit / 'events.jsonl').read_text().splitlines():
            thread, observed = self._event(raw, thread)
            if observed and first is None:
                first = observed; first_thread = thread
        require(first is not None, 'existing host exit lacks an actual model event')
        dispatch_path = audit / 'dispatch.json'
        if dispatch_path.is_file():
            dispatch = read_ref(file_ref(dispatch_path))
            observed = read_ref(dispatch, self.root)
            require(observed['host_lock'] == self.host_lock and observed['prompt'] == request['prompt'] and
                    observed['model_contract'] == request['model_contract'] and
                    observed['thread_id'] == first_thread and observed['observed_event'] == first,
                    'actual model dispatch differs from immutable session evidence')
        else:
            dispatch = seal(self.root, dict(schema_version='existing_host_dispatch_v1',
                host_lock=self.host_lock, prompt=request['prompt'], model_contract=request['model_contract'],
                thread_id=first_thread, observed_event=first, observed_at=datetime.now(timezone.utc).isoformat()))
            publish(dispatch_path, canonical(dispatch).encode())
        result = dict(schema_version='existing_host_result_v1', status='agent_returned',
                      dispatch=dispatch, events=file_ref(audit / 'events.jsonl'), execution=execution_ref,
                      final=file_ref(audit / 'final.txt'), exit=exit_ref, launch=launch_ref)
        publish(audit / 'completed.json', canonical(result).encode())
        return result

    def run(self, *, prompt, model_contract, work, audit, runtime_root, registry,
            gpu, data_root, main_root, import_binding=None, evidence_access=None,
            compute_contract=None,
            resource_admission=None, resource_lease=None,
            on_started=None, heartbeat=lambda: None):
        from .scene_budget import cancellable_heartbeat
        heartbeat = cancellable_heartbeat(heartbeat)
        self._locked(model_contract)
        read_ref(prompt, json_value=False); read_ref(registry)
        runtime = Path(runtime_root).resolve(strict=True)
        require((runtime / '.libero').is_dir() and (runtime / '.venv-libero/bin').is_dir(),
                'isolated native runtime is incomplete')
        require(str(gpu).isdigit(), 'explicit existing Player GPU required')
        audit = Path(audit).resolve(); work = Path(work).resolve(strict=True)
        require(not audit.is_relative_to(work), 'private host audit must be outside Player workspace')
        read_ref(self.child_ref,json_value=False)
        child = Path(self.child_ref['path'])
        request = dict(schema_version='existing_host_request_v1', host_lock=self.host_lock,
                       prompt=prompt, model_contract=model_contract, child=file_ref(child),
                       work=str(work), audit=str(audit), runtime_root=str(runtime), registry=registry,
                       gpu=str(gpu), data_root=str(Path(data_root).resolve()),
                       main_root=str(Path(main_root).resolve()), import_binding=import_binding)
        if compute_contract is not None:
            require(evidence_access is None and resource_admission is not None and
                    resource_admission.get('phase') in ('baseline','guided'),
                    'Player compute transport requires a charged Player phase')
            request['compute_contract']=compute_contract
        if resource_admission is not None:
            require(resource_lease is not None and resource_lease.resources == resource_admission['resources'],
                    'live training resource lease differs from phase admission')
            request['resource_admission'] = resource_admission
        else:
            require(resource_lease is None, 'training resource lease requires an admission contract')
        if evidence_access is not None:
            require(evidence_access.get('mode') == 'read-only', 'read-only evidence contract required')
            inputs = evidence_access.get('read_roots', []) + evidence_access.get('read_files', [])
            require(all(not Path(path).resolve().is_relative_to(work) for path in inputs),
                    'review workspace must not contain original inputs')
            request['evidence_access'] = evidence_access
        audit.mkdir(parents=True, exist_ok=True, mode=0o700)
        with ownership(audit / 'owner.lock') as fd:
            # Durable semantic request excludes the process-local FD. A crash after
            # intent publication cannot silently launch another paid session.
            intent = audit / 'intent.json'
            if intent.exists():
                require(read_ref(file_ref(intent)) == request, 'existing host request changed on retry')
                result = self._finish(audit, request)
                if on_started:
                    on_started(result['dispatch'])
                return result
            publish(intent, canonical(request).encode())
            private = dict(request, owner_fd=fd)
            descriptors = (fd,)
            if resource_lease is not None:
                private['resource_reservation'] = dict(path=str(resource_lease.path), fd=resource_lease.fileno())
                descriptors += resource_lease.inherited_fds()
            request_path = audit / 'process-request.json'
            publish(request_path, canonical(private).encode())
            events_path = audit / 'events.jsonl'
            dispatch = None; thread = None
            def capture(stream):
                nonlocal dispatch, thread
                while True:
                    offset = stream.tell(); raw = stream.readline()
                    if not raw or not raw.endswith('\n'):
                        stream.seek(offset); break
                    thread, observed = self._event(raw, thread)
                    if observed and dispatch is None:
                        dispatch = seal(self.root, dict(schema_version='existing_host_dispatch_v1',
                            host_lock=self.host_lock, prompt=prompt, model_contract=model_contract,
                            thread_id=thread, observed_event=observed,
                            observed_at=datetime.now(timezone.utc).isoformat()))
                        publish(audit / 'dispatch.json', canonical(dispatch).encode())
                        if on_started:
                            on_started(dispatch)
            with events_path.open('x', encoding='utf-8') as output:
                os.chmod(events_path, 0o600)
                from .training_budget import OWNERSHIP_ENV, stop_training_process
                marker = str(resource_lease.path if resource_lease is not None else audit / 'owner.lock')
                process = self.popen([sys.executable, '-I', str(child), str(request_path)],
                    cwd=str(runtime), stdin=subprocess.DEVNULL, stdout=output,
                    stderr=subprocess.STDOUT, pass_fds=descriptors, start_new_session=True,
                    env=dict(os.environ, **{OWNERSHIP_ENV: marker}))
                try:
                    with events_path.open(encoding='utf-8') as source:
                        while process.poll() is None:
                            heartbeat(); capture(source); self.sleep(.25)
                        capture(source)
                    heartbeat()
                finally:
                    # A successful host may still have background tools. Reap its
                    # entire isolated group before the phase reservation releases.
                    stop_training_process(process, marker)
            require(dispatch is not None, 'existing host returned without an actual model event')
            require(process.returncode == 0, 'existing host failed; preserve diagnostics and do not relaunch')
            return self._finish(audit, request)


def ac_input(request, history_path):
    """Pass original coach prompts and own public history, never private TG refs."""
    parts = [read_ref(ref, json_value=False).decode() for ref in request['prompts']]
    visible = {key: request[key] for key in
               ('request_id', 'round', 'max_rounds', 'round_policy', 'required_revision_evidence')}
    # These are the original same-task public learning archives. Family_contract
    # includes registration/native provenance and is deliberately not serialized.
    for key in ('current_baseline', 'previous_guided', 'previous_candidate',
                'previous_verdict', 'parent_candidate_sha256', 'prior_rounds',
                'evidence_access', 'verifier_version'):
        if key in request:
            visible[key] = request[key]
    # Prior-round dicts also contain staging/private family-adjacent data. Limit
    # each to the original public Player/AC/V archives allowed by revision.md.
    visible['prior_rounds'] = [{k: row[k] for k in ('number', 'baseline', 'guided', 'candidate', 'verdict') if k in row}
                               for row in request.get('prior_rounds', [])]
    parts.append('Original AC request context:\n' + canonical(visible))
    parts.append('Read only the original frozen prompts, the public learning files listed by '
                 f'this history index: {Path(history_path).resolve()}, and the supplied prior-round '
                 'public Player/AC/V archives. Do not execute the robot. Return the exact '
                 'request_id/candidate JSON object as your final answer. Do not read native assets, '
                 'Oracle, task-generator artifacts, sibling runs, or future guided results.')
    return '\n\n'.join(parts) + '\n'


def verifier_input(request):
    """Expose the frozen review and public evidence, never TG delivery internals."""
    visible = {key: request[key] for key in (
        'request_id', 'role', 'verifier_version', 'branch', 'round', 'task', 'metrics',
        'candidate', 'baseline', 'guided', 'evidence', 'current_guided_evidence',
        'evidence_access', 'selection_required', 'accepted_rounds')}
    visible['prior_rounds'] = [{key: row[key] for key in
        ('number', 'baseline', 'guided', 'candidate', 'verdict', 'v_metrics') if key in row}
        for row in request.get('prior_rounds', [])]
    return (read_ref(request['prompt'], json_value=False).decode() +
            '\n\nOriginal V request context:\n' + canonical(visible) +
            '\nReturn the exact verdict JSON as your final answer. The coordinator submits it. '
            'Only your scratch workspace is writable; all supplied evidence is read-only. '
            'Do not read native assets, Oracle, task-generator artifacts, sibling runs or '
            'future results. Do not invoke robot or orchestration tools.\n')


def advance_original(store, branch, state, result, *, guided_run_root=None):
    require(result.get('status') == 'agent_returned', 'actual model-owned host result required')
    if state['phase'] == 'baseline':
        return store.baseline_ready(branch)
    if state['phase'] == 'guided':
        return store.verify(branch)
    if state['phase'] == 'verifier':
        return store.submit_verdict(branch, read_ref(result['final']))
    require(state['phase'] == 'ac', 'no model work is requested for this phase')
    response = read_ref(result['final'])
    return store.submit_ac(branch, response, guided_run_root)


def phase_job(state, store_root, audit_root):
    """Resolve only the original handoff requested by the current branch phase."""
    phase = state['phase']; number = state['round']; branch = state['branch']
    require(phase in ('baseline', 'ac', 'guided', 'verifier'), 'branch has no pending model job')
    cycle = Path(store_root) / 'branches' / branch / f'round-{number:02d}' / 'cycle'
    record = state['rounds'][-1]
    audit = Path(audit_root) / branch / f'round-{number:02d}' / phase
    contract = dict(id=state['model'], reasoning_effort=state['effort'])
    access = None
    if phase == 'ac':
        request = read_ref(record['ac_request'])
        require(request['branch'] == branch and request['round'] == number, 'AC request identity changed')
        history = cycle / 'history.json'
        require(history.is_file(), 'original AC history index missing')
        prompt = publish(audit.parent / 'ac-input.md', ac_input(request, history).encode())
        work = audit.parent / 'ac-work'; work.mkdir(parents=True, exist_ok=True, mode=0o700)
        data_root = work
        access = request.get('evidence_access')
    elif phase == 'verifier':
        request = read_ref(record['v_request'])
        require(request['branch'] == branch and request['round'] == number, 'V request identity changed')
        model = request['model_contract']
        require(model['fresh_agent_session_required'] is True and model['model'] == contract['id']
                and model['reasoning_effort'] == contract['reasoning_effort'], 'V model contract changed')
        prompt = publish(audit.parent / 'verifier-input.md', verifier_input(request).encode())
        work = Path(request['response_path']).parent / 'scratch'
        require(str(work) in request['evidence_access']['write_paths'], 'V scratch permission missing')
        work.mkdir(parents=True, exist_ok=True, mode=0o700)
        data_root = work
        access = request['evidence_access']
    else:
        handoff = record['baseline_handoff' if phase == 'baseline' else 'guided_handoff']
        require(handoff.get('fresh_agent_session_required') is True, 'original Player requires a fresh model session')
        require(handoff['model_contract'] == contract, 'original handoff model contract changed')
        prompt = dict(path=handoff['package'], sha256=handoff['package_sha256'])
        read_ref(prompt, json_value=False)
        if phase == 'baseline':
            work = Path(handoff['baseline_task'])
            work.mkdir(parents=True, exist_ok=True, mode=0o700)
            data_root = Path(state['template']['run_root'])
        else:
            from player.context import build
            guided = build(**handoff['player'])
            work = guided.task_dir
            data_root = guided.run_root
    job = dict(prompt=file_ref(prompt) if isinstance(prompt, Path) else prompt,
               model_contract=contract, work=work, audit=audit, data_root=data_root)
    if access is not None:
        job['evidence_access'] = access
    return job


def training_runtime(delivery):
    """Require a real FrozenTask and its actual native runtime, never raw refs."""
    from .delivery import DeliveryEnvelope
    from .native_worker import verify_runtime
    require(isinstance(delivery, DeliveryEnvelope), 'verified delivery envelope required')
    delivery.revalidate()
    facts = delivery.frozen.revalidate()
    root = delivery.frozen.artifact_root
    runner = read_ref(delivery.runner_ref, root)
    runtime_binding = read_ref(facts['build']['runtime_lock'], root)
    proof = runtime_binding.get('proof_native_compile_runtime')
    require(proof, 'actual NativeCompile runtime proof required for training')
    lock = verify_runtime(proof, root)
    require(lock['mode'] == 'production', 'calibration runtime cannot dispatch training')
    require(Path(runner['context']['aspire_root']).resolve() == Path(lock['runtime_root']).resolve(),
            'original Player ASPIRE root differs from qualified native runtime')
    registry = facts['index']['native_registry']
    read_ref(registry, root)
    main = original_main_binding()
    isolation=read_ref(lock['isolation_manifest'],root)
    return dict(runtime_root=Path(lock['runtime_root']), registry=registry,
                compute_transport=isolation.get('harness_transport')=='player-compute-v1',
                main_root=Path(main['root']), import_binding=training_import_binding(lock, main),
                gpu=runner['context']['gpu'], seed_workers=runner['campaign'].get('seed_workers', 4),
                model_contract=dict(id=runner['settings']['model'],
                reasoning_effort=runner['settings']['effort']))


def player_compute_contract(state, runtime):
    if state['phase'] not in ('baseline','guided'):return None
    campaign=state['campaign'];workers=runtime['seed_workers']
    require(type(workers) is int and workers==campaign.get('seed_workers')==4,
            'Player compute worker count differs from frozen campaign')
    require(str(runtime['gpu']) in {str(i) for i in range(1,8)},'Player GPU is reserved or unsupported')
    dev=list(campaign['dev_seeds']);unseen=list(campaign['unseen_seeds'])
    for seeds in (dev,unseen):
        require(seeds and all(type(x) is int and x>=0 for x in seeds) and len(set(seeds))==len(seeds),
                'Player compute seeds are invalid or duplicated')
    require(not set(dev)&set(unseen),'Player compute seed sets overlap')
    task=state['rounds'][-1]['task']
    return dict(benchmark=task['benchmark'],suite=task['suite'],task_id=task['task_id'],
                dev_seeds=dev,unseen_seeds=unseen,seed_workers=workers)


def existing_delivery_start(queue,root,delivery_id,branch,handoff_receipt,host_lock,model_contract):
    store=vars(queue).get('store') if queue is not None else None
    if store is None:return None
    with store.transaction() as db:
        row=db.execute('SELECT payload FROM deliveries WHERE id=?',(delivery_id,)).fetchone()
    if row is None:return None
    ref=json.loads(row['payload']).get('runner_ack')
    if ref is None:return None
    ack=read_ref(ref,root)
    require(ack.get('schema_version')=='runner_started_v1' and ack.get('status')=='started' and
            ack.get('delivery_id')==delivery_id and ack.get('branch_id')==branch and
            ack.get('handoff_receipt')==handoff_receipt and
            ack.get('runner_id')=='existing-codex-'+host_lock['sha256'][:24],
            'existing delivery start identity changed')
    dispatch=read_ref(ack['model_dispatch'],root)
    require(dispatch['host_lock']==host_lock and dispatch['model_contract']==model_contract,
            'existing delivery start host/model changed')
    return ref


def host_audit_root(store_root,host):
    root=Path(store_root)/'original-host-sessions'
    ref=vars(host).get('child_ref')
    if ref is None:return root
    read_ref(ref,json_value=False)
    # A repaired adapter creates a distinct attempt; old intents and failures
    # remain at their original paths and can never be overwritten on retry.
    # Include the immutable frozen root path: broker dependencies may change
    # without changing the adapter's own bytes.
    return root/('adapter-'+hashlib.sha256(canonical(ref).encode()).hexdigest())


class OriginalMainRunner:
    """Run one exact original branch; original audits control every transition."""
    def __init__(self, delivery, original_store, host, *, queue=None, budget_spec=None):
        self.budget_spec = budget_spec
        self.delivery = delivery; self.store = original_store; self.host = host; self.queue = queue

    def run(self, *, through='branch', heartbeat=lambda: None):
        from .delivery import start_or_reconcile
        require(through in ('baseline', 'branch'), 'unknown original runner boundary')
        runtime = training_runtime(self.delivery)
        self.host._locked(runtime['model_contract'])
        handoff = start_or_reconcile(self.delivery, self.store)
        if self.queue is not None:
            self.queue.record_handoff(handoff['delivery_id'], handoff)
        root = self.delivery.frozen.artifact_root
        branch = self.delivery.document['branch_id']
        audit_root = host_audit_root(self.store.root,self.host)
        def started(dispatch_ref):
            # Delivery has one immutable first-start acknowledgement. A repair
            # records its own dispatch but never replaces that original receipt.
            if existing_delivery_start(self.queue,root,handoff['delivery_id'],branch,
                    handoff['receipt'],self.host.host_lock,runtime['model_contract']) is not None:
                return
            actual = read_ref(dispatch_ref, root)
            ack = seal(root, dict(schema_version='runner_started_v1', status='started',
                delivery_id=handoff['delivery_id'], branch_id=branch,
                runner_id='existing-codex-' + self.host.host_lock['sha256'][:24],
                started_at=actual['observed_at'], handoff_receipt=handoff['receipt'],
                model_dispatch=dispatch_ref))
            # The one delivery is acknowledged at its first actual model event.
            # Later AC/guided events remain in their own session receipts.
            ack_path = self.store.root / 'original-host-sessions' / branch / 'delivery-started.json'
            if ack_path.exists():
                previous = read_ref(file_ref(ack_path)); read_ref(previous, root)
                ack = previous
            else:
                publish(ack_path, canonical(ack).encode())
            if self.queue is not None:
                self.queue.ack_started(handoff['delivery_id'], branch, ack)
        while True:
            heartbeat()
            state = self.store.status(branch)
            if state['phase'] in ('accepted', 'discarded'):
                return state
            if through == 'baseline' and state['phase'] != 'baseline':
                return state
            if state['phase'] == 'verifier' and state['rounds'][-1].get('v_responses'):
                # INSUFFICIENT stays pending until an explicit coordinator submission.
                return state
            # No pre-staged/raw phase can skip the unchanged campaign checks.
            from acv import campaign
            cycle = self.store.root / 'branches' / branch / f"round-{state['round']:02d}" / 'cycle'
            campaign.contract(cycle)
            job = phase_job(state, self.store.root, audit_root)
            arguments = dict(job, runtime_root=runtime['runtime_root'],
                registry=runtime['registry'], gpu=runtime['gpu'],
                main_root=runtime['main_root'], import_binding=runtime['import_binding'],
                on_started=started, heartbeat=heartbeat)
            if runtime.get('compute_transport'):
                compute=player_compute_contract(state,runtime)
                if compute is not None:arguments['compute_contract']=compute
            if 'seed_workers' in runtime:
                from .training_budget import training_admission
                self.delivery.revalidate()
                with training_admission(self.budget_spec, phase=state['phase'],
                        gpu=runtime['gpu'], seed_workers=runtime['seed_workers'],
                        heartbeat=heartbeat) as (admission, lease):
                    result = self.host.run(**arguments, resource_admission=admission, resource_lease=lease)
            else:
                # Compatibility for synthetic/offline custom runtime adapters.
                result = self.host.run(**arguments)
            guided = Path(state['template']['run_root']).parent / (branch + f"-guided-{state['round']:02d}")
            require(original_main_binding() == runtime['import_binding']['main'], 'original main sources changed during model work')
            advanced = advance_original(self.store, branch, state, result, guided_run_root=guided)
            if state['phase'] == 'verifier' and advanced['phase'] == 'verifier':
                return advanced


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    freeze = commands.add_parser('freeze-host', help='CPU-only lock of existing model host; no model calls')
    freeze.add_argument('--artifact-root', type=Path, required=True)
    for name in ('launch', 'api-agent', 'client-env', 'codex'):
        freeze.add_argument('--' + name, type=Path, required=True)
    run = commands.add_parser('run', help='Execute original model-owned Player/AC/V, after real FrozenTask validation')
    run.add_argument('--delivery-record', type=Path, required=True, help='DeliveryQueue bundle JSON (not a raw task)')
    run.add_argument('--store', type=Path, required=True, help='Original BranchStore root')
    run.add_argument('--host-lock', type=Path, required=True)
    run.add_argument('--outer-store', type=Path, help='Existing OuterStore DB for real started acknowledgement')
    run.add_argument('--scene-budget', type=Path, help='Shared native scene budget spec JSON; otherwise inherited from environment')
    run.add_argument('--through', choices=('baseline', 'branch'), default='branch')
    args = parser.parse_args(argv)
    try:
        if args.command == 'freeze-host':
            result = freeze_existing_host(args.artifact_root, launch=file_ref(args.launch),
                api_agent=file_ref(args.api_agent), client_env=file_ref(args.client_env), codex=file_ref(args.codex))
        else:
            from acv.loop import BranchStore
            from task_proposer.queue import DeliveryQueue
            from task_proposer.store import OuterStore
            record = read_ref(file_ref(args.delivery_record))
            record = record.get('bundle', record)
            delivery = DeliveryQueue._envelope(record)
            queue = None
            if args.outer_store is not None:
                require(args.outer_store.is_file(), 'existing outer queue required')
                queue = DeliveryQueue(OuterStore(args.outer_store))
            host = ExistingCodexHost(file_ref(args.host_lock), delivery.frozen.artifact_root)
            budget_spec = None if args.scene_budget is None else read_ref(file_ref(args.scene_budget))
            result = OriginalMainRunner(delivery, BranchStore(args.store), host, queue=queue, budget_spec=budget_spec).run(through=args.through)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, str(error) + '\n')


if __name__ == '__main__':
    raise SystemExit(main())
