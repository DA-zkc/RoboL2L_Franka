"""One shared multi-entity entry smoke, not family admission or calibration."""
import argparse
import copy
import importlib
import json
import os
from pathlib import Path
import shutil


def main():
    parser=argparse.ArgumentParser()
    for name in ('catalog','annotations','config','artifact-root','frozen-code','runtime-root'):parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--source-root',action='append',required=True,type=Path)
    parser.add_argument('--collect-necessary',action='store_true')
    parser.add_argument('--local-probe',choices=('push',))
    parser.add_argument('--calibration-probe',choices=('global','seed'),action='append',default=[])
    parser.add_argument('--control-check',action='append',default=[])
    parser.add_argument('--control-seed',type=int)
    parser.add_argument('--registration-source',type=Path)
    parser.add_argument('--gpu',required=True);parser.add_argument('--egl-device-id',required=True)
    args=parser.parse_args()
    from task_proposer.artifacts import seal,file_ref,publish
    from task_proposer.identity import canonical
    from task_proposer.contracts import require
    from task_generator.native_worker import freeze_native_compile_runtime,NativeCompileCallback
    from task_generator.native_context import open_native_context
    from runtime_plugins.freeze_code import verify_code
    root=args.artifact_root.resolve();root.mkdir(parents=True,exist_ok=True,mode=0o700)
    work=root/'context-smoke-runs'/__import__('uuid').uuid4().hex;work.mkdir(parents=True,mode=0o700)
    require(args.frozen_code.resolve().is_relative_to(root) and args.runtime_root.resolve().is_relative_to(root),'frozen code and runtime must be inside the artifact root')
    frozen=verify_code(args.frozen_code)
    catalog=json.loads(args.catalog.read_text());config=json.loads(args.config.read_text());replacements={}
    from task_generator.runtime_catalog import pending_runtime_catalog,stage_functional_source_closure
    pending=pending_runtime_catalog(catalog,json.loads(args.annotations.read_text()))
    closed=stage_functional_source_closure(pending['native_catalog'],pending['annotations'],work/'functional-sources',source_roots=args.source_root)
    catalog=closed['native_catalog']
    publish(work/'source-closure-mapping.json',canonical(closed['source_mapping']).encode())
    # Copy only declared source asset roots; all files retain their exact bytes.
    # Metadata paths are relocated into this test's private artifact tree.
    for index,value in enumerate(catalog['asset_roots']):
        source=Path(value).resolve()
        if source.is_relative_to(work):continue
        destination=work/'source-assets'/str(index)
        shutil.copytree(source,destination,ignore=shutil.ignore_patterns('__pycache__','.git'))
        replacements[str(source)]=str(destination)
    def relocate(value):
        if isinstance(value,dict):return {relocate(k):relocate(v) for k,v in value.items()}
        if isinstance(value,list):return [relocate(v) for v in value]
        if isinstance(value,str):
            for before,after in replacements.items():
                if value==before or value.startswith(before+'/'):return after+value[len(before):]
        return value
    catalog=relocate(catalog)
    for key in list(catalog['runtime_lock']):
        if key.startswith('proof_'):del catalog['runtime_lock'][key]
    catalog_ref=seal(work/'inputs',catalog);config_ref=seal(work/'inputs',config)
    modules={name:str(Path(importlib.import_module(name).__file__).resolve().parent) for name in ('cap_harness','libero','robosuite','mujoco')}
    roots=[*catalog['asset_roots'],*modules.values(),str(args.runtime_root.resolve())]
    lock=freeze_native_compile_runtime(root,runtime_root=args.runtime_root,frozen_code_root=args.frozen_code,helper_script=args.frozen_code/'task_generator/native_serial_compile.py',catalog=catalog_ref,module_roots=modules,source_roots=roots,gpu=args.gpu,egl_device_id=args.egl_device_id,mode='calibration',seed=1001)
    build=NativeCompileCallback(lock,root)(config,work/'compile',lambda:None)
    require(isinstance(build,dict) and set(build)=={'path','sha256'},'actual common native compilation failed: '+repr(build))
    profile=seal(work/'inputs',dict(id=config['verification_profile'],artifact_root=str(root),runtime_options=dict(init_mode='seeded',horizon=1000,camera_height=128,camera_width=128,post_settle_steps=10)))
    # The parent is the same locked interpreter and uses the same explicit GPU
    # mapping. No second live scene is open during serial compilation/reopen.
    os.environ.update(LIBERO_CONFIG_PATH=str(args.runtime_root/'.libero'),MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',CUDA_VISIBLE_DEVICES=args.gpu,MUJOCO_EGL_DEVICE_ID=args.egl_device_id)
    with open_native_context(build,lock,1001,profile,artifact_root=root) as context:
        before=context.data.qpos.copy();frame=context.entry._tg_bridge.tracker.frame
        first=context.snapshot();second=context.snapshot()
        require(first==second and context.data.qpos.tolist()==before.tolist() and context.entry._tg_bridge.tracker.frame==frame,'read-only common snapshots mutated state/checker')
        require(set(context.bindings)=={e['id'] for e in config['definition']['entities']},'common context dropped entities')
        require(context.observations['rgb_valid'],'actual original-entry RGB missing')
        relations=context.entry.observe_generated_initial_relations()
        from runtime_plugins.tg_generated_env.public_observation import check_public_goal_visibility
        public_regions=check_public_goal_visibility(context)
        from task_generator.native_control import controller_probe
        robots=context.entry.robots;time_before=float(context.data.time)
        zero_probe=controller_probe(context,joint_values={},action=[0.]*context.entry.action_dim,duration_s=float(context.model.opt.timestep)*2,max_duration_s=float(context.model.opt.timestep)*2,heartbeat=lambda:None)
        require(context.entry.robots is robots and context.data.qpos.tolist()==before.tolist() and float(context.data.time)==time_before,'local original-controller probe changed caller state')
        from task_generator.native_candidates import measure_gripper_geometry,native_grasp_candidates
        morphology=measure_gripper_geometry(context)
        from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
        from task_generator.native_candidates import native_target_candidates
        functional={c['id']:collect_functional_records(context,c) for c in context.config['definition']['goal']['conditions']}
        targets={c['id']:native_target_candidates(context,c,functional[c['id']]) for c in context.config['definition']['goal']['conditions']}
        candidates={entity:native_grasp_candidates(context,entity) for entity,binding in context.bindings.items() if any(context.model.jnt_type[j]==0 for j in binding['joint_ids'])}
        result=dict(schema_version='common_native_context_smoke_v1',status='pass',qualified=False,code_sha256=frozen['code_sha256'],runtime_lock=lock,config=config_ref,build_manifest=build,profile=profile,seed=1001,entity_count=len(context.bindings),bindings=context.bindings,original_adapter=context.provenance,rgb_valid=True,snapshot_pure=True,initial_relations=relations,public_regions=public_regions,zero_controller_probe=zero_probe,gripper_geometry=morphology,grasp_candidates=candidates,functional_records=functional,target_candidates=targets,gpu=args.gpu,egl_device_id=args.egl_device_id,scope='single_common_multi_entity_entry_smoke_not_family_acceptance')
    if args.collect_necessary or args.local_probe or args.calibration_probe or args.control_check:
        from task_generator.native_protocol import default_protocol
        from task_generator.native_verifier_child import prepare_inputs,collect_oracles
        from task_generator.oracle_registry import create_registry
        from task_generator.oracle_checks import run_checks
        protocol_ref=seal(work/'inputs',default_protocol(preflight_seed=1001))
        request=dict(artifact_root=str(root),protocol=protocol_ref,config=config_ref,build_manifest=build,runtime_lock=lock)
        prepared=prepare_inputs(request,work/'automatic-inputs',lambda:None)
        with open_native_context(build,lock,1001,prepared['profile'],artifact_root=root) as context:
            plan=create_registry().plan(context)
            if args.local_probe:
                from task_generator.native_push import find_native_push_candidate
                selected={spec.condition_id for spec in plan if spec.kind==args.local_probe}
                rows={}
                for condition in context.config['definition']['goal']['conditions']:
                    if condition['id'] not in selected:continue
                    rows[condition['id']]=find_native_push_candidate(context,condition,parameters=context.profile['kinematics'],protocol=context.profile['native_measurement_plan']['search']['push_probe'],heartbeat=lambda:None)
                require(rows,'requested common local probe has no source-bound condition')
                result['local_probe']=dict(kind=args.local_probe,measurements=rows,qualified=False,scope='common_local_primitive_not_task_policy_or_family_acceptance')
            if args.collect_necessary:
                measurements=collect_oracles(context,plan,lambda:None);registry={}
                for check_id,measurement in measurements.items():
                    ref=seal(work/'necessary-evidence',measurement);eid='native:'+ref['sha256'];registry[eid]=ref;context.evidence[check_id]=[eid]
                context.measurements=measurements;checks=run_checks(context,plan,lambda:None)
                result['necessary_measurements']=dict(profile=prepared['profile'],checks=checks,evidence_registry=registry,qualified=False)
        result['prepared_inputs']=prepared
        if args.calibration_probe or args.control_check:
            require(args.registration_source is not None,'original registration source required for public calibration collector probe')
            from task_generator.native_registration import materialize_registration
            from task_generator.native_verifier import NativeVerifierCallbacks
            closure=materialize_registration(args.registration_source,work/'original-registration')
            policy=seal(work/'inputs',dict(profile=prepared['profile'],goal_controls=prepared['goal_controls'],preflight_seed=prepared['preflight_seed'],registration_closure=closure))
            callbacks=NativeVerifierCallbacks(None,root,policy);job=dict(task_id=config['definition']['task_id'],config=config,build_manifest=build)
            probes=[]
            for stage in args.calibration_probe:
                measured=callbacks.collect_calibration(job,stage=stage,heartbeat=lambda:None,seed=1001 if stage=='seed' else None)
                probes.append(dict(stage=stage,native_result=measured,scope='single_common_collector_probe_not_calibration_assembly'))
            definitions=prepared['negative_control_plan']['controls'];selected=[row for row in definitions if 'all' in args.control_check or row['check_id'] in args.control_check]
            require(not args.control_check or selected,'requested negative control has no actual input definition')
            for row in selected:
                fault=dict(row['fault']);stage=row.get('stage','seed')
                if fault['kind']=='reopen_seed_changed':
                    require(args.control_seed is not None and args.control_seed!=prepared['preflight_seed'],'explicit distinct debug control seed required');fault['seed']=args.control_seed
                measured=callbacks.collect_calibration(job,stage=stage,heartbeat=lambda:None,seed=1001 if stage=='seed' else None,fault=fault)
                probes.append(dict(stage=stage,control=dict(row,fault=fault),native_result=measured,scope='measured_negative_probe_not_calibration_assembly'))
            result['calibration_probes']=dict(policy=policy,probes=probes,qualified=False)
    publish(work/'result.json',canonical(result).encode());print(canonical(dict(status=result['status'],entity_count=result['entity_count'],result=file_ref(work/'result.json'))))


if __name__=='__main__':main()
