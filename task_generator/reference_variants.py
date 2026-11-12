"""Data-only composition of source controls for the common acceptance matrix.

This is not a production task generator. It preserves actual source objects,
backgrounds, named geometry and goal semantics while instantiating source stages.
No runtime, calibration or success receipt is fabricated.
"""
import copy
import math
import re
from .catalog_projection import record_sha256
from .config import resolve_bindings
from task_proposer.contracts import require,validate_document


def translate_world_profile(profile, shift):
    """Move explicit world-frame goals; body-local functional geometry stays local."""
    require(len(shift)==3 and all(type(v) in (int,float) and math.isfinite(v) for v in shift),
            'finite three-dimensional composition translation required')
    result=copy.deepcopy(profile)
    for key in ('region_xy_lower_m','region_xy_upper_m'):
        if key in result:result[key]=[v+shift[i] for i,v in enumerate(result[key])]
    if 'support_height_m' in result:result['support_height_m']+=shift[2]
    marker=result.get('public_region')
    if marker:
        marker['translation_m']=[v+shift[i] for i,v in enumerate(marker['translation_m'])]
        marker['support_height_m']+=shift[2]
    provenance=result.get('region_provenance',{})
    if 'workspace_translation_m' in provenance:
        provenance['workspace_translation_m']=[v+shift[i] for i,v in enumerate(provenance['workspace_translation_m'])]
    return result


def compose_reference_configs(configs,catalog,annotations,*,task_id,translations):
    require(len(configs)==len(translations) and configs,'explicit reference placement data required')
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    result=copy.deepcopy(configs[0]);task=result['definition'];all_entities=[];all_conditions=[];all_relations=[];all_references=[];all_initial=[];all_bindings=[];stages=[];dependencies=[];orders=[];process=[];instructions=[];families=set();initial_requirements=set();allowed=set()
    for index,(original,shift) in enumerate(zip(configs,translations)):
        source=copy.deepcopy(original);old_task=source['definition'];prefix='component_'+str(index)+'_'
        names={e['id']:prefix+e['id'] for e in old_task['entities']};condition_ids={c['id']:prefix+c['id'] for c in old_task['goal']['conditions']}
        old_sid=old_task['references'][0]['structure_id'];base_sid=old_sid if old_sid.endswith(':composable-v1') else old_sid+':composable-v1'
        require(base_sid in native['structures'] and base_sid in semantic['structures'],'composable source scope missing')
        leaf_refs={c['profile_ref'] for c in old_task['goal']['conditions']}|set(old_task['goal']['process_constraints'])
        profile_ids={ref:ref+':binding-'+record_sha256(dict(names=names,conditions=condition_ids,translation_m=shift))[:16] for ref in leaf_refs}
        def replace(value):
            if isinstance(value,dict):return {k:(v if k in ('role','predicate','family','allowed_vary') else replace(v)) for k,v in value.items()}
            if isinstance(value,list):return [replace(v) for v in value]
            if not isinstance(value,str):return value
            if value in profile_ids:return profile_ids[value]
            if value in condition_ids:return condition_ids[value]
            if value in names:return names[value]
            for old,new in sorted(names.items(),key=lambda item:-len(item[0])):
                if value.startswith(old+'_') or value.startswith(old+'.'):return new+value[len(old):]
            return value
        for old,new in profile_ids.items():
            profile=translate_world_profile(replace(native['profiles'][old]),shift);profile.update(calibration_status='pending',calibration_refs=[],enabled=False)
            native['profiles'][new]=profile
            wrapper=copy.deepcopy(semantic['profiles'][old]);wrapper['native_ref']=new;wrapper['native_sha256']=record_sha256(profile);wrapper['profile']['id']=new;wrapper['profile']['summary']='Source profile with explicit new named-entity binding; no new calibration claimed.'
            if 'parameters' in wrapper['profile']:wrapper['profile']['parameters']=translate_world_profile(replace(wrapper['profile']['parameters']),shift)
            semantic['profiles'][new]=wrapper
        source=replace(source);current=source['definition'];sid=base_sid+':binding-'+record_sha256(dict(profiles=profile_ids))[:16]
        record=copy.deepcopy(native['structures'][base_sid]);record.update(enabled=False,calibration_status='pending',calibration_refs=[]);native['structures'][sid]=record
        annotation=copy.deepcopy(semantic['structures'][base_sid]);annotation['structure']['structure_id']=sid
        for condition in annotation['structure']['goal_template']['conditions']:condition['profile_ref']=profile_ids.get(condition['profile_ref'],condition['profile_ref'])
        annotation['structure']['goal_template']['process_constraints']=[profile_ids.get(p,p) for p in annotation['structure']['goal_template']['process_constraints']]
        annotation['native_sha256']=record_sha256(record);semantic['structures'][sid]=annotation
        reference=current['references'][0];reference['structure_id']=sid;all_references.append(reference)
        old_roles={r['role']:r['entities'] for r in original['definition']['references'][0]['role_bindings']}
        def expand(value):
            if value is None:return [None]
            head,sep,tail=value.partition('.')
            return [e+(sep+tail if sep else '') for e in old_roles.get(head,[head])]
        mapped={}
        for template in semantic['structures'][base_sid]['structure']['goal_template']['conditions']:
            mapped[template['id']]=[condition_ids[c['id']] for c in original['definition']['goal']['conditions'] if c['predicate']==template['predicate'] and c['profile_ref']==template['profile_ref'] and c['subject'] in expand(template['subject']) and c['target'] in expand(template['target'])]
        graph=annotation['structure']['operation_graph'];stage_ids={n['id']:prefix+'stage_'+n['id'] for n in graph['nodes']}
        for node in graph['nodes']:
            families.add(node['family']);cids=[cid for template in node['completion_condition_ids'] for cid in mapped[template]]
            require(cids,'source stage condition mapping missing')
            stages.append(dict(stage_id=stage_ids[node['id']],family=node['family'],condition_ids=cids,source_structure_id=sid,source_operation_id=node['id'],role_bindings=copy.deepcopy(reference['role_bindings']),change_reason='Instantiate this actual source operation with explicit named entities for acceptance variation.'))
        dependencies.extend(dict(before=stage_ids[a],after=stage_ids[b],basis_ref=reference['source_refs'][0]) for a,b in graph['edges'])
        for p in source['initialization_parameters']:p['position_m']=[x+delta for x,delta in zip(p['position_m'],shift)]
        instruction=original['definition']['instruction']
        for old,new in sorted(names.items(),key=lambda item:-len(item[0])):instruction=re.sub(r'\b'+re.escape(old)+r'\b',new,instruction)
        instructions.append(instruction);all_entities+=current['entities'];all_conditions+=current['goal']['conditions'];all_relations+=current['scene']['relations'];all_initial+=source['initialization_parameters'];all_bindings+=source['asset_bindings'];orders+=current['goal']['order_edges'];process+=current['goal']['process_constraints'];initial_requirements.update(current['initialization']['required_initial_conditions']);allowed.update(current['initialization']['allowed_vary'])
    task.update(task_id=task_id,family=next(iter(families)) if len(families)==1 else 'Mix',instruction=' '.join(instructions),entities=all_entities,references=all_references,composition=dict(schema_version='task_composition_v1',stages=stages,dependencies=dependencies))
    task['scene']['relations']=all_relations
    task['initialization']['required_initial_conditions']=sorted(initial_requirements);task['initialization']['allowed_vary']=sorted(allowed)
    # One gripper cannot simultaneously hold several independently lifted objects.
    mode='achievement_set' if len(all_conditions)>1 and all(c['predicate']=='lifted_held' for c in all_conditions) else ('ordered_events' if orders else configs[0]['definition']['goal']['mode'])
    task['goal'].update(conditions=all_conditions,order_edges=orders,process_constraints=sorted(set(process)),mode=mode)
    result['initialization_parameters']=all_initial;result['asset_bindings']=all_bindings
    workspace=task['scene']['workspace_profile'];result['parameter_sources']=[dict(json_pointer='/initialization_parameters/'+str(i),source_ref=workspace,kind='hard_profile',explanation='Actual source geometry/protocol domain; acceptance variation, not qualification.') for i,_ in enumerate(all_initial)]
    for i,p in enumerate(all_initial):
        binding=next(b for b in all_bindings if b['entity']==p['entity']);physical=semantic['assets'][binding['manifest_id']]['semantics']['physical_definition_ref']
        if p['joints']:result['parameter_sources'].append(dict(json_pointer='/initialization_parameters/'+str(i)+'/joints',source_ref=physical,kind='hard_profile',explanation='Actual source geometry/protocol domain; acceptance variation, not qualification.'))
    validate_document('resolved_config_v1',result);resolve_bindings(result,native,mode='calibration')
    return dict(config=result,native_catalog=native,annotations=semantic)


def write_reference_matrix(repository, output_directory, *, catalog_override=None, annotations_override=None, config_overrides=None):
    """Write 13 actual controls and 13 compositional candidates, without qualification."""
    import hashlib
    import json
    from pathlib import Path
    root=Path(repository);out=Path(output_directory);out.mkdir(parents=True,exist_ok=True)
    read=lambda path:json.loads(Path(path).read_text())
    catalog=copy.deepcopy(catalog_override) if catalog_override is not None else read(root/'catalogs/unified/native-catalog-v1.json')
    annotations=copy.deepcopy(annotations_override) if annotations_override is not None else read(root/'catalogs/unified/annotations-v1.json')
    records=read(root/'catalogs/unified/reference-config-index-v1.json')['records']
    configs={row['family']:read(root/row['config']) for row in records}
    configs.update(copy.deepcopy(config_overrides or {}))
    rows=[]
    def write(path,value):
        path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
        return dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    for row in records:
        family=row['family'];source=configs[family]
        # This is explicit acceptance data, never a production placement restriction.
        components=[source,configs['F01'] if family=='Mix' else source]
        variant=compose_reference_configs(components,catalog,annotations,
            task_id='common-'+family.lower()+'-composition-v1',translations=[[0,-.20,0],[0,.20,0]])
        catalog=variant['native_catalog'];annotations=variant['annotations']
        for label,config in [('source',source),('composition',variant['config'])]:
            case_id=family+'-'+label+'-v1'
            config_ref=write(out/(case_id+'.json'),config)
            rows.append(dict(case_id=case_id,family=family,config_ref=config_ref,
                source_refs=sorted({ref for reference in config['definition']['references'] for ref in reference['source_refs']}),
                variation=dict(kind=label,component_count=1 if label=='source' else 2,
                    entity_count=len(config['definition']['entities']),condition_count=len(config['definition']['goal']['conditions']),
                    status='unverified_source_control' if label=='source' else 'unverified_composition_candidate')))
    manifest=dict(schema_version='common_source_reference_matrix_v1',
        native_catalog_ref=write(out/'native-catalog.json',catalog),
        annotations_ref=write(out/'annotations.json',annotations),cases=rows,
        scope='Source controls and common composition candidates; no native or calibration qualification claimed.')
    write(out/'matrix.json',manifest)
    return manifest
