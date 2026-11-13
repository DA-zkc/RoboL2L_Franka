"""Adapt existing source records through one data path, without running tasks.

Historical checker configurations supply explicit role/part/goal declarations,
not production proposals, certified quantity bounds, or calibration evidence.
Resolved poses are reference orientations only; never inferred hard domains.
"""
import copy
from .catalog_projection import project_catalog,record_sha256
from task_proposer.contracts import require,validate_document
from runtime_plugins.tg_generated_env.composition import condition_family


def insertion_source_profile(profile):
    """Reference projection: fitted overlap, not an invented through-face task.

    The minimum engagement uses actual bore thickness less the existing source
    seating tolerance. This does not alter collision, axis or radial tolerances.
    """
    from runtime_plugins.tg_generated_env.apertures import validate_aperture_profile
    result=copy.deepcopy(profile)
    if result.get('aperture_relation')=='inserted_overlap':
        validate_aperture_profile('F06',result);return result
    depth=2*profile['aperture_half_thickness_m']-profile['seat_tolerance_m']
    require(depth>0,'source seating tolerance cannot establish positive insertion overlap')
    result.update(aperture_relation='inserted_overlap',min_insertion_depth_m=depth,
        require_seat_support=profile.get('require_seat_support',True),
        insertion_relation_provenance=dict(source_refs=copy.deepcopy(profile['source_refs']),
            geometry_refs=copy.deepcopy(profile['geometry_refs']),
            original_profile_sha256=record_sha256(profile),
            original_aperture_relation=profile.get('aperture_relation','legacy_through'),
            derivation='2 * source aperture_half_thickness_m - existing seat_tolerance_m',
            source_aperture_half_thickness_m=profile['aperture_half_thickness_m'],
            source_seat_tolerance_m=profile['seat_tolerance_m'],
            scope='explicit reference assembly relation; original coarse position predicate is not geometry proof'))
    if result.get('calibration_status')=='calibrated' or result.get('calibration_refs'):
        result.update(enabled=False,calibration_status='pending',calibration_refs=[])
    validate_aperture_profile('F06',result)
    return result


def annotate_source_record(catalog,config):
    validate_document('resolved_config_v1',config)
    native=copy.deepcopy(catalog);resolved=copy.deepcopy(config);task=resolved['definition']
    require(len(task['references'])==1,'source record requires one explicit reference graph')
    for condition in task['goal']['conditions']:
        if condition['predicate']=='inserted':
            key=condition['profile_ref'];native['profiles'][key]=insertion_source_profile(native['profiles'][key])
    reference=task['references'][0];original=native['structures'][reference['structure_id']]
    require(original['family']==task['family'] and set(reference['source_refs'])<=set(original['source_refs']),'source record family/provenance mismatch')
    kinds={task['runtime_profile']:'runtime',task['verification_profile']:'verification',task['scene']['workspace_profile']:'workspace',task['initialization']['profile_ref']:'initialization',task['goal']['checker_profile']:'checker'}
    kinds.update({c['profile_ref']:'goal' for c in task['goal']['conditions']});kinds.update({p:'checker' for p in task['goal']['process_constraints']})
    ids={old:kind+':source_record/'+record_sha256(native['profiles'][old]) for old,kind in kinds.items()}
    def replace(value):
        if isinstance(value,dict):return {ids.get(k,k):replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(v) for v in value]
        return ids.get(value,value) if isinstance(value,str) else value
    native['profiles']={ids[old]:replace(native['profiles'][old]) for old in kinds}
    resolved=replace(resolved);task=resolved['definition'];reference=task['references'][0]
    annotations=dict(schema_version='native_semantic_annotations_v1',revision='source_record:seed-capabilities-v1:'+record_sha256(dict(catalog=catalog,config=config)),source_refs=sorted({r for a in native['assets'].values() for r in a['source_refs']}|set(original['source_refs'])),assets={},profiles={},structures={})
    safe_parameters={'aperture_relation','min_insertion_depth_m','require_seat_support','lift_clearance_m','support_height_m','cavity_lower_m','cavity_upper_m','max_penetration_m','mechanism','joint_ref','joint_type','axis','limits','target_interval','state_label','require_released','aperture_role','aperture_shape','aperture_center_m','aperture_rotation','aperture_half_extents_m','aperture_radius_m','aperture_half_thickness_m','min_axis_alignment','min_through_m','clearance_margin_m','geometry_tolerance_m','max_pair_penetration_m','stable_duration_s','max_linear_speed_m_s','max_angular_speed_rad_s','region_xy_lower_m','region_xy_upper_m','max_lift_m'}
    for old,kind in kinds.items():
        key=ids[old];row=native['profiles'][key]
        annotations['profiles'][key]=dict(native_kind='profile',native_ref=key,native_sha256=record_sha256(row),profile=dict(id=key,kind=kind,summary='Exact historical source profile; pending status and original evidence scope preserved.',source_refs=row['source_refs']),parameter_domains=[],locked_constraints=['No hard parameter domain is inferred from reference point values.'])
        annotations['profiles'][key]['profile']['parameters']={k:copy.deepcopy(v) for k,v in row.items() if k in safe_parameters}
        if row.get('aperture_relation')=='inserted_overlap':annotations['profiles'][key]['profile']['summary']='Source-derived insertion overlap relation; original source geometry and explicit reference seating choices preserved.'
    source_assets=native['assets'];native['assets']={};asset_entities={}
    source_runtime=copy.deepcopy(native['runtime_lock'])
    native['runtime_lock']={k:v for k,v in source_runtime.items() if k in ('robot','mujoco','robosuite','aspire_commit','libero_commit')}
    for binding in resolved['asset_bindings']:
        asset=source_assets[binding['manifest_id']];require(asset['asset_ref']==binding['asset_ref'],'source asset identity mismatch')
        digest=record_sha256(asset);mid='manifest:source_record/'+digest;binding['manifest_id']=mid
        asset=copy.deepcopy(asset);original_ref=asset['asset_ref'];asset['asset_ref']=original_ref+':record-'+digest[:16]
        binding['asset_ref']=asset['asset_ref']
        for entity in task['entities']:
            if entity['id']==binding['entity']:entity['asset_ref']=asset['asset_ref']
        native['assets'][mid]=asset;asset_entities.setdefault(mid,[]).append(binding['entity'])
    for mid,asset in native['assets'].items():
        require(asset.get('native_binding') and asset.get('source_hashes'),'measured native source binding missing')
        physical='physical:source_record/'+record_sha256(asset);refs=asset['source_refs']
        annotations['profiles'][physical]=dict(native_kind='asset',native_ref=mid,native_sha256=record_sha256(asset),profile=dict(id=physical,kind='physical',summary='Actual source collision/body/joint record; not a generalized calibration.',source_refs=refs),parameter_domains=[],locked_constraints=['Preserve source physical properties and named native geometry.'])
        parts=[]
        bindings=asset['native_binding']
        for name,part in asset.get('native_parts',{}).items():
            require(part['kind'] in ('body','site','geom'),'source part requires explicit body/site/geom binding')
            parts.append(dict(name=name,kind=part['kind'] if part['kind']!='geom' else 'region',affordances=[],profile_ref=physical,native_kind=part['kind'],native_ref=part['name']))
        if not any(p['native_kind']=='body' for p in parts):parts.append(dict(name='body',kind='body',affordances=[],profile_ref=physical,native_kind='body',native_ref=bindings['body']))
        for joint in asset.get('scalar_joints',[]):
            parts.append(dict(name=joint['joint_ref'],kind='joint',affordances=[],profile_ref=physical,native_kind='joint',native_ref=joint['joint_ref'],unit='m' if joint['joint_type']=='slide' else 'rad'))
        names=asset_entities[mid];entities=[e for e in task['entities'] if e['id'] in names]
        orientation=next(p['rpy_rad'] for p in resolved['initialization_parameters'] if p['entity']==names[0])
        from .seed_capabilities import source_seed_capability
        capability=source_seed_capability(asset,source_roots=native.get('asset_roots',()))
        semantics=dict(source_ref=refs[0],affordances=sorted({a for e in entities for a in e['affordance_refs']}),physical_definition_ref=physical,native_orientation_rpy_rad=orientation,allowed_vary=capability['allowed_vary'],parts=parts,orientation_scope='historical_source_control_initialization_reference_not_a_hard_domain',historical_control_allowed_vary=copy.deepcopy(task['initialization']['allowed_vary']),seed_capability=capability)
        annotations['profiles'][physical]['profile'].setdefault('parameters',{})['seed_capability']=copy.deepcopy(capability)
        annotations['assets'][mid]=dict(native_sha256=record_sha256(asset),semantics=semantics)
    role_entities={r['role']:r['entities'] for r in reference['role_bindings']}
    entity_roles={e:role for role,names in role_entities.items() for e in names}
    require(all(e['id'] in entity_roles or e['role']=='distractor' for e in task['entities']),'source record omits entity role')
    def role_endpoint(endpoint):
        if endpoint is None:return None
        entity,sep,part=endpoint.partition('.')
        return entity_roles.get(entity,entity)+(sep+part if sep else '')
    goal=copy.deepcopy(task['goal'])
    for c in goal['conditions']:c['subject']=role_endpoint(c['subject']);c['target']=role_endpoint(c['target'])
    source_graph=copy.deepcopy(original.get('operation_graph',{}));nodes=source_graph.get('nodes',[])
    if not nodes:
        nodes=[dict(id='source_operation_'+str(i),family=condition_family(c,native['profiles']),roles=sorted({entity_roles[c['subject']]}|({entity_roles[c['target'].split('.')[0]]} if c['target'] and not c['target'].startswith('workspace.') else set())),completion_condition_ids=[c['id']]) for i,c in enumerate(task['goal']['conditions'])]
        source_graph=dict(nodes=nodes,edges=[])
    else:
        source_nodes=original.get('native_goal_nodes',[])
        for node in nodes:
            templates=[r for r in source_nodes if r['id']==node['id']]
            matched=[]
            for c in goal['conditions']:
                for template in templates:
                    target=template.get('target_role')
                    if target and template.get('target_part'):target+='.'+template['target_part']
                    if c['predicate']==template['predicate'] and c['subject']==template['subject_role'] and c['target']==target:matched.append(c['id'])
            require(matched,'source operation has no explicit goal mapping');node['completion_condition_ids']=matched
    roles=[]
    for role,names in role_entities.items():
        affordances=set.intersection(*(set(e['affordance_refs']) for e in task['entities'] if e['id'] in names))
        roles.append(dict(role=role,required_affordances=sorted(affordances),min_count=len(names),max_count=len(names)))
    sid='structure:source_record/'+record_sha256(dict(original=original,goal=goal,roles=roles));reference['structure_id']=sid
    record=copy.deepcopy(original);record['operation_graph']=source_graph
    native['structures']={sid:record}
    structure=dict(structure_id=sid,family=task['family'],source_refs=original['source_refs'],components=sorted({n['family'] for n in nodes}),goal_modes=[goal['mode']],allowed_changes=['Source-grounded composition and quantity changes require the composable scope and real scene verification.'],roles=roles,initial_conditions=task['initialization']['required_initial_conditions'],operation_graph=source_graph,goal_template=goal,fixed_requirements=['Historical source checker scene; not a complete benchmark or a task solution.','Preserve every supplied source/background entity and physical record.'])
    required=[task['runtime_profile'],task['scene']['workspace_profile'],task['initialization']['profile_ref'],task['verification_profile']]
    annotations['structures'][sid]=dict(native_sha256=record_sha256(record),structure=structure,required_profiles=required)
    projection=project_catalog(native,annotations)
    return dict(native_catalog=native,annotations=annotations,reference_config=resolved,catalog_projection=projection,source_record_only=True,source_runtime_lock=source_runtime)


def project_insertion_relations(catalog,annotations,configs):
    """Version reference goals and both projections together; no runtime evidence."""
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    ids={}
    for config in configs:
        for condition in config['definition']['goal']['conditions']:
            if condition['predicate']!='inserted':continue
            old=condition['profile_ref']
            if old in ids:continue
            profile=insertion_source_profile(native['profiles'][old])
            new='goal:source_insertion/'+record_sha256(profile);ids[old]=new
            native['profiles'][new]=profile
            wrapper=copy.deepcopy(semantic['profiles'][old]);wrapper.update(native_ref=new,native_sha256=record_sha256(profile))
            wrapper['profile']['id']=new
            wrapper['profile']['summary']='Source-derived insertion overlap relation; explicit reference projection, not an exact copy of the original coarse success predicate.'
            wrapper['profile'].setdefault('parameters',{}).update({k:profile[k] for k in ('aperture_relation','min_insertion_depth_m','require_seat_support')})
            semantic['profiles'][new]=wrapper
    def replace(value):
        if isinstance(value,dict):return {ids.get(k,k):replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(v) for v in value]
        return ids.get(value,value) if isinstance(value,str) else value
    # Structures carry goal templates in their public annotation; rebind all
    # references and measured row hashes, leaving physical assets unchanged.
    native['structures']=replace(native['structures']);semantic['structures']=replace(semantic['structures'])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    return native,semantic,[replace(config) for config in configs]
