"""Native geometry/state measurements. Thresholds come from frozen profiles.

These necessary checks do not replace settling tests, target semantics or a
family-specific Oracle. No profile is enabled or calibrated by this module.
"""
import math
from task_proposer.contracts import require


PHYSICS_CHECKS=('native_state_finite','mass_inertia_valid','joint_limits',
                'collision_geometry','penetration','target_workspace')


def static_cross_entity_contacts(model,data,target_body_ids):
    """Measure world-weld collisions omitted by MuJoCo's contact generator.

    Source entity roots define ownership; welded pieces inside one asset are
    never reinterpreted as inter-object collisions. Unbound arena geometry is
    compared only against a bound source entity, with original collision masks.
    """
    import mujoco
    import numpy as np
    roots=set(target_body_ids);owners=[]
    for body in range(model.nbody):
        current=body
        while current and current not in roots:current=int(model.body_parentid[current])
        owners.append(current if current in roots else None)
    geoms=[g for g in range(model.ngeom) if int(model.body_weldid[int(model.geom_bodyid[g])])==0 and (model.geom_contype[g] or model.geom_conaffinity[g])]
    bounds={}
    for g in geoms:
        if int(model.geom_type[g])==0:continue  # infinite plane
        rotation=data.geom_xmat[g].reshape(3,3)
        center=data.geom_xpos[g]+rotation@model.geom_aabb[g,:3]
        half=np.abs(rotation)@model.geom_aabb[g,3:]
        bounds[g]=(center-half,center+half)
    rows=[]
    for index,a in enumerate(geoms):
        for b in geoms[index+1:]:
            oa,ob=owners[int(model.geom_bodyid[a])],owners[int(model.geom_bodyid[b])]
            if oa==ob:continue
            if not ((int(model.geom_contype[a])&int(model.geom_conaffinity[b])) or (int(model.geom_contype[b])&int(model.geom_conaffinity[a]))):continue
            if a in bounds and b in bounds:
                la,ua=bounds[a];lb,ub=bounds[b]
                if np.any(ua<lb) or np.any(ub<la):continue
            distance=float(mujoco.mj_geomDistance(model,data,a,b,1.,None))
            require(math.isfinite(distance),'nonfinite static collision distance')
            if distance<0:rows.append(dict(geom_pair=[a,b],penetration_m=-distance,measurement='native_static_geom_distance'))
    return rows


def _scalar_weld_inertia_valid(model,data,weld,masses,inertia):
    """Original arithmetic for numerically exceptional batch reductions."""
    import numpy as np
    members=np.flatnonzero(model.body_weldid==weld);weights=masses[members];total=float(np.sum(weights))
    if weld==0 or not math.isfinite(total) or total<=0:return False
    positions=np.asarray(data.xipos[members]);rotations=np.asarray(data.ximat[members]).reshape(-1,3,3)
    if not (np.isfinite(positions).all() and np.isfinite(rotations).all()):return False
    positions=positions-positions[0];center=np.sum(weights[:,None]*positions,axis=0)/total
    offsets=positions-center;tensor=np.zeros((3,3))
    for index,body in enumerate(members):
        rotation=rotations[index];offset=offsets[index]
        tensor+=rotation@np.diag(inertia[body])@rotation.T
        tensor+=weights[index]*(float(offset@offset)*np.eye(3)-np.outer(offset,offset))
    if not np.isfinite(tensor).all():return False
    try:principal=np.linalg.eigvalsh((tensor+tensor.T)/2)
    except np.linalg.LinAlgError:return False
    return bool(np.isfinite(principal).all() and (principal>0).all())


def mass_inertia_valid(model,data):
    """Batch live weld inertia; never cache mutable model or inertial poses."""
    import numpy as np
    masses=np.asarray(model.body_mass);inertia=np.asarray(model.body_inertia)
    maximum=np.max(inertia,axis=1)
    if not (np.isfinite(masses).all() and np.isfinite(inertia).all() and (masses>=0).all()
            and (inertia>=0).all() and (maximum<=np.sum(inertia,axis=1)-maximum+1e-12).all()):return False
    welds=np.unique(model.body_weldid[model.jnt_bodyid])
    if not len(welds):return True
    if welds[0]==0:return False
    def scalar_all():return all(_scalar_weld_inertia_valid(model,data,weld,masses,inertia) for weld in welds)
    members=np.flatnonzero(np.isin(model.body_weldid,welds))
    labels=np.searchsorted(welds,model.body_weldid[members]);count=len(welds)
    weights=masses[members];member_counts=np.bincount(labels,minlength=count)
    # Extreme finite values can overflow one summation order but not another.
    # Keep the frozen arithmetic whenever any reduction approaches that scale.
    safe_sum_term=np.finfo(float).max/4/member_counts
    if np.any(weights>safe_sum_term[labels]):return scalar_all()
    totals=np.bincount(labels,weights=weights,minlength=count)
    if not (np.isfinite(totals).all() and (totals>0).all()):return scalar_all()
    positions=np.asarray(data.xipos[members]);rotations=np.asarray(data.ximat[members]).reshape(-1,3,3)
    if not (np.isfinite(positions).all() and np.isfinite(rotations).all()):return False
    first=np.full(count,len(members),dtype=int);np.minimum.at(first,labels,np.arange(len(members)))
    positions=positions-positions[first[labels]]
    weighted_positions=weights[:,None]*positions
    if not np.isfinite(weighted_positions).all() or np.any(np.abs(weighted_positions)>safe_sum_term[labels,None]):return scalar_all()
    centers=np.stack([np.bincount(labels,weights=weighted_positions[:,axis],minlength=count) for axis in range(3)],axis=1)/totals[:,None]
    offsets=positions-centers[labels]
    rotated=(rotations*inertia[members,None,:])@rotations.transpose(0,2,1)
    parallel=weights[:,None,None]*(np.einsum('ni,ni->n',offsets,offsets)[:,None,None]*np.eye(3)-offsets[:,:,None]*offsets[:,None,:])
    # Retain the original per-body rotated/parallel-axis addition order.
    terms=np.empty((2*len(members),3,3));terms[0::2]=rotated;terms[1::2]=parallel
    tensors=np.zeros((count,3,3));np.add.at(tensors,np.repeat(labels,2),terms)
    if not np.isfinite(tensors).all():return scalar_all()
    try:principal=np.linalg.eigvalsh((tensors+tensors.transpose(0,2,1))/2)
    except np.linalg.LinAlgError:return scalar_all()
    if not np.isfinite(principal).all():return scalar_all()
    # Batch COM summation can round differently at a singular boundary. Only
    # those groups use the frozen scalar arithmetic to retain its exact verdict.
    boundary=principal[:,0]<=64*member_counts*np.finfo(float).eps*np.max(np.abs(tensors),axis=(1,2))
    if not (principal[~boundary]>0).all():return False
    return all(_scalar_weld_inertia_valid(model,data,welds[group],masses,inertia) for group in np.flatnonzero(boundary))



def measure_native(model,data,target_body_ids):
    import numpy as np
    require(target_body_ids and len(set(target_body_ids))==len(target_body_ids),'nonempty distinct target body bindings required')
    require(all(type(i) is int and 0<i<model.nbody for i in target_body_ids),'invalid native body binding')
    finite=all(np.isfinite(x).all() for x in (data.qpos,data.qvel,data.qacc,data.xpos,data.xquat))
    valid_inertia=mass_inertia_valid(model,data)
    violations={'revolute':0.0,'prismatic':0.0}
    for j in range(model.njnt):
        if not model.jnt_limited[j] or model.jnt_type[j] not in (2,3):continue
        q=float(data.qpos[model.jnt_qposadr[j]]);lo,hi=model.jnt_range[j]
        kind='prismatic' if model.jnt_type[j]==2 else 'revolute'
        violations[kind]=max(violations[kind],float(max(lo-q,q-hi,0)))
    target_collision=[]
    for body in target_body_ids:
        descendants={body}
        for child in range(body+1,model.nbody):
            if int(model.body_parentid[child]) in descendants:descendants.add(child)
        geoms=[g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants]
        target_collision.append(any(model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0 for g in geoms))
    contacts=[]
    for index in range(data.ncon):
        c=data.contact[index];a,b=sorted((int(c.geom1),int(c.geom2)))
        distance=float(c.dist)
        if not math.isfinite(distance):finite=False;continue
        contacts.append(dict(geom_pair=[a,b],penetration_m=max(0.,-distance)))
    contacts.extend(static_cross_entity_contacts(model,data,target_body_ids))
    positions=[]
    for body in target_body_ids:
        vector=[float(x) for x in data.xpos[body]]
        positions.append(vector if all(math.isfinite(x) for x in vector) else None)
    return dict(finite=finite,mass_inertia_valid=valid_inertia,
        max_revolute_violation_rad=violations['revolute'],max_prismatic_violation_m=violations['prismatic'],
        target_collision_present=all(target_collision),contacts=contacts,target_positions_m=positions)


def judge_native(measurements,profile):
    """Assess an independent environment copy, using explicit calibrated limits.

    Profiles can list numeric geom-pair overrides only after native binding and
    calibration. An unspecified contact gets the strict default depth bound.
    Full profile/hash/calibration validation belongs to the verifier runner.
    """
    p=profile;m=measurements
    required=('max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m')
    require(all(k in p and type(p[k]) in (int,float) and math.isfinite(p[k]) and p[k]>=0 for k in required),
            'finite explicit physical thresholds required')
    lo,hi=p['workspace_bounds_m']
    require(len(lo)==len(hi)==3 and all(math.isfinite(a) and math.isfinite(b) and a<=b for a,b in zip(lo,hi)),
            'invalid physical workspace profile')
    override=p.get('allowed_contact_depth_m',{})
    require(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in override.values()),'invalid contact calibration')
    excess=max([c['penetration_m']-override.get(':'.join(map(str,c['geom_pair'])),p['max_penetration_m']) for c in m['contacts']]+[0.])
    limits=m['max_revolute_violation_rad']<=p['max_revolute_violation_rad'] and m['max_prismatic_violation_m']<=p['max_prismatic_violation_m']
    workspace=all(v is not None and all(a<=x<=b for x,a,b in zip(v,lo,hi)) for v in m['target_positions_m'])
    values=dict(native_state_finite=m['finite'],mass_inertia_valid=m['mass_inertia_valid'],
                joint_limits=limits,collision_geometry=m['target_collision_present'],penetration=excess<=0,target_workspace=workspace)
    return [dict(check_id=name,status='pass' if values[name] else 'fail',required=True,
                 profile_ref=p['profile_ref'],measurements=[],evidence_refs=[],
                 reason='native_necessary_condition_satisfied' if values[name] else 'native_physical_contradiction') for name in PHYSICS_CHECKS]


def judge_stability_samples(samples,limits):
    """Check every measured local state, not just the final settled frame."""
    fields=('displacement_m','rotation_rad','linear_speed_m_s','angular_speed_rad_s')
    require(samples,'nonempty actual short-stability samples required')
    require(all(type(limits.get('max_'+name)) in (int,float) and math.isfinite(limits['max_'+name]) and limits['max_'+name]>=0 for name in fields),'explicit calibrated stability limits required')
    for sample in samples:
        require(all(type(sample.get(name)) in (int,float) and math.isfinite(sample[name]) and sample[name]>=0 for name in fields),'finite native stability sample required')
    if 'settled_window_s' not in limits:return all(sample[name]<=limits['max_'+name] for sample in samples for name in fields)
    duration=limits['duration_s'];window=limits['settled_window_s']
    require(0<window<=duration and all(type(s.get('elapsed_s')) in (int,float) and math.isfinite(s['elapsed_s']) and 0<=s['elapsed_s'] for s in samples),'actual elapsed time for settling window required')
    tail=[s for s in samples if s['elapsed_s']>=duration-window]
    require(tail,'measured final settling window missing')
    pose_safe=all(s[name]<=limits['max_'+name] for s in samples for name in fields[:2])
    velocity_safe=all(s[name]<=limits['max_'+name] for s in tail for name in fields[2:])
    # Explicit initial-hold-only exception: small bounded poses can have contact
    # solver velocity spikes. Never apply this implicitly to release witnesses.
    jitter=limits.get('bounded_pose_jitter')
    if jitter is None:return pose_safe and velocity_safe
    require(all(type(jitter.get(name)) in (int,float) and math.isfinite(jitter[name]) and 0<=jitter[name]<=limits['max_'+name] for name in fields[:2]),'bounded jitter limits must fit the existing pose safety envelope')
    bounded=all(s[name]<=jitter[name] for s in samples for name in fields[:2])
    return pose_safe and (velocity_safe or bounded)
