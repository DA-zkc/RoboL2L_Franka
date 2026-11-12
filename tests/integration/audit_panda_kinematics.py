"""Private Panda pose/sweep integration; does not qualify a manipulation task."""
import argparse
import json
import math
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--runtime-config',type=Path,required=True);p.add_argument('--suite',required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    cfg=json.loads(a.runtime_config.read_text())
    from tools.register_libero_family import LiberoRuntime
    from task_generator.kinematics import find_pose_witness,check_local_sweep
    import mujoco
    import numpy as np
    parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=math.radians(5),
        damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.003,
        sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2),sweep_joint_step=math.radians(2))
    runtime=LiberoRuntime(cfg['aspire_root'],cfg['gpu'],camera_width=64,camera_height=64)
    with runtime.adapter_class(**runtime.options) as adapter:
        adapter.reset(f'{a.suite}:0',1001);inner=adapter.native_env.env
        model=getattr(inner.sim.model,'_model',inner.sim.model);data=getattr(inner.sim.data,'_data',inner.sim.data)
        site=int(inner.robots[0].eef_site_id)
        joints=[int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,f'robot0_joint{i}')) for i in range(1,8)]
        before=np.array(data.qpos);time_before=float(data.time)
        target=np.array(data.site_xpos[site])+np.array([0,0,.02])
        rotation=np.array(data.site_xmat[site]).reshape(3,3)
        pose=find_pose_witness(model,data,site,joints,target,parameters=parameters,target_rotation=rotation)
        sweep=check_local_sweep(model,data,site,joints,pose['qpos'],parameters=parameters) if pose['status']=='pass' else dict(status='unknown',reason='pose_witness_missing')
        result=dict(pose=pose,sweep=sweep,source_state_unchanged=np.array_equal(before,data.qpos) and time_before==float(data.time),
            profile_enabled=False,scope='native_panda_pose_and_robot_only_local_sweep_not_a_task_oracle')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x') as out:json.dump(result,out,indent=2,allow_nan=False)
    print(json.dumps(dict(pose=pose['status'],sweep=sweep['status'],source_state_unchanged=result['source_state_unchanged'])))


if __name__=='__main__':main()
