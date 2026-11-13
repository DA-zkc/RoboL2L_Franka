"""Geometry-derived goal corridors checked with the unchanged native sweeps."""
import math


def geometry_goal_corridors(model,endpoint,site_id,joint_ids,*,object_joint_id,
                            object_geom_ids,parameters,seed,edge,state_projector,heartbeat):
    import mujoco
    import numpy as np
    from .kinematics import clone_native_data,find_pose_witness
    from task_proposer.contracts import require
    qids=[int(model.jnt_qposadr[j]) for j in joint_ids]
    body=int(model.jnt_bodyid[object_joint_id]);points=[]
    for geom in object_geom_ids:
        rotation=endpoint.geom_xmat[geom].reshape(3,3);bounds=model.geom_aabb[geom]
        center=endpoint.geom_xpos[geom]+rotation@bounds[:3];half=np.abs(rotation)@bounds[3:]
        points.extend([center-half,center+half])
    require(points,'actual carried geometry required for corridor search')
    points=np.asarray(points);extent=float(np.linalg.norm(points.max(0)-points.min(0)))
    require(math.isfinite(extent) and extent>0,'positive native collision extent required')
    step=max(4*parameters['sweep_translation_step_m'],parameters['position_tolerance_m'])
    count=math.ceil(extent/step);axes=endpoint.xmat[body].reshape(3,3).copy()
    origin=endpoint.site_xpos[site_id].copy();rotation=endpoint.site_xmat[site_id].reshape(3,3).copy()
    candidates=[];attempts=[];samples=0
    for axis in range(3):
        for sign in (-1,1):
            current=clone_native_data(model,endpoint);waypoints=[current.qpos[qids].tolist()];checks=[];stop=None
            for index in range(1,count+1):
                heartbeat();position=origin+axes[:,axis]*sign*min(index*step,extent)
                ik=find_pose_witness(model,current,site_id,joint_ids,position,parameters=parameters,seed=seed,target_rotation=rotation,state_projector=state_projector)
                if ik['status']!='pass':stop=dict(stage='ik',measurement=ik);break
                arm=np.asarray(ik['qpos'])[qids].tolist();previous=current.qpos[qids].tolist()
                outward=edge(previous,arm);samples+=outward.get('samples_checked',0)
                if outward['status']!='pass':stop=dict(stage='outward_sweep',measurement=outward);break
                execution=edge(arm,previous);samples+=execution.get('samples_checked',0)
                if execution['status']!='pass':stop=dict(stage='execution_sweep',measurement=execution);break
                current.qpos[:]=outward['qpos'];mujoco.mj_forward(model,current)
                waypoints.append(arm);checks.append(dict(ik=ik,outward=outward,execution=execution))
            measured_distance=float(np.linalg.norm(current.site_xpos[site_id]-origin))
            attempt=dict(axis=axis,sign=sign,steps=len(checks),distance_m=measured_distance,stop=stop)
            attempts.append(attempt)
            if checks:
                candidates.append(dict(**attempt,waypoints=list(reversed(waypoints)),segments=[row['execution'] for row in reversed(checks)],retreat_checks=checks))
    candidates.sort(key=lambda row:-row['distance_m'])
    return dict(candidates=candidates,attempts=attempts,samples_checked=samples,
                extent_m=extent,step_m=step,scope='finite_actual_body_axis_corridors_not_task_domain_bounds')
