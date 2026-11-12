"""Private calibration measurements on independent native environment copies."""
import argparse
import json
import math
import os
from pathlib import Path
import time

_RUNTIME=None
_TASK_REF=None


def initialize_worker(config,suite,task_id):
    global _RUNTIME,_TASK_REF
    from tools.register_libero_family import LiberoRuntime
    _RUNTIME=LiberoRuntime(config['aspire_root'],config['gpu'],camera_width=64,camera_height=64)
    _TASK_REF=f'{suite}:{task_id}'


def collect_seed(seed):
    from task_generator.physics import measure_native
    import numpy as np
    with _RUNTIME.adapter_class(**_RUNTIME.options) as adapter:
        adapter.reset(_TASK_REF,seed)
        opened=time.monotonic()
        inner=adapter.native_env.env
        ids=[int(inner.obj_body_id[name]) for name in sorted(inner.obj_of_interest)]
        model=getattr(inner.sim.model,'_model',inner.sim.model)
        data=getattr(inner.sim.data,'_data',inner.sim.data)
        before=measure_native(model,data,ids);goal=adapter.check_success()
        idle=np.zeros(inner.action_dim);idle[-1]=-1
        for _ in range(20):inner.step(idle)
        after=measure_native(model,data,ids)
        displacement=[math.dist(x,y) if x is not None and y is not None else None
                      for x,y in zip(before['target_positions_m'],after['target_positions_m'])]
        return dict(seed=seed,initial=before,after_idle=after,goal_at_reset=goal,
                    target_displacements_m=displacement,idle_control_steps=20,
                    worker_pid=os.getpid(),scene_ready_at=opened,scene_finished_at=time.monotonic())


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--runtime-config',type=Path,required=True)
    p.add_argument('--suite',required=True);p.add_argument('--task-id',type=int,default=0)
    p.add_argument('--seeds',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--workers',type=int,choices=(1,2,3),default=3)
    a=p.parse_args();cfg=json.loads(a.runtime_config.read_text())
    from task_generator.parallel import run_jobs
    start,stop=map(int,a.seeds.split('-'));seeds=range(start,stop+1)
    started=time.monotonic()
    rows=run_jobs(collect_seed,seeds,workers=a.workers,initializer=initialize_worker,initargs=(cfg,a.suite,a.task_id))
    events=sorted([(r['scene_ready_at'],1) for r in rows]+[(r['scene_finished_at'],-1) for r in rows])
    active=peak=0
    for _,change in events:
        active+=change;peak=max(peak,active)
    result=dict(status='measurements_collected',profile_enabled=False,
                scope='uncalibrated_native_physics_only_no_oracle_or_delivery_qualification',seeds=rows,
                execution=dict(mode='spawn_process_pool',workers=a.workers,elapsed_s=time.monotonic()-started,
                    observed_worker_pids=sorted({r['worker_pid'] for r in rows}),peak_ready_scenes=peak))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x') as out:json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps(dict(status=result['status'],seeds=len(rows),profile_enabled=False)))


if __name__=='__main__':main()
