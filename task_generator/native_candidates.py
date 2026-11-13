"""Finite geometric candidates from source parts and the actual native model.

This is shared search input, not an affordance certificate or an expert policy.
No object/target count is capped, and an empty finite pool does not prove that
an asset/family is unsupported. Native geometry/contact/reach checks still own
all admission evidence.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import itertools
import math
from task_proposer.contracts import require


def _dot(a,b):return sum(x*y for x,y in zip(a,b))
def _cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def _matmul(a,b):return [[sum(a[i][k]*b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def _mv(a,v):return [_dot(row,v) for row in a]


def box_pose_candidates(box,*,max_jaw_width_m,pad_offset_eef_m,eef_from_contact,approach_distance_m):
    require(all(type(v) in (float,int) and math.isfinite(v) for v in [max_jaw_width_m,approach_distance_m,*pad_offset_eef_m,*box['center_m'],*box['half_size_m']]),'finite native candidate geometry required')
    require(max_jaw_width_m>0 and approach_distance_m>0 and all(v>0 for v in box['half_size_m']),'positive native candidate dimensions required')
    # Reuse the strict proper-rotation check, including handedness.
    from task_generator.geometry import transform_bounds
    transform_bounds([0,0,0],[0,0,0],box['rotation'],[0,0,0]);transform_bounds([0,0,0],[0,0,0],eef_from_contact,[0,0,0])
    axes=[[box['rotation'][i][j] for i in range(3)] for j in range(3)];result=[]
    for jaw_index in range(3):
        width=2*box['half_size_m'][jaw_index]
        if width>max_jaw_width_m:continue
        for approach_index in range(3):
            if approach_index==jaw_index:continue
            for jaw_sign,approach_sign in itertools.product((-1,1),repeat=2):
                jaw=[jaw_sign*v for v in axes[jaw_index]];approach=[approach_sign*v for v in axes[approach_index]];other=_cross(approach,jaw)
                contact=[[jaw[i],other[i],approach[i]] for i in range(3)]
                rotation=_matmul(contact,eef_from_contact);offset=_mv(rotation,pad_offset_eef_m)
                position=[c-o for c,o in zip(box['center_m'],offset)]
                result.append(dict(candidate_id=box['native_geom']+':'+str(jaw_index)+':'+str(approach_index)+':'+str(jaw_sign)+':'+str(approach_sign),
                    source_geom=box['native_geom'],object_width_m=width,contact_span_m=2*min(box['half_size_m'][i] for i in range(3) if i!=jaw_index),
                    pose=dict(frame='world',position_m=position,rotation=rotation),
                    approach_pose=dict(frame='world',position_m=[x-approach_distance_m*a for x,a in zip(position,approach)],rotation=rotation),
                    scope='finite_native_geometry_candidate_not_grasp_proof'))
    return result


def native_grasp_candidates(context,entity,*,geom_ids=None):
    """Sample actual OBB frames; prefer explicit source grasp-region parts."""
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    model=context.model;data=context.data;body=context.bindings[entity]['body_id'];physical=set(native_physical_geoms(model,body))
    annotated=[p['native_id'] for p in context.semantic_parts.get(entity,{}).values() if p['kind']=='grasp_region' and p['native_kind']=='geom']
    require(not annotated or set(annotated)<=physical,'source grasp part is not actual subject collision geometry')
    geoms=annotated or sorted(physical)
    if geom_ids is not None:
        require(set(geom_ids)<=physical,'candidate geometry outside actual subject');geoms=[g for g in geoms if g in set(geom_ids)]
    parameters=measure_gripper_geometry(context);result=[];boxes=[]
    for geom in geoms:
        local=[float(v) for v in model.geom_aabb[geom]];rotation=[[float(data.geom_xmat[geom][3*i+j]) for j in range(3)] for i in range(3)]
        center=[float(data.geom_xpos[geom][i])+sum(rotation[i][j]*local[j] for j in range(3)) for i in range(3)]
        if not all(v>0 for v in local[3:]):continue
        box=dict(center_m=center,half_size_m=local[3:],rotation=rotation,native_geom=context.entry.sim.model.geom_id2name(geom))
        boxes.append(box)
        result.extend(box_pose_candidates(box,**{key:parameters[key] for key in ('max_jaw_width_m','pad_offset_eef_m','eef_from_contact','approach_distance_m')}))
    from task_generator.native_grasp_sampling import supplemental_grasp_candidates
    compound,interior=supplemental_grasp_candidates(context,entity,boxes,parameters)
    result=(result+compound if annotated else compound+result)+interior
    return dict(entity=entity,candidates=result,source_grasp_region=bool(annotated),
                source_scope='source_named_grasp_region' if annotated else 'actual_collision_surface_search_not_inferred_affordance',
                qualified=False)


def measure_gripper_geometry(context):
    """Measure the fixed native gripper's opening and contact frame once.

    This reads original model joints/sites/pad groups and searches their actual
    endpoint configurations in independent MjData. It does not run a controller
    or assume an object-specific grasp policy.
    """
    import mujoco
    import numpy as np
    from task_generator.kinematics import clone_native_data
    model=context.model;source=context.data;gripper=context.entry.robots[0].gripper;wrapper=context.entry.sim.model
    site_name=gripper.important_sites['grip_site'];site=int(wrapper.site_name2id(site_name))
    names=[list(gripper.important_geoms[key]) for key in ('left_fingerpad','right_fingerpad')]
    groups=[[int(wrapper.geom_name2id(n)) for n in group] for group in names]
    joints=[int(wrapper.joint_name2id(n)) for n in gripper.joints]
    require(len(joints)==2 and all(model.jnt_limited[j] and model.jnt_type[j] in (2,3) for j in joints),'source fixed two-finger scalar gripper required')
    require(all(groups),'actual source fingerpad geometry required')
    best=None;least=None
    for endpoints in itertools.product((0,1),repeat=len(joints)):
        data=clone_native_data(model,source)
        for joint,end in zip(joints,endpoints):data.qpos[model.jnt_qposadr[joint]]=model.jnt_range[joint][end]
        mujoco.mj_forward(model,data)
        centers=[np.mean([data.geom_xpos[g] for g in group],axis=0) for group in groups]
        delta=centers[1]-centers[0];norm=float(np.linalg.norm(delta))
        if norm<1e-9:continue
        jaw=delta/norm
        def interval(group):
            intervals=[]
            for g in group:
                bound=np.asarray(model.geom_aabb[g]);rotation=np.asarray(data.geom_xmat[g]).reshape(3,3)
                center=data.geom_xpos[g]+rotation@bound[:3];half=float(np.abs(jaw@rotation)@bound[3:])
                value=float(jaw@center);intervals.append((value-half,value+half))
            return min(v[0] for v in intervals),max(v[1] for v in intervals)
        a=interval(groups[0]);b=interval(groups[1]);gap=b[0]-a[1]
        if best is None or gap>best[0]:best=(gap,data,centers,jaw)
        if least is None or gap<least[0]:least=(gap,data)
    require(best is not None and best[0]>0,'native gripper has no measured opening')
    gap,data,centers,jaw=best;rotation=np.asarray(data.site_xmat[site]).reshape(3,3);midpoint=(centers[0]+centers[1])/2
    offset=rotation.T@(midpoint-data.site_xpos[site]);local_jaw=rotation.T@jaw
    base=int(wrapper.body_name2id(gripper.root_body));approach=rotation.T@(midpoint-data.xpos[base]);approach-=local_jaw*float(local_jaw@approach)
    require(float(np.linalg.norm(approach))>1e-9,'source gripper approach frame unresolved')
    approach/=np.linalg.norm(approach);other=np.cross(approach,local_jaw);frame=np.column_stack((local_jaw,other,approach))
    approach_distance=max(float(np.linalg.norm(midpoint-data.xpos[base])),max(float(np.max(model.geom_aabb[g][3:]))*2 for group in groups for g in group))
    return dict(max_jaw_width_m=float(gap),pad_offset_eef_m=offset.tolist(),eef_from_contact=frame.T.tolist(),approach_distance_m=approach_distance,
                site_name=site_name,gripper_joint_names=list(gripper.joints),pad_geom_groups=names,
                open_joint_values={name:[float(data.qpos[model.jnt_qposadr[j]])] for name,j in zip(gripper.joints,joints)},
                closed_joint_values={name:[float(least[1].qpos[model.jnt_qposadr[j]])] for name,j in zip(gripper.joints,joints)},
                scope='measured_native_gripper_geometry_not_object_grasp_proof')


def measure_pose_groups(groups,measure):
    """Find one joint IK/path witness per necessary pose, preserving misses.

    A group is either a legacy single pose or explicit alternative candidates.
    IK and path must pass for the SAME alternative; separate successful poses
    may not be combined into a fabricated common witness.
    """
    require(isinstance(groups,list) and groups,'necessary pose groups required')
    result=[]
    for group in groups:
        candidates=group.get('candidates',[group]);require(isinstance(candidates,list) and candidates,'nonempty necessary pose alternatives required')
        attempts=[];selected=None
        for index,pose in enumerate(candidates):
            witness,path=measure(pose);attempts.append(dict(pose=pose,witness=witness,path=path))
            if witness['status']=='pass' and path['status']=='pass':selected=index;break
        row=dict(status='pass' if selected is not None else 'unknown',selected_index=selected,attempts=attempts)
        if selected is not None:row.update(attempts[selected])
        result.append(row)
    return result


def align_frame_candidates(*,body_position,body_rotation,source_position,source_rotation,target_position,target_rotation,axial_offsets,rolls_rad,axis_signs=(1,)):
    """Rigidly align actual functional frames, independent of global axes.

    Used by aperture/shaft and other source-frame operations. Positions are
    measured world coordinates. Offsets/rolls are finite search samples, not
    calibrated domain limits or proof of physical passage/contact.
    """
    from task_generator.geometry import transform_bounds
    transpose=lambda m:[list(row) for row in zip(*m)]
    for rotation in (body_rotation,source_rotation,target_rotation):transform_bounds([0,0,0],[0,0,0],rotation,[0,0,0])
    require(all(len(v)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in v) for v in (body_position,source_position,target_position)),'finite source/target frames required')
    require(axial_offsets and rolls_rad and all(type(x) in (int,float) and math.isfinite(x) for x in [*axial_offsets,*rolls_rad]),'finite nonempty frame samples required')
    local_position=_mv(transpose(body_rotation),[a-b for a,b in zip(source_position,body_position)])
    local_rotation=_matmul(transpose(body_rotation),source_rotation);result=[]
    require(axis_signs and all(sign in (-1,1) for sign in axis_signs),'functional axis signs must be explicit unit directions')
    for sign,offset,roll in itertools.product(axis_signs,axial_offsets,rolls_rad):
        c=math.cos(roll);s=math.sin(roll);spin=[[c,-s,0],[s,c,0],[0,0,1]]
        oriented=_matmul(target_rotation,[[1,0,0],[0,sign,0],[0,0,sign]])
        desired=_matmul(oriented,spin);rotation=_matmul(desired,transpose(local_rotation))
        origin=[target_position[i]+target_rotation[i][2]*offset for i in range(3)];displacement=_mv(rotation,local_position)
        result.append(dict(frame='world',position_m=[a-b for a,b in zip(origin,displacement)],rotation=rotation,
                           axial_offset_m=offset,roll_rad=roll,axis_sign=sign,scope='source_frame_alignment_candidate_not_goal_proof'))
    return result


def axial_support_offset(body_position,axis,plane_position,plane_normal,body_lower_projection):
    """Intersect an aligned body's actual lowest support plane along its axis."""
    dot=sum(a*b for a,b in zip(axis,plane_normal))
    if abs(dot)<=1e-12:return None
    return (sum(n*(p-b) for n,p,b in zip(plane_normal,plane_position,body_position))-body_lower_projection)/dot


def native_target_candidates(context,condition,functional):
    """Construct finite source-frame target states, without executing a policy.

    Native goal/physics/stability checks must measure these constructions. No
    candidate pool size, axis direction or primitive shape becomes a product
    restriction; missing functional data is an implementation/data fault.
    """
    import mujoco
    import numpy as np
    from task_generator.kinematics import clone_native_data
    from runtime_plugins.tg_generated_env.parts import collision_bounds_in_frame
    from task_generator.oracle_checks import MissingChecker
    records=functional['records'];subject=condition['subject'].split('.')[0];binding=context.bindings[subject]
    profile=condition_profile(context.profiles,condition);predicate=condition['predicate'];model=context.model;source=context.data
    if predicate=='joint_in_state':
        from runtime_plugins.tg_generated_env.articulated import articulation_joint_values,verify_native_couplings
        name=profile['joint_ref'];joint=int(context.entry.sim.model.joint_name2id(name));lo,hi=profile['target_interval']
        require(joint in binding['joint_ids'] and model.jnt_type[joint] in (2,3),'actual source scalar mechanism binding required')
        lookup=context.entry.sim.model.joint_name2id;verify_native_couplings(model,lookup,profile)
        refs={n:float(model.qpos0[int(model.jnt_qposadr[int(lookup(n))])]) for row in profile.get('source_joint_couplings',[]) for n in (row['joint1'],row['joint2'])}
        return [dict(joint_values=articulation_joint_values(profile,value,reference_values=refs),scope='source_joint_interval_candidate_not_actuation_proof') for value in dict.fromkeys(((lo+hi)/2,lo,hi))]
    free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0]
    if len(free)!=1:raise MissingChecker('source subject target construction requires a bound free body: '+subject)
    joint=free[0];name=context.entry.sim.model.joint_id2name(joint);address=int(model.jnt_qposadr[joint]);body=binding['body_id']
    initial_position=source.xpos[body].tolist();initial_rotation=np.asarray(source.xmat[body]).reshape(3,3)
    identity=np.eye(3);result=[]
    def add(position,rotation,**metadata):
        quaternion=np.empty(4);mujoco.mju_mat2Quat(quaternion,np.asarray(rotation).reshape(9))
        result.append(dict(joint_values={name:[*map(float,position),*map(float,quaternion)]},pose=dict(position_m=list(map(float,position)),rotation=np.asarray(rotation).tolist(),frame='world'),scope='source_functional_target_candidate_not_goal_proof',**metadata))
    def oriented_bounds(rotation,frame):
        data=clone_native_data(model,source);quaternion=np.empty(4);mujoco.mju_mat2Quat(quaternion,np.asarray(rotation).reshape(9))
        data.qpos[address:address+3]=0;data.qpos[address+3:address+7]=quaternion;mujoco.mj_forward(model,data)
        bounds=collision_bounds_in_frame(model,data,body,origin=np.zeros(3),rotation=np.asarray(frame))
        com=np.asarray(frame).T@data.subtree_com[body]
        return np.asarray(bounds['lower_m']),np.asarray(bounds['upper_m']),com
    # 24 proper frames; used as a finite orientation pool, never a completeness
    # claim. Shape-specific source frames below avoid axis-aligned substitutes.
    frames=[np.asarray(c['pose']['rotation']) for c in box_pose_candidates(dict(center_m=[0,0,0],half_size_m=[1,1,1],rotation=identity.tolist(),native_geom='orientation'),max_jaw_width_m=3,pad_offset_eef_m=[0,0,0],eef_from_contact=identity.tolist(),approach_distance_m=1)]
    if predicate=='lifted_held':
        lower,_,_=oriented_bounds(initial_rotation,identity)
        position=list(initial_position);position[2]=profile['support_height_m']+profile['lift_clearance_m']-float(lower[2])
        add(position,initial_rotation);return result
    if predicate=='pushed_to_region':
        target=(np.asarray(profile['region_xy_lower_m'])+np.asarray(profile['region_xy_upper_m']))/2
        lower,upper,_=oriented_bounds(initial_rotation,identity);position=list(initial_position)
        position[:2]=(target-(lower[:2]+upper[:2])/2).tolist();add(position,initial_rotation);return result
    if predicate in ('inserted','threaded','hung'):
        bore=next((r for r in records if r['kind']=='bore'),None);shaft=next((r for r in records if r['kind']=='shaft'),None)
        if bore is None or shaft is None:raise MissingChecker('source bore/shaft functional records missing')
        moving,fixed=(bore,shaft) if bore['entity']==subject else (shaft,bore)
        require(moving['entity']==subject and fixed['entity']!=subject,'aperture source roles mismatch')
        half=float(shaft['dimensions']['half_length_m']);thickness=float(bore['dimensions']['half_thickness_m'])
        offsets=sorted(set((0.,-max(0.,half-thickness),max(0.,half-thickness))))
        poses=align_frame_candidates(body_position=initial_position,body_rotation=initial_rotation.tolist(),source_position=moving['frame']['position_m'],source_rotation=moving['frame']['rotation'],target_position=fixed['frame']['position_m'],target_rotation=fixed['frame']['rotation'],axial_offsets=offsets,rolls_rad=[i*math.pi/2 for i in range(4)],axis_signs=(1,-1))
        # Add axis/surface intersections before the retained midpoint/endpoints.
        # Actual oriented collision bounds supply the touching offset; later
        # collision, goal and stability checks remain authoritative.
        from runtime_plugins.tg_generated_env.functional_geometry import collect_scene_support_patches
        patches=collect_scene_support_patches(context,exclude_entities=[subject]);supported=[];axis=np.asarray(fixed['frame']['rotation'])[:,2]
        zero_poses=align_frame_candidates(body_position=initial_position,body_rotation=initial_rotation.tolist(),source_position=moving['frame']['position_m'],source_rotation=moving['frame']['rotation'],target_position=fixed['frame']['position_m'],target_rotation=fixed['frame']['rotation'],axial_offsets=[0.],rolls_rad=[i*math.pi/2 for i in range(4)],axis_signs=(1,-1))
        for pose in zero_poses:
            for patch in patches:
                frame=np.asarray(patch['frame']['rotation']);origin=np.asarray(patch['frame']['position_m']);normal=frame[:,2]
                lower,upper,_=oriented_bounds(pose['rotation'],frame)
                offset=axial_support_offset(pose['position_m'],axis,origin,normal,float(lower[2]))
                if offset is None or not math.isfinite(offset):continue
                position=np.asarray(pose['position_m'])+axis*offset;local=frame.T@(position-origin);dimensions=patch['dimensions']
                half=dimensions.get('half_extents_m')
                if half is None and dimensions.get('shape')=='disk':half=[dimensions['radius_m']]*2
                if half is not None and any(local[i]+upper[i]<-half[i] or local[i]+lower[i]>half[i] for i in (0,1)):continue
                supported.append(dict(pose,position_m=position.tolist(),axial_offset_m=offset,source_support_patch=patch))
        poses=supported+poses
        for pose in poses:
            add(pose['position_m'],pose['rotation'],functional_kinds=['bore','shaft'],**({'source_support_patch':pose['source_support_patch']} if 'source_support_patch' in pose else {}))
            if predicate=='hung' and moving is bore:
                body_r=np.asarray(pose['rotation']);local_bore=initial_rotation.T@np.asarray(bore['frame']['rotation']);bore_r=body_r@local_bore
                shaft_r=np.asarray(shaft['frame']['rotation']);axis=shaft_r[:,2];gravity=np.asarray(model.opt.gravity);radial=gravity-axis*float(gravity@axis);norm=float(np.linalg.norm(radial))
                if norm<1e-12:continue
                down=radial/norm;direction=-(bore_r.T@down)[:2];dims=bore['dimensions'];section=shaft['dimensions']['cross_section']
                if dims['shape']=='source_polygon':planes=dims['halfplanes']
                elif dims['shape']=='rectangular':
                    x,y=dims['half_extents_m'];planes=[[1,0,x],[-1,0,x],[0,1,y],[0,-1,y]]
                else:planes=[[float(direction[0]),float(direction[1]),dims['radius_m']]]
                gaps=[]
                for plane in planes:
                    normal=np.asarray(plane[:2]);along=float(normal@direction)
                    if along<=1e-12:continue
                    world=bore_r[:,:2]@normal
                    support=section['radius_m'] if section['kind']=='circle' else sum(abs(float(world@shaft_r[:,i]))*section['half_extents_m'][i] for i in (0,1))
                    gaps.append((float(plane[2])-support)/along)
                if not gaps or min(gaps)<0:continue
                # Candidate contact offsets use actual inner planes and the
                # existing source pair-depth cap, never an enlarged bore.
                for contact_band in (0.,float(profile['max_pair_penetration_m'])/2):
                    position=np.asarray(pose['position_m'])+down*(min(gaps)+contact_band)
                    add(position,pose['rotation'],functional_kinds=['bore','shaft'],source_inner_plane_contact_candidate=True)
        return result
    needed='cavity' if predicate=='inside_released' else 'support' if predicate in ('on_released','stack_stable') else None
    if needed is None:raise MissingChecker('native target construction missing predicate: '+predicate)
    targets=[r for r in records if r['kind']==needed and r['entity']!=subject]
    if needed=='support':targets.sort(key=lambda record:-sum(-float(model.opt.gravity[i])*record['frame']['rotation'][i][2] for i in range(3)))
    if not targets:raise MissingChecker('source '+needed+' target record missing')
    for target in targets:
        rotation=np.asarray(target['frame']['rotation']);origin=np.asarray(target['frame']['position_m']);dimensions=target['dimensions']
        # Preserve the observed source pose as the first candidate. A lower
        # support can itself be a later target: rotating a symmetric body must
        # not accidentally turn its source-bound support face sideways. All
        # other orientations remain available; this only orders finite search.
        orientations=[initial_rotation,*[rotation@relative for relative in frames]]
        for orientation in orientations:
            lower,upper,com=oriented_bounds(orientation,rotation)
            if needed=='cavity':
                lo=np.asarray(dimensions['lower_m']);hi=np.asarray(dimensions['upper_m'])
                if np.any(upper-lower>hi-lo):continue
                translation=(lo+hi-lower-upper)/2;translation[2]=lo[2]-lower[2]
            else:
                # Place COM over actual source patch center; overhang is not
                # rejected merely because the object's full box exceeds it.
                translation=np.array([-com[0],-com[1],-lower[2]])
            add(origin+rotation@translation,orientation,functional_kind=needed,native_refs=target['native_refs'])
    return result


def install_candidate_joints(context,data,joint_values):
    import numpy as np
    import mujoco
    for name,values in joint_values.items():
        joint=int(context.entry.sim.model.joint_name2id(name));address=int(context.model.jnt_qposadr[joint]);size=(7,4,1,1)[int(context.model.jnt_type[joint])]
        values=np.asarray(values,dtype=float).reshape(-1)
        require(len(values)==size and np.isfinite(values).all(),'invalid actual candidate joint state')
        data.qpos[address:address+size]=values
    mujoco.mj_forward(context.model,data)


def prepare_native_grasp_search(context,entity,*,joint_values):
    """Prepare the unchanged finite pool in independently owned native data.

    The returned native data belongs to this process. Only candidate dictionaries
    and the exact integration state may cross a worker boundary.
    """
    from task_generator.kinematics import clone_native_data
    model=context.model;original=context.data;data=clone_native_data(model,original)
    install_candidate_joints(context,data,joint_values)
    morphology=measure_gripper_geometry(context);install_candidate_joints(context,data,morphology['open_joint_values'])
    wrapper=context.entry.sim.model;site=int(wrapper.site_name2id(morphology['site_name']))
    arm_names=list(context.entry.robots[0].robot_model.joints);arm=[int(wrapper.joint_name2id(n)) for n in arm_names]
    subject=set(context.bindings[entity]['geom_ids'].values());groups=[{int(wrapper.geom_name2id(n)) for n in names} for names in morphology['pad_geom_groups']]
    try:
        context.data=data;pool=native_grasp_candidates(context,entity)['candidates']
    finally:context.data=original
    return dict(data=data,morphology=morphology,site=site,arm_names=arm_names,arm=arm,subject=subject,groups=groups,candidates=pool,joint_values=joint_values)


def evaluate_native_grasp_candidate(context,search,candidate,*,parameters,closure_samples,heartbeat):
    """Measure one original contact candidate without touching another job.

    All IK restarts, closure fractions, contact and full-scene collision tests
    are identical to the serial iterator. A miss remains a finite-search miss.
    """
    from task_generator.kinematics import clone_native_data,find_pose_witness,_collision_free
    require(type(closure_samples) is int and closure_samples>=2,'finite gripper closure sampling protocol required')
    model=context.model;data=search['data'];morphology=search['morphology'];pose=candidate['pose'];heartbeat()
    witness=find_pose_witness(model,data,search['site'],search['arm'],pose['position_m'],parameters=parameters,seed=context.seed,target_rotation=pose['rotation'])
    record=dict(candidate_id=candidate['candidate_id'],ik=witness)
    if witness['status']!='pass':return dict(record=record,grasp=None)
    held=clone_native_data(model,data);held.qpos[:]=witness['qpos'];contact_samples=[];result=None
    for index in range(closure_samples):
        heartbeat();fraction=index/(closure_samples-1)
        values={name:[start[0]+fraction*(morphology['closed_joint_values'][name][0]-start[0])] for name,start in morphology['open_joint_values'].items()}
        install_candidate_joints(context,held,values);bilateral=[False,False]
        for contact in held.contact[:held.ncon]:
            if not math.isfinite(float(contact.dist)) or contact.dist>0:continue
            pair={int(contact.geom1),int(contact.geom2)}
            if not pair.intersection(search['subject']):continue
            for i,group in enumerate(search['groups']):bilateral[i]=bilateral[i] or bool(pair.intersection(group))
        collision_free=_collision_free(held,parameters);contact_samples.append(dict(fraction=fraction,bilateral=bilateral,collision_free=collision_free))
        if all(bilateral) and collision_free:
            all_values=dict(search['joint_values'],**values,**{name:[float(held.qpos[model.jnt_qposadr[j]])] for name,j in zip(search['arm_names'],search['arm'])})
            result=dict(status='pass',joint_values=all_values,qpos=held.qpos.tolist(),approach_qpos=witness['qpos'],approach_ik=witness,pose=pose,candidate=candidate,scope='native_bilateral_contact_configuration_not_executed_grasp_or_lift')
            break
    record['closure_samples']=contact_samples
    return dict(record=record,grasp=result)


def iter_native_grasp_candidates(context,entity,*,joint_values,parameters,closure_samples,heartbeat,attempts=None):
    """Yield original ordered bilateral configurations; serial baseline remains."""
    require(type(closure_samples) is int and closure_samples>=2,'finite gripper closure sampling protocol required')
    search=prepare_native_grasp_search(context,entity,joint_values=joint_values)
    attempts=[] if attempts is None else attempts
    for candidate in search['candidates']:
        measured=evaluate_native_grasp_candidate(context,search,candidate,parameters=parameters,closure_samples=closure_samples,heartbeat=heartbeat)
        attempts.append(measured['record']);result=measured['grasp']
        if result is not None:
            yield dict(result,attempts=attempts,samples_checked=sum(len(a.get('closure_samples',[])) for a in attempts))


def find_native_grasp_candidate(context,entity,*,joint_values,parameters,closure_samples,heartbeat,continuation=None):
    first=None;attempts=[]
    for source in iter_native_grasp_candidates(context,entity,joint_values=joint_values,parameters=parameters,closure_samples=closure_samples,heartbeat=heartbeat,attempts=attempts):
        attempts=source['attempts'];result=dict(source)
        if continuation is None:return result
        measured=continuation(result);require(measured.get('status') in ('pass','unknown','fail'),'actual grasp continuation status required')
        attempts[-1]['continuation']=measured;result['continuation']=measured
        if measured['status']=='pass':return result
        if first is None:first=result
    if first is not None:
        first['samples_checked']=sum(len(a.get('closure_samples',[])) for a in attempts)
        return first
    return dict(status='unknown',reason='finite_native_grasp_configuration_search_miss',attempts=attempts,samples_checked=sum(len(a.get('closure_samples',[])) for a in attempts))


def condition_dependency_order(conditions):
    """Resolve target support dependencies for one shared candidate stage."""
    by_subject={};by_id={c['id']:c for c in conditions}
    require(len(by_id)==len(conditions),'duplicate condition')
    for condition in conditions:by_subject.setdefault(condition['subject'].split('.')[0],[]).append(condition['id'])
    visited=set();active=set();result=[]
    def visit(cid):
        if cid in visited:return
        require(cid not in active,'cyclic shared target construction dependencies');active.add(cid);condition=by_id[cid]
        target=(condition.get('target') or '').split('.')[0]
        for dependency in by_subject.get(target,[]):
            if dependency!=cid:visit(dependency)
        active.remove(cid);visited.add(cid);result.append(condition)
    for condition in conditions:visit(condition['id'])
    return result


def construct_native_target_scene(context,conditions,*,physics,kinematics,closure_samples,heartbeat,continuation=None):
    """Backtrack shared physical targets using the same measured access scene.

    The optional continuation validates a COMPLETE stage, before successors are
    built. Rejected access does not discard other source-backed target poses.
    """
    import mujoco
    from task_generator.kinematics import clone_native_data
    from task_generator.native_context import temporary_native_state,observe_candidate_state
    from task_generator.physics import measure_native,judge_native
    from runtime_plugins.tg_generated_env.functional_geometry import collect_functional_records
    ordered=condition_dependency_order(conditions);fallback=None;search_attempts=[];complete_stages=[]
    def values_of(state):
        values={}
        for j in range(context.model.njnt):
            name=context.entry.sim.model.joint_id2name(j);address=int(context.model.jnt_qposadr[j]);size=(7,4,1,1)[int(context.model.jnt_type[j])]
            require(name,'candidate scene joint needs stable source name');values[name]=state.qpos[address:address+size].tolist()
        return values
    def apply_continuation(stage,measured):
        stage['continuation']=measured;stage['status']='pass' if measured['status']=='pass' else 'unknown'
        if stage['status']!='pass' or not measured.get('realized_joint_values'):return
        actual=clone_native_data(context.model,context.data)
        install_candidate_joints(context,actual,dict(stage['joint_values'],**measured['realized_joint_values']))
        actual_goal=observe_candidate_state(context,actual)
        actual_physics=measure_native(context.model,actual,[b['body_id'] for b in context.bindings.values()])
        valid=all(actual_goal['candidate_values'].get(c['id']) is True for c in conditions) and all(check['status']=='pass' for check in judge_native(actual_physics,physics))
        stage['realized_release_validation']=dict(status='pass' if valid else 'unknown',goal=actual_goal,physics=actual_physics,joint_values=values_of(actual))
        if valid:
            stage['joint_values']=values_of(actual);stage['final_candidates']=actual_goal
            stage['condition_results']={cid:dict(row,status='pass',reason='native_revalidated_realized_release_stage',attempts=[*row.get('attempts',[]),dict(status='pass',candidate=dict(joint_values=values_of(actual),scope='actual_release_state_revalidated_as_shared_target'),physics=actual_physics,goal=actual_goal)]) for cid,row in stage['condition_results'].items()}
            with temporary_native_state(context,actual):stage['source_functional_records']={c['id']:collect_functional_records(context,c) for c in conditions}
        else:
            stage['status']='unknown'
            if hasattr(continuation,'reject_realized'):continuation.reject_realized(stage,measured)

    def visit(index,state,results,source_records):
        nonlocal fallback
        if index==len(ordered):
            final=observe_candidate_state(context,state)
            passed=all(final['candidate_values'].get(c['id']) is True for c in conditions)
            stage=dict(status='pass' if passed else 'unknown',joint_values=values_of(state),condition_results=results,source_functional_records=source_records,final_candidates=final,scope='shared_necessary_target_configuration_not_task_strategy_or_temporal_success')
            if passed and continuation is not None:
                complete_stages.append(stage)
                measured=continuation(stage)
                require(measured.get('status') in ('pass','unknown','fail'),'actual stage continuation status required')
                apply_continuation(stage,measured)
                search_attempts.append(dict(joint_values=stage['joint_values'],status=stage['status'],source_grasp_round=measured.get('source_grasp_round')))
            if fallback is None or fallback.get('reason')=='incomplete_target_dependencies':fallback=stage
            return stage if stage['status']=='pass' else None
        condition=ordered[index];cid=condition['id'];attempts=[]
        with temporary_native_state(context,state):
            records=collect_functional_records(context,condition)
            candidates=native_target_candidates(context,condition,records)
            for candidate in candidates:
                heartbeat();values=candidate['joint_values'];grasp=None
                if condition['predicate']=='lifted_held':
                    grasp=find_native_grasp_candidate(context,condition['subject'].split('.')[0],joint_values=values,parameters=kinematics,closure_samples=closure_samples,heartbeat=heartbeat)
                    if grasp['status']!='pass':attempts.append(dict(status='unknown',grasp=grasp));continue
                    values=grasp['joint_values']
                proposed=clone_native_data(context.model,context.data);install_candidate_joints(context,proposed,values)
                measurement=measure_native(context.model,proposed,[b['body_id'] for b in context.bindings.values()]);checks=judge_native(measurement,physics)
                goal=observe_candidate_state(context,proposed)
                physical=all(c['status']=='pass' for c in checks);settle=None
                # Exact contact-boundary placements need actual gravity/contact
                # settling, not an invented penetration offset or fake boolean.
                if physical and not goal['candidate_values'].get(cid) and condition['predicate'] in ('on_released','inside_released','stack_stable','inserted','hung'):
                    from task_generator.native_control import controller_probe
                    import numpy as np
                    duration=context.profile['native_measurement_plan']['search']['target_stability']['duration_s']
                    settle=controller_probe(context,joint_values=values,action=[0.]*context.entry.action_dim,duration_s=duration,max_duration_s=context.profile['max_local_probe_duration_s'],heartbeat=heartbeat)
                    spec=mujoco.mjtState.mjSTATE_INTEGRATION;mujoco.mj_setState(context.model,proposed,np.asarray(settle['final_integration_state']),spec);mujoco.mj_forward(context.model,proposed)
                    physical=physical and all(all(check['status']=='pass' for check in judge_native(row['physics'],physics)) for row in settle['rows'])
                    measurement=measure_native(context.model,proposed,[b['body_id'] for b in context.bindings.values()]);goal=observe_candidate_state(context,proposed)
                passed=physical and goal['candidate_values'].get(cid) is True
                attempts.append(dict(status='pass' if passed else 'unknown',candidate=candidate,physics=measurement,goal=goal,grasp=grasp,settle=settle))
                if passed:
                    branch=dict(results);branch[cid]=dict(status='pass',reason='native_target_configuration_witness',attempts=list(attempts))
                    chosen=visit(index+1,proposed,branch,dict(source_records,**{cid:records}))
                    if chosen is not None:return chosen
        if fallback is None:
            missing=dict(results);missing[cid]=dict(status='unknown',reason='finite_source_target_configuration_search_miss',attempts=attempts)
            # Preserve explicit coverage even when an earlier dependency has no
            # target; no missing condition is treated as a successful witness.
            for pending in ordered[index+1:]:missing[pending['id']]=dict(status='unknown',reason='target_dependency_unresolved',attempts=[])
            all_records=dict(source_records,**{cid:records})
            for pending in ordered[index+1:]:
                with temporary_native_state(context,state):all_records[pending['id']]=collect_functional_records(context,pending)
            fallback=dict(status='unknown',reason='incomplete_target_dependencies',joint_values=values_of(state),condition_results=missing,source_functional_records=all_records,final_candidates=observe_candidate_state(context,state),scope='shared_necessary_target_configuration_not_task_strategy_or_temporal_success')
        return None
    selected=visit(0,clone_native_data(context.model,context.data),{}, {})
    # Later rounds reuse the exact already-checked complete target scenes. No
    # source/target pair is silently dropped and no total search cap is added.
    if selected is None and continuation is not None and hasattr(continuation,'advance_round'):
        while any(continuation.has_more(stage) for stage in complete_stages):
            continuation.advance_round()
            for stage in complete_stages:
                if not continuation.has_more(stage):continue
                heartbeat();measured=continuation(dict(stage,status='pass'))
                apply_continuation(stage,measured)
                search_attempts.append(dict(joint_values=stage['joint_values'],status=stage['status'],source_grasp_round=measured.get('source_grasp_round')))
                if stage['status']=='pass':selected=stage;break
            if selected is not None:break
    result=selected if selected is not None else fallback
    if continuation is not None:result['target_search_attempts']=search_attempts
    return result


def functional_clearance(records, *, center_axis=False):
    """Measure actual shaft section margin at both physical bore faces."""
    bore=next((r for r in records if r['kind']=='bore'),None);shaft=next((r for r in records if r['kind']=='shaft'),None)
    if bore is None or shaft is None:return None
    transpose=lambda m:[list(row) for row in zip(*m)]
    r=transpose(bore['frame']['rotation']);relative=_matmul(r,shaft['frame']['rotation']);center=_mv(r,[a-b for a,b in zip(shaft['frame']['position_m'],bore['frame']['position_m'])]);axis=[row[2] for row in relative]
    if center_axis:center[:2]=[0.,0.]
    alignment=abs(axis[2]);half=shaft['dimensions']['half_length_m'];dimensions=bore['dimensions'];section=shaft['dimensions']['cross_section']
    if alignment<=1e-12:return dict(minimum_clearance_m=None,reason='shaft_parallel_to_bore_plane')
    margins=[]
    def support(normal):
        if section['kind']=='circle':return section['radius_m']/alignment
        return sum(abs(sum(normal[i]*relative[i][k] for i in (0,1)))*section['half_extents_m'][k] for k in (0,1))/alignment
    for z in (-dimensions['half_thickness_m'],dimensions['half_thickness_m']):
        offset=(z-center[2])/axis[2];uv=[center[i]+offset*axis[i] for i in (0,1)]
        if dimensions['shape']=='rectangular':
            for i in (0,1):margins.append(dimensions['half_extents_m'][i]-abs(uv[i])-support([1 if j==i else 0 for j in (0,1)]))
        elif dimensions['shape']=='source_polygon':
            for nx,ny,distance in dimensions['halfplanes']:margins.append(distance-nx*uv[0]-ny*uv[1]-support([nx,ny]))
        elif dimensions['shape']=='circular':
            if section['kind']=='circle':radial=math.hypot(*uv)+support([1,0])
            else:radial=max(math.hypot(*[uv[i]+sum(sign*relative[i][k]*section['half_extents_m'][k]/alignment for k,sign in enumerate(signs)) for i in (0,1)]) for signs in itertools.product((-1,1),repeat=2))
            margins.append(dimensions['radius_m']-radial)
        else:raise ValueError('unknown source bore shape')
    return dict(minimum_clearance_m=min(margins),face_margins_m=margins,axis_alignment=alignment,shaft_half_length_m=half,scope='actual_source_frame_section_margins_not_outer_aabb')
