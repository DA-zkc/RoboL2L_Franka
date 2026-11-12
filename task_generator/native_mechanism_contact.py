"""Finite external pad access to actual moving-part collision surfaces."""
import math
import itertools
from task_proposer.contracts import require


def contact_candidates(context,entity,geom_ids,*,parameters):
    """Add contact alternatives without imposing a bilateral-grasp mechanism."""
    import numpy as np
    from task_generator.native_candidates import box_pose_candidates,measure_gripper_geometry
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    if not geom_ids:return []
    model=context.model;data=context.data;physical=set(native_physical_geoms(model,context.bindings[entity]['body_id']))
    require(set(geom_ids)<=physical,'mechanism contact geometry outside actual entity')
    morphology=measure_gripper_geometry(context);wrapper=context.entry.sim.model;site=int(wrapper.site_name2id(morphology['site_name']))
    eef_r=data.site_xmat[site].reshape(3,3);eef_p=data.site_xpos[site]
    pads=[int(wrapper.geom_name2id(name)) for group in morphology['pad_geom_groups'] for name in group];result=[];tilted=[]
    for geom in geom_ids:
        rotation=data.geom_xmat[geom].reshape(3,3);bounds=model.geom_aabb[geom];center=data.geom_xpos[geom]+rotation@bounds[:3]
        if not np.all(bounds[3:]>0):continue
        name=wrapper.geom_id2name(geom)
        box=dict(center_m=center.tolist(),half_size_m=bounds[3:].tolist(),rotation=rotation.tolist(),native_geom=name)
        # Width filtering belongs to bilateral grasp. External touch can use a
        # panel larger than the gripper; actual native contact validates it.
        frames=box_pose_candidates(box,max_jaw_width_m=2*float(max(bounds[3:])),pad_offset_eef_m=[0,0,0],eef_from_contact=morphology['eef_from_contact'],approach_distance_m=morphology['approach_distance_m'])
        tilted.extend(_tilted_external_contacts(context,geom,morphology,parameters,frames))
        for candidate in frames:
            r=np.asarray(candidate['pose']['rotation']);direction=np.asarray(candidate['pose']['position_m'])-np.asarray(candidate['approach_pose']['position_m']);direction/=np.linalg.norm(direction)
            surface=center-direction*float(np.abs(direction@rotation)@bounds[3:])
            for pad in pads:
                pad_r=eef_r.T@data.geom_xmat[pad].reshape(3,3);pad_center=eef_r.T@(data.geom_xpos[pad]+data.geom_xmat[pad].reshape(3,3)@model.geom_aabb[pad,:3]-eef_p)
                extent=float(np.abs(direction@(r@pad_r))@model.geom_aabb[pad,3:])
                pair=':'.join(map(str,sorted((int(geom),pad))));cap=parameters.get('allowed_contact_depth_m',{}).get(pair,parameters['max_penetration_m'])
                depth=float(cap)/4;require(math.isfinite(depth) and depth>=0,'finite source pair depth required')
                axis=int(np.argmax(np.abs(direction@rotation)));tangents=[i for i in range(3) if i!=axis]
                # A face center may be occluded by the fixed frame or by the
                # finger backing. Sample the finite overlap domain of actual
                # face and pad footprints, retaining the original center.
                spans=[float(bounds[3+i]+np.abs(rotation[:,i]@(r@pad_r))@model.geom_aabb[pad,3:]) for i in tangents]
                for fractions in itertools.product((0.,-.5,.5),repeat=2):
                    point=surface+sum((rotation[:,i]*span*fraction for i,span,fraction in zip(tangents,spans,fractions)),np.zeros(3))
                    position=point-direction*(extent-depth)-r@pad_center
                    contact=dict(source_geom_ids=[int(geom)],pad_geom_ids=[pad],candidate_depth_m=depth)
                    suffix='' if fractions==(0.,0.) else ':face:'+':'.join(map(str,fractions))
                    result.append(dict(candidate_id=candidate['candidate_id']+':pad:'+str(pad)+suffix,source_geom=name,face_offset_fractions=list(fractions),pose=dict(frame='world',position_m=position.tolist(),rotation=r.tolist(),native_contact=contact),scope='external_actual_pad_contact_candidate_not_actuation_policy'))
    return _refined_contacts(context,geom_ids,morphology,parameters)+tilted+result


def _tilted_external_contacts(context,geom,morphology,parameters,frames):
    """Rotate the wrist around actual source-face tangents, retaining one-pad access.

    These are finite search alternatives, not affordance or actuation proofs.
    Unlike bilateral refinements they do not require the part to fit the jaws.
    """
    import numpy as np
    model=context.model;data=context.data;wrapper=context.entry.sim.model
    site=int(wrapper.site_name2id(morphology['site_name']));eef_r=data.site_xmat[site].reshape(3,3);eef_p=data.site_xpos[site]
    gr=data.geom_xmat[geom].reshape(3,3);bounds=model.geom_aabb[geom];center=data.geom_xpos[geom]+gr@bounds[:3]
    pads=[int(wrapper.geom_name2id(name)) for group in morphology['pad_geom_groups'] for name in group]
    ranked=[]
    for candidate in frames:
        direction=np.asarray(candidate['pose']['position_m'])-np.asarray(candidate['approach_pose']['position_m']);direction/=np.linalg.norm(direction)
        ranked.append((float((-direction)@(eef_p-center)),candidate,direction))
    result=[]
    # Prioritize the face toward the actual source wrist, retaining every face.
    for _,candidate,direction in sorted(ranked,key=lambda row:-row[0]):
        face_axis=int(np.argmax(np.abs(direction@gr)));surface=center-direction*float(np.abs(direction@gr)@bounds[3:])
        for tangent in (i for i in range(3) if i!=face_axis):
            axis=gr[:,tangent];cross=np.array([[0,-axis[2],axis[1]],[axis[2],0,-axis[0]],[-axis[1],axis[0],0]])
            for angle in (-math.pi/6,math.pi/6,-math.pi/3,math.pi/3):
                rotation=(np.eye(3)+math.sin(angle)*cross+(1-math.cos(angle))*(cross@cross))@np.asarray(candidate['pose']['rotation'])
                for pad in pads:
                    pad_r=eef_r.T@data.geom_xmat[pad].reshape(3,3);pad_center=eef_r.T@(data.geom_xpos[pad]+data.geom_xmat[pad].reshape(3,3)@model.geom_aabb[pad,:3]-eef_p)
                    extent=float(np.abs(direction@(rotation@pad_r))@model.geom_aabb[pad,3:])
                    cap=parameters.get('allowed_contact_depth_m',{}).get(':'.join(map(str,sorted((int(geom),pad)))),parameters['max_penetration_m'])
                    require(math.isfinite(cap) and cap>=0,'finite source pair depth required');depth=cap/4
                    position=surface-direction*(extent-depth)-rotation@pad_center
                    contact=dict(source_geom_ids=[int(geom)],pad_geom_ids=[pad],candidate_depth_m=depth)
                    pose=dict(frame='world',position_m=position.tolist(),rotation=rotation.tolist(),native_contact=contact)
                    result.append(dict(candidate_id=candidate['candidate_id']+':external_tilt:'+str(tangent)+':'+str(angle)+':pad:'+str(pad),source_geom=wrapper.geom_id2name(geom),external_orientation_refinement_rad=angle,source_tangent_axis=tangent,pose=pose,approach_pose=dict(pose,position_m=(position-direction*morphology['approach_distance_m']).tolist()),scope='source_frame_tilted_external_pad_candidate_not_actuation_policy'))
    return result


def measure_contact(model,data,definition):
    """Require actual non-positive pad/source distance, not an OBB assertion."""
    sources=set(definition['source_geom_ids']);pads=set(definition['pad_geom_ids']);rows=[]
    for contact in data.contact[:data.ncon]:
        a,b=int(contact.geom1),int(contact.geom2);distance=float(contact.dist)
        if not math.isfinite(distance) or distance>0:continue
        if (a in sources and b in pads) or (b in sources and a in pads):rows.append(dict(geom_pair=sorted((a,b)),signed_distance_m=distance))
    groups=definition.get('pad_geom_groups',[list(pads)])
    touched=all(any(any(g in row['geom_pair'] for g in group) for row in rows) for group in groups)
    return dict(status='pass' if touched else 'unknown',reason='actual_moving_part_pad_contact' if touched else 'finite_moving_part_contact_miss',contacts=rows,scope='local_contact_access_not_complete_actuation')


def _refined_contacts(context,geom_ids,morphology,parameters):
    """Finite source-frame tilt alternatives with measured interior jaw openings.

    Candidate angles subdivide the source orthogonal frames; they do not bound
    allowable task orientation. Actual contact/IK/path checks decide admission.
    """
    import mujoco
    import numpy as np
    from .kinematics import clone_native_data
    from .native_candidates import box_pose_candidates
    model=context.model;original=context.data;wrapper=context.entry.sim.model
    site=int(wrapper.site_name2id(morphology['site_name']))
    groups=[[int(wrapper.geom_name2id(n)) for n in group] for group in morphology['pad_geom_groups']]
    names=morphology['gripper_joint_names'];cache={};result=[]
    def install(values):
        state=clone_native_data(model,original)
        for name,value in values.items():state.qpos[model.jnt_qposadr[wrapper.joint_name2id(name)]]=value[0]
        mujoco.mj_forward(model,state);return state
    def pads(state):
        centers=[np.mean([state.geom_xpos[g]+state.geom_xmat[g].reshape(3,3)@model.geom_aabb[g,:3] for g in group],axis=0) for group in groups]
        direction=centers[1]-centers[0];norm=float(np.linalg.norm(direction))
        require(norm>0,'distinct native gripper pad groups required');direction/=norm
        def interval(group):
            pairs=[]
            for g in group:
                r=state.geom_xmat[g].reshape(3,3);center=state.geom_xpos[g]+r@model.geom_aabb[g,:3]
                radius=float(np.abs(direction@r)@model.geom_aabb[g,3:]);value=float(direction@center);pairs.append((value-radius,value+radius))
            return min(v[0] for v in pairs),max(v[1] for v in pairs)
        gap=interval(groups[1])[0]-interval(groups[0])[1]
        return gap,state.site_xmat[site].reshape(3,3).T@((centers[0]+centers[1])/2-state.site_xpos[site])
    closed=morphology['closed_joint_values'];opened=morphology['open_joint_values']
    low_gap,_=pads(install(closed));high_gap,_=pads(install(opened))
    require(high_gap>low_gap,'actual source opening interval required')
    def opening(desired):
        key=round(desired,12)
        if key in cache:return cache[key]
        if not low_gap<desired<high_gap:return None
        low=0.;high=1.
        for _ in range(24):
            fraction=(low+high)/2
            values={name:[closed[name][0]+fraction*(opened[name][0]-closed[name][0])] for name in names}
            actual,offset=pads(install(values))
            if actual<desired:low=fraction
            else:high=fraction
        if abs(actual-desired)>1e-7:return None
        cache[key]=(values,offset,actual);return cache[key]
    frame=np.asarray(morphology['eef_from_contact']).T
    for geom in geom_ids:
        gr=original.geom_xmat[geom].reshape(3,3);bounds=model.geom_aabb[geom]
        if not np.all(bounds[3:]>0):continue
        center=original.geom_xpos[geom]+gr@bounds[:3];name=wrapper.geom_id2name(geom)
        box=dict(center_m=center.tolist(),half_size_m=bounds[3:].tolist(),rotation=gr.tolist(),native_geom=name)
        frames=box_pose_candidates(box,max_jaw_width_m=2*float(max(bounds[3:])),pad_offset_eef_m=[0,0,0],eef_from_contact=morphology['eef_from_contact'],approach_distance_m=morphology['approach_distance_m'])
        caps=[parameters.get('allowed_contact_depth_m',{}).get(':'.join(map(str,sorted((geom,pad)))),parameters['max_penetration_m']) for group in groups for pad in group]
        require(all(math.isfinite(cap) and cap>=0 for cap in caps),'finite native contact caps required')
        for base in frames:
            initial=np.asarray(base['pose']['rotation']);axis=(initial@frame)[:,1]
            skew=np.array([[0,-axis[2],axis[1]],[axis[2],0,-axis[0]],[-axis[1],axis[0],0]])
            for angle in (-math.pi/6,math.pi/6,-math.pi/3,math.pi/3):
                rotation=(np.eye(3)+math.sin(angle)*skew+(1-math.cos(angle))*(skew@skew))@initial
                contact_frame=rotation@frame;jaw=contact_frame[:,0]
                width=2*float(np.abs(jaw@gr)@bounds[3:]);depth=min(min(caps)/4,width/4)
                measured=opening(width-2*depth)
                if measured is None:continue
                values,offset,gap=measured;position=center-rotation@offset
                definition=dict(source_geom_ids=[int(geom)],pad_geom_ids=[pad for group in groups for pad in group],pad_geom_groups=groups,candidate_depth_m=depth)
                pose=dict(frame='world',position_m=position.tolist(),rotation=rotation.tolist(),native_contact=definition,gripper_joint_values=values)
                approach=dict(pose,position_m=(position-contact_frame[:,2]*morphology['approach_distance_m']).tolist())
                result.append(dict(candidate_id=base['candidate_id']+':tilt:'+str(angle),source_geom=name,orientation_refinement_rad=angle,projected_object_width_m=width,measured_jaw_gap_m=gap,gripper_joint_values=values,pose=pose,approach_pose=approach,scope='source_frame_and_actual_opening_candidate_not_actuation_policy'))
    return result
