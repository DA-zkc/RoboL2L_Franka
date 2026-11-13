"""Supplement center grasps with measured compound envelopes and interior points.

These are finite search candidates, never contact certificates or limits on the
object domain. All original per-geom candidates remain available.
"""
import itertools


def supplemental_grasp_candidates(context,entity,boxes,parameters):
    import numpy as np
    from task_generator.native_candidates import box_pose_candidates
    if not boxes:return [],[]
    keys=('max_jaw_width_m','pad_offset_eef_m','eef_from_contact','approach_distance_m')
    geometry={key:parameters[key] for key in keys}
    def offsets(box):return box_surface_samples(box,geometry)
    compound=[]
    if len(boxes)>1:
        body=context.bindings[entity]['body_id'];data=context.data
        rotation=np.asarray(data.xmat[body]).reshape(3,3);origin=np.asarray(data.xpos[body]);corners=[]
        for box in boxes:
            frame=np.asarray(box['rotation']);center=np.asarray(box['center_m']);half=np.asarray(box['half_size_m'])
            for signs in itertools.product((-1,1),repeat=3):corners.append(rotation.T@(center+frame@(half*signs)-origin))
        lower=np.min(corners,axis=0);upper=np.max(corners,axis=0)
        envelope=dict(center_m=(origin+rotation@((lower+upper)/2)).tolist(),half_size_m=((upper-lower)/2).tolist(),rotation=rotation.tolist(),native_geom=entity+':physical_envelope',source_geoms=[box['native_geom'] for box in boxes])
        for candidate in box_pose_candidates(envelope,**geometry):
            candidate['native_geometry_sampling']=dict(kind='compound_collision_envelope_center',source_geoms=envelope['source_geoms']);compound.append(candidate)
        compound.extend(offsets(envelope))
    return compound,[candidate for box in boxes for candidate in offsets(box)]


def box_surface_samples(box,geometry):
    """Reallocate the existing eight offsets, without growing the finite pool.

    Four midpoint corners remain; four slots sample nearer an edge with tilt.
    Fractions/angles are search samples, not supported-object domain limits.
    Original center candidates are retained by the caller. Actual contact and
    collision checks, not the bounding box, determine whether any grasp works.
    """
    import math
    from task_generator.native_candidates import box_pose_candidates,_matmul,_mv
    result=[]
    for candidate in box_pose_candidates(box,**geometry):
        jaw=int(candidate['candidate_id'].rsplit(':',4)[1])
        axes=[axis for axis in range(3) if axis!=jaw]
        edge_axis=max(axes,key=lambda axis:box['half_size_m'][axis])
        other=next(axis for axis in axes if axis!=edge_axis)
        choices=[(dict(zip(axes,f)),0.) for f in itertools.product((-.5,.5),repeat=2)]
        choices.extend(({edge_axis:edge,other:.5},angle) for edge,angle in itertools.product((-.75,.75),(-math.pi/3,math.pi/3)))
        for fractions,angle in choices:
            base=candidate['pose']['rotation']
            contact=_matmul(base,[list(row) for row in zip(*geometry['eef_from_contact'])])
            axis=[row[0] for row in contact];co=math.cos(angle);si=math.sin(angle)
            cross=[[0,-axis[2],axis[1]],[axis[2],0,-axis[0]],[-axis[1],axis[0],0]]
            turn=[[co*float(i==j)+(1-co)*axis[i]*axis[j]+si*cross[i][j] for j in range(3)] for i in range(3)]
            rotation=_matmul(turn,base)
            shift=_mv(box['rotation'],[box['half_size_m'][i]*fractions.get(i,0.) for i in range(3)])
            center=[a+b for a,b in zip(box['center_m'],shift)]
            offset=_mv(rotation,geometry['pad_offset_eef_m']);position=[a-b for a,b in zip(center,offset)]
            approach=[row[2] for row in _matmul(rotation,[list(row) for row in zip(*geometry['eef_from_contact'])])]
            kind='box_edge_tilt' if angle else 'box_interior_midpoints'
            item=dict(candidate,candidate_id=candidate['candidate_id']+':'+kind+':'+':'.join(str(fractions[i]) for i in axes)+':'+str(angle))
            item['pose']=dict(frame='world',position_m=position,rotation=rotation)
            item['approach_pose']=dict(frame='world',position_m=[x-geometry['approach_distance_m']*a for x,a in zip(position,approach)],rotation=rotation)
            item['native_geometry_sampling']=dict(kind=kind,source_geoms=box.get('source_geoms',[box['native_geom']]),axes=axes,fractions=[fractions[i] for i in axes],tilt_rad=angle)
            result.append(item)
    return result
