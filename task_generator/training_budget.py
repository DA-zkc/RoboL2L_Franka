"""Phase-wide admission for unchanged, frozen Player/AC/V campaigns.

The cap-harness batch parent creates no scene and spawns at most seed_workers
workers. Reserve that complete GPU group before the model host, plus one CPU
and memory slot for the host. No worker performs a second global admission.
"""
from contextlib import contextmanager
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .scene_budget import (budget_from_spec, current_budget_spec,
                           current_scene_group, cancellable_heartbeat)


def phase_resources(spec, *, phase, gpu, seed_workers):
    require(phase in ('baseline', 'guided', 'ac', 'verifier'), 'unknown training phase')
    require(type(seed_workers) is int and seed_workers > 0, 'positive frozen seed worker count required')
    policy = spec['policy']
    require('max_gpu_scenes' in policy, 'training requires a shared split GPU scene budget')
    require(policy['max_gpu_scenes'] <= 28 and policy['max_cpu_tokens'] <= 72 and
            policy['max_memory_mib'] <= 131072, 'training budget exceeds authorized resource capacity')
    require(policy['gpu_limits'] and all(key in {str(i) for i in range(1, 8)} and
            type(value) is int and 0 < value <= 4 for key, value in policy['gpu_limits'].items()),
            'training GPU capacity is limited to GPUs 1 through 7, four scenes each')
    require(str(gpu) in policy['gpu_limits'], 'frozen training GPU is outside the shared GPU budget')
    estimate = spec['scene_memory_mib']
    require(type(estimate) is int and estimate > 0, 'positive training scene memory estimate required')
    player = phase in ('baseline', 'guided')
    count = seed_workers if player else 0
    require(count <= policy['gpu_limits'][str(gpu)] and count <= policy['max_gpu_scenes'],
            'frozen seed worker count exceeds shared GPU capacity')
    slots = count + 1
    row = dict(scenes=slots, cpu_tokens=slots, memory_mib=slots*estimate,
               gpu=str(gpu) if player else None, gpu_scenes=count)
    for key, limit, retained in (('scenes','max_scenes','reserved_scenes'),
            ('cpu_tokens','max_cpu_tokens','reserved_cpu_tokens'),
            ('memory_mib','max_memory_mib','reserved_memory_mib')):
        require(row[key] <= policy[limit]-policy[retained], 'training phase exceeds available '+key+' capacity')
    return row


@contextmanager
def training_admission(spec, *, phase, gpu, seed_workers, heartbeat):
    active = current_budget_spec()
    require(spec is not None or active is not None, 'explicit shared training budget required')
    spec = active if spec is None else spec
    require(active is None or canonical(active) == canonical(spec), 'training budget differs from active shared budget scope')
    require(current_scene_group() is None, 'training phase must not nest inside another scene reservation')
    # Copy through canonical JSON so later caller mutations cannot alter receipts.
    import json
    spec = json.loads(canonical(spec))
    budget = budget_from_spec(spec)
    resources = phase_resources(spec,phase=phase,gpu=gpu,seed_workers=seed_workers)
    receipt = dict(schema_version='training_resource_admission_v1', budget=spec,
                   phase=phase, seed_workers=seed_workers, resources=resources)
    with budget.acquire(resources,heartbeat=cancellable_heartbeat(heartbeat)) as lease:
        yield receipt, lease


OWNERSHIP_ENV = 'TG_TRAINING_PROCESS_OWNER'


def stop_training_process(process, marker, *, timeout=10):
    """Wait for actual Player descendants, including its separate-session tools.

    Player copies the host environment when spawning cap-harness. The unique
    non-secret marker survives both setsid and reparenting; process group alone
    cannot identify that topology. Never release admission while it is live.
    """
    import os
    from pathlib import Path
    import signal
    import time
    import subprocess
    from .native_process import terminate_owned
    proc = Path('/proc')
    # Keep the existing portable process-group cleanup for offline platforms.
    if not proc.is_dir():
        terminate_owned(process, grouped=True)
        return
    expected = (OWNERSHIP_ENV+'='+marker).encode()
    def owned():
        result = []
        for entry in proc.iterdir():
            if not entry.name.isdecimal():continue
            try:
                # Read only for exact in-memory comparison; never log environment.
                if expected not in (entry/'environ').read_bytes().split(b'\0'):continue
                state = (entry/'stat').read_text().rsplit(')',1)[1].split()[0]
                if state != 'Z':result.append(int(entry.name))
            except (FileNotFoundError,ProcessLookupError,PermissionError):continue
        return result
    def send(pids, signum):
        for pid in pids:
            try:os.kill(pid,signum)
            except ProcessLookupError:pass
    try:
        initial = owned()
        send(initial, signal.SIGTERM)
        # Kill the root even if it failed before establishing its environment.
        if process.poll() is None:
            process.terminate()
        grace = time.monotonic()+.5
        while True:
            pids = owned()
            if not pids:break
            if time.monotonic()>=grace:send(pids,signal.SIGKILL)
            # Even a process stuck in kernel teardown keeps the reservation
            # charged. A timeout must never release live scene capacity.
            time.sleep(.01)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError('training host remains live after owned cleanup') from None
