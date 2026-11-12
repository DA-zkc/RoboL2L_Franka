"""Explicit source-pair candidate bridge; no simulation or calibration upgrade.

Annotations are versioned public records. Actual manifests remain byte-content
equivalent to the measured source catalog. Private Oracle traces never enter the
proposal projection and resolved points never become hard domain bounds.
"""
import copy
from task_proposer.contracts import require,validate_document
from .catalog_projection import project_catalog,project_generator_inputs,record_sha256
from .config import resolve_bindings


def prepare_candidate(native_catalog,config,annotations):
    native=copy.deepcopy(native_catalog);resolved=copy.deepcopy(config)
    task=resolved['definition'];family=task['family']
    require(family in ('F02','F03'),'placement source-pair family required')
    require(all(a.get('status')=='candidate_only' and a.get('calibration_status')!='calibrated' for a in native['assets'].values()),'source-pair candidate bridge cannot enable assets')
    require(all(p.get('enabled') is not True and p.get('calibration_status')=='pending' for p in native['profiles'].values()),'source-pair profiles must remain pending')
    require(all(s.get('status')!='enabled' and s.get('calibration_status')!='calibrated' for s in native['structures'].values()),'source structures must remain candidates')
    projection=project_catalog(native,annotations)
    require(not projection['diagnostics'],'incomplete or changed source annotation: '+str(projection['diagnostics']))
    require(len(projection['catalog']['assets'])==len(native['assets']) and len(projection['catalog']['structures'])==len(native['structures']),'source annotation omits native records')
    inputs=project_generator_inputs(task,native,annotations)
    require(not any(d['code']=='projection_unavailable' for d in inputs['diagnostics']),'source goal/profile binding mismatch: '+str(inputs['diagnostics']))
    require(inputs['status']=='skip' and inputs['generator_inputs'] is None,'uncalibrated candidate cannot enter production generator')
    resolve_bindings(resolved,native,mode='calibration')
    operation='place the grasped source object on the ready support and release it' if family=='F02' else 'place the grasped source object fully inside the true ready cavity and release it'
    task['learning_intent']=dict(task['learning_intent'],question='Can the original fixed Panda '+operation+' under source-compatible layout variation?',condition_delta='Vary object_xy/object_yaw only within future explicitly calibrated domains while preserving the complete '+family+' source goal.',observable_evidence='Actual generated native task must satisfy '+task['goal']['conditions'][0]['predicate']+' after release. Current private candidate experiments are not formal family calibration, task qualification, or training.',evidence_refs=[])
    validate_document('resolved_config_v1',resolved)
    return dict(schema_version='placement_candidate_bridge_v1',native_catalog=native,config=resolved,catalog_projection=projection,generator_projection=inputs,qualified=False,profile_enabled=False,training_started=False)


def namespace_candidate(native_catalog,config,annotations,namespace):
    """Create new data IDs from an explicit, exact-source namespace document.

    Neither previous catalogs nor enabled F01 profile records are modified.
    IDs only change references: source physical/checker profile values stay exact.
    """
    require(record_sha256(native_catalog)==namespace['native_catalog_sha256'] and record_sha256(annotations)==namespace['annotations_sha256'],'namespace source catalog/annotation hash mismatch')
    prepare_candidate(native_catalog,config,annotations)
    require(not any(k.startswith('proof_') for k in native_catalog['runtime_lock']),'old runtime compile proof cannot be rebound to a new catalog')
    ids=namespace['profile_ids'];task=config['definition']
    required={config['runtime_profile'],task['scene']['workspace_profile'],task['initialization']['profile_ref']}
    require(set(ids)==required and len(set(ids.values()))==len(ids),'explicit runtime/workspace/init namespace required')
    require(all(isinstance(v,str) and v!=k and v.startswith(k.split(':')[0]+':') and v not in native_catalog['profiles'] for k,v in ids.items()),'profile namespace collision or changed kind')
    def replace(value):
        if isinstance(value,dict):return {ids.get(k,k):replace(v) for k,v in value.items()}
        if isinstance(value,list):return [replace(v) for v in value]
        return ids.get(value,value) if isinstance(value,str) else value
    native=copy.deepcopy(native_catalog);native['profiles']=replace(native['profiles'])
    resolved=replace(config);a=replace(annotations);a['revision']=namespace['revision']
    for row in a['profiles'].values():
        source=native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']]
        row['native_sha256']=record_sha256(source)
    prepared=prepare_candidate(native,resolved,a)
    return dict(prepared,annotations=a,namespace=copy.deepcopy(namespace))


def merge_catalogs(base_catalog,base_annotations,candidates):
    """Strictly compose candidate data without overwriting any base record.

    The base runtime lock is authoritative; new runtime proof must be produced
    by the common compile callback for the resulting combined catalog.
    """
    native=copy.deepcopy(base_catalog);annotations=copy.deepcopy(base_annotations)
    require(annotations['schema_version']=='native_semantic_annotations_v1','explicit semantic annotations required')
    require(not any(k.startswith('proof_') for k in native['runtime_lock']),'existing compile proof does not cover a composed catalog')
    lineage=[dict(native_catalog_sha256=record_sha256(base_catalog),annotation_sha256=record_sha256(base_annotations))]
    for catalog,a in candidates:
        require(a['schema_version']=='native_semantic_annotations_v1','explicit semantic annotations required')
        require(all(k in native['runtime_lock'] and native['runtime_lock'][k]==v for k,v in catalog['runtime_lock'].items()),'candidate native runtime metadata differs from base')
        for kind in ('assets','profiles','structures'):
            for key,row in catalog[kind].items():
                require(key not in native[kind] or native[kind][key]==row,'native '+kind+' ID collision: '+key)
                native[kind][key]=copy.deepcopy(row)
            for key,row in a[kind].items():
                require(key not in annotations[kind] or annotations[kind][key]==row,'semantic '+kind+' ID collision: '+key)
                annotations[kind][key]=copy.deepcopy(row)
        native['asset_roots']=sorted(set(native['asset_roots'])|set(catalog['asset_roots']))
        annotations['source_refs']=sorted(set(annotations['source_refs'])|set(a['source_refs']))
        lineage.append(dict(native_catalog_sha256=record_sha256(catalog),annotation_sha256=record_sha256(a)))
    annotations['revision']='semantic:composed-source-candidates-v2@'+record_sha256(lineage)
    projection=project_catalog(native,annotations)
    require(not projection['diagnostics'],'composed catalog annotations unavailable: '+str(projection['diagnostics']))
    return dict(schema_version='placement_candidate_catalog_composition_v2',native_catalog=native,annotations=annotations,catalog_projection=projection,source_lineage=lineage,qualified=False,training_started=False)
