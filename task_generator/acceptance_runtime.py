"""One qualification command for the entire native acceptance matrix."""
from pathlib import Path
from task_proposer.artifacts import read_ref, file_ref, seal
from task_proposer.contracts import require, validate_document


def partition_runtime_bindings(bindings):
    ready, pending = {}, {}
    for key, binding in bindings.items():
        if binding.get('status') == 'awaiting_calibration':
            require(binding.get('reason'), 'pending calibration requires a reason')
            require(not binding.get('verification_policy_ref'), 'pending calibration cannot provide a production policy')
            pending[key] = binding
        else:
            require(binding.get('compile_runtime_ref') and binding.get('verification_policy_ref'),
                    'ready case requires a production runtime and policy')
            ready[key] = binding
    return ready, pending


def validate_runtime_bindings(bindings, resources):
    require(bindings and resources,'explicit case bindings and resources required')
    require(all(type(row.get('slots')) is int and row['slots']>0 and 'gpu' in row for row in resources.values()),'positive explicit GPU scene capacities required')
    code_ids=set()
    for binding in bindings.values():
        require(binding['resource'] in resources,'undeclared resource')
        lock=read_ref(binding['compile_runtime_ref'])
        require(lock['mode']=='production','qualification requires production runtime')
        require(str(lock['gpu'])==str(resources[binding['resource']]['gpu']),'runtime GPU differs from resource assignment')
        code=read_ref(lock['code_manifest']);code_ids.add(code['code_sha256'])
        read_ref(binding['verification_policy_ref'])
    require(len(code_ids)==1,'all cases must use the same frozen code')
    return next(iter(code_ids))


def run_qualification_matrix(matrix_ref, runtime_config, *, output, parallel_slots=None, resume=False):
    """Run calibrated cases while retaining explicit pending scopes in the matrix.

    This invokes no Player or AC; qualified tasks remain acceptance artifacts.
    Compilation and seed results never substitute for a revalidated FrozenTask.
    """
    from .acceptance import validate_matrix, run_job_graph
    from .acceptance_driver import NativeStageDriver, initial_jobs, expand_stage
    from .native_worker import NativeCompileCallback
    from .native_verifier import NativeVerifierCallbacks
    from task_proposer.store import OuterStore
    import hashlib
    from task_proposer.identity import canonical
    matrix=read_ref(matrix_ref);cases=validate_matrix(matrix)
    bindings=runtime_config['cases'];resources=runtime_config['resources']
    require(set(bindings)=={c['case_id'] for c in cases},'runtime must bind every matrix case')
    available,pending=partition_runtime_bindings(bindings)
    code_id=validate_runtime_bindings(available,resources) if available else runtime_config.get('source_code_sha256')
    require(code_id,'frozen code identity required even when calibration is pending')
    root=Path(runtime_config['artifact_root']).resolve();output=Path(output).resolve()
    require(output.is_relative_to(root),'acceptance output must be inside artifact root')
    output.mkdir(parents=True,exist_ok=True,mode=0o700)
    capacities={key:row['slots'] for key,row in resources.items()}
    from .native_device import matrix_parallel_slots
    slots=matrix_parallel_slots(capacities,parallel_slots)
    campaign=hashlib.sha256(canonical(dict(matrix=matrix_ref,bindings=bindings,code=code_id)).encode()).hexdigest()
    store=OuterStore(output/('sampler-'+campaign+'.sqlite'))
    specs={}
    task_ids=set()
    for case in cases:
        key=case['case_id'];binding=bindings[key];config=read_ref(case['config_ref'])
        validate_document('resolved_config_v1',config)
        require(config['definition']['family']==case['family'],'matrix family differs from configuration')
        require(config['definition']['task_id'] not in task_ids,'different acceptance cases must use distinct task IDs')
        task_ids.add(config['definition']['task_id'])
        if key in pending:continue
        specs[key]=dict(config=config,config_ref=case['config_ref'],compile_runtime_ref=binding['compile_runtime_ref'],
            verification_policy_ref=binding['verification_policy_ref'],
            compiler=NativeCompileCallback(binding['compile_runtime_ref'],root),
            verifier=NativeVerifierCallbacks(store,root,binding['verification_policy_ref']))
    driver=NativeStageDriver(root,specs,store=store)
    jobs=initial_jobs([case for case in cases if case['case_id'] in available],available)
    from .native_device import runtime_execution_devices, runtime_resource_admission
    devices=runtime_execution_devices(runtime_config)
    admission=runtime_resource_admission(runtime_config)
    from .scene_budget import runtime_scene_budget
    budget=runtime_scene_budget(runtime_config,root)
    results=run_job_graph(jobs,driver.execute,slots=slots,resources=capacities,
        checkpoint=output/('jobs-'+campaign+'.json'),resume=resume,expand=expand_stage,execution_devices=devices,resource_admission=admission,scene_budget=budget)
    summary=[]
    for case in cases:
        if case['case_id'] in pending:
            summary.append(dict(case_id=case['case_id'],family=case['family'],config_ref=case['config_ref'],
                status='pending',qualified=False,frozen_index=None,seed_environment_results=[],
                reasons=[dict(status='pending',phase='awaiting_calibration',reason=pending[case['case_id']]['reason'])]))
            continue
        prefix=case['case_id']+':'
        rows=[r for r in results if r.get('task_case')==case['case_id']]
        final=next((r for r in rows if r['case_id']==prefix+'freeze'),None)
        qualified=bool(final and final.get('qualified') is True and final['status']=='pass')
        failures=[r for r in rows if r['status'] in ('fail','skip')]
        summary.append(dict(case_id=case['case_id'],family=case['family'],config_ref=case['config_ref'],
            status='pass' if qualified else 'fail' if failures else 'pending',qualified=qualified,
            frozen_index=final.get('frozen_index') if qualified else None,
            reasons=[r for r in rows if r['status']!='pass'],
            seed_environment_results=[dict(report=r['report'],status=r['environment_status']) for r in rows if 'environment_status' in r]))
    report=dict(schema_version='unified_acceptance_report_v1',phase='qualification',code_sha256=code_id,
        matrix=matrix_ref,campaign=campaign,status='pass' if all(r['qualified'] for r in summary) else 'incomplete',
        cases=summary,jobs=results,training_started=False)
    return seal(output/'reports',report)
