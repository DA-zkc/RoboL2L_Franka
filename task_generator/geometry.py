"""Conservative compiled collision bounds; never infer cavities from an AABB."""
import math
from task_proposer.contracts import require


def transform_bounds(center,half_size,rotation,translation):
    require(len(center)==len(half_size)==len(translation)==3 and len(rotation)==3
            and all(len(row)==3 for row in rotation),'invalid geometry dimensions')
    numbers=list(center)+list(half_size)+list(translation)+[x for row in rotation for x in row]
    require(all(type(x) in (int,float) and math.isfinite(x) for x in numbers),'finite geometry required')
    require(all(x>=0 for x in half_size),'negative collision extent')
    require(all(abs(sum(rotation[i][k]*rotation[j][k] for k in range(3))-(1 if i==j else 0))<1e-9
                for i in range(3) for j in range(3)),'invalid geometry rotation')
    r=rotation
    det=r[0][0]*(r[1][1]*r[2][2]-r[1][2]*r[2][1])-r[0][1]*(r[1][0]*r[2][2]-r[1][2]*r[2][0])+r[0][2]*(r[1][0]*r[2][1]-r[1][1]*r[2][0])
    require(abs(det-1)<1e-9,'geometry frame must be a proper rotation')
    world=[translation[i]+sum(r[i][j]*center[j] for j in range(3)) for i in range(3)]
    extent=[sum(abs(r[i][j])*half_size[j] for j in range(3)) for i in range(3)]
    return [world[i]-extent[i] for i in range(3)],[world[i]+extent[i] for i in range(3)]


def body_collision_bounds(model,data,body_id):
    require(type(body_id) is int and 0<body_id<model.nbody,'invalid native object body')
    descendants={body_id}
    while True:
        expanded=descendants|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in descendants}
        if expanded==descendants:break
        descendants=expanded
    geoms=[g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants
           and (model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0)]
    require(geoms,'required object collision geometry missing')
    lower=[math.inf]*3;upper=[-math.inf]*3
    for g in geoms:
        require(2<=int(model.geom_type[g])<=7,'unbounded or unsupported collision geometry')
        local=[float(v) for v in model.geom_aabb[g]]
        rotation=[list(map(float,data.geom_xmat[g][i:i+3])) for i in (0,3,6)]
        lo,hi=transform_bounds(local[:3],local[3:],rotation,list(map(float,data.geom_xpos[g])))
        lower=[min(a,b) for a,b in zip(lower,lo)];upper=[max(a,b) for a,b in zip(upper,hi)]
    return dict(frame='world',lower_m=lower,upper_m=upper,geom_ids=geoms,
                scope='conservative_collision_bounds_not_cavity_or_grasp_proof')


def _fixed_world_body_chain(model,body_id):
    """Prove a fixed plane from actual joints, welds and mocap ownership."""
    fields=('body_parentid','body_jntnum','body_weldid','body_mocapid')
    if not all(hasattr(model,field) for field in fields):
        return False,[],'fixed_body_chain_evidence_missing'
    chain=[];seen=set();body=int(body_id)
    while body:
        require(0<body<int(model.nbody) and body not in seen,'invalid native plane body ancestry')
        seen.add(body)
        row=dict(body_id=body,joint_count=int(model.body_jntnum[body]),weld_id=int(model.body_weldid[body]),mocap_id=int(model.body_mocapid[body]))
        chain.append(row);body=int(model.body_parentid[body])
    if any(row['joint_count']!=0 for row in chain):return False,chain,'plane_ancestor_has_joint'
    if any(row['mocap_id']>=0 for row in chain):return False,chain,'plane_ancestor_is_mocap'
    if any(row['weld_id']!=0 for row in chain):return False,chain,'plane_not_world_welded'
    return True,chain,'actual_jointless_world_weld_without_mocap'


def body_collision_inventory(model,data,body_id):
    """Observe every collider without inventing a finite box for a plane.

    Finite component bounds are explicitly a subset. Only whole_asset_bounds
    has the old full finite-volume meaning; unsupported/moving geometry never
    becomes a geometry or Oracle pass merely by being present in this record.
    """
    require(type(body_id) is int and 0<body_id<model.nbody,'invalid native object body')
    descendants={body_id}
    while True:
        expanded=descendants|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in descendants}
        if expanded==descendants:break
        descendants=expanded
    physical=[g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants and (model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0)]
    require(physical,'required object collision geometry missing')
    finite=[];fixed=[];unresolved=[];unsupported=[]
    for geom in physical:
        kind=int(model.geom_type[geom])
        if 2<=kind<=7:finite.append(geom);continue
        if kind!=0:unsupported.append(geom);continue
        rotation=[list(map(float,data.geom_xmat[geom][i:i+3])) for i in (0,3,6)];position=list(map(float,data.geom_xpos[geom]))
        transform_bounds([0.,0.,0.],[0.,0.,0.],rotation,position)
        normal=[rotation[i][2] for i in range(3)];owner=int(model.geom_bodyid[geom])
        is_fixed,chain,reason=_fixed_world_body_chain(model,owner)
        lookup=getattr(model,'geom',None);name=lookup(geom).name if callable(lookup) else None
        row=dict(geom_id=int(geom),name=name,owner_body_id=owner,body_chain=chain,position_m=position,normal_world=normal,
                 offset_m=float(sum(a*b for a,b in zip(normal,position))),collision_masks=[int(model.geom_contype[geom]),int(model.geom_conaffinity[geom])],fixed_to_world=bool(is_fixed),reason=reason)
        (fixed if is_fixed else unresolved).append(row)
    whole=body_collision_bounds(model,data,body_id) if len(finite)==len(physical) else None
    component=None
    if finite:
        if whole is not None:
            lower=list(whole['lower_m']);upper=list(whole['upper_m'])
        else:
            lower=[math.inf]*3;upper=[-math.inf]*3
            for geom in finite:
                local=list(map(float,model.geom_aabb[geom]));rotation=[list(map(float,data.geom_xmat[geom][i:i+3])) for i in (0,3,6)]
                lo,hi=transform_bounds(local[:3],local[3:],rotation,list(map(float,data.geom_xpos[geom])))
                lower=[min(a,b) for a,b in zip(lower,lo)];upper=[max(a,b) for a,b in zip(upper,hi)]
        component=dict(frame='world',lower_m=lower,upper_m=upper,geom_ids=list(finite),scope='finite_components_only_not_whole_asset_envelope')
    extent='unresolved' if unresolved or unsupported else 'finite' if whole is not None else 'fixed_planes_with_finite_components' if finite else 'fixed_planes_only'
    return dict(schema_version='native_collision_inventory_v1',body_id=int(body_id),physical_geom_ids=physical,
                extent_kind=extent,whole_asset_bounds=whole,finite_component_bounds=component,fixed_planes=fixed,
                unresolved_planes=unresolved,unsupported_geom_ids=unsupported,
                scope='complete_native_collision_inventory_not_an_oracle_pass')
