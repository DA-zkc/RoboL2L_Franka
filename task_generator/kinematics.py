"""Private native pose/sweep witnesses; not complete family-level task Oracles.

Uses an independent MjData and never advances the Player's environment. Object
transport attachments, grasp mechanics and family geometry checks are separate
required witnesses; this module alone cannot qualify a manipulation task.
"""
import math
from task_proposer.contracts import require


def _parameters(p):
    for key in ('attempts','max_iterations'):
        require(type(p[key]) is int and p[key]>0,'positive finite search count required')
    for key in ('position_tolerance_m','rotation_tolerance_rad','damping','max_joint_step',
                'rotation_weight_m_per_rad','sweep_translation_step_m','sweep_rotation_step_rad','sweep_joint_step'):
        require(type(p[key]) in (int,float) and math.isfinite(p[key]) and p[key]>0,'positive calibrated kinematics parameter required')
    require(type(p['max_penetration_m']) in (int,float) and math.isfinite(p['max_penetration_m']) and p['max_penetration_m']>=0,
            'explicit collision tolerance required')


def _bind(model,data,site_id,joints):
    import mujoco
    import numpy as np
    require(type(site_id) is int and 0<=site_id<model.nsite,'invalid native site binding')
    require(joints and len(joints)==len(set(joints)) and all(type(j) is int and 0<=j<model.njnt for j in joints),
            'invalid native joint bindings')
    require(all(model.jnt_type[j] in (2,3) and model.jnt_limited[j] for j in joints),'IK requires limited scalar native joints')
    require(np.isfinite(data.qpos).all(),'nonfinite initial native state')
    cloned=mujoco.MjData(model);cloned.qpos[:]=data.qpos
    if model.nmocap:
        cloned.mocap_pos[:]=data.mocap_pos;cloned.mocap_quat[:]=data.mocap_quat
    if model.na:cloned.act[:]=data.act
    mujoco.mj_forward(model,cloned)
    qids=[int(model.jnt_qposadr[j]) for j in joints];dofs=[int(model.jnt_dofadr[j]) for j in joints]
    limits=np.asarray([model.jnt_range[j] for j in joints])
    require(np.isfinite(limits).all() and (limits[:,0]<limits[:,1]).all(),'invalid native joint ranges')
    return cloned,qids,dofs,limits


def _rotation_error(target,current):
    import numpy as np
    r=target@current.T;angle=math.acos(float(np.clip((np.trace(r)-1)/2,-1,1)))
    skew=np.array([r[2,1]-r[1,2],r[0,2]-r[2,0],r[1,0]-r[0,1]])
    if angle<1e-7:return skew/2,angle
    if math.pi-angle<1e-5:
        axis=np.sqrt(np.maximum((np.diag(r)+1)/2,0));i=int(np.argmax(axis))
        if axis[i]>1e-8:
            for j in range(3):
                if j!=i:axis[j]=(r[i,j]+r[j,i])/(4*axis[i])
        axis=axis/np.linalg.norm(axis)
        return axis*angle,angle
    return skew*angle/(2*math.sin(angle)),angle


def _collision_free(data,parameters):
    allowances=parameters.get('allowed_contact_depth_m',{})
    for i in range(data.ncon):
        c=data.contact[i];pair=':'.join(map(str,sorted((int(c.geom1),int(c.geom2)))))
        limit=allowances.get(pair,parameters['max_penetration_m'])
        require(type(limit) in (int,float) and math.isfinite(limit) and limit>=0,'invalid contact allowance')
        if not math.isfinite(float(c.dist)) or c.dist < -limit:return False
    return True


def collision_evidence(data,parameters):
    """Actual failed state and offending pair depths, never a failure label alone."""
    caps=parameters.get('allowed_contact_depth_m',{});contacts=[]
    for contact in data.contact[:data.ncon]:
        pair=sorted((int(contact.geom1),int(contact.geom2)));cap=caps.get(':'.join(map(str,pair)),parameters['max_penetration_m']);distance=float(contact.dist)
        if not math.isfinite(distance) or distance < -cap:
            contacts.append(dict(geom_pair=pair,signed_distance_m=distance if math.isfinite(distance) else None,allowed_depth_m=cap))
    return dict(qpos=data.qpos.tolist(),violating_contacts=contacts)


def find_pose_witness(model,source_data,site_id,joint_ids,target_position_m,*,parameters,seed=0,target_rotation=None,state_projector=None):
    import mujoco
    import numpy as np
    _parameters(parameters)
    require(state_projector is None or callable(state_projector),'invalid native state projector')
    data,qids,dofs,limits=_bind(model,source_data,site_id,joint_ids)
    target=np.asarray(target_position_m,dtype=float)
    require(target.shape==(3,) and np.isfinite(target).all(),'invalid IK target position')
    rotation=None if target_rotation is None else np.asarray(target_rotation,dtype=float)
    if rotation is not None:
        require(rotation.shape==(3,3) and np.isfinite(rotation).all()
                and np.allclose(rotation.T@rotation,np.eye(3),atol=1e-9) and abs(np.linalg.det(rotation)-1)<1e-9,
                'invalid IK target rotation')
    rng=np.random.default_rng(seed);initial=np.clip(source_data.qpos[qids],limits[:,0],limits[:,1])
    best=None;iterations=0;collision_rejections=[]
    for attempt in range(parameters['attempts']):
        data.qpos[qids]=initial if attempt==0 else rng.uniform(limits[:,0],limits[:,1])
        for _ in range(parameters['max_iterations']):
            iterations+=1;mujoco.mj_forward(model,data)
            if state_projector is not None:
                state_projector(model,data)
                mujoco.mj_forward(model,data)
            delta=target-data.site_xpos[site_id];position_error=float(np.linalg.norm(delta))
            angular,angle=(np.zeros(3),0.) if rotation is None else _rotation_error(rotation,data.site_xmat[site_id].reshape(3,3))
            if not math.isfinite(position_error) or not math.isfinite(angle):break
            if best is None or position_error<best[0]:best=(position_error,angle)
            if position_error<=parameters['position_tolerance_m'] and angle<=parameters['rotation_tolerance_rad']:
                if _collision_free(data,parameters):
                    return dict(status='pass',reason='native_collision_checked_pose_witness',qpos=data.qpos.tolist(),
                        position_error_m=position_error,rotation_error_rad=angle,attempts_used=attempt+1,iterations=iterations)
                rejection=dict(attempt=attempt+1,position_error_m=position_error,rotation_error_rad=angle,collision_evidence=collision_evidence(data,parameters))
                if collision_rejections and collision_rejections[-1]['attempt']==attempt+1:
                    collision_rejections[-1]=rejection
                else:collision_rejections.append(rejection)
                # Pose tolerance is not a collision tolerance. A coarse pose can
                # intersect a support even when its exact target is clear.
                # Refine the same residual without relaxing contact limits.
            jp=np.zeros((3,model.nv));jr=np.zeros((3,model.nv));mujoco.mj_jacSite(model,data,jp,jr,site_id)
            weight=parameters['rotation_weight_m_per_rad']
            jac=jp[:,dofs] if rotation is None else np.vstack([jp[:,dofs],jr[:,dofs]*weight])
            error=delta if rotation is None else np.concatenate([delta,angular*weight])
            step=jac.T@np.linalg.solve(jac@jac.T+np.eye(len(error))*parameters['damping'],error)
            if not np.isfinite(step).all():break
            step=np.clip(step,-parameters['max_joint_step'],parameters['max_joint_step'])
            updated=np.clip(data.qpos[qids]+step,limits[:,0],limits[:,1])
            if np.max(np.abs(updated-data.qpos[qids]))<1e-12:break
            data.qpos[qids]=updated
    return dict(status='unknown',reason='finite_ik_search_exhausted',attempts_used=parameters['attempts'],iterations=iterations,
                best_position_error_m=best[0] if best else None,best_rotation_error_rad=best[1] if best else None,collision_rejections=collision_rejections)


def check_local_sweep(model,source_data,site_id,joint_ids,target_qpos,*,parameters):
    """Check one interpolated robot-only local path, at adaptive native resolution.

    A miss invalidates this candidate path, not every possible task solution.
    Collision sampling is discrete and is recorded as a necessary local witness.
    Non-robot qpos must stay unchanged; carried-object sweeps need another checker.
    """
    import mujoco
    import numpy as np
    _parameters(parameters)
    data,qids,_,limits=_bind(model,source_data,site_id,joint_ids)
    target=np.asarray(target_qpos,dtype=float)
    require(target.shape==source_data.qpos.shape and np.isfinite(target).all(),'invalid local path target')
    other=[i for i in range(model.nq) if i not in qids]
    require(np.array_equal(target[other],source_data.qpos[other]),'robot sweep cannot teleport other scene entities')
    first=np.array(source_data.qpos[qids]);last=target[qids]
    count=max(1,math.ceil(float(np.max(np.abs(last-first)))/parameters['sweep_joint_step']))
    while True:
        previous=None;refine=False
        for index in range(count+1):
            data.qpos[qids]=first+(last-first)*(index/count)
            if not ((data.qpos[qids]>=limits[:,0]-1e-10).all() and (data.qpos[qids]<=limits[:,1]+1e-10).all()):
                return dict(status='unknown',reason='candidate_sweep_joint_limit',samples_checked=index+1)
            mujoco.mj_forward(model,data)
            if not _collision_free(data,parameters):
                return dict(status='unknown',reason='candidate_sweep_collision',samples_checked=index+1,collision_evidence=collision_evidence(data,parameters))
            position=data.site_xpos[site_id].copy();rotation=data.site_xmat[site_id].reshape(3,3).copy()
            if previous:
                _,angle=_rotation_error(rotation,previous[1])
                if np.linalg.norm(position-previous[0])>parameters['sweep_translation_step_m'] or angle>parameters['sweep_rotation_step_rad']:
                    refine=True;break
            previous=(position,rotation)
        if not refine:return dict(status='pass',reason='native_discrete_local_sweep_witness',samples_checked=count+1)
        count*=2


def check_attached_sweep(model,source_data,site_id,joint_ids,target_qpos,*,object_joint_id,
                         pad_geom_groups,object_geom_ids,gripper_root_body_id,parameters):
    """Collision-check a rigid attachment AFTER actual bilateral pad contact.

    This private kinematic witness preserves the measured hand/object transform;
    it does not establish force closure or simulate a successful dynamic grasp.
    Non-arm coordinates must be unchanged in the supplied target. All working
    states are independent copies; no Player/environment state is advanced.
    """
    import mujoco
    import numpy as np
    _parameters(parameters)
    data,qids,_,limits=_bind(model,source_data,site_id,joint_ids)
    require(type(object_joint_id) is int and 0<=object_joint_id<model.njnt
            and model.jnt_type[object_joint_id]==mujoco.mjtJoint.mjJNT_FREE,'attachment requires a native free object joint')
    body=int(model.jnt_bodyid[object_joint_id]);address=int(model.jnt_qposadr[object_joint_id])
    require(model.body_parentid[body]==0 and model.body_jntnum[body]==1,'attachment requires a top-level free object body')
    require(not set(range(address,address+7)).intersection(qids),'object joint overlaps arm binding')
    descendants={body}
    while True:
        expanded=descendants|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in descendants}
        if expanded==descendants:break
        descendants=expanded
    native_object={g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants
                   and (model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0)}
    require(object_geom_ids and set(object_geom_ids)==native_object,'complete physical object geometry binding required')
    require(len(pad_geom_groups)==2 and all(group for group in pad_geom_groups),'two nonempty pad groups required')
    groups=[set(group) for group in pad_geom_groups]
    require(all(type(g) is int and 0<=g<model.ngeom for group in groups for g in group),'invalid pad geom binding')
    require(not groups[0].intersection(groups[1]) and not native_object.intersection(groups[0]|groups[1]),'pad and object groups must be disjoint')
    require(all(model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0 for group in groups for g in group),'pad collision geometry missing')
    require(type(gripper_root_body_id) is int and 0<gripper_root_body_id<model.nbody,'invalid gripper chain root')
    def ancestors(body_id):
        result=set()
        while body_id:
            result.add(body_id);body_id=int(model.body_parentid[body_id])
        return result
    root_ancestors=ancestors(gripper_root_body_id)
    require(all(int(model.jnt_bodyid[j]) in root_ancestors for j in joint_ids),'gripper chain does not follow bound arm joints')
    require(gripper_root_body_id in ancestors(int(model.site_bodyid[site_id]))
            and all(gripper_root_body_id in ancestors(int(model.geom_bodyid[g])) for group in groups for g in group),
            'pad/site outside bound gripper chain')
    target=np.asarray(target_qpos,dtype=float)
    require(target.shape==source_data.qpos.shape and np.isfinite(target).all(),'invalid attached path target')
    other=[i for i in range(model.nq) if i not in qids]
    require(np.array_equal(target[other],source_data.qpos[other]),'attached sweep cannot teleport nonrobot scene coordinates')
    contacts=[False,False]
    for i in range(data.ncon):
        contact=data.contact[i];pair={int(contact.geom1),int(contact.geom2)}
        if not math.isfinite(float(contact.dist)) or contact.dist>0:continue
        for index,group in enumerate(groups):
            if pair.intersection(group) and pair.intersection(native_object):contacts[index]=True
    if not all(contacts):return dict(status='unknown',reason='bilateral_gripper_contact_missing',samples_checked=0)
    rotation=data.site_xmat[site_id].reshape(3,3).copy()
    relative_position=rotation.T@(data.xpos[body]-data.site_xpos[site_id])
    relative_rotation=rotation.T@data.xmat[body].reshape(3,3)
    first=np.array(source_data.qpos[qids]);last=target[qids]
    # Before projecting the payload, only the achieved hand frame is consumed.
    # Its kinematics are identical to the first stage of mj_forward; collision,
    # dynamics and sensors would be discarded by the full postprojection call.
    # Keep the complete original call sequence for native callbacks or plugins,
    # whose side effects may depend on those intermediate configurations.
    callbacks=[getattr(mujoco,'get_mjcb_'+name,None) for name in
               ('act_bias','act_dyn','act_gain','contactfilter','control','passive','sensor','time')]
    frame_forward=(mujoco.mj_kinematics if getattr(model,'nplugin',1)==0
                   and all(callable(getter) and getter() is None for getter in callbacks)
                   else mujoco.mj_forward)
    count=max(1,math.ceil(float(np.max(np.abs(last-first)))/parameters['sweep_joint_step']))
    while True:
        previous=None;refine=False
        for index in range(count+1):
            data.qpos[qids]=first+(last-first)*(index/count)
            if not ((data.qpos[qids]>=limits[:,0]-1e-10).all() and (data.qpos[qids]<=limits[:,1]+1e-10).all()):
                return dict(status='unknown',reason='candidate_attached_sweep_joint_limit',samples_checked=index+1)
            frame_forward(model,data)
            hand_rotation=data.site_xmat[site_id].reshape(3,3).copy()
            data.qpos[address:address+3]=data.site_xpos[site_id]+hand_rotation@relative_position
            quaternion=np.empty(4);mujoco.mju_mat2Quat(quaternion,(hand_rotation@relative_rotation).reshape(9))
            data.qpos[address+3:address+7]=quaternion
            mujoco.mj_forward(model,data)
            if not _collision_free(data,parameters):
                return dict(status='unknown',reason='candidate_attached_sweep_collision',samples_checked=index+1,collision_evidence=collision_evidence(data,parameters))
            position=data.xpos[body].copy();hand=data.site_xpos[site_id].copy()
            if previous:
                _,angle=_rotation_error(hand_rotation,previous[2])
                if max(np.linalg.norm(position-previous[0]),np.linalg.norm(hand-previous[1]))>parameters['sweep_translation_step_m'] or angle>parameters['sweep_rotation_step_rad']:
                    refine=True;break
            previous=(position,hand,hand_rotation)
        if not refine:
            return dict(status='pass',reason='native_discrete_attached_sweep_witness',samples_checked=count+1,qpos=data.qpos.tolist(),
                        scope='kinematic_attached_collision_witness_not_dynamic_grasp_proof')
        count*=2


def joint_sweep_values(start,target_interval,limits,step):
    require(len(target_interval)==len(limits)==2 and all(type(x) in (int,float) and math.isfinite(x) for x in [start,step,*target_interval,*limits]),'finite scalar sweep parameters required')
    lo,hi=target_interval;a,b=limits
    require(step>0 and a<=start<=b and a<=lo<=hi<=b,'scalar sweep outside native limits')
    target=(lo+hi)/2;count=max(1,math.ceil(abs(target-start)/step))
    return [start+(target-start)*i/count for i in range(count+1)]


def _scalar_sweep_step(model,data,joint_id,parameters):
    step=parameters['sweep_translation_step_m'] if model.jnt_type[joint_id]==2 else parameters['sweep_rotation_step_rad']
    if model.jnt_type[joint_id]==3:
        import numpy as np
        body=int(model.jnt_bodyid[joint_id]);descendants={body}
        for child in range(body+1,model.nbody):
            if int(model.body_parentid[child]) in descendants:descendants.add(child)
        radius=max([float(np.linalg.norm(data.geom_xpos[g]-data.xanchor[joint_id]))+float(np.linalg.norm(model.geom_aabb[g][:3]))+float(np.linalg.norm(model.geom_aabb[g][3:])) for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants and (model.geom_contype[g] or model.geom_conaffinity[g])]+[0.])
        if radius>0:step=min(step,parameters['sweep_translation_step_m']/radius)
    return step


def check_joint_sweep(model,source_data,joint_id,target_interval,*,parameters,coupled_joint_values=None):
    """Sweep the actual mechanism and descendant geometry in a private MjData.

    This candidate witness does not prove no other robot posture/path exists;
    collision or finite sampling miss remains unknown. Invalid source target
    ranges are a deterministic binding error before any search.
    """
    import mujoco
    _parameters(parameters)
    require(type(joint_id) is int and 0<=joint_id<model.njnt and model.jnt_type[joint_id] in (2,3) and model.jnt_limited[joint_id],'named limited scalar mechanism required')
    data=clone_native_data(model,source_data)
    adr=int(model.jnt_qposadr[joint_id]);step=_scalar_sweep_step(model,data,joint_id,parameters)
    if coupled_joint_values is not None:
        require(callable(coupled_joint_values),'source passive joint projection required')
        start=float(data.qpos[adr]);end=sum(target_interval)/2
        first=coupled_joint_values(start);last=coupled_joint_values(end)
        require(set(first)==set(last),'passive source joint set changed')
        for joint in first:
            require(type(joint) is int and 0<=joint<model.njnt and model.jnt_type[joint] in (2,3) and model.jnt_limited[joint],'named source passive scalar joint required')
            if end!=start:
                slope=abs((last[joint]-first[joint])/(end-start))
                if slope>0:step=min(step,_scalar_sweep_step(model,data,joint,parameters)/slope)
    values=joint_sweep_values(float(data.qpos[adr]),target_interval,list(map(float,model.jnt_range[joint_id])),step)
    for i,value in enumerate(values):
        data.qpos[adr]=value
        if coupled_joint_values is not None:
            for joint,coordinate in coupled_joint_values(value).items():
                require(math.isfinite(coordinate) and model.jnt_range[joint][0]<=coordinate<=model.jnt_range[joint][1],'source passive joint projection outside native limits')
                data.qpos[int(model.jnt_qposadr[joint])]=coordinate
        mujoco.mj_forward(model,data)
        if not _collision_free(data,parameters):return dict(status='unknown',reason='candidate_mechanism_sweep_collision',samples_checked=i+1,collision_evidence=collision_evidence(data,parameters))
    return dict(status='pass',reason='native_entire_mechanism_discrete_sweep',samples_checked=len(values),joint_id=joint_id,start_value=values[0],target_value=values[-1])


def check_free_body_sweep(model,source_data,joint_id,target_pose,*,parameters):
    """Private candidate rigid-object transport, not a dynamic grasp claim.

    All contacts include the transported actual collision mesh and surrounding
    scene. The object path is necessary local evidence only; its candidate
    attachment/pose source is retained by the caller.
    """
    import mujoco
    import numpy as np
    _parameters(parameters)
    require(type(joint_id) is int and 0<=joint_id<model.njnt and model.jnt_type[joint_id]==0,'transport requires actual free-joint binding')
    target=np.asarray(target_pose,dtype=float);require(target.shape==(7,) and np.isfinite(target).all() and abs(np.linalg.norm(target[3:])-1)<1e-6,'finite normalized target object pose required')
    data=clone_native_data(model,source_data);adr=int(model.jnt_qposadr[joint_id]);start=data.qpos[adr:adr+7].copy()
    q0=start[3:];q1=target[3:].copy()
    if q0@q1<0:q1=-q1
    dot=float(np.clip(q0@q1,-1,1));angle=math.acos(dot)
    count=max(1,math.ceil(float(np.linalg.norm(target[:3]-start[:3]))/parameters['sweep_translation_step_m']),math.ceil(2*angle/parameters['sweep_rotation_step_rad']))
    for i in range(count+1):
        t=i/count;data.qpos[adr:adr+3]=start[:3]+t*(target[:3]-start[:3])
        q=(1-t)*q0+t*q1 if angle<1e-8 else (math.sin((1-t)*angle)*q0+math.sin(t*angle)*q1)/math.sin(angle)
        data.qpos[adr+3:adr+7]=q/np.linalg.norm(q);mujoco.mj_forward(model,data)
        if not _collision_free(data,parameters):return dict(status='unknown',reason='candidate_rigid_object_sweep_collision',samples_checked=i+1,collision_evidence=collision_evidence(data,parameters))
    return dict(status='pass',reason='native_candidate_rigid_object_collision_sweep',samples_checked=count+1,scope='kinematic_object_transport_not_dynamic_grasp')


def clone_native_data(model,source_data):
    """Copy the complete integration state using the locked MuJoCo 3.3 API.

    mj_copyData is not exposed by that Python binding. Integration state includes
    applied forces, control, activation, warmstart, mocap and equality state;
    copying only qpos would silently alter local stability/contact probes.
    """
    import mujoco
    import numpy as np
    spec=mujoco.mjtState.mjSTATE_INTEGRATION
    state=np.empty(mujoco.mj_stateSize(model,spec))
    mujoco.mj_getState(model,source_data,state,spec)
    clone=mujoco.MjData(model);mujoco.mj_setState(model,clone,state,spec);mujoco.mj_forward(model,clone)
    return clone
