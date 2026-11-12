"""Absolute-script single-scene private production measurement child.

Every helper runs synchronously and closes its scene before the next starts.
Registration uses the unchanged original capture/verify_reopen implementation.
No model API, training, Player campaign, pool, or SDK modification occurs here.
"""
import argparse
import copy
import gc
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from task_proposer.artifacts import read_ref,file_ref,publish,seal
from task_proposer.contracts import require
from task_proposer.identity import canonical
from task_generator.lift_worker import LiftWorkerCallbacks,production_subject,validate_result_identity,validate_production_sources,PRODUCTION_MODULES,evaluation_seeds


def call_helper(ref,arguments):
    read_ref(ref,json_value=False)
    spec=importlib.util.spec_from_file_location('_production_measurement_'+ref['sha256'],ref['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    previous=sys.argv
    try:
        sys.argv=[ref['path'],*map(str,arguments)];module.main()
    finally:sys.argv=previous;gc.collect()


def register_current(request,policy,lock,folder,seeds):
    require(not set(seeds)&set(evaluation_seeds(policy)),'original evaluation seed cannot enter private registration')
    from task_generator.lift_global_controls import _original_tool,validate_reopen_controls
    from runtime_plugins.tg_generated_env import register_suites
    register_suites(str(Path(request['bundle'])/'registry-native.json'))
    tool=_original_tool(policy['registration_tool']);registry_ref=file_ref(Path(request['bundle'])/'registry-native.json');registry=read_ref(registry_ref);suite=registry['suites'][0]['name']
    runtime=tool.LiberoRuntime(lock['runtime_root'],int(lock['gpu']),camera_width=policy.get('camera_width',800),camera_height=policy.get('camera_height',512))
    # LiberoRuntime's actual source sets EGL device to gpu. Exact runtime lock
    # must agree; never override a changed source-defined registration protocol.
    require(lock['gpu']==lock['egl_device_id'],'original registration requires matching physical gpu/EGL id')
    tool.register(runtime,folder,suite,0,seeds,'production_'+hashlib.sha256((request['task_id']+canonical(seeds)).encode()).hexdigest()[:24])
    wrapper=dict(schema_version='lift_runtime_reopen_controls_v1',qualified=False,scope='original_seeded_initial_reset_and_fresh_reopen_only',build_manifest=request['build_manifest'],runtime_lock=request['runtime_lock'],registration_tool=policy['registration_tool'],registration=file_ref(folder/'registration.json'),family=file_ref(folder/'family.json'),registry=registry_ref,registration_contract=file_ref(folder/'registration-contract.json'))
    receipt=seal(folder/'bound-receipt',wrapper);facts=validate_reopen_controls(receipt,request['build_manifest'],request['artifact_root'])
    return receipt,facts


def build_goal_cases(request,witness_ref,output):
    """Checker-only controls from this task's observed good/low native states."""
    import mujoco
    import numpy as np
    witness=read_ref(witness_ref);bundle=Path(request['bundle']);manifest=read_ref(file_ref(bundle/'build-manifest.json'))
    require(witness['binding']['config']==request['config'] and witness['binding']['build_manifest']==file_ref(bundle/'build-manifest.json'),'current-task checker witness identity changed')
    require(witness['status']=='pass' and witness['initial_goal_false'],'no measured positive state for production checker controls')
    model=mujoco.MjModel.from_xml_path(str(bundle/'native-model/model.xml'))
    phase=lambda value:np.array([r for r in witness['rows'] if r['phase']==value][-1]['qpos'])
    good=phase('grasp_hold');low=phase('close');released=good.copy();far=good.copy()
    for name in ('gripper0_finger_joint1','gripper0_finger_joint2'):
        jid=int(model.joint(name).id);released[int(model.jnt_qposadr[jid])]=max(model.jnt_range[jid],key=abs)
    joint=manifest['binding_map'][0]['joints'][0];far[int(model.jnt_qposadr[int(model.joint(joint).id)])]+=.2
    def joints(values):
        result={}
        for j in range(model.njnt):
            address=int(model.jnt_qposadr[j]);width=(7,4,1,1)[int(model.jnt_type[j])];value=values[address:address+width].tolist()
            result[model.joint(j).name]=value if width>1 else value[0]
        return result
    cases=[dict(family='F01',name=name,seed=witness['seed'],bundle=str(bundle),joint_qpos=joints(q),expected_success=okay,source_witness=witness_ref,case_builder=file_ref(__file__),build_manifest=file_ref(bundle/'build-manifest.json'),qualified=False) for name,q,okay in [('held_and_clear',good,True),('grasped_below_clearance',low,False),('lifted_open_gripper',released,False),('lifted_away_from_gripper',far,False)]]
    del model;gc.collect() # CPU model released BEFORE actual checker scenes.
    return file_ref(publish(output,canonical(cases).encode()))


def make_run(request,policy,lock,seed,folder):
    helpers=read_ref(policy['helpers'])['helpers'];label=request['task_id']
    build=read_ref(request['build_manifest']);entry=dict(task_id=label,bundle=request['bundle'],build=request['build_manifest'],runtime_lock=request['runtime_lock'],model_fields=41)
    run=dict(schema_version='private_lift_production_run_v1',policy=request['policy'],qualified=False,profile=policy['caps'],helpers=helpers,planned=[[label,seed]],builds={label:entry},isolation=lock['isolation_manifest'],code=read_ref(lock['code_manifest'])['code_sha256'])
    return seal(folder/'run',run)


def measure(request,policy,lock,folder,seed,*,native_ref=None):
    helpers=read_ref(policy['helpers'])['helpers'];bundle=request['bundle'];dynamic=folder/'dynamic.json';paths=folder/'path.json'
    call_helper(helpers['audit_lift_oracle_vertical.py'],['--bundle',bundle,'--profile',policy['caps']['path'],'--seed',seed,'--output',dynamic])
    dynamic_ref=file_ref(dynamic)
    if native_ref is None:
        native_path=folder/'native-binding.json'
        call_helper(helpers['audit_lift_native_controls.py'],['--bundle',bundle,'--witness',dynamic,'--profile',policy['caps']['path'],'--output',native_path]);native_ref=file_ref(native_path)
    call_helper(helpers['audit_lift_paths.py'],['--bundle',bundle,'--witness',dynamic,'--profile',policy['caps']['path'],'--evaluation-profile',policy['evaluation']['path'],'--output',paths])
    return dynamic_ref,file_ref(paths),native_ref


def execute(request,output):
    from task_generator.lift_production import ProductionReportProducer
    from task_generator.lift_verifier import register,unknown_report,validate_measurement_execution
    root=Path(request['artifact_root']);config=read_ref(request['config'],root)
    job=dict(task_id=request['task_id'],config=config,build_manifest=request['build_manifest'])
    callbacks=LiftWorkerCallbacks(None,root,request['policy']);policy,build,proof,lock=callbacks._context(job)
    require(request['schema_version']=='private_lift_worker_request_v1' and proof==request['runtime_lock'],'private production request/runtime changed')
    require(request['operation'] in ('prepare','seed','register'),'unknown production verification operation')
    require(Path.cwd()==Path(lock['runtime_root']) and Path(sys.prefix).resolve()==Path(lock['python']).parent.parent.resolve(),'child must use exact isolated native cwd/interpreter prefix')
    require(file_ref(sys.executable)==file_ref(lock['python']) and os.environ.get('PYTHONPATH') is None and os.environ.get('PYTHONHOME') is None,'child interpreter or startup override changed')
    require(os.environ.get('TG_BUNDLE_REGISTRY')==str(Path(request['bundle'])/'registry-native.json'),'child startup registry differs from actual task')
    require(file_ref(sys.argv[0])==policy['runner'],'child executed a different producer script')
    require(not output.exists(),'new immutable production result path required');folder=output.parent/'measurements';folder.mkdir(mode=0o700)
    result=dict(schema_version='private_lift_worker_result_v1',request=request,qualified=False,profile_enabled=False,status='complete',measurement_refs=[],evidence_registry={},execution=dict(python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),runtime_lock=proof,code_manifest=lock['code_manifest'],isolation_manifest=lock['isolation_manifest'],script=file_ref(sys.argv[0]),mode='private_production_verification_v1',max_simultaneous_scenes=1))
    origins={name:file_ref(importlib.import_module(name).__file__) for name in PRODUCTION_MODULES}
    validate_production_sources(origins,lock['code_manifest'])
    require(origins['task_generator.lift_production']==policy['decoder'],'actual decoder differs from policy source')
    result['execution']['actual_module_sources']=origins
    registry=result['evidence_registry']
    for ref in origins.values():register(registry,ref)
    for ref in (request['policy'],request['config'],request['build_manifest'],proof,policy['runner'],policy['decoder'],policy['helpers']):register(registry,ref)
    try:
        if request['operation']=='register':
            seeds=request['seeds'];require(len(seeds)==len(set(seeds))==15 and not set(seeds)&set(policy['preflight_seeds']),'final registration requires exact selected fifteen distinct from excluded preflight')
            receipt,facts=register_current(request,policy,lock,folder/'selected-registration',seeds)
            registry.update(facts['evidence_registry']);registration=read_ref(read_ref(receipt)['registration'])
            result.update(registration=receipt,family=read_ref(receipt)['family'],seed_evidence=[dict(seed=seed,initial_state=a,reopen_evidence=b) for seed,a,b in zip(seeds,registration['initial_samples'],registration['reopened_samples'])])
            result['measurement_refs']=[receipt]
        else:
            seed=request['probe_seed'] if request['operation']=='prepare' else request['seed']
            require(seed not in evaluation_seeds(policy),'original evaluation seed cannot enter private native measurements')
            if request['operation']=='seed':
                require(seed not in policy['preflight_seeds'],'preflight seed cannot enter candidate sampler')
                preparation=request['preparation'];require(preparation['request']['operation']=='prepare' and preparation['request']['build_manifest']==request['build_manifest'] and preparation['request']['policy']==request['policy'],'seed preflight borrowed another production task/policy')
                native_ref=preparation['native_binding'];registration_root=Path(preparation['registration_root'])
            else:native_ref=None;registration_root=None
            dynamic,path,native=measure(request,policy,lock,folder,seed,native_ref=native_ref)
            run_ref=make_run(request,policy,lock,seed,folder);producer=ProductionReportProducer(run_ref,root)
            if request['operation']=='prepare':
                reopen,facts=register_current(request,policy,lock,folder/'preflight-registration',policy['preflight_seeds'])
                cases=build_goal_cases(request,dynamic,folder/'goal-cases.json');goals=folder/'goal-controls.json';helpers=read_ref(policy['helpers'])['helpers']
                call_helper(helpers['audit_lift_goal_controls.py'],['--build',request['build_manifest']['path'],'--runtime-lock',proof['path'],'--cases',cases['path'],'--artifact-root',root,'--output',goals])
                bundle=producer.global_receipt(request['task_id'],seed,dynamic,path,native,file_ref(goals),reopen)
                result.update(native_binding=native,registration_root=str(folder/'preflight-registration'),preflight_registration=reopen,preflight_seeds=policy['preflight_seeds'])
                result['measurement_refs']=[dynamic,path,native,file_ref(goals),reopen]
            else:
                helpers=read_ref(policy['helpers'])['helpers'];entry_path=folder/'adapter-entry.json'
                call_helper(helpers['audit_lift_player_entry.py'],['--bundle',request['bundle'],'--profile',policy['caps']['path'],'--contract-helper',helpers['audit_lift_oracle.py']['path'],'--registration-tool',policy['registration_tool']['path'],'--registration-root',registration_root,'--seed',seed,'--output',entry_path])
                source_index=seal(folder/'entry-run',dict(run_binding=run_ref))
                entry_run=seal(folder/'entry-run',dict(schema_version='private_player_entry_run_v1',source_run=run_ref,source_index=source_index,planned=[[request['task_id'],seed]],qualified=False,profile=policy['caps'],contract_helper=helpers['audit_lift_oracle.py'],evaluation_profile=policy['evaluation'],helper=helpers['audit_lift_player_entry.py'],registration_tool=policy['registration_tool']))
                bundle=producer.seed_receipt(request['task_id'],seed,dynamic,path,native,file_ref(entry_path),entry_run)
                result['entry_snapshot']=read_ref(file_ref(entry_path))['entry_binding']['initial_snapshot']
                result['measurement_refs']=[dynamic,path,native,file_ref(entry_path),entry_run,result['entry_snapshot']]
            registry.update(bundle['evidence_registry']);result['report']=seal(folder/'reports',bundle['report']);result['observations']=seal(folder/'reports',bundle)
            register(registry,result['report']);register(registry,result['observations']);result['measurement_refs'].append(run_ref)
    except Exception as error:
        # Keep partial actual artifacts and unknown; an absent observation never
        # becomes a success or a proof of physical impossibility.
        if request['operation']=='register':raise
        diagnostic=seal(folder/'diagnostics',dict(schema_version='private_lift_production_diagnostic_v1',error_type=type(error).__name__,message=str(error),request=request,qualified=False))
        report=unknown_report(request['task_id'],request['config']['sha256'],config['verification_profile'],None if request['operation']=='prepare' else request['seed'],'fresh production measurements incomplete: '+str(error))
        result.update(status='unknown',report=seal(folder/'reports',report),measurement_refs=[diagnostic],diagnostic=diagnostic)
        register(registry,diagnostic)
    for ref in result['measurement_refs']:register(registry,ref)
    callbacks._context(job) # Detect runtime/source drift across all actual work.
    validate_result_identity(result,request);publish(output,canonical(result).encode());return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    require(args.request.is_absolute() and args.output.is_absolute() and Path(sys.argv[0]).is_absolute(),'absolute frozen script and private I/O paths required')
    result=execute(read_ref(file_ref(args.request)),args.output)
    print(json.dumps(dict(result=file_ref(args.output),status=result['status'],operation=result['request']['operation'],qualified=False)))


if __name__=='__main__':main()
