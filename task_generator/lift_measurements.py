"""Pure measurements/calibration candidates. No simulator, qualification or writes."""
import math
from task_proposer.contracts import require

SPEC_CAPS=dict(translation_drift_m=.01,rotation_drift_rad=math.radians(5),tail_linear_speed_m_s=.02,tail_angular_speed_rad_s=.2,support_gap_m=.005)


def finite(value):return type(value) in (int,float) and math.isfinite(value)


def geometry_floor(feature_m):
    require(finite(feature_m) and feature_m>0,'actual positive native feature required')
    return max(1e-5,1e-4*feature_m)


def fit_length_limit(observations,*,feature_m,cap_m):
    require(observations and all(finite(v) and v>=0 for v in observations),'finite nonnegative actual measurements required')
    require(finite(cap_m) and cap_m>=0,'explicit physical cap required')
    floor=geometry_floor(feature_m);maximum=max(observations);value=max(floor,maximum+floor)
    require(value<=cap_m,'observed maximum plus numerical floor exceeds physical cap; do not clip or relax')
    return dict(value=value,observed_max_m=maximum,numerical_floor_m=floor,cap_m=cap_m,method='max(spec_geometry_floor,actual_max_plus_spec_geometry_floor)')


def fit_physics_evaluation(samples):
    require(samples,'actual calibration samples required')
    require(len({s['model_fields_sha256'] for s in samples})==1,'different native model layouts require separate evaluation profiles')
    profiles=[s['cap_profile'] for s in samples];first=profiles[0]
    require(all(p['profile_ref']==first['profile_ref'] and p['workspace_bounds_m']==first['workspace_bounds_m'] and p['max_revolute_violation_rad']==first['max_revolute_violation_rad'] and p['max_prismatic_violation_m']==first['max_prismatic_violation_m'] for p in profiles),'calibration physical-cap bindings changed')
    feature=min(s['feature_m'] for s in samples);floor=geometry_floor(feature)
    default=min(p['max_penetration_m'] for p in profiles)
    require(floor<=default,'geometry numerical floor exceeds default penetration cap')
    pairs=sorted({pair for s in samples for pair in s['pair_max_depth_m']})
    fitted={}
    for pair in pairs:
        cap=min(p.get('allowed_contact_depth_m',{}).get(pair,p['max_penetration_m']) for p in profiles)
        fitted[pair]=fit_length_limit([s['pair_max_depth_m'].get(pair,0.) for s in samples],feature_m=feature,cap_m=cap)
    physics=dict(profile_ref=first['profile_ref'],max_penetration_m=floor,max_revolute_violation_rad=first['max_revolute_violation_rad'],max_prismatic_violation_m=first['max_prismatic_violation_m'],workspace_bounds_m=first['workspace_bounds_m'],allowed_contact_depth_m={pair:values['value'] for pair,values in fitted.items()})
    return physics,dict(schema_version='lift_threshold_candidates_v1',enabled=False,qualified=False,status='candidates_pending_fault_controls',model_fields_sha256=samples[0]['model_fields_sha256'],feature_m=feature,numerical_floor_m=floor,pair_candidates=fitted,joint_limits_source='existing_frozen_boundcaps_not_relaxed',stability_caps=dict(SPEC_CAPS),scope='measured_candidates_not_environment_qualification')


def quat(q):
    require(len(q)==4 and all(finite(v) for v in q),'finite actual quaternion required')
    norm=math.sqrt(sum(v*v for v in q));require(norm>0 and math.isclose(norm,1.,rel_tol=1e-6,abs_tol=1e-6),'native unit quaternion required')
    return [v/norm for v in q]


def rotation_drift(rows,qpos_indices):
    if qpos_indices is None:return None
    require(len(qpos_indices)==7 and len(set(qpos_indices))==7 and all(type(i) is int and i>=0 for i in qpos_indices),'actual seven-qpos native address binding required')
    require(rows,'actual pose rows required')
    values=[]
    for row in rows:
        require(max(qpos_indices)<len(row['qpos']),'native quaternion address outside measured state')
        values.append(quat([row['qpos'][i] for i in qpos_indices[3:]]))
    first=values[0]
    return max(2*math.acos(min(1.,abs(sum(a*b for a,b in zip(first,value))))) for value in values)


def rotate(q,point):
    w,x,y,z=quat(q);a,b,c=point
    return [(1-2*(y*y+z*z))*a+2*(x*y-w*z)*b+2*(x*z+w*y)*c,2*(x*y+w*z)*a+(1-2*(x*x+z*z))*b+2*(y*z-w*x)*c,2*(x*z-w*y)*a+2*(y*z+w*x)*b+(1-2*(x*x+y*y))*c]


def norm(values):return math.hypot(*values)


def subtract(a,b):return [x-y for x,y in zip(a,b)]


def dot(a,b):return sum(x*y for x,y in zip(a,b))


def object_world_corners(row,supplement):
    target=supplement['target'];ids=target['qpos_indices'];pose=[row['qpos'][i] for i in ids]
    return [[position+offset for position,offset in zip(pose[:3],rotate(pose[3:],corner))] for geom in target['collision_geometry'] for corner in geom['corners_local_m']]


def summarize_initial_hold(dynamic,supplement=None):
    rows=dynamic['rows'];initial=rows[0];hold=[r for r in rows if r['phase']=='initial_hold']
    require(hold,'independent reset initial_hold observations required')
    summary=dynamic['initial_hold_observations'];tail=[rows[i] for i in summary['tail_row_indices']]
    result=dict(translation_drift_m=max(norm(subtract(row['object_position'],initial['object_position'])) for row in hold),rotation_drift_rad=rotation_drift([initial,*hold],None if supplement is None else supplement['target']['qpos_indices']),tail_linear_speed_m_s=max(norm(r['target_freebody_velocity']['linear_qvel_m_s']) for r in tail),tail_angular_speed_rad_s=max(norm(r['target_freebody_velocity']['angular_qvel_rad_s']) for r in tail),duration_s=hold[-1]['time']-initial['time'],tail_span_s=tail[-1]['time']-tail[0]['time'])
    return result


def pair_depths(dynamic):
    result={}
    for row in dynamic['rows']:
        for contact in row['physics']['contacts']:
            pair=contact['geom_pair'];depth=contact['penetration_m']
            require(len(pair)==2 and all(type(i) is int and i>=0 for i in pair) and pair[0]<pair[1] and finite(depth) and depth>=0,'actual finite native contact depth required')
            key=':'.join(map(str,pair));result[key]=max(result.get(key,0.),depth)
    return result


def native_feature(supplement):
    points=[point for geom in supplement['target']['collision_geometry'] for point in geom['corners_local_m']]
    require(points and all(len(point)==3 and all(finite(v) for v in point) for point in points),'actual native collision corners required')
    return min(max(point[i] for point in points)-min(point[i] for point in points) for i in range(3))


def recompute_caps(base,supplement):
    feature=native_feature(supplement);ng=len(supplement['native_binding_arrays']['geom_bodyid'])
    robot=set(supplement['robot']['geom_ids']);target={g['geom_id'] for g in supplement['target']['collision_geometry']}
    result=dict(base);robot_cap=result.pop('robot_scene_cap_m');overrides=dict(base.get('allowed_contact_depth_m',{}))
    for i in range(ng):
        for j in range(i+1,ng):
            if i in robot or j in robot:overrides.setdefault(f'{i}:{j}',robot_cap)
            elif i in target or j in target:overrides.setdefault(f'{i}:{j}',min(.003,.05*feature))
    result.update(allowed_contact_depth_m=overrides,target_feature_m=feature,target_nonrobot_pair_cap_m=min(.003,.05*feature))
    return result


def quat_product(a,b):
    w,x,y,z=a;s,t,u,v=b
    return [w*s-x*t-y*u-z*v,w*t+x*s+y*v-z*u,w*u-x*v+y*s+z*t,w*v+x*u-y*t+z*s]


def native_geom_pose(fields,arrays,geom_id,*,ancestor=0):
    """Compose actual model parameters through fixed bodies only."""
    body=arrays['geom_bodyid'][geom_id];position=list(fields['geom_pos'][geom_id]);orientation=list(fields['geom_quat'][geom_id]);visited=set()
    while body!=ancestor:
        require(body and body not in visited and body not in arrays['jnt_bodyid'],'native fixed geometry ancestry is missing or articulated')
        visited.add(body)
        position=[a+b for a,b in zip(fields['body_pos'][body],rotate(fields['body_quat'][body],position))]
        orientation=quat_product(fields['body_quat'][body],orientation);body=arrays['body_parentid'][body]
    rotation=[[rotate(orientation,[1. if i==j else 0. for i in range(3)])[axis] for j in range(3)] for axis in range(3)]
    return position,rotation,orientation
