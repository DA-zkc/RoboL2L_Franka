"""Resume verified generated configurations through the common freeze DAG.

No proposal list, benchmark matrix, altered configuration, or development
calibration is manufactured here. Immutable prior outputs are revalidated.
"""
from pathlib import Path
from task_proposer.artifacts import read_ref, seal, publish
from task_proposer.contracts import require
from task_proposer.identity import canonical


def completed_blocks(cases, checkpoint):
    ready={};blocked=[]
    for case in cases:
        key=case['case_id'];results=checkpoint['results'];nodes=checkpoint['jobs']
        compile_id=key+':compile';prepare_id=key+':prepare'
        prepare=results.get(prepare_id,{})
        ids=[compile_id,prepare_id]+[key+':seed:'+str(s) for s in prepare.get('seeds',[])]
        if not prepare.get('seeds') or any(results.get(i,{}).get('status')!='pass' for i in ids):
            blocked.append(dict(case_id=key,status='pending',qualified=False,reason='prior_verification_block_incomplete',prior_prepare_status=prepare.get('status')))
            continue
        for i in ids:
            require(i in nodes and nodes[i]['case_id']==i and nodes[i]['task_case']==key
                    and results[i]['case_id']==i and results[i]['task_case']==key,'prior stage identity mismatch')
        ready[key]=ids
    return ready,blocked


def restore_completed_blocks(driver,checkpoint,ready,*,max_workers):
    """Read prior evidence only; a missing receipt defers its own task."""
    from concurrent.futures import ThreadPoolExecutor
    from .native_verifier import NativeCacheMiss
    def restore_case(item):
        key,ids=item
        try:
            for i in ids:
                require(driver.validate_cached(checkpoint['jobs'][i],checkpoint['results'][i]),'prior native evidence could not be restored')
        except NativeCacheMiss as exc:
            return key,dict(case_id=key,status='awaiting_evidence',qualified=False,reason='native_cache_missing',
                            operation=exc.operation,seed=exc.seed,cache_path=exc.path)
        return key,None
    restored={};blocked=[]
    with ThreadPoolExecutor(max_workers=max(1,min(len(ready),max_workers))) as pool:
        for key,pending in pool.map(restore_case,ready.items()):
            if pending is None:restored[key]=ready[key]
            else:blocked.append(pending)
    return restored,blocked


def finalize_generated(spec_ref, checkpoint_ref, *, output, resume=False):
    from task_proposer.store import OuterStore
    from .business_runtime import BusinessNativeCallbacks
    from .acceptance_driver import NativeStageDriver,expand_stage
    from .acceptance import run_job_graph
    from .native_device import runtime_execution_devices,runtime_resource_admission
    from .scene_budget import runtime_scene_budget
    spec=read_ref(spec_ref);root=Path(spec['artifact_root']).resolve();out=Path(output).resolve()
    require(out.is_relative_to(root) and out!=root,'finalization output must be below artifact root')
    require(resume==out.exists(),'new output required or explicitly resume')
    checkpoint=read_ref(checkpoint_ref,root) if checkpoint_ref is not None else None
    require(len({c['case_id'] for c in spec['cases']})==len(spec['cases']),'unique generated case IDs required')
    ready,blocked=completed_blocks(spec['cases'],checkpoint) if checkpoint is not None else ({c['case_id']:[] for c in spec['cases']},[])
    from .initial_state_diversity import sampling_variation
    for case in spec['cases']:
        key=case['case_id']
        if key not in ready:continue
        variation=sampling_variation(read_ref(case['config_ref'],root))
        if variation['status']=='needs_generator_revision':
            del ready[key]
            blocked.append(dict(case_id=key,status='needs_generator_revision',qualified=False,reason=variation['reason'],variation=variation))
    out.mkdir(parents=True,exist_ok=resume)
    publish(out/'inputs.json',canonical(dict(spec=spec_ref,checkpoint=checkpoint_ref)).encode())
    store=OuterStore(out/'sampler.sqlite');specs={}
    expected_versions=dict(protocol=spec['protocol_ref'],task_verification=spec['task_verification'],scope='driver_input_versions_not_an_admission_policy')
    for row in spec['cases']:
        key=row['case_id']
        if key not in ready:continue
        config=read_ref(row['config_ref'],root)
        prior=checkpoint['jobs'][key+':compile']['input_versions'] if checkpoint is not None else dict(config=row['config_ref'],runtime=spec['compile_runtime_ref'],policy=seal(out/'inputs',expected_versions))
        require(prior['config']==row['config_ref'] and prior['runtime']==spec['compile_runtime_ref'],'prior immutable configuration/runtime changed')
        require(read_ref(prior['policy'],root)==expected_versions,'prior protocol or task settings changed')
        callbacks=BusinessNativeCallbacks(store,root,spec['compile_runtime_ref'],spec['protocol_ref'],[],task_verification=spec['task_verification'])
        specs[key]=dict(config=config,config_ref=row['config_ref'],compiler=callbacks.compile,verifier=callbacks,
                        compile_runtime_ref=spec['compile_runtime_ref'],verification_policy_ref=prior['policy'])
    driver=NativeStageDriver(root,specs,store=store)
    restore_workers=min(4,spec['native_parallel']['max_scenes'])
    if checkpoint is not None:
        ready,missing=restore_completed_blocks(driver,checkpoint,ready,max_workers=restore_workers)
        blocked.extend(missing)
    resources=spec['resources'];capacities={k:v['slots'] for k,v in resources.items()}
    runtime=dict(spec,native_parallel={k:v for k,v in spec['native_parallel'].items() if k!='cpu_only_workers' or v})
    budget=runtime_scene_budget(runtime,root)
    jobs=[dict(case_id=key+':finish_block:restored',task_case=key,stage='finish_block',dependencies=[],resource=next(iter(resources))) for key in ready]
    if checkpoint is None:
        from .acceptance_driver import initial_jobs
        jobs=initial_jobs([c for c in spec['cases'] if c['case_id'] in ready],{key:dict(resource=next(iter(resources))) for key in ready})
    rows=run_job_graph(jobs,driver.execute,slots=spec['native_parallel']['max_scenes'],resources=capacities,
                       checkpoint=out/'jobs.json',resume=resume,expand=expand_stage,
                       execution_devices=runtime_execution_devices(runtime),resource_admission=runtime_resource_admission(runtime),scene_budget=budget,restore_workers=restore_workers)
    cases=list(blocked)
    for key in ready:
        stages=[r for r in rows if r['task_case']==key];final=next((r for r in stages if r['case_id']==key+':freeze'),{})
        cases.append(dict(case_id=key,qualified=final.get('qualified') is True and final.get('status')=='pass',
                          frozen_index=final.get('frozen_index'),stages=stages))
    return seal(out/'reports',dict(schema_version='generated_finalization_report_v1',spec=spec_ref,source_checkpoint=checkpoint_ref,
                                  cases=cases,training_started=False,scope='common_native_registration_and_freeze_not_training'))


def frozen_outputs(report):
    require(report.get('schema_version')=='generated_finalization_report_v1','common generated finalization report required')
    rows=[c for c in report['cases'] if c.get('qualified') is True]
    require(all(isinstance(c.get('frozen_index'),dict) and set(('path','sha256'))<=set(c['frozen_index']) for c in rows),'qualified output lacks frozen evidence')
    return rows


def handoff_generated(report_ref,runner_config_ref,*,original_store,output):
    """Stage original baseline handoffs; no model call or learning claim."""
    from .freeze import FrozenTask
    from .delivery import prepare_delivery,start_or_reconcile
    from .training_runner import original_main_binding
    from acv.loop import BranchStore
    report=read_ref(report_ref);spec=read_ref(report['spec']);root=Path(spec['artifact_root']).resolve()
    out=Path(output).resolve();require(out.is_relative_to(root) and out!=root,'handoff receipts must be below artifact root')
    binding=original_main_binding();runner=read_ref(runner_config_ref,root)
    store=BranchStore(original_store);rows=[]
    for case in frozen_outputs(report):
        frozen=FrozenTask(root,case['frozen_index']);frozen.revalidate()
        envelope=prepare_delivery(frozen,runner)
        receipt=start_or_reconcile(envelope,store)
        record=seal(out/'deliveries',dict(artifact_root=str(root),frozen_task=frozen.index_ref,document=envelope.document,runner_ref=envelope.runner_ref,handoff=receipt))
        rows.append(dict(case_id=case['case_id'],task_id=frozen.task_id,status=receipt['status'],delivery=record,receipt=receipt['receipt']))
    return seal(out/'reports',dict(schema_version='generated_handoff_report_v1',source_report=report_ref,runner_config=runner_config_ref,original_main=binding,cases=rows,
                                  training_started=False,scope='original_BranchStore_baseline_handoff_created_no_model_execution'))
