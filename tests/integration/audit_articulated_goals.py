"""Native target and adversarial scalar-joint cases from approved profiles.

State installation tests checker semantics only. It never claims manipulation
reachability or policy success and never writes a production task definition.
"""
import argparse
import importlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--seed',type=int,default=1001)
    a=p.parse_args()
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.articulated import MECHANISMS
    register_native_problem()
    package=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.bundle/'task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(a.seed);wrapper.reset();env=wrapper.env
        goal=env._tg['config']['definition']['goal'];family=env._tg['config']['definition']['family']
        assert family in MECHANISMS,'not a scalar mechanism family'
        assert not env._check_success(),'goal true at reset'
        assert all(not env._tg['profiles'][c['profile_ref']]['require_released'] for c in goal['conditions']),'release-specific cases require actual contact witnesses'
        profiles=[env._tg['profiles'][c['profile_ref']] for c in goal['conditions']]
        positive={p['joint_ref']:sum(p['target_interval'])/2 for p in profiles}
        target=profiles[0];lo,hi=target['limits'];start,end=target['target_interval']
        outside=[x for x in (lo,hi) if not start<=x<=end]
        assert outside,'goal interval spans all source joint limits; cannot provide an initial false state'
        edge=outside[0]
        near=(edge+(start if edge<start else end))/2
        initial={p['joint_ref']:float(env.sim.data.get_joint_qpos(p['joint_ref'])) for p in profiles}
        specs=[('positive_target_interval',positive,True),('bad_initial_state',initial,False),
               ('bad_within_limits_outside_target',dict(positive,**{target['joint_ref']:near}),False),
               ('bad_beyond_source_joint_limit',dict(positive,**{target['joint_ref']:hi+(hi-lo)/10}),False)]
        cases=[];observations=[]
        for name,joints,expected in specs:
            wrapper.seed(a.seed);wrapper.reset()
            for joint,value in joints.items():env.sim.data.set_joint_qpos(joint,value)
            env.sim.forward();result=env.observe_generated_goal()
            assert result['success'] is expected,(name,result)
            cases.append(dict(family=family,name=name,bundle=str(a.bundle.resolve()),seed=a.seed,joint_qpos=joints,expected_success=expected,expected_conditions=result['condition_values']))
            observations.append(dict(name=name,goal_result=result,native_qpos={j:float(env.sim.data.get_joint_qpos(j)) for j in joints}))
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(cases,sort_keys=True,allow_nan=False)+'\n')
        report=dict(status='native_scalar_goal_cases_pass',scope='checker_semantics_only_not_physical_reachability',family=family,mechanisms=[p['mechanism'] for p in profiles],cases=observations,production_enabled=False,qualified=False)
        a.output.with_suffix('.report.json').write_text(json.dumps(report,sort_keys=True,allow_nan=False)+'\n')
        print(json.dumps(report,sort_keys=True))
    finally:wrapper.close()


if __name__=='__main__':main()
