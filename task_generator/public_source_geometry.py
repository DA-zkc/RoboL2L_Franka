"""Public numerical source references, without private paths or native claims."""
import copy
import math
from task_proposer.artifacts import read_ref


def _pose(value):
    if not isinstance(value,dict):return None
    p,q=value.get('position_m'),value.get('quaternion_wxyz')
    if not (isinstance(p,list) and len(p)==3 and isinstance(q,list) and len(q)==4):return None
    if not all(type(x) in (int,float) and math.isfinite(x) for x in p+q):return None
    if not math.isclose(sum(x*x for x in q),1.,abs_tol=1e-6,rel_tol=0):return None
    return dict(position_m=list(p),quaternion_wxyz=list(q))


def _rotation(q):
    w,x,y,z=q
    return [[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
            [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
            [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]


def _relative(anchor,target):
    a=anchor['quaternion_wxyz'];b=target['quaternion_wxyz'];w,x,y,z=[a[0],-a[1],-a[2],-a[3]];v,i,j,k=b
    q=[w*v-x*i-y*j-z*k,w*i+x*v+y*k-z*j,w*j-x*k+y*v+z*i,w*k+x*j-y*i+z*v]
    r=_rotation(a);delta=[a-b for a,b in zip(target['position_m'],anchor['position_m'])]
    return dict(position_m=[sum(r[k][i]*delta[k] for k in range(3)) for i in range(3)],quaternion_wxyz=q)


def public_preassembly_evidence(ref,cache):
    key=(ref['path'],ref['sha256'])
    if key not in cache:
        try:cache[key]=read_ref(ref)
        except OSError:cache[key]=None
    proof=cache[key]
    result=dict(evidence_sha256=ref['sha256'],status='unknown',reason='source_preassembly_evidence_unavailable')
    if proof is None:return result,None
    result.update(source_checker=proof.get('source_checker'),source_checker_result=proof.get('source_checker_result'),scope='source_spatial_reference_only_not_stability_reachability_or_task_admission')
    if proof.get('source_checker_result') is True:result.update(status='source_spatial_check_passed',reason='hash_locked_source_spatial_checker_result')
    else:result['reason']='source_spatial_check_not_proven'
    return result,proof


def public_asset_geometry(catalog,asset,cache):
    """Expose real installation references and local functional axes.

    Reference poses and relative transforms are usable known source choices,
    never invented hard limits on installations. Missing records stay unknown.
    """
    out=dict(native_kind=asset.get('native_kind','object'));pose=_pose(asset.get('source_native_pose'))
    if pose:
        out['source_native_pose']=pose
        out['source_pose_scope']='source_world_reference_not_hard_pose_bounds_or_native_validity'
    geometry={}
    if asset.get('measured_source_sites'):geometry['sites_in_asset_frame']=copy.deepcopy(asset['measured_source_sites'])
    if asset.get('measured_source_bore'):
        bore=asset['measured_source_bore'];fields=('aperture_role','aperture_shape','aperture_center_m','aperture_rotation','aperture_radius_m','aperture_half_extents_m','aperture_half_thickness_m','aperture_halfplanes','wall_geoms')
        geometry['bore']={k:copy.deepcopy(bore[k]) for k in fields if k in bore}
    if asset.get('measured_source_shaft'):
        shaft=asset['measured_source_shaft'];public={k:copy.deepcopy(shaft[k]) for k in ('shaft_geom','shaft_axis','geom_type','geom_size_m') if k in shaft}
        geom=asset.get('measured_source_geoms',{}).get(shaft.get('shaft_geom'),{})
        if 'position_m' in geom and 'rotation' in geom and type(shaft.get('shaft_axis')) is int:
            axis=shaft['shaft_axis'];public.update(position_m=copy.deepcopy(geom['position_m']),rotation=copy.deepcopy(geom['rotation']),axis_in_asset_frame=[row[axis] for row in geom['rotation']])
        else:public['diagnostic']='source_shaft_local_transform_missing'
        geometry['shaft']=public
    if geometry:
        geometry['scope']='measured_source_asset_local_frames_not_fit_support_or_reachability_proof'
        out['source_functional_geometry']=geometry
    ref=asset.get('preassembled_evidence')
    if ref:
        summary,proof=public_preassembly_evidence(ref,cache)
        group=[a for a in catalog['assets'].values() if a.get('preassembled_evidence')==ref and a.get('native_kind')=='fixture']
        group.sort(key=lambda a:a['asset_ref'])
        poses=[_pose(a.get('source_native_pose')) for a in group]
        if not group or any(p is None for p in poses):summary.update(status='unknown',reason='source_pose_missing_for_fixed_preassembly_member')
        elif proof is not None and summary['status']=='source_spatial_check_passed':
            accepted=[_pose(v) for v in proof.get('source_poses',{}).values()]
            if not all(p in accepted for p in poses):summary.update(status='unknown',reason='source_member_pose_not_in_verified_preassembly_evidence')
            else:
                summary['anchor_asset_ref']=group[0]['asset_ref']
                summary['fixed_support_members']=[dict(asset_ref=a['asset_ref'],source_native_pose=p,pose_in_anchor_frame=_relative(poses[0],p)) for a,p in zip(group,poses)]
                summary['installation_scope']='known_source_relative_installation_reference_not_hard_relative_or_world_pose_bounds'
        out['source_preassembly']=summary
    return out
