"""Absolute-script, frozen-runtime F01 checker controls; no qualification claim.

Run only in a coordinator-granted native slot. The reference CPU model is
released before any scene; cases create one independent scene at a time.
"""
import argparse
import copy
import gc
import importlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace


def main():
    parser=argparse.ArgumentParser()
    for name in ('build','runtime-lock','cases','artifact-root','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    from task_proposer.artifacts import file_ref,read_ref
    from task_proposer.contracts import require
    from task_generator.native_worker import verify_runtime,NativeCompileCallback
    from task_generator.importers.native_check import FIELDS,compare_models
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    require('PYTHONPATH' not in os.environ and 'PYTHONHOME' not in os.environ and os.environ.get('PYTHONNOUSERSITE')=='1' and os.environ.get('PYTHONDONTWRITEBYTECODE')=='1','native receipt requires clean pre-start Python environment and frozen pth binding')
    import mujoco
    import numpy as np
    require(args.output.is_absolute() and not args.output.exists(),'new absolute output path required')
    require(Path(sys.argv[0]).is_absolute(),'helper must execute by immutable absolute script path')
    args.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    def private(path,value):
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(value,stream,allow_nan=False,sort_keys=True)
        return file_ref(path)
    root=args.artifact_root.resolve();build_ref=file_ref(args.build);build=read_ref(build_ref,root);config=read_ref(build['config'],root)
    require(config['definition']['family']=='F01' and len(config['definition']['entities'])==len(config['definition']['goal']['conditions'])==1,'explicit single-object F01 controls required')
    runtime_ref=file_ref(args.runtime_lock);lock=verify_runtime(runtime_ref,root)
    require(read_ref(build['runtime_lock'],root)['proof_native_compile_runtime']==runtime_ref,'build/runtime proof differs')
    model_refs=[ref for ref in build['native_files'] if ref['path'].endswith('/native-model/model.xml')];require(len(model_refs)==1,'unique finalized native model required')
    model_ref=model_refs[0];bundle=Path(model_ref['path']).parent.parent;request=json.loads((bundle.parent/'request.json').read_bytes())
    NativeCompileCallback(runtime_ref,root)._output(request,expected=build_ref)
    require(Path.cwd()==Path(lock['runtime_root']),'native helper cwd must be isolated runtime')
    registry_ref=file_ref(bundle/'registry-native.json');require(os.environ.get('TG_BUNDLE_REGISTRY')==registry_ref['path'],'wrong pre-start registry')
    def fields(model):return {name:(getattr(model,name).tolist() if hasattr(getattr(model,name),'tolist') else getattr(model,name)) for name in FIELDS}
    # A model object counts against the scene budget. Release this CPU model
    # before opening the first renderer/environment.
    reference=mujoco.MjModel.from_xml_path(model_ref['path']);reference_fields=fields(reference);del reference;gc.collect()
    reference_ref=private(args.output.with_name(args.output.stem+'.exported-fields.json'),reference_fields)
    register_native_problem();package=native_benchmark().__name__.rsplit('.',1)[0];wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
    names=['task_generator','task_generator.goals','task_generator.config','task_generator.importers.native_check','runtime_plugins','runtime_plugins.tg_generated_env.native_domain','runtime_plugins.tg_generated_env.procedural_asset','task_proposer',*read_ref(lock['sdk_lock'],root)['module_roots']]
    execution=dict(runtime_lock=runtime_ref,code_manifest=lock['code_manifest'],isolation_manifest=lock['isolation_manifest'],python=file_ref(sys.executable),cwd=str(Path.cwd()),registry=registry_ref,mujoco_version=mujoco.__version__,origins={name:file_ref(importlib.import_module(name).__file__) for name in names},startup_environment={key:os.environ.get(key) for key in ('LIBERO_CONFIG_PATH','TG_BUNDLE_REGISTRY','MUJOCO_GL','PYOPENGL_PLATFORM','EGL_PLATFORM','CUDA_VISIBLE_DEVICES','MUJOCO_EGL_DEVICE_ID','TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD','PYTHONPATH','PYTHONHOME','PYTHONNOUSERSITE','PYTHONDONTWRITEBYTECODE')},argv=sys.argv,pid=os.getpid())
    cases_ref=file_ref(args.cases);cases=read_ref(cases_ref,root);require(len(cases)==4,'exact four source cases required')
    rows=[];error=None
    def snapshot(env):
        data=env.sim.data._data;tracker=env._tg_bridge.tracker
        return dict(native=dict(time=float(data.time),qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),act=data.act.tolist(),ctrl=data.ctrl.tolist()),tracker=dict(values=copy.deepcopy(tracker.values),achieved=copy.deepcopy(tracker.achieved),frame=tracker.frame,process_ok=tracker.process_ok))
    try:
        for index,case in enumerate(cases):
            require(case['family']=='F01' and Path(case['bundle']).resolve()==bundle and case['build_manifest']==file_ref(bundle/'build-manifest.json'),'source case build changed')
            wrapper=wrapper_type(bddl_file_name=str(bundle/'task.bddl'),camera_heights=64,camera_widths=64)
            try:
                wrapper.seed(case['seed']);wrapper.reset();env=wrapper.env
                require(env._tg['config']==config and env._tg['binding_map']==build['binding_map'],'actual native config/bindings changed')
                initial=snapshot(env);require(env._check_success() is False,'source case already successful at reset')
                phases=case.get('phases',[case])
                for phase in phases:
                    for name,value in phase.get('joint_qpos',{}).items():env.sim.data.set_joint_qpos(name,value)
                    for name,value in phase.get('joint_qvel',{}).items():env.sim.data.set_joint_qvel(name,value)
                    env.sim.forward();env.observe_generated_goal()
                    for action in phase.get('actions',[]):wrapper.step(np.asarray(action,dtype=float))
                result=env.observe_generated_goal();actual=fields(env.sim.model._model);comparison=compare_models(SimpleNamespace(**reference_fields),SimpleNamespace(**actual))
                actual_ref=private(args.output.with_name(args.output.stem+'.case-'+str(index)+'.fields.json'),actual)
                native_model=env.sim.model._model
                joint_bindings=[dict(id=i,name=native_model.joint(i).name,type=int(native_model.jnt_type[i]),qpos_adr=int(native_model.jnt_qposadr[i]),dof_adr=int(native_model.jnt_dofadr[i])) for i in range(native_model.njnt)]
                installed_qpos={name:(env.sim.data.get_joint_qpos(name).tolist() if hasattr(env.sim.data.get_joint_qpos(name),'tolist') else env.sim.data.get_joint_qpos(name)) for name in case.get('joint_qpos',{})}
                installed_qvel={name:(env.sim.data.get_joint_qvel(name).tolist() if hasattr(env.sim.data.get_joint_qvel(name),'tolist') else env.sim.data.get_joint_qvel(name)) for name in case.get('joint_qvel',{})}
                before=snapshot(env);queries=[bool(env._check_success()) for _ in range(20)];after=snapshot(env)
                wrapper.seed(case['seed']);wrapper.reset();reset_goal=env._tg_bridge.query();reset=snapshot(env)
                rows.append(dict(name=case['name'],seed=case['seed'],observed=result,before=before,queries=queries,after=after,initial_reset=initial,after_reset=reset,reset_goal=reset_goal,model_fields=actual_ref,model_comparison=comparison,joint_bindings=joint_bindings,installed_joint_qpos=installed_qpos,installed_joint_qvel=installed_qvel))
                require(comparison['status']=='pass','actual live checker41-field model differs from finalized export')
                require(result['success']==case['expected_success'],'actual source checker case failed')
                require(before==after and all(value==result['success'] for value in queries),'actual success queries mutated state/history')
                require(reset_goal['success'] is False and reset_goal['achieved_ids']==[],'reset retained checker history')
            finally:wrapper.close()
    except Exception as exc:error=dict(type=type(exc).__name__,message=str(exc))
    receipt=dict(schema_version='lift_goal_checker_controls_v1',scope='checker_states_only_not_physical_validity_or_reachability',status='observations_collected' if error is None else 'failed',qualified=False,build_manifest=build_ref,config=build['config'],exported_model=model_ref,compiled_exported_fields=reference_ref,helper=file_ref(Path(__file__)),cases=cases_ref,execution=execution,rows=rows,error=error)
    ref=private(args.output,receipt);print(json.dumps(dict(receipt=ref,status=receipt['status'],cases=len(rows),qualified=False)))
    require(error is None,'native checker controls failed; immutable partial evidence retained: '+str(error))


if __name__=='__main__':main()
