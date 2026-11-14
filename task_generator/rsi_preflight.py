"""Readiness checks without model calls, simulator episodes or training dispatch."""
import argparse
import json
import os
from pathlib import Path
import time

from task_proposer.artifacts import file_ref,read_ref,seal
from task_proposer.contracts import require
from task_proposer.scheduler import allocate_slots
from .rsi_campaign import validate_settings,validate_execution_spec


def preflight(spec,settings):
    from .business_runtime import BusinessRuntime
    from .native_worker import verify_runtime
    from .scene_budget import runtime_scene_budget,budget_from_spec
    from .training_runner import original_main_binding,training_import_binding,ExistingCodexHost
    from .training_host_child import native_import_probe
    from .training_budget import phase_resources
    validate_settings(settings)
    runtime=BusinessRuntime(spec)
    validate_execution_spec(spec,settings,runtime)
    root=Path(spec['campaign_root'])
    budget=runtime_scene_budget(spec,runtime.root)
    require(spec['unhanded_limit']==12 and runtime.store.unhanded_limit==12,'warmup queue must fit twelve')
    require(spec['native_parallel']==settings['resources']['native_parallel'] or
            {k:v for k,v in spec['native_parallel'].items() if k!='budget_directory'}==settings['resources']['native_parallel'],'resource configuration drift')
    require(spec['require_acceptance_ref'] is None,'all-family acceptance must not gate this campaign')
    actual=budget_from_spec(budget).usage()
    require(all(actual[k]==0 for k in ('scenes','cpu_tokens','memory_mib')) and not any(actual['gpus'].values()),'preflight requires idle campaign budget')
    model=read_ref(file_ref(spec['model_config']))
    require(model['model']=='gpt-6-astra' and model['reasoning_effort']=='high','TG model drift')
    runner=read_ref(spec['runner_config_ref'],runtime.root)
    require(runner['model']=='gpt-6-astra' and runner['effort']=='high','Player/AC/V model drift')
    campaign=json.loads(Path(runner['campaign_path']).read_text())
    require(campaign['seed_workers']==4 and campaign.get('prior_skill_library') is None,'explicit four seed workers and empty prior library required')
    require(runner.get('fixed_rounds') is None,'original AC early-stop round policy required')
    host=ExistingCodexHost(spec['host_lock_ref'],runtime.root)
    host._locked(dict(id='gpt-6-astra',reasoning_effort='high'))
    main=original_main_binding();locks=[]
    for worker in spec['workers']:
        lock=verify_runtime(worker['compile_runtime_ref'],runtime.root)
        require(lock['mode']=='production' and lock['runtime_root']==runner['aspire_root'],'native and Player runtime must match')
        locks.append(lock)
    require(len(locks)==3,'three native workers required')
    binding=training_import_binding(locks[0],main)
    registry=seal(root/'preflight-inputs',dict(schema_version='generated_suite_registry_v2',suites=[]))
    env=dict(os.environ,TG_BUNDLE_REGISTRY=registry['path'],LIBERO_CONFIG_PATH=str(Path(locks[0]['runtime_root'])/'.libero'),PYTHONPATH=os.pathsep.join((binding['code_root'],main['root'],str(Path(locks[0]['runtime_root'])/'src'))),PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONHOME',None);env.pop('PYTHONSTARTUP',None)
    audit=root/'preflight-imports'/str(time.time_ns());audit.mkdir(parents=True)
    imports=native_import_probe(binding,env,audit)
    snapshot_ref=runtime.snapshot(dict(snapshot_id='preflight-'+str(time.time_ns()),available_slots=7,expires_at=time.time()+60))
    snapshot=read_ref(snapshot_ref,runtime.root)
    allocation=allocate_slots(snapshot,[])
    require(allocation['status']=='allocated','no supported three-family proposal allocation: '+str(allocation))
    reservations={phase:phase_resources(budget,phase=phase,gpu='1',seed_workers=4) for phase in ('baseline','guided','ac','verifier')}
    with runtime.store.transaction() as db:
        counts={table:db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('tasks','deliveries','coordinator_batches')}
    require(not any(counts.values()),'initial preflight must not contain started tasks')
    with runtime.original.transaction() as db:branch_count=db.execute('SELECT count(*) FROM branches').fetchone()[0]
    require(branch_count==0,'new campaign must start with empty training store')
    result=dict(spec=file_ref(root/'business-spec.json'),settings=file_ref(root/'campaign-settings.json'),launch_input_refs=[file_ref(spec['model_config']),file_ref(runner['campaign_path']),spec['runner_config_ref'],spec['host_lock_ref'],spec['catalog_ref'],spec['annotations_ref']],status='pass',model_called=False,training_started=False,native_episodes_started=False,launch_requires_user_confirmation=True,code_root=spec['outer_code_root'],runtime_root=runner['aspire_root'],protected_main_files=len(main['files']),model=model['model'],reasoning_effort=model['reasoning_effort'],queue_capacity=runtime.store.unhanded_limit,budget=budget,initial_usage=actual,snapshot=snapshot_ref,initial_family_slots=allocation['slots'],family_capabilities={f['family']:f['capability_status'] for f in snapshot['task_space']['families']},training_reservations=reservations,imports=imports,empty_store_counts=counts)
    (root/'preflight.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--spec',type=Path,required=True);p.add_argument('--settings',type=Path,required=True)
    a=p.parse_args(argv);print(json.dumps(preflight(json.loads(a.spec.read_text()),json.loads(a.settings.read_text()))))


if __name__=='__main__':main()
