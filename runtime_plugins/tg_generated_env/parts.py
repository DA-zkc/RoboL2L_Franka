"""Resolve approved source part aliases to actual registered native names."""
from task_proposer.contracts import require


def target_state_name(target,assets):
    entity,separator,part=target.partition('.')
    asset=next(a for a in assets if a['entity']==entity)
    if not separator:return entity
    require(part in asset.get('native_parts',{}),'native target part must be explicitly declared: '+target)
    binding=asset['native_parts'][part];name=binding['name'].format(entity=entity)
    require(binding['kind'] in ('site','body'),'unsupported native target part kind')
    if binding['kind']=='site':require(name in [s.format(entity=entity) for s in asset['native_binding']['sites']],'source target site not in native binding')
    else:require(name==asset['native_binding']['body'].format(entity=entity),'unsupported non-root body part target')
    return name if binding['kind']=='site' else entity


def source_part_bindings(binding):
    result={'surface':dict(kind='body',name=binding['body'])}
    for site in binding['sites']:
        require(site.startswith('{entity}_'),'native source site must carry entity namespace')
        result[site.removeprefix('{entity}_')]=dict(kind='site',name=site)
    return result


def collision_bounds_in_frame(model,data,body_id,*,origin,rotation):
    """Bound actual collision geoms directly in a named target frame.

    Transforming an already aggregated world AABB back to a rotated container
    invents extra occupied volume. Here each source local bound is transformed
    exactly once. Bounds remain conservative; no cavity is inferred from them.
    """
    import math
    from task_generator.geometry import transform_bounds
    from .native_domain import native_physical_geoms
    require(0<int(body_id)<model.nbody,'invalid native collision body')
    geoms=native_physical_geoms(model,int(body_id));require(geoms,'missing native collision geometry')
    lower=[math.inf]*3;upper=[-math.inf]*3
    for geom in geoms:
        require(2<=int(model.geom_type[geom])<=7,'unbounded or unsupported collision geometry')
        local=[float(v) for v in model.geom_aabb[geom]]
        world=[[float(data.geom_xmat[geom][3*i+j]) for j in range(3)] for i in range(3)]
        relative=[[sum(float(rotation[k][i])*world[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        center=[sum(float(rotation[k][i])*(float(data.geom_xpos[geom][k])-float(origin[k])) for k in range(3)) for i in range(3)]
        lo,hi=transform_bounds(local[:3],local[3:],relative,center)
        lower=[min(a,b) for a,b in zip(lower,lo)];upper=[max(a,b) for a,b in zip(upper,hi)]
    return dict(lower_m=lower,upper_m=upper,geom_ids=geoms,scope='compiled_collision_bounds_in_supplied_frame_not_cavity_proof')
