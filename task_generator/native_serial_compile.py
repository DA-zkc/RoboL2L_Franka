"""Shared NativeCompileCallback helper: one live model, then one CPU model.

One config/catalog-driven lifecycle for all supported F0x and Mix families.
This emits compile proof, not Oracle or task qualification. The existing locked
child verifies exact helper bytes, frozen outer imports and SDK origins.
"""
import argparse
import copy
import gc
import importlib
import json
import math
from pathlib import Path
from types import SimpleNamespace


def finalize_serial_export(manifest,live,recompiled,exports,source_fields,*,mode,mujoco_version):
    from task_generator.importers.native_check import FIELDS,compare_models
    from task_proposer.artifacts import read_ref,file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    require(mode in ('calibration','production'),'explicit native compile mode required')
    require(set(live)==set(recompiled)==set(FIELDS),'exact actual native41 fields required')
    require(read_ref(source_fields)==live,'persisted live source fields differ from captured model')
    require(exports and Path(exports[0]['path']).suffix=='.xml','actual exported MJCF required')
    for ref in exports:read_ref(ref,json_value=False)
    root=Path(manifest['config']['path']).parent
    require(not (root/'child-receipt.json').exists(),'sealed native child cannot be changed')
    pending_status=root/'native-build-status.json'
    require(json.loads(pending_status.read_text())['status']=='pending_native_export','attempt is already finalized')
    comparison=compare_models(SimpleNamespace(**live),SimpleNamespace(**recompiled))
    require(comparison['status']=='pass','actual live native model differs from serial recompiled model')
    comparison.update(scope='actual_live_native_model_vs_exported_recompiled_model',mujoco_version=mujoco_version,exported_mjcf=exports[0],source_fields=source_fields)
    evidence=file_ref(publish(root/'native-model-fidelity.json',canonical(comparison).encode()))
    result=copy.deepcopy(manifest);result['native_files']+=exports+[source_fields,evidence]
    pending=root/'build-manifest.json'
    publish(root/'pre-native-build-manifest.json',pending.read_bytes())
    publish(root/'pre-native-build-status.json',pending_status.read_bytes())
    # This attempt is not yet sealed: the original child receipt is published
    # only after helper success. Earlier experiment/evidence files are untouched.
    replacement=root/'final-build-manifest.tmp';replacement.write_text(canonical(result)+'\n');replacement.replace(pending)
    status=dict(status='native_exported_verification_pending',calibration_only=mode=='calibration',native_files=exports+[source_fields,evidence],model_fidelity='pass',model_fidelity_evidence=evidence)
    replacement=root/'final-build-status.tmp';replacement.write_text(canonical(status)+'\n');replacement.replace(pending_status)
    return result


def _bind_evidence(manifest,refs):
    from task_proposer.artifacts import read_ref
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    root=Path(manifest['config']['path']).parent
    require(not (root/'child-receipt.json').exists(),'sealed native child cannot be changed')
    require(json.loads((root/'build-manifest.json').read_text())==manifest,'finalizing a different native manifest')
    status=json.loads((root/'native-build-status.json').read_text());require(status['model_fidelity']=='pass','suite cannot bind before actual model fidelity')
    result=copy.deepcopy(manifest)
    for ref in refs:
        read_ref(ref,json_value=False)
        if ref not in result['native_files']:result['native_files'].append(ref)
        if ref not in status['native_files']:status['native_files'].append(ref)
    for name,value in [('build-manifest.json',result),('native-build-status.json',status)]:
        temporary=root/(name+'.tmp');temporary.write_text(canonical(value)+'\n');temporary.replace(root/name)
    return result


def publish_workspace_receipt(manifest,receipt):
    """Bind the actual verified installation before the child attempt is sealed."""
    from task_proposer.artifacts import read_ref,file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    root=Path(manifest['config']['path']).parent
    require(not (root/'child-receipt.json').exists(),'sealed native child cannot be changed')
    workspace=read_ref(file_ref(root/'native-task.json')).get('workspace')
    require(workspace is not None and isinstance(receipt,dict),'actual source workspace receipt required')
    require(receipt.get('schema_version')=='native_workspace_pose_receipt_v1' and receipt.get('fixed_base') is True and receipt.get('reachability_validated') is False,'workspace installation is not a reachability certificate')
    require(receipt['anchor']==workspace['anchor'] and receipt['mount_transform']==workspace['mount_transform'],'workspace receipt differs from compiled config')
    evidence=file_ref(publish(root/'native-workspace-installation.json',canonical(receipt).encode()))
    return _bind_evidence(manifest,[evidence])


def publish_native_suite(manifest,*,task_id,suite,state):
    """Bind the actual captured reset state and registry before child sealing."""
    from task_proposer.artifacts import file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    require(manifest['task_id']==task_id,'suite task identity differs from actual build')
    require(state and all(type(v) in (int,float) and math.isfinite(v) for v in state),'finite actual native reset state required')
    root=Path(manifest['config']['path']).parent
    require(not (root/'child-receipt.json').exists(),'sealed native child cannot be changed')
    bddl=file_ref(root/'task.bddl');descriptor=file_ref(root/'native-task.json')
    require(bddl in manifest['native_files'] and descriptor in manifest['native_files'],'suite source descriptor/BDDL not bound by actual manifest')
    states=file_ref(publish(root/'native-states.json',canonical([state]).encode()))
    registry=dict(schema_version='generated_suite_registry_v2',suites=[dict(name=suite,task_name=task_id,bddl_path='task.bddl',bddl_sha256=bddl['sha256'],init_states_path='native-states.json',init_states_sha256=states['sha256'],native_task_path='native-task.json',native_task_sha256=descriptor['sha256'])])
    evidence=file_ref(publish(root/'registry-native.json',canonical(registry).encode()))
    return _bind_evidence(manifest,[states,evidence])


def validate_query_purity(before_state,after_state,before_fields,after_fields,before_frame,after_frame,queries):
    from task_generator.importers.native_check import FIELDS
    from task_proposer.contracts import require
    require(len(queries)==20 and all(type(v) is bool for v in queries) and len(set(queries))==1,'native success queries must be pure and constant')
    require(before_state==after_state,'success query changed native state/time/velocity')
    require(set(before_fields)==set(after_fields)==set(FIELDS) and before_fields==after_fields,'success query changed native model fields')
    require(before_frame==after_frame,'success query sampled goal history')
    return dict(queries=20,initial_success=queries[0],scope='full_native_sim_state_live41_model_parameters_and_goal_tracker_frame')


def main():
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--catalog',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--mode',choices=['calibration','production'],required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--suite',required=True);p.add_argument('--source-root',type=Path,action='append',required=True);a=p.parse_args()
    from task_generator.compiler import build
    from task_generator.importers.native_check import FIELDS
    from task_proposer.artifacts import file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.native_export import export_native_model
    import mujoco
    import numpy as np
    config=json.loads(a.config.read_text());catalog=json.loads(a.catalog.read_text())
    manifest=build(config,a.output,catalog,mode=a.mode);register_native_problem();prefix=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper_type=importlib.import_module(prefix+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.output/'task.bddl'),camera_heights=128,camera_widths=128)
    def values(model):return {f:getattr(model,f).tolist() if hasattr(getattr(model,f),'tolist') else getattr(model,f) for f in FIELDS}
    def write(name,value):return file_ref(publish(a.output/name,canonical(value).encode()))
    try:
        wrapper.seed(a.seed);obs=wrapper.reset();inner=wrapper.env
        goal=inner.observe_generated_goal()
        before=inner._tg_bridge.tracker.frame;before_state=np.asarray(wrapper.get_sim_state()).reshape(-1).tolist();before_fields=values(inner.sim.model._model)
        # Initial success is a seed-local verifier fact, not structural failure.
        initial_leaf_candidates=dict(inner._tg_leaf_candidates)
        queries=[bool(inner._check_success()) for _ in range(20)]
        live=values(inner.sim.model._model);state=np.asarray(wrapper.get_sim_state()).reshape(-1).tolist()
        purity=validate_query_purity(before_state,state,before_fields,live,before,inner._tg_bridge.tracker.frame,queries)
        images=[v for k,v in obs.items() if k.endswith('_image')];require(images and all(np.isfinite(v).all() for v in images),'native RGB missing/nonfinite')
        rgb_count=len(images);require(state and all(np.isfinite(state)),'native reset state invalid')
        for binding in manifest['binding_map']:
            obj=inner.get_object(binding['entity']);require(obj.root_body==binding['body'] and list(obj.joints)==binding['joints'],'actual object binding differs from source manifest')
            for key,method in [('sites','site_name2id'),('geoms','geom_name2id')]:
                for name in binding[key]:getattr(inner.sim.model,method)(name)
        source_fields=write('native-source-fields.json',live)
        workspace_receipt=copy.deepcopy(getattr(inner,'_tg_workspace_receipt',None))
        exports=export_native_model(inner,a.output/'native-model',a.source_root)
    finally:
        wrapper.close();wrapper=inner=obs=images=obj=None;gc.collect()
    # The environment and all its model-owning references are gone before CPU
    # compilation. Per leaf there is never an overlapping second native model.
    cpu=mujoco.MjModel.from_xml_path(exports[0]['path'])
    try:recompiled=values(cpu)
    finally:cpu=None;gc.collect()
    manifest=finalize_serial_export(manifest,live,recompiled,exports,source_fields,mode=a.mode,mujoco_version=mujoco.__version__)
    if workspace_receipt is not None:manifest=publish_workspace_receipt(manifest,workspace_receipt)
    manifest=publish_native_suite(manifest,task_id=config['definition']['task_id'],suite=a.suite,state=state)
    report=dict(status='native_compiler_smoke_pass',calibration_only=a.mode=='calibration',seed=a.seed,goal_at_reset=goal,initial_leaf_candidates=initial_leaf_candidates,query_pure=True,query_purity=purity,queries=queries,rgb_images=rgb_count,native_state_values=len(state),native_files=manifest['native_files'],qualified=False,required_pending=['physics','family_positive_negative_controls','family_oracle','original_adapter_entry_postsettle','seed_selection','original_registration_fresh_reopen','task_qualification']+(['family_verifier_calibration'] if a.mode=='calibration' else []))
    evidence=write('native-compiler-report.json',report);_bind_evidence(manifest,[evidence]);print(canonical(report))


if __name__=='__main__':main()
