"""Finite shared joint-space search; every returned edge uses native sweep checks.

A search miss is unknown, never a proof that the task has no solution. This
adds candidate paths, without altering collisions, joint limits or task scope.
"""
import math
import random
from task_proposer.contracts import require


def search_checked_path(start, goal, limits, edge, *, attempts, step, seed, heartbeat):
    """Deterministic goal-biased RRT with fully checked edges and ancestry."""
    require(type(attempts) is int and attempts>0 and math.isfinite(step) and step>0,
            'finite path search parameters required')
    require(len(start)==len(goal)==len(limits) and len(start)>0,'path dimension mismatch')
    require(all(math.isfinite(x) for x in [*start,*goal]),'nonfinite path endpoint')
    require(all(math.isfinite(lo) and math.isfinite(hi) and lo<hi and lo<=a<=hi and lo<=b<=hi
                for (lo,hi),a,b in zip(limits,start,goal)), 'path endpoint outside joint limits')
    start=list(start);goal=list(goal);rng=random.Random(seed)
    heartbeat();direct=edge(start,goal)
    if direct['status']=='pass':
        return dict(status='pass',reason='native_checked_direct_path',waypoints=[start,goal],
                    segments=[direct],samples_checked=direct['samples_checked'],attempts_used=0)
    nodes=[start];parents=[None];edges=[None];samples=direct.get('samples_checked',0)
    spans=[hi-lo for lo,hi in limits]
    for attempt in range(attempts):
        heartbeat()
        desired=goal if attempt%4==0 else [rng.uniform(lo,hi) for lo,hi in limits]
        nearest=min(range(len(nodes)),key=lambda i:sum(((a-b)/span)**2 for a,b,span in zip(nodes[i],desired,spans)))
        origin=nodes[nearest];delta=[b-a for a,b in zip(origin,desired)]
        scale=min(1.,step/max(map(abs,delta))) if any(delta) else 0.
        if scale==0:continue
        candidate=[a+scale*b for a,b in zip(origin,delta)]
        checked=edge(origin,candidate);samples+=checked.get('samples_checked',0)
        if checked['status']!='pass':continue
        nodes.append(candidate);parents.append(nearest);edges.append(checked);index=len(nodes)-1
        terminal=edge(candidate,goal);samples+=terminal.get('samples_checked',0)
        if terminal['status']!='pass':continue
        lineage=[]
        while index is not None:lineage.append(index);index=parents[index]
        lineage.reverse()
        return dict(status='pass',reason='native_checked_joint_detour',
                    waypoints=[nodes[i] for i in lineage]+[goal],
                    segments=[edges[i] for i in lineage[1:]]+[terminal],
                    samples_checked=samples,attempts_used=attempt+1,direct_attempt=direct)
    return dict(status='unknown',reason='finite_checked_path_search_exhausted',
                samples_checked=samples,attempts_used=attempts,direct_attempt=direct,
                checked_nodes=len(nodes))


def _native_path(model,source_data,site_id,joint_ids,target_qpos,*,parameters,seed,heartbeat,attachment=None):
    import mujoco
    import numpy as np
    from task_generator.kinematics import (_bind,_parameters,clone_native_data,
        check_local_sweep,check_attached_sweep)
    heartbeat();_parameters(parameters)
    _,qids,_,limits=_bind(model,source_data,site_id,joint_ids)
    target=np.asarray(target_qpos,dtype=float)
    require(target.shape==source_data.qpos.shape and np.isfinite(target).all(),'invalid native path target')
    other=[i for i in range(model.nq) if i not in qids]
    require(np.array_equal(target[other],source_data.qpos[other]),'path cannot teleport nonrobot scene coordinates')
    initial=clone_native_data(model,source_data)
    if attachment is not None:
        joint=attachment['object_joint_id'];body=int(model.jnt_bodyid[joint]);address=int(model.jnt_qposadr[joint])
        rotation=initial.site_xmat[site_id].reshape(3,3)
        relative_position=rotation.T@(initial.xpos[body]-initial.site_xpos[site_id])
        relative_rotation=rotation.T@initial.xmat[body].reshape(3,3)
    def project(native_model,data):
        rot=data.site_xmat[site_id].reshape(3,3)
        data.qpos[address:address+3]=data.site_xpos[site_id]+rot@relative_position
        quat=np.empty(4);mujoco.mju_mat2Quat(quat,(rot@relative_rotation).reshape(9))
        data.qpos[address+3:address+7]=quat
    def state(arm):
        data=clone_native_data(model,initial);data.qpos[qids]=arm;mujoco.mj_forward(model,data)
        if attachment is not None:
            project(model,data);mujoco.mj_forward(model,data)
        return data
    def edge(a,b):
        heartbeat();data=state(a);destination=data.qpos.copy();destination[qids]=b
        if attachment is None:
            result=check_local_sweep(model,data,site_id,joint_ids,destination,parameters=parameters)
            if result['status']=='pass':result=dict(result,qpos=destination.tolist())
            return result
        return check_attached_sweep(model,data,site_id,joint_ids,destination,parameters=parameters,**attachment)
    # Validate bilateral attachment and all bindings before searching, using the
    # original source state rather than a reconstructed pseudo-contact.
    if attachment is not None:
        source_check=check_attached_sweep(model,source_data,site_id,joint_ids,source_data.qpos,
                                         parameters=parameters,**attachment)
        if source_check['status']!='pass':return source_check
    for coordinates,label in ((source_data.qpos[qids].tolist(),'source'),(target[qids].tolist(),'target')):
        endpoint=edge(coordinates,coordinates)
        if endpoint['status']!='pass':return dict(endpoint,reason='candidate_path_'+label+'_collision',endpoint=label)
    corridor_evidence=None
    if attachment is not None:
        start=source_data.qpos[qids].tolist();goal=target[qids].tolist();direct=edge(start,goal)
        if direct['status']=='pass':
            return dict(status='pass',reason='native_checked_direct_path',waypoints=[start,goal],segments=[direct],samples_checked=direct['samples_checked'],attempts_used=0,qpos=direct['qpos'],scope='kinematic_collision_checked_path_not_dynamic_strategy')
        from task_generator.attachment_corridor import geometry_goal_corridors
        corridors=geometry_goal_corridors(model,state(goal),site_id,joint_ids,
            object_joint_id=attachment['object_joint_id'],object_geom_ids=attachment['object_geom_ids'],
            parameters=parameters,seed=seed,edge=edge,state_projector=project,heartbeat=heartbeat)
        connections=[];sample_count=direct.get('samples_checked',0)+corridors['samples_checked']
        for corridor in corridors['candidates']:
            heartbeat();connection=search_checked_path(start,corridor['waypoints'][0],limits.tolist(),edge,
                attempts=parameters['attempts']*parameters['max_iterations'],step=parameters['max_joint_step'],seed=seed,heartbeat=heartbeat)
            sample_count+=connection.get('samples_checked',0)
            connections.append(dict(axis=corridor['axis'],sign=corridor['sign'],connection=connection))
            if connection['status']=='pass':
                segments=connection['segments']+corridor['segments']
                return dict(status='pass',reason='native_checked_geometry_corridor',
                    waypoints=connection['waypoints']+corridor['waypoints'][1:],segments=segments,
                    samples_checked=sample_count,attempts_used=connection['attempts_used'],qpos=segments[-1]['qpos'],
                    direct_attempt=direct,corridor=corridor,corridor_search={k:v for k,v in corridors.items() if k!='candidates'},connections=connections,
                    scope='kinematic_collision_checked_path_not_dynamic_strategy')
        corridor_evidence=dict(search={k:v for k,v in corridors.items() if k!='candidates'},connections=connections,samples_checked=sample_count)
    result=search_checked_path(source_data.qpos[qids].tolist(),target[qids].tolist(),limits.tolist(),edge,
        attempts=parameters['attempts']*parameters['max_iterations'],step=parameters['max_joint_step'],
        seed=seed,heartbeat=heartbeat)
    if corridor_evidence is not None:
        result['corridor_search']=corridor_evidence;result['samples_checked']+=corridor_evidence['samples_checked']
    if result['status']=='pass':result['qpos']=result['segments'][-1]['qpos']
    result['scope']='kinematic_collision_checked_path_not_dynamic_strategy'
    return result


def find_local_path(model,source_data,site_id,joint_ids,target_qpos,*,parameters,seed=0,heartbeat=lambda:None):
    return _native_path(model,source_data,site_id,joint_ids,target_qpos,
                        parameters=parameters,seed=seed,heartbeat=heartbeat)


def find_attached_path(model,source_data,site_id,joint_ids,target_qpos,*,object_joint_id,
                       pad_geom_groups,object_geom_ids,gripper_root_body_id,parameters,seed=0,heartbeat=lambda:None):
    return _native_path(model,source_data,site_id,joint_ids,target_qpos,
        parameters=parameters,seed=seed,heartbeat=heartbeat,attachment=dict(object_joint_id=object_joint_id,
        pad_geom_groups=pad_geom_groups,object_geom_ids=object_geom_ids,gripper_root_body_id=gripper_root_body_id))
