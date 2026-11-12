"""Evidence-scoped production catalog promotion; never hand-enable source rows."""
import copy
import hashlib
from pathlib import Path
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .catalog_projection import record_sha256


def configuration_scope(config,catalog):
    """Source asset and checker capabilities, not instance names/count/whole graph.

    Repetition, omission, role renaming and ordering remain task choices; their
    actual geometry, dependencies and every target are checked per native seed.
    """
    from .compiler import _physical
    task=config['definition'];entities=[e['id'] for e in task['entities']]
    refs={config[k] for k in ('runtime_profile','verification_profile','checker_profile')}
    refs|={task['scene']['workspace_profile'],task['initialization']['profile_ref']}
    refs|={c['profile_ref'] for c in task['goal']['conditions']}|set(task['goal']['process_constraints'])
    condition_ids={c['id'] for c in task['goal']['conditions']};active=set()
    def profile_content(ref):
        require(ref not in active,'cyclic source profile binding');active.add(ref)
        def normalize(value,key=None):
            if isinstance(value,dict):return {k:normalize(v,k) for k,v in value.items() if k!='id'}
            if isinstance(value,list):return [normalize(v) for v in value]
            if isinstance(value,str):
                if value in condition_ids:return '{condition}'
                if value in catalog['profiles']:return dict(bound_profile=profile_content(value))
            return value
        result=normalize(_physical(catalog['profiles'][ref],entities));active.remove(ref);return result
    assets=[]
    for binding in config['asset_bindings']:
        asset=catalog['assets'][binding['manifest_id']]
        # Serialized source identity is its original immutable byte set. Runtime
        # closure copies do not change the source model's physical definitions.
        assets.append(record_sha256(_physical(asset,entities)))
    operations=[]
    for condition in task['goal']['conditions']:
        part=lambda endpoint: endpoint.partition('.')[2] if endpoint else None
        operations.append(dict(predicate=condition['predicate'],subject_part=part(condition['subject']),target_part=part(condition.get('target')),profile=profile_content(condition['profile_ref'])))
    return dict(source_assets=sorted(set(assets)),source_profiles=sorted({record_sha256(profile_content(ref)) for ref in refs}),operation_capabilities=sorted({canonical(operation) for operation in operations}))


def scope_signature(config,catalog):return record_sha256(configuration_scope(config,catalog))


def scope_covered(candidate,measured):
    return all(set(candidate[key])<=set(measured[key]) for key in ('source_assets','source_profiles','operation_capabilities'))


def production_scope_applies(config,catalog):
    scopes=catalog.get('production_scope_bindings')
    if scopes is None:return True
    candidate=configuration_scope(config,catalog);signature=record_sha256(candidate)
    return any(scope_covered(candidate,row['capabilities']) if 'capabilities' in row else signature==row['signature_sha256'] for row in scopes)


def calibration_scales(assets,scope):
    """Use source-keyed scopes, while accepting existing entity-keyed receipts."""
    if set(scope['scale_intervals'])=={asset['asset_ref'] for asset in assets}:
        values={}
        for asset in assets:values.setdefault(asset['asset_ref'],set()).add(float(asset.get('scale',1.)))
        return {key:sorted(scales) for key,scales in values.items()}
    return {asset['entity']:float(asset.get('scale',1.)) for asset in assets}


def promote_calibrated_catalog(catalog_ref,annotations_ref,profile_ref,calibration_ref,runtime_ref,artifact_root,output_root,*,config_refs=None):
    """Revalidate calibration and promote covered source/checker capabilities.

    Instance count, role names, layout and composition remain task choices.
    Per-seed native checks remain mandatory; changed source geometry, scales
    or checker parameters require applicable evidence.
    """
    from .calibration import assemble_calibration,profile_scope_match
    from .native_worker import verify_runtime
    from .config import resolve_bindings
    from .qualification import verify_build_tree
    from .compiler import _physical
    root=Path(artifact_root).resolve();out=Path(output_root).resolve();require(out.is_relative_to(root),'promotion output escapes artifact root')
    catalog=read_ref(catalog_ref,root);annotations=read_ref(annotations_ref,root);profile=read_ref(profile_ref,root);record=read_ref(calibration_ref,root)
    require(profile.get('oracle_protocol') in ('necessary_local_v1','necessary_local_v2') and profile.get('calibration_scope'),'source-scoped common native calibration required')
    from .oracle_scope import validate_calibration_protocol
    validate_calibration_protocol(profile,record)
    require(record.get('profile_sha256')==profile_ref['sha256'] and record.get('profile_ref')==profile['id'],'calibration/profile version mismatch')
    verified=assemble_calibration(profile_ref,record['good_cases'],record['global_cases'],record['bad_cases'],record['evidence_registry'],root)
    require(verified==record,'calibration receipt differs from reassembled actual evidence')
    runtime=verify_runtime(runtime_ref,root)
    def runtime_identity(lock):return {key:(lock[key]['sha256'] if isinstance(lock[key],dict) else lock[key]) for key in ('python_sha256','code_manifest','sdk_lock','helper_script','child_script')}
    identity=runtime_identity(runtime);covered={};bindings={};profile_versions={};structures=set();good_configs={}
    for case in record['global_cases']:
        build=verify_build_tree(case['build_manifest'],root);runtime_proof=read_ref(build['runtime_lock'],root)['proof_native_compile_runtime'];actual_runtime=verify_runtime(runtime_proof,root)
        require(runtime_identity(actual_runtime)==identity,'calibration runtime/source implementation differs from promotion runtime')
        config=read_ref(case['config'],root);require(build['config']==case['config'],'calibration source build/config mismatch')
        descriptor=next(read_ref(ref,root) for ref in build['native_files'] if ref['path'].endswith('/native-task.json'))
        hashes=sorted({sha for asset in descriptor['assets'] for sha in asset['source_hashes'].values()});scales=calibration_scales(descriptor['assets'],profile['calibration_scope'])
        facts=dict(asset_hashes=hashes,scales=scales,controller_hash=profile['calibration_scope']['controller_hash'])
        require(profile_scope_match(profile,facts).applicable,'actual calibration asset tuple/scale scope mismatch')
        resolved=resolve_bindings(config,catalog,mode='calibration')
        for asset in resolved['assets']:
            actual=next(a for a in descriptor['assets'] if a['entity']==asset['entity'])
            require(asset['asset_ref']==actual['asset_ref'] and set(asset['source_hashes'].values())<=set(actual['source_hashes'].values()),'catalog source asset differs from measured source bytes')
        for ref,row in resolved['profiles'].items():require(_physical(row)==_physical(descriptor['profiles'][ref]),'catalog source checker/physical parameters changed after calibration')
        signature=scope_signature(config,catalog);covered[signature]=configuration_scope(config,catalog);good_configs[signature]=case['config']
        for b in config['asset_bindings']:bindings[b['manifest_id']]=True
        # Condition views are compiler instances, not catalog profile versions.
        # All views were compared to the measured descriptor above.
        for ref in resolved['profiles']:
            if ref in catalog['profiles']:profile_versions[ref]=True
        structures.update(r['structure_id'] for r in config['definition']['references'])
    selected=list(config_refs) if config_refs is not None else list(good_configs.values());require(selected,'promotion needs covered configurations')
    signatures=set();selected_scopes={}
    for ref in selected:
        config=read_ref(ref,root);resolve_bindings(config,catalog,mode='calibration');signature=scope_signature(config,catalog)
        candidate=configuration_scope(config,catalog)
        require(any(scope_covered(candidate,scope) for scope in covered.values()),'configuration source asset/checker capability scope awaits calibration')
        require(config['verification_profile']==profile['id'],'configuration uses a different calibrated verifier')
        signatures.add(signature);selected_scopes[signature]=candidate
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    promoted=dict(assets=sorted(bindings),profiles=sorted(profile_versions),structures=sorted(structures))
    for group,keys in promoted.items():
        for key in keys:
            row=native[group][key];row.update(enabled=True,calibration_status='calibrated',calibration_refs=[calibration_ref,profile_ref])
            if group in ('assets','structures'):row['status']='enabled'
    # Scope bindings are qualification metadata, not a new product capability cap.
    entries=[dict(signature_sha256=s,capabilities=selected_scopes[s],profile_ref=profile_ref,calibration_ref=calibration_ref,runtime_identity=identity) for s in sorted(signatures)]
    native['production_scope_bindings']=list(native.get('production_scope_bindings',[]))+entries
    for key,row in semantic['assets'].items():row['native_sha256']=record_sha256(native['assets'][key])
    for row in semantic['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    semantic['revision']+=':measured-promotion-'+calibration_ref['sha256'][:16]
    for ref in selected:resolve_bindings(read_ref(ref,root),native,mode='production')
    catalog_out=seal(out/'objects',native);annotations_out=seal(out/'objects',semantic)
    receipt=seal(out/'objects',dict(schema_version='source_scoped_catalog_promotion_v1',source_catalog=catalog_ref,source_annotations=annotations_ref,profile=profile_ref,calibration=calibration_ref,runtime=runtime_ref,runtime_identity=identity,covered_configurations=selected,scope_signatures=sorted(signatures),promoted=promoted,catalog=catalog_out,annotations=annotations_out,scope='measured_source_asset_and_checker_capabilities_not_instance_graph_limits_or_task_qualification'))
    return dict(catalog_ref=catalog_out,annotations_ref=annotations_out,promotion_receipt_ref=receipt)
