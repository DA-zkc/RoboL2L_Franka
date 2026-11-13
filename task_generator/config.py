"""Resolve only explicit, version-locked native catalog bindings."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import copy
import math
import re
from task_proposer.contracts import require, validate_document

from runtime_plugins.tg_generated_env.articulated import MECHANISMS, validate_articulation

from .capabilities import BASE_PREDICATES
SUPPORTED = BASE_PREDICATES


def resolve_bindings(config, catalog, *, mode="production"):
    require(mode in ("production","calibration"),"invalid native build mode")
    validate_document('resolved_config_v1',config)
    task=config['definition'];family=task['family']
    require(family in SUPPORTED or family=='Mix',f'unsupported native family: {family}')
    require(len(task['references'])==1 or task.get('composition'),'multiple sources require explicit composition')
    structure=catalog['structures'][task['references'][0]['structure_id']]
    require((structure['family']==family or task.get('composition')) and structure['source_refs'],'structure family/source mismatch')
    conditions=task['goal']['conditions']
    limit=structure.get('generation_limits',{}).get('max_conditions',structure.get('max_conditions'))
    if not task.get('composition'):
        require(limit is None or len(conditions)<=limit,'source does not support this target multiplicity')
    if task.get('composition'):
        from runtime_plugins.tg_generated_env.composition import validate_composition
        condition_families=validate_composition(task,catalog['structures'],catalog['profiles'])
    elif family=='Mix':
        from runtime_plugins.tg_generated_env.composition import validate_mix_graph
        condition_families=validate_mix_graph(task,structure,catalog['profiles'])
    else:condition_families={c['id']:family for c in conditions}
    names={e['id'] for e in task['entities']}
    for c in conditions:
        leaf_family=condition_families[c['id']]
        require(c['predicate']==SUPPORTED[leaf_family] and (task.get('composition') or c['predicate'] in structure['predicates']),'unsupported native predicate/core')
        if leaf_family=='F05':require(c['target'] is not None and c['target'].startswith('workspace.'),'push target must use explicit world workspace region profile')
        elif leaf_family in MECHANISMS:require(c['target'] is None or c['target'].split('.')[0]==c['subject'],'articulated goal must bind subject mechanism')
        else:require(c['target'] is None if leaf_family=='F01' else c['target'] is not None and c['target'].split('.')[0] in names and c['target'].split('.')[0]!=c['subject'],'unsupported native goal target')
    for p in config['initialization_parameters']:
        allowed=task['initialization']['allowed_vary']
        require((p['position_radius_m']==0 or 'object_xy' in allowed) and (p['rotation_radius_rad']==0 or 'object_yaw' in allowed),'undeclared initialization variation')
        require(not any(j['range_rad_or_m'][0]!=j['range_rad_or_m'][1] for j in p['joints']) or 'articulation_qpos' in allowed,'undeclared joint variation')
    require('F05' in condition_families.values() or not task['goal']['process_constraints'],'native process monitor unavailable')
    roles=task['references'][0]['role_bindings']
    require(set(x['role'] for x in roles)==set(structure['roles']),'source role graph mismatch')
    grounded={e for ref in task['references'] for r in ref['role_bindings'] for e in r['entities']}
    require(all(e['id'] in grounded or e['role']=='distractor' for e in task['entities']),'ungrounded entity')
    mechanism_subjects={c['subject'] for c in conditions if condition_families[c['id']] in MECHANISMS}
    bindings=[];assets=[]
    for binding in config['asset_bindings']:
        name=binding['entity'];require(re.fullmatch('[a-z][a-z0-9_]*',name),'unsafe native entity identifier')
        asset=copy.deepcopy(catalog['assets'][binding['manifest_id']])
        require(asset['status'] in ('enabled','candidate_only'),'native asset must be enabled')
        require(asset.get('units')=='m_kg_s' and asset.get('source_hashes') and asset.get('collision_geometry') is True and asset.get('runtime_compatible') is True,'native asset physical/source/unit binding incomplete')
        require(asset['asset_ref']==binding['asset_ref'] and asset['source_refs'],'asset provenance mismatch')
        require(re.fullmatch('[a-z][a-z0-9_]*',asset['category']),'unsafe native asset category')
        native=asset['native_binding']
        if name in mechanism_subjects or asset.get('scalar_joints') or (asset.get('native_kind')=='fixture' and native['joints']):
            require(asset.get('native_kind')=='fixture','articulated mechanism must retain fixed source fixture base')
            scalar=asset.get('scalar_joints',[])
            require(scalar,'source scalar joint declarations missing')
            for joint in scalar:
                mechanism_family=next((f for f,(mechanism,_) in MECHANISMS.items() if mechanism==joint.get('mechanism')),None)
                targeted=any(c['subject'].split('.')[0]==name and c['predicate']=='joint_in_state' and catalog['profiles'][c['profile_ref']]['joint_ref'].format(entity=name)==joint['joint_ref'].format(entity=name) for c in conditions)
                if targeted or mechanism_family is not None:
                    require(mechanism_family is not None,'unresolved source scalar mechanism')
                    validate_articulation(mechanism_family,dict(joint,target_interval=joint.get('target_interval',joint['limits']),state_label=joint.get('state_label','position'),require_released=joint.get('require_released',False)))
                else:
                    # Background joints need exact physical bindings, not invented goal semantics.
                    require(joint.get('joint_type') in ('slide','hinge') and joint.get('source_refs') and joint.get('geometry_refs'),'background source scalar physical evidence missing')
                    axis=joint.get('axis',[]);limits=joint.get('limits',[])
                    require(len(axis)==3 and all(type(v) in (int,float) and math.isfinite(v) for v in axis) and math.isclose(sum(v*v for v in axis),1.,abs_tol=1e-9),'invalid background source scalar axis')
                    require(len(limits)==2 and all(type(v) in (int,float) and math.isfinite(v) for v in limits) and limits[0]<limits[1],'invalid background source scalar limits')
                require(joint['joint_ref'].format(entity=name) in [x.format(entity=name) for x in native['joints']],'scalar joint not in native binding')
            init=next(p for p in config['initialization_parameters'] if p['entity']==name)
            declared={j['joint_ref'].format(entity=name):j for j in scalar}
            require(len(declared)==len(scalar) and set(declared)=={j.format(entity=name) for j in native['joints']},'complete source scalar joint declarations required')
            require({j['joint_ref'] for j in init['joints']}==set(declared),'complete scalar joint initialization required')
            for joint in init['joints']:
                lo,hi=declared[joint['joint_ref']]['limits'];a,b=joint['range_rad_or_m']
                require(lo<=a<=b<=hi and (joint['distribution']!='constant' or a==b),'joint initialization outside source limits')
        bindings.append(dict(entity=name,body=native['body'].format(entity=name),**{k:[s.format(entity=name) for s in native[k]] for k in ('joints','sites','geoms')}))
        assets.append(dict(entity=name,manifest_id=binding['manifest_id'],**asset))
    from runtime_plugins.tg_generated_env.goal_regions import validate_public_goal_region
    public_regions=[validate_public_goal_region(c['id'],catalog['profiles'][c['profile_ref']],task['instruction']) for c in conditions if catalog['profiles'][c['profile_ref']].get('public_region')]
    from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile
    workspace=validate_workspace_profile(catalog['profiles'][task['scene']['workspace_profile']],config.get('workspace_parameters'))
    from runtime_plugins.tg_generated_env.initialization import validate_initial_relations
    initial_relations=validate_initial_relations(task['scene']['relations'],assets,workspace_anchor='workspace.table' if workspace is None else workspace['anchor'])
    required={config[k] for k in ('runtime_profile','checker_profile','verification_profile')}
    required|={task['scene']['workspace_profile'],task['initialization']['profile_ref']}
    required|={c['profile_ref'] for c in conditions}
    required|=set(task['goal']['process_constraints'])
    profiles={ref:copy.deepcopy(catalog['profiles'][ref]) for ref in sorted(required)}
    from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles
    profiles=bind_condition_profiles(task,catalog['structures'],assets,profiles)
    require(all(p['source_refs'] for p in profiles.values()),'profile provenance missing')
    require(all(p.get('status') not in ('disabled','unavailable') for p in profiles.values()),'native profile disabled')
    for c in conditions:
        leaf_family=condition_families[c['id']]
        p=condition_profile(profiles,c)
        fields={'F01':['lift_clearance_m','support_height_m'],'F02':[], 'F03':['cavity_lower_m','cavity_upper_m','max_penetration_m']}.get(leaf_family,[])
        require(all(k in p for k in fields),'native leaf profile geometry missing')
        if leaf_family in ('F06','F07','F08'):
            from runtime_plugins.tg_generated_env.apertures import validate_aperture_profile
            validate_aperture_profile(leaf_family,p)
            if leaf_family in ('F06','F08'):
                target=c['target'].split('.')[0];asset=next(a for a in assets if a['entity']==target)
                require(asset.get('native_kind')=='fixture','source insertion/hanging support must already be fixed and ready')
        if leaf_family=='F04':
            from runtime_plugins.tg_generated_env.stack_push import validate_stack_profile
            validate_stack_profile(p)
            pair={c['subject'],c['target'].split('.')[0]}
            require(all(a.get('native_kind','object')=='object' and len(a['native_binding']['joints'])==1 for a in assets if a['entity'] in pair),'stacking requires free rigid source objects')
        if leaf_family=='F05':
            from runtime_plugins.tg_generated_env.stack_push import validate_push_profile
            require(p.get('process_profile') in task['goal']['process_constraints'],'push process profile not approved')
            process=condition_profile(profiles,c,ref=p['process_profile'])
            require(process.get('type')=='native_push_monitor_v1','unsupported push process implementation')
            validate_push_profile(dict(process,**p))
        if leaf_family in MECHANISMS:
            validate_articulation(leaf_family,p)
            asset=next(a for a in assets if a['entity']==c['subject'])
            joint=next((j for j in asset['scalar_joints'] if j['joint_ref'].format(entity=c['subject'])==p['joint_ref']),None)
            require(joint is not None,'goal scalar joint not bound to subject')
            require(all(joint[k]==p[k] for k in ('mechanism','joint_type','axis','limits')),'goal/source mechanism binding mismatch')
        def finite(x):return type(x) in (int,float) and math.isfinite(x)
        if leaf_family=='F01':
            require(finite(p['lift_clearance_m']) and p['lift_clearance_m']>0 and finite(p['support_height_m']),'invalid lift clearance profile')
        if leaf_family=='F03':
            lo,hi=p['cavity_lower_m'],p['cavity_upper_m']
            require(len(lo)==len(hi)==3 and all(finite(x) for x in lo+hi) and all(a<b for a,b in zip(lo,hi)),'invalid cavity geometry profile')
            require(finite(p['max_penetration_m']) and p['max_penetration_m']>=0,'invalid cavity penetration cap')
    if 'F05' in condition_families.values():require({condition_profile(profiles,c)['process_profile'] for c in conditions if condition_families[c['id']]=='F05'}==set(task['goal']['process_constraints']),'unused/unbound push process constraint')
    if 'F04' in condition_families.values():
        from runtime_plugins.tg_generated_env.stack_push import stack_support_order
        stack_support_order(conditions,profiles)
    require(catalog['runtime_lock'].get('robot')=='MountedPanda','native runtime requires fixed-base MountedPanda')
    return dict(binding_map=bindings,assets=assets,profiles=profiles,structure=copy.deepcopy(structure),condition_families=condition_families,initial_relations=initial_relations,public_goal_regions=public_regions,**({} if workspace is None else {'workspace':workspace}))
