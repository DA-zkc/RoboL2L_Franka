"""Run native compilation against a resolved model response and supplied catalog.

This helper never constructs a proposal or changes catalog readiness. It exports
actual native model/state evidence; physical and family Oracle checks remain
separate requirements. Invoke on the deployed, frozen outer code runtime.
"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--catalog',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--mode',choices=('production','calibration'),default='calibration')
    parser.add_argument('--seed',type=int,default=1001)
    parser.add_argument('--source-root',type=Path,action='append',required=True)
    parser.add_argument('--suite',default='tg_native_compiler')
    args=parser.parse_args()
    from task_generator.compiler import build
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.native_export import finalize_native_build
    import numpy as np
    config=json.loads(args.config.read_text());catalog=json.loads(args.catalog.read_text())
    manifest=build(config,args.output,catalog,mode=args.mode)
    register_native_problem()
    module=native_benchmark().__name__.rsplit('.',1)[0]
    OffScreenRenderEnv=importlib.import_module(module+'.envs').OffScreenRenderEnv
    wrapper=OffScreenRenderEnv(bddl_file_name=str(args.output/'task.bddl'),camera_heights=128,camera_widths=128)
    try:
        wrapper.seed(args.seed);obs=wrapper.reset();inner=wrapper.env
        result=inner.observe_generated_goal()
        assert not result['success'],'generated task is already complete at reset'
        if inner._tg_leaf_candidates:
            assert not all(inner._tg_leaf_candidates.values()),'terminal geometry already satisfied at reset; history/process warmup cannot hide trivial initial task'
        qpos=inner.sim.data.qpos.copy();before=inner._tg_bridge.tracker.frame
        for _ in range(10):inner._check_success()
        assert inner._tg_bridge.tracker.frame==before,'success query sampled history'
        assert np.array_equal(qpos,inner.sim.data.qpos),'success query changed state'
        images=[v for k,v in obs.items() if k.endswith('_image')]
        assert images and all(np.isfinite(v).all() for v in images),'native RGB missing'
        state=np.asarray(wrapper.get_sim_state()).reshape(-1)
        assert state.size and np.isfinite(state).all(),'native state invalid'
        manifest=finalize_native_build(manifest,inner,source_roots=args.source_root)
        def write(name,value):
            p=args.output/name;p.write_text(json.dumps(value,sort_keys=True,allow_nan=False)+'\n')
            return hashlib.sha256(p.read_bytes()).hexdigest()
        states_hash=write('native-states.json',[state.tolist()])
        registry=dict(schema_version='generated_suite_registry_v2',suites=[dict(name=args.suite,task_name=config['definition']['task_id'],bddl_path='task.bddl',bddl_sha256=hashlib.sha256((args.output/'task.bddl').read_bytes()).hexdigest(),init_states_path='native-states.json',init_states_sha256=states_hash,native_task_path='native-task.json',native_task_sha256=hashlib.sha256((args.output/'native-task.json').read_bytes()).hexdigest())])
        write('registry-native.json',registry)
        report=dict(status='native_compiler_smoke_pass',calibration_only=args.mode=='calibration',seed=args.seed,goal_at_reset=result,query_pure=True,rgb_images=len(images),native_state_values=int(state.size),native_files=manifest['native_files'],qualified=False,required_pending=['native_model_fidelity','physics','family_positive_negative_cases','family_oracle','calibration','fifteen_seeds','fresh_reopen'])
        write('native-compiler-report.json',report)
        print(json.dumps(report,sort_keys=True))
    finally:wrapper.close()


if __name__=='__main__':main()
