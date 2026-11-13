"""Geometry/protocol-backed domains for a source-supported tabletop scene.

Reference coordinates never enter these calculations. These are broad necessary
support-scene bounds, not stable-placement, IK, clearance or calibration proofs.
"""
import ast
import copy
import hashlib
import math
from task_proposer.contracts import require
from .catalog_projection import record_sha256


def workspace_certificate(source_text,source_ref,registration_text,registration_ref):
    values={}
    for node in ast.walk(ast.parse(source_text)):
        if isinstance(node,ast.Assign) and isinstance(node.value,(ast.Tuple,ast.List)):
            for target in node.targets:
                if isinstance(target,ast.Attribute) and target.attr in ('table_full_size','table_offset'):
                    value=list(ast.literal_eval(node.value))
                    require(target.attr not in values or values[target.attr]==value,'ambiguous source workspace declaration')
                    values[target.attr]=value
    function=next(n for n in ast.walk(ast.parse(registration_text)) if isinstance(n,ast.FunctionDef) and n.name=='build_family')
    defaults=dict(zip([arg.arg for arg in function.args.args][-len(function.args.defaults):],[ast.literal_eval(x) for x in function.args.defaults]))
    require(set(values)=={'table_full_size','table_offset'},'source workspace dimensions unavailable')
    return dict(schema_version='tabletop_domain_certificate_v1',table_full_size_m=values['table_full_size'],table_offset_m=values['table_offset'],max_translation_m=defaults['max_translation'],max_rotation_deg=defaults['max_rotation'],source_refs=[source_ref,registration_ref],workspace_source_sha256=hashlib.sha256(source_text.encode()).hexdigest(),registration_source_sha256=hashlib.sha256(registration_text.encode()).hexdigest(),scope='source_table_geometry_and_unchanged_registration_limits_not_calibration')


def layout_domains(task,assets,certificate,source_ref):
    anchor=certificate.get('workspace_anchor','workspace.table')
    require(anchor in ('workspace.table','workspace.world'),'explicit supported workspace anchor required')
    entities={e['id']:e for e in task['entities']};radii={};finite_recommendations=set()
    for name,entity in entities.items():
        asset=assets[entity['asset_ref']];envelope=asset.get('measured_source_envelope')
        require(envelope and type(envelope.get('collision_radius_m')) in (int,float),'actual source collision envelope missing')
        radius=envelope['collision_radius_m'];require(math.isfinite(radius) and radius>0,'invalid source envelope')
        inventory=asset.get('evidence_source_joint_constraints',{}).get('collision_inventory')
        if inventory and inventory.get('extent_kind')!='finite':
            require(anchor=='workspace.world' and asset.get('native_kind')=='fixture','unbounded collision geometry requires explicit fixed world fixture')
            require(any(r['kind']=='fixed_to' and r['subject']==name and r['target']==anchor for r in task['scene']['relations']),'fixed plane layout requires actual fixed world relation')
            require(inventory.get('schema_version')=='native_collision_inventory_v1' and inventory.get('extent_kind')=='fixed_planes_with_finite_components','finite source recommendation unavailable for unresolved collision geometry')
            require(not inventory['unresolved_planes'] and not inventory['unsupported_geom_ids'],'unresolved collision geometry cannot supply finite recommendation')
            planes=inventory['fixed_planes'];finite=inventory['finite_component_bounds']
            require(planes and finite and finite.get('scope')=='finite_components_only_not_whole_asset_envelope','finite source component bounds required')
            require(all(p['fixed_to_world'] is True and p['body_chain'] and all(c['joint_count']==0 and c['weld_id']==0 and c['mocap_id']<0 for c in p['body_chain']) for p in planes),'fixed source plane ancestry proof required')
            plane_ids=[p['geom_id'] for p in planes];finite_ids=finite['geom_ids'];physical=inventory['physical_geom_ids']
            require(len(set(physical))==len(physical) and len(set(plane_ids+finite_ids))==len(plane_ids+finite_ids) and set(plane_ids+finite_ids)==set(physical),'complete source collision inventory partition required')
            lo=finite['lower_m'];hi=finite['upper_m']
            require(finite.get('frame')=='world' and len(lo)==len(hi)==3 and all(type(v) in (int,float) and math.isfinite(v) for v in lo+hi) and all(a<=b for a,b in zip(lo,hi)),'finite ordered source component bounds required')
            radius=math.sqrt(sum(max(abs(a),abs(b))**2 for a,b in zip(lo,hi)))
            require(radius>0,'nonzero finite source components required');finite_recommendations.add(name)
        radii[name]=radius
    parent={}
    for relation in task['scene']['relations']:
        if relation['kind'] in ('on','inside','fixed_to'):
            if relation['target'].startswith('workspace.'):
                require(relation['target']==anchor,'scene relation differs from source workspace anchor')
                if anchor=='workspace.world':
                    require(relation['kind']=='fixed_to' and assets[entities[relation['subject']]['asset_ref']].get('native_kind')=='fixture','world workspace needs an actual fixed fixture; it is not a support surface')
            parent[relation['subject']]=relation['target'].split('.')[0] if not relation['target'].startswith('workspace.') else relation['target']
    for entity,definition in entities.items():
        asset=assets[definition['asset_ref']]
        if anchor=='workspace.table' and entity not in parent and asset.get('native_kind')=='fixture' and asset.get('preassembled_evidence'):
            # A source-certified preassembled fixture already has a fixed world root.
            # This supplies a workspace anchor, not a fabricated surface contact.
            parent[entity]='workspace.table'
    for entity in entities:
        seen=set();current=entity
        while current!=anchor:
            require(current not in seen and current in parent,'source support-scene domain needs an explicit path to its workspace')
            seen.add(current);current=parent[current]
    if anchor=='workspace.table':
        size=certificate['table_full_size_m'];center=certificate['table_offset_m'];top=center[2]
    else:
        recommendation=certificate['recommended_bounds_m']
        lo,hi=recommendation['lower'],recommendation['upper']
        require(len(lo)==len(hi)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in [*lo,*hi]) and all(a<=b for a,b in zip(lo,hi)),'finite ordered source workspace recommendations required')
    height=2*sum(radii.values());rows=[]
    for entity,radius in radii.items():
        ancestors=[];current=parent[entity]
        while current!=anchor:ancestors.append(current);current=parent[current]
        reach=radius+2*sum(radii[name] for name in ancestors)
        if anchor=='workspace.table':
            lower=[center[0]-size[0]/2-reach,center[1]-size[1]/2-reach,top-height]
            upper=[center[0]+size[0]/2+reach,center[1]+size[1]/2+reach,top+height]
        else:
            lower=[x-reach for x in lo];upper=[x+reach for x in hi]
        unbounded=anchor=='workspace.world' or any(assets[entities[name]['asset_ref']].get('native_kind')=='fixture' for name in [entity,*ancestors])
        position=dict(entity=entity,field='position_m',lower=[None]*3 if unbounded else lower,upper=[None]*3 if unbounded else upper,unit='m',source_ref=source_ref)
        if unbounded:position.update(open_bound_basis='Actual fixed world-root source supplies no scalar position limit; support/attachment, camera visibility and task-interaction reach remain native checks.',recommended_lower=lower,recommended_upper=upper)
        if finite_recommendations.intersection([entity,*ancestors]):
            position['open_bound_basis']+=' Recommendation uses actual finite_components_only_not_whole_asset_envelope; fixed infinite planes remain in physics, and this is not reachability or complete asset bounds.'
        rows.append(position)
        bounds=[('rpy_rad',[-math.pi]*3,[math.pi]*3,'rad'),('position_radius_m',[0.],[certificate['max_translation_m']/2],'m'),('rotation_radius_rad',[0.],[math.radians(certificate['max_rotation_deg'])/2],'rad')]
        rows.extend(dict(entity=entity,field=field,lower=lo,upper=hi,unit=unit,source_ref=source_ref) for field,lo,hi,unit in bounds)
    return rows


def attach_source_domains(catalog,annotations,inventory,certificate):
    """Create fresh pending domain profiles without changing old source artifacts."""
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    for mid,asset in native['assets'].items():
        require(asset['asset_ref'] in inventory['records'],'source envelope inventory missing asset '+asset['asset_ref'])
        envelope=inventory['records'][asset['asset_ref']]
        require(envelope['source_hashes']==asset['source_hashes'],'source envelope belongs to different source bytes')
        asset['measured_source_envelope']=copy.deepcopy(envelope)
        digest=record_sha256(asset);semantic['assets'][mid]['native_sha256']=digest
        for p in semantic['profiles'].values():
            if p['native_kind']=='asset' and p['native_ref']==mid:
                p['native_sha256']=digest
                p['profile']['parameters']={key:copy.deepcopy(envelope[key]) for key in ('collision_lower_m','collision_upper_m','collision_radius_m')}
                p['profile']['parameters']['frame']='asset_root_source_zero_joint_pose_for_bounds_full_joint_radius_for_envelope'
    source_refs=certificate['source_refs']
    workspace='workspace:source_geometry/'+record_sha256(certificate)
    initialization='initialization:source_small_pose/'+record_sha256(certificate)
    replacements={}
    for key,row in list(semantic['profiles'].items()):
        kind=row['profile']['kind']
        if kind in ('workspace','initialization'):
            replacements[key]=workspace if kind=='workspace' else initialization
            semantic['profiles'].pop(key);native['profiles'].pop(row['native_ref'],None)
    for key,kind in ((workspace,'workspace'),(initialization,'initialization')):
        profile=dict(source_refs=source_refs,calibration_status='pending',enabled=False,pending_calibration_reason='New geometry/protocol domain scope needs applicable real calibration.',domain_certificate=certificate)
        native['profiles'][key]=profile
        semantic['profiles'][key]=dict(native_kind='profile',native_ref=key,native_sha256=record_sha256(profile),profile=dict(id=key,kind=kind,summary='Measured source geometry and unchanged registration domain; recommendations are separate; real seed checks required.',source_refs=source_refs),parameter_domains=[],locked_constraints=['Support-scene bounds are necessary envelopes, not stability, reachability or collision proofs.'])
        if kind=='workspace':semantic['profiles'][key]['domain_recipe']=dict(kind='source_supported_tabletop_v1' if certificate.get('workspace_anchor','workspace.table')=='workspace.table' else 'source_supported_workspace_v1',certificate=certificate)
    def replace(value):
        if isinstance(value,dict):return {replacements.get(k,k):replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(v) for v in value]
        return replacements.get(value,value) if isinstance(value,str) else value
    for row in semantic['structures'].values():row['required_profiles']=replace(row['required_profiles'])
    semantic['source_refs']=sorted(set(semantic['source_refs'])|set(source_refs));semantic['revision']+=':geometry-domains-v1'
    return dict(native_catalog=native,annotations=semantic,profile_replacements=replacements)
