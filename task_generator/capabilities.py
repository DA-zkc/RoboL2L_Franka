"""Shared operation semantics. Registration is not calibration or runtime proof."""
from runtime_plugins.tg_generated_env.articulated import MECHANISMS

BASE_PREDICATES = {
    'F01':'lifted_held', 'F02':'on_released', 'F03':'inside_released',
    'F04':'stack_stable', 'F05':'pushed_to_region', 'F06':'inserted',
    'F07':'threaded', 'F08':'hung',
    **{family:'joint_in_state' for family in MECHANISMS},
}
PREDICATE_FAMILIES = {predicate:family for family,predicate in BASE_PREDICATES.items()
                      if predicate != 'joint_in_state'}


def merge_catalogs(*catalogs):
    """Combine source records without silently overwriting conflicting IDs."""
    import copy
    from task_proposer.identity import canonical
    result={}
    for catalog in catalogs:
        for kind,records in catalog.items():
            if kind in ('assets','profiles','structures'):
                target=result.setdefault(kind,{})
                for identifier,record in records.items():
                    if identifier in target and canonical(target[identifier])!=canonical(record):
                        raise ValueError(f'conflicting {kind} ID: {identifier}')
                    target[identifier]=copy.deepcopy(record)
            elif kind=='runtime_lock':
                target=result.setdefault(kind,{})
                for key,value in records.items():
                    if key in target and canonical(target[key])!=canonical(value):raise ValueError('conflicting runtime metadata: '+key)
                    target[key]=copy.deepcopy(value)
            elif kind in ('asset_roots','source_refs'):
                result[kind]=sorted(set(result.get(kind,[]))|set(records))
            elif kind in result and canonical(result[kind])!=canonical(records):
                raise ValueError(f'conflicting catalog metadata: {kind}')
            else:result[kind]=copy.deepcopy(records)
    return result


def merge_semantic_annotations(*annotations):
    """Merge only identical shared annotations; profile IDs are immutable."""
    import copy
    from task_proposer.identity import canonical
    from task_proposer.contracts import require
    result=dict(schema_version='native_semantic_annotations_v1',revision='merged',source_refs=[],assets={},profiles={},structures={})
    revisions=[]
    for source in annotations:
        require(source['schema_version']==result['schema_version'],'unsupported semantic annotation version')
        revisions.append(source['revision'])
        result['source_refs']=sorted(set(result['source_refs'])|set(source['source_refs']))
        for kind in ('assets','profiles','structures'):
            for identifier,row in source[kind].items():
                require(identifier not in result[kind] or canonical(result[kind][identifier])==canonical(row),'conflicting semantic '+kind+' ID: '+identifier)
                result[kind][identifier]=copy.deepcopy(row)
    result['revision']='merged:'+':'.join(sorted(set(revisions)))
    return result


def audit_capabilities(catalog,annotations,*,checkers=None):
    """Expose every family and distinguish implementation, data and calibration.

    Callable checkers are required, not a string-only registration. No result of
    this audit substitutes for native construction or physical verification.
    """
    from task_generator.catalog_projection import project_catalog
    from task_generator.oracle_registry import OracleContext,create_registry
    from task_generator.oracle_checks import CHECKERS,MissingChecker
    available=CHECKERS if checkers is None else checkers
    projection=project_catalog(catalog,annotations)
    structures=projection['catalog']['structures']
    result={}
    for family in (*BASE_PREDICATES,'Mix'):
        rows=[s for s in structures if s['family']==family]
        native=[key for key,row in catalog['structures'].items() if row['family']==family]
        missing=[]
        leaf_families=['F01','F02'] if family=='Mix' else [family]
        conditions=[dict(id=str(i),predicate=BASE_PREDICATES[f],subject='audit_entity',target=None,profile_ref=f) for i,f in enumerate(leaf_families)]
        profiles={f:dict(mechanism=MECHANISMS[f][0]) if f in MECHANISMS else {} for f in leaf_families}
        context=OracleContext(dict(definition=dict(family=family,goal=dict(conditions=conditions))),profiles,{})
        try:
            plan=create_registry().plan(context)
            missing.extend('checker_implementation_missing:'+s.kind for s in plan if not callable(available.get(s.kind)))
        except MissingChecker as exc:missing.append('checker_implementation_missing:'+str(exc))
        if not native:missing.append('native_structure_missing')
        if not rows:missing.append('semantic_structure_missing')
        assets=projection['catalog']['assets']
        for row in rows:
            for role in row['roles']:
                if not any(set(role['required_affordances'])<=set(asset['affordances']) for asset in assets):missing.append('source_asset_missing:'+role['role'])
        result[family]=dict(implementation_status='incomplete' if missing else 'implemented',missing=sorted(set(missing)),native_structure_ids=native,semantic_structure_ids=[s['structure_id'] for s in rows],calibration_status=projection['capability_status'][family])
    return dict(schema_version='capability_audit_v1',families=result,projection_diagnostics=projection['diagnostics'],runtime_verified=False)


def load_catalog_bundles(paths):
    """One source-data entry point for all families; immutable bundle lineage."""
    import hashlib
    import json
    from pathlib import Path
    from task_proposer.contracts import require
    natives=[];annotations=[];lineage=[]
    for path in paths:
        root=Path(path);provenance=json.loads((root/'provenance.json').read_text())
        require(provenance['schema_version']=='catalog_source_bundle_v1','unsupported catalog bundle')
        values={}
        for name in ('native_catalog.json','annotations.json'):
            raw=(root/name).read_bytes();digest=hashlib.sha256(raw).hexdigest()
            require(provenance['files'][name]==digest,'catalog bundle byte hash changed: '+name)
            values[name]=json.loads(raw)
        natives.append(values['native_catalog.json']);annotations.append(values['annotations.json'])
        lineage.append(dict(path=str(root.resolve()),provenance_sha256=hashlib.sha256((root/'provenance.json').read_bytes()).hexdigest(),files=provenance['files']))
    require(natives,'at least one actual source bundle required')
    return dict(native_catalog=merge_catalogs(*natives),annotations=merge_semantic_annotations(*annotations),source_lineage=lineage)


def materialize_source_semantics(catalog,annotations):
    """Compile trusted source annotations to shared native operation records.

    This is a data adaptation, not new physics or calibration. Original bundle
    hashes remain in lineage; every derived structural record is re-bound to
    its exact annotation. Invalid/missing annotations remain explicit diagnostics.
    """
    import copy
    from task_generator.catalog_projection import project_catalog,record_sha256
    from task_proposer.contracts import require
    projection=project_catalog(catalog,annotations)
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    projected_assets={row['manifest_id'] for row in projection['catalog']['assets']}
    for mid in projected_assets:
        native['assets'][mid]['semantic_parts']=copy.deepcopy(annotations['assets'][mid]['semantics']['parts'])
        digest=record_sha256(native['assets'][mid]);semantic['assets'][mid]['native_sha256']=digest
        for profile in semantic['profiles'].values():
            if profile['native_kind']=='asset' and profile['native_ref']==mid:profile['native_sha256']=digest
    for structure in projection['catalog']['structures']:
        sid=structure['structure_id'];record=native['structures'][sid]
        source_digest=record_sha256(record)
        conditions={c['id']:c for c in structure['goal_template']['conditions']}
        mapping=[]
        for node in structure['operation_graph']['nodes']:
            for cid in node['completion_condition_ids']:
                condition=conditions[cid];subject=condition['subject']
                require('.' not in subject,'source subject part needs explicit native body semantics')
                item=dict(id=node['id'],predicate=condition['predicate'],subject_role=subject,target_role=None)
                target=condition['target']
                if target is not None:
                    head,sep,part=target.partition('.')
                    if head=='workspace':item['target_workspace_region']=part
                    else:
                        item['target_role']=head
                        if sep:item['target_part']=part
                mapping.append(item)
        record.update(operation_graph=copy.deepcopy(structure['operation_graph']),native_goal_nodes=mapping,goal_mode=structure['goal_template']['mode'])
        # Goal-order records are operation IDs in the native representation.
        owners={cid:node['id'] for node in structure['operation_graph']['nodes'] for cid in node['completion_condition_ids']}
        record['goal_order_edges']=[[owners[a],owners[b]] for a,b in structure['goal_template']['order_edges'] if owners[a]!=owners[b]]
        record['semantic_lineage']=dict(native_source_sha256=source_digest,annotation_sha256=record_sha256(annotations['structures'][sid]))
        semantic['structures'][sid]['native_sha256']=record_sha256(record)
    semantic['revision']=annotations['revision']+':native-stage-bindings-v1'
    return dict(native_catalog=native,annotations=semantic,diagnostics=projection['diagnostics'])


def derive_composable_catalog(catalog,annotations):
    """Create candidate generation structures; retain source counts as evidence.

    No numeric maximum is invented. Geometry/runtime/profile scopes decide
    feasibility. Existing enabled structures and historical calibration records
    are preserved; the new composition scope remains pending calibration.
    """
    import copy
    from task_generator.catalog_projection import record_sha256
    result=materialize_source_semantics(catalog,annotations)
    native=result['native_catalog'];semantic=result['annotations']
    for sid,row in list(semantic['structures'].items()):
        if sid not in native['structures']:continue
        original=native['structures'][sid]
        if 'native_goal_nodes' not in original:continue
        generated=sid+':composable-v1';record=copy.deepcopy(original);annotation=copy.deepcopy(row);structure=annotation['structure']
        observed={r['role']:dict(min=r['min_count'],max=r['max_count']) for r in structure['roles']}
        hard={r['role']:dict(min=r['min_count'],max=None) for r in structure['roles']}
        structure['quantity_policy']=dict(source_observed_role_counts=observed,recommended_role_counts=copy.deepcopy(observed),hard_role_counts=hard,source_refs=structure['source_refs'],physical_enforcement='per_scene_geometry_runtime_and_calibration')
        for role in structure['roles']:role['max_count']=None
        structure['structure_id']=generated
        record.update(enabled=False,generation_limits=dict(max_conditions=None),status='candidate_only',calibration_status='pending',calibration_refs=[],pending_calibration_reason='Generated multiplicity/composition scope requires actual per-scene geometry and applicable calibration; original evidence is not generalized.')
        annotation['native_sha256']=record_sha256(record)
        native['structures'][generated]=record;semantic['structures'][generated]=annotation
    semantic['revision']+=':composable-v1'
    return result
