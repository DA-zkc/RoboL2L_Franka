"""Shared dependency scheduler for isolated acceptance jobs.

Callbacks launch isolated native children; threads here only coordinate them.
Any internal workers share the same process-level scene/CPU/memory budget.
This module makes no claim of qualification from a process exit code.
"""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import time
import hashlib
import json
from pathlib import Path
from threading import Event
from task_proposer.identity import canonical
from task_proposer.contracts import require


def run_job_graph(jobs, execute, *, slots, checkpoint=None, resume=False, validate_cached=None, expand=None, resources=None, execution_devices=None, resource_admission=None, heartbeat=None, scene_budget=None, restore_workers=1):
    """Opt-in threaded recovery requires thread-safe cache validators."""
    kwargs=dict(slots=slots,checkpoint=checkpoint,resume=resume,validate_cached=validate_cached,expand=expand,resources=resources,execution_devices=execution_devices,resource_admission=resource_admission,heartbeat=heartbeat,scene_budget=scene_budget,restore_workers=restore_workers)
    if checkpoint is None:
        return _run_job_graph(jobs,execute,**kwargs)
    import fcntl
    checkpoint=Path(checkpoint);checkpoint.parent.mkdir(parents=True,exist_ok=True)
    with checkpoint.with_suffix(checkpoint.suffix+'.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('acceptance checkpoint already owned') from None
        return _run_job_graph(jobs,execute,**kwargs)


def _run_job_graph(jobs, execute, *, slots, checkpoint=None, resume=False, validate_cached=None, expand=None, resources=None, execution_devices=None, resource_admission=None, heartbeat=None, scene_budget=None, restore_workers=1):
    require(type(slots) is int and slots > 0, 'positive resource capacity required')
    require(type(restore_workers) is int and restore_workers>0,'positive cache restore worker count required')
    resources = {'default': slots} if resources is None else dict(resources)
    require(resources and all(type(v) is int and v > 0 for v in resources.values()), 'positive resource capacities required')
    from .native_device import normalize_execution_device, execution_device_scope
    if execution_devices is not None:
        require(set(execution_devices)==set(resources),'execution device inventory differs from resource capacities')
        execution_devices={key:normalize_execution_device(dict(value,resource=key)) for key,value in execution_devices.items()}
        require(len({row['gpu'] for row in execution_devices.values()})==len(execution_devices),'duplicate physical GPU devices would bypass capacity')
    occupied = {key: 0 for key in resources}
    from .scene_budget import budget_from_spec,native_job_scene_slots,scene_resources
    joint=scene_budget is not None and scene_budget.get('reserve_worker_groups',False)
    shared=budget_from_spec(scene_budget) if joint else None
    require(not joint or execution_devices is not None,'joint reservations require explicit dynamic device inventory')
    split=joint and scene_budget.get('cpu_only_workers',False)
    if joint:
        require(all(value>=(1 if split else scene_budget['worker_count']+1) for value in resources.values()),'joint resource capacity must fit a complete worker group')
    def weight(job):return 1 if split else native_job_scene_slots(job,scene_budget)
    def invoke(job,resource,reservation,cancel):
        device=None if execution_devices is None else execution_devices[resource]
        from .scene_budget import budget_scope,group_scope,cancellation_scope,cancellable_heartbeat
        with execution_device_scope(device),budget_scope(scene_budget),group_scope(reservation),cancellation_scope(cancel):
            cancellable_heartbeat(lambda:None)()
            return execute(job)
    def available_resources(job):
        count=weight(job)
        if joint and not split and sum(occupied.values())+count>scene_budget['policy']['max_scenes']-scene_budget['policy']['reserved_scenes']:return []
        choices=resources if execution_devices is not None else (job.get('resource','default'),)
        def admitted(key):
            if resource_admission is None:return True
            if hasattr(resource_admission,'admit_weight'):return resource_admission.admit_weight(key,occupied[key],count)
            return resource_admission(key,occupied[key])
        available=[key for key in choices if occupied[key]+count<=resources[key] and admitted(key)]
        return sorted(available,key=lambda key:occupied[key]/resources[key])
    def available_resource(job):
        available=available_resources(job);return available[0] if available else None
    jobs = list(jobs)
    owner=getattr(execute,'__self__',None)
    if owner is not None and hasattr(owner,'prepare_jobs'):jobs=owner.prepare_jobs(jobs)
    if owner is not None and hasattr(owner,'validate_cached'):
        custom_validator=validate_cached
        validate_cached=owner.validate_cached if custom_validator is None else lambda job,result:custom_validator(job,result) and owner.validate_cached(job,result)
    seed_demand_callback=getattr(owner,"remaining_seed_demand",None)
    def seed_demand(job):
        callback=seed_demand_callback
        return callback(job) if callback is not None else None
    ids = [job['case_id'] for job in jobs]
    require(len(ids) == len(set(ids)), 'duplicate acceptance job')
    remaining = dict(zip(ids, jobs))
    known = set(ids)
    for job in jobs:
        require(set(job.get('dependencies', [])) <= known, 'missing dependency')
        require(job.get('resource', 'default') in resources, 'unknown resource')
    visited = set()
    while len(visited) < len(jobs):
        ready = {key for key, job in remaining.items()
                 if key not in visited and set(job.get('dependencies', [])) <= visited}
        require(ready, 'cyclic acceptance dependencies')
        visited.update(ready)
    fingerprints = {}
    original = dict(zip(ids, jobs))
    def fingerprint(key):
        if key not in fingerprints:
            job = original[key]
            deps = {d: fingerprint(d) for d in job.get('dependencies', [])}
            fingerprints[key] = hashlib.sha256(canonical(dict(job=job, dependencies=deps)).encode()).hexdigest()
        return fingerprints[key]
    for key in ids:
        fingerprint(key)
    results = {}
    checkpoint = Path(checkpoint) if checkpoint is not None else None
    saved=json.loads(checkpoint.read_text()) if resume and checkpoint is not None and checkpoint.exists() else {}
    expanded=set()
    def add_children(parent,result):
        if expand is None or parent['case_id'] in expanded:return
        children=list(expand(parent,result));child_ids=[child['case_id'] for child in children]
        require(len(set(child_ids))==len(child_ids) and not set(child_ids)&set(ids),'duplicate expanded job')
        allowed=set(ids)|set(child_ids)
        for child in children:
            require(set(child.get('dependencies',[]))<=allowed,'missing expanded dependency')
            require(child.get('resource','default') in resources,'unknown expanded resource')
        reachable=set(ids)
        while len(reachable)<len(allowed):
            ready={child['case_id'] for child in children if child['case_id'] not in reachable and set(child.get('dependencies',[]))<=reachable}
            require(ready,'cyclic expanded dependencies');reachable.update(ready)
        for child in children:
            key=child['case_id'];remaining[key]=child;original[key]=child;ids.append(key)
        for key in child_ids:fingerprint(key)
        expanded.add(parent['case_id'])
    # Reconstruct the current expansion graph from validated upstream outputs.
    # Never load descendants of a stale/reexecuted parent from the old graph.
    attempted_restore=set()
    def validate_restore(key):
        try:return validate_cached is None or validate_cached(original[key],saved['results'][key])
        except Exception:return False
    restore_pool=ThreadPoolExecutor(max_workers=restore_workers) if saved and restore_workers>1 else None
    try:
        while saved:
            wave=[key for key in ids if key not in results and key not in attempted_restore
                  and all(dep in results for dep in original[key].get('dependencies',[]))
                  and saved.get('results',{}).get(key,{}).get('status')=='pass'
                  and saved.get('fingerprints',{}).get(key)==fingerprint(key)]
            if not wave:break
            attempted_restore.update(wave)
            # Validate independent nodes only. Commit/expand in stable order on
            # the caller thread after the entire dependency wave has finished.
            valid=list(map(validate_restore,wave)) if restore_pool is None else list(restore_pool.map(validate_restore,wave))
            for key,reusable in zip(wave,valid):
                if not reusable:continue
                job=original[key];row=dict(saved['results'][key],task_case=job.get('task_case',job.get('task_id',key)))
                results[key]=row;remaining.pop(key);add_children(job,row)
    finally:
        if restore_pool is not None:restore_pool.shutdown(wait=True,cancel_futures=True)
    def persist():
        if checkpoint is not None:
            checkpoint.parent.mkdir(parents=True, exist_ok=True)
            temp = checkpoint.with_suffix(checkpoint.suffix + '.tmp')
            temp.write_text(canonical(dict(schema_version='acceptance_checkpoint_v2',jobs=original,fingerprints=fingerprints,results=results)))
            temp.replace(checkpoint)
    running = {}
    stopped_for_target=set()
    dispatches = {}
    pool=ThreadPoolExecutor(max_workers=slots)
    try:
        while remaining or running:
            for future,(key,_,_,_,_,cancel) in list(running.items()):
                if not future.done() and seed_demand(original[key])==0:
                    stopped_for_target.add(key)
                    cancel.set()
                    future.cancel()
            if heartbeat is not None:heartbeat()
            while True:
                eligible=[]
                for key, job in list(remaining.items()):
                    if seed_demand(job)==0:
                        results[key]=dict(case_id=key,task_case=job.get("task_case"),status="skip",reason="fifteen_distinct_seeds_available",cancelled_after_seed_target=True)
                        del remaining[key]
                        continue
                    deps=job.get('dependencies', [])
                    if not all(dep in results for dep in deps):continue
                    if any(results[dep]['status']!='pass' and not (job.get("stage")=="finish_block" and results[dep].get("cancelled_after_seed_target") and original[dep].get("stage")=="seed" and original[dep].get("task_case")==job.get("task_case")) for dep in deps):
                        results[key]=dict(case_id=key,task_case=job.get('task_case',job.get('task_id',key)),status='pending',reason='dependency_not_passed')
                        del remaining[key]
                    elif available_resource(job) is not None:
                        eligible.append((key,job))
                if not eligible or len(running)>=slots:break
                def owner(job):return job.get('task_case',job.get('task_id',job['case_id']))
                key,job=min(eligible,key=lambda pair:dispatches.get(owner(pair[1]),0))
                who=owner(job);resource=None;reservation=None;count=weight(job)
                for candidate in available_resources(job):
                    if shared is not None:
                        reservation=shared.try_acquire(scene_resources(scene_budget,gpu=execution_devices[candidate]['gpu'],scenes=native_job_scene_slots(job,scene_budget),**({'gpu_scenes':1} if split else {})))
                        if reservation is None:continue
                    resource=candidate;break
                if resource is None:break  # live admission may change since eligibility
                dispatches[who]=dispatches.get(who,0)+1
                occupied[resource]+=count
                try:
                    if hasattr(resource_admission,'reserve_weight'):resource_admission.reserve_weight(resource,key,count)
                    elif hasattr(resource_admission,'reserve'):resource_admission.reserve(resource,key)
                    execution_job=dict(job,dependency_results_sha256={dep:hashlib.sha256(canonical({k:v for k,v in results[dep].items() if k not in ('started_at','ended_at')}).encode()).hexdigest() for dep in job.get('dependencies',[])})
                    if execution_devices is not None:execution_job=dict(execution_job,resource=resource,declared_resource=job.get('resource','default'))
                    cancel=Event();future=pool.submit(invoke,execution_job,resource,reservation,cancel)
                    running[future]=(key,time.time(),resource,count,reservation,cancel)
                except BaseException:
                    occupied[resource]-=count
                    if reservation is not None:reservation.close()
                    if hasattr(resource_admission,'release'):resource_admission.release(resource,key)
                    raise
                del remaining[key]
            if not running:
                persist()
                if remaining and (resource_admission is not None or joint):time.sleep(.25)
                continue
            done, _ = wait(running, return_when=FIRST_COMPLETED,timeout=.25 if resource_admission is not None or joint or heartbeat is not None else None)
            for future in done:
                key, started, resource,count,reservation,cancel = running.pop(future)
                occupied[resource] -= count
                if reservation is not None:reservation.close()
                if hasattr(resource_admission,'release'):resource_admission.release(resource,key)
                try:
                    result = future.result()
                    require(isinstance(result, dict) and result.get('status') in
                            ('pass', 'fail', 'unknown', 'pending', 'skip'), 'explicit check result required')
                    result = dict(result)
                except Exception as exc:
                    result = dict(status='fail', reason=type(exc).__name__ + ': ' + str(exc))
                if key in stopped_for_target and result.get("status")!="pass":
                    result=dict(status="skip",reason="fifteen_distinct_seeds_available",cancelled_after_seed_target=True,cancellation_detail=result.get("reason"))
                results[key] = dict(result, case_id=key, task_case=original[key].get('task_case',original[key].get('task_id',key)), resource=resource, started_at=started, ended_at=time.time())
                if execution_devices is not None:
                    results[key]['declared_resource']=original[key].get('resource','default')
                    results[key]['resource_allocation']=execution_devices[resource]
                if joint:results[key]['resource_slots_reserved']=count
                add_children(original[key],results[key])
            persist()
    finally:
        # Do not block indefinitely in ThreadPoolExecutor.__exit__. Common
        # native lifecycle heartbeats see this cancellation and terminate only
        # their owned process tree. A reservation stays held until its future
        # actually stops, including during submit/expand/heartbeat failures.
        for future,(_,_,_,_,reservation,cancel) in list(running.items()):
            cancel.set();future.cancel()
            if reservation is not None:future.add_done_callback(lambda done,lease=reservation:lease.close())
        pool.shutdown(wait=False,cancel_futures=True)
    persist()
    return [results[key] for key in ids]


def registration_jobs(task_id, seeds, *, dependency):
    """Expand independent original-entry captures into the shared scene queue."""
    seeds = list(seeds)
    require(len(seeds) == len(set(seeds)) == 15 and
            all(type(s) is int and s >= 0 for s in seeds), 'fifteen distinct seeds required')
    jobs = [dict(case_id=f'{task_id}:capture:{seed}:{role}', task_id=task_id,
                 stage='capture_entry', seed=seed, capture_role=role,
                 dependencies=[dependency])
            for seed in seeds for role in ('initial', 'reopen')]
    jobs.append(dict(case_id=f'{task_id}:registration', task_id=task_id,
                     stage='assemble_registration', seeds=seeds,
                     dependencies=[job['case_id'] for job in jobs]))
    return jobs


def validate_matrix(matrix):
    """Acceptance coverage is separate from three-slot business proposals."""
    from task_proposer.contracts import FAMILIES
    cases = matrix.get('cases')
    require(isinstance(cases, list) and cases, 'nonempty acceptance cases required')
    ids = [case.get('case_id') for case in cases]
    require(all(isinstance(key, str) and key for key in ids) and len(ids) == len(set(ids)), 'unique case IDs required')
    families = {case.get('family') for case in cases}
    require(families <= FAMILIES, 'unknown acceptance family')
    require(families == FAMILIES, 'missing families: ' + ','.join(sorted(FAMILIES - families)))
    for case in cases:
        ref = case.get('config_ref', {})
        require(isinstance(ref, dict) and isinstance(ref.get('path'), str) and
                isinstance(ref.get('sha256'), str) and len(ref['sha256']) == 64,
                'immutable configuration reference required')
    return cases
