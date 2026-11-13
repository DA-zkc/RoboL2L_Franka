"""Explicit immutable source-version publication; never rewrite approved tasks."""
import copy
from pathlib import Path
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require
from .catalog_projection import record_sha256,project_catalog
from .proposal_inputs import source_parameter_annotations


def _rewrite(value,mapping):
    if isinstance(value,str):return mapping.get(value,value)
    if isinstance(value,list):return [_rewrite(row,mapping) for row in value]
    if isinstance(value,dict):return {mapping.get(k,k):_rewrite(v,mapping) for k,v in value.items()}
    return value


def prepare_catalog_release(spec,*,output):
    """Publish only caller-selected, hash-locked source profile versions.

    Inputs are catalogs and source evidence, not generated task definitions.
    A profile change yields new source structure identities and requires new
    task identities/reverification. No goal substitution occurs at runtime.
    """
    require(spec.get('schema_version')=='source_catalog_release_spec_v1','unsupported source catalog release spec')
    out=Path(output).resolve();require(not out.exists(),'new source catalog release output required')
    native=read_ref(spec['native_catalog_ref']);annotations=read_ref(spec['annotations_ref'])
    baseline=project_catalog(native,annotations)
    require(not baseline['diagnostics'],'input catalog source annotations are not valid: '+str(baseline['diagnostics']))
    source_native=copy.deepcopy(native);source_annotations=copy.deepcopy(annotations)
    dormant_assets={key:copy.deepcopy(row) for key,row in annotations['assets'].items() if key not in native['assets']}
    dormant_structures={key:copy.deepcopy(row) for key,row in annotations['structures'].items() if key not in native['structures']}
    versions={};selected={};evidence=[]
    for row in spec.get('source_profile_versions',[]):
        old=row['previous_ref'];new=row['profile_ref']
        require(old in native['profiles'] and record_sha256(native['profiles'][old])==row['previous_sha256'],'source profile version does not match selected old catalog')
        require(old!=new and old not in versions and new not in selected,'source profile version must have a unique new identity')
        catalog=read_ref(row['native_catalog_ref']);public=read_ref(row['annotations_ref']);proof=read_ref(row['evidence_ref'])
        require(proof.get('schema_version')=='source_profile_version_evidence_v1','source profile evidence must explicitly bind this version')
        binding_fields=('previous_ref','previous_sha256','profile_ref','profile_sha256','native_catalog_ref','annotations_ref')
        require(all(proof.get(key)==row[key] for key in binding_fields),'source profile evidence belongs to another source version')
        require(proof.get('source_projection_refs'),'source profile evidence lacks source projection provenance')
        for basis in proof['source_projection_refs']:read_ref(basis)
        require(new in catalog['profiles'] and new in public['profiles'],'source profile version records missing')
        profile=catalog['profiles'][new];wrapper=public['profiles'][new]
        require(record_sha256(profile)==row['profile_sha256'] and wrapper['native_sha256']==row['profile_sha256'],'source profile version hash mismatch')
        require(wrapper['native_kind']=='profile' and wrapper['native_ref']==wrapper['profile']['id']==new,'source profile version annotation mismatch')
        require(wrapper['profile']['kind']==annotations['profiles'][old]['profile']['kind'] and profile.get('source_refs'),'source profile version kind/provenance mismatch')
        require(new not in native['profiles'] or native['profiles'][new]==profile,'source profile version target conflicts with catalog')
        versions[old]=new;selected[new]=(copy.deepcopy(profile),copy.deepcopy(wrapper));evidence.append(row['evidence_ref'])
    require(not set(versions)&set(versions.values()),'source profile version chains require one explicit final version')
    native=_rewrite(native,versions);annotations=_rewrite(annotations,versions)
    for ref,(profile,wrapper) in selected.items():native['profiles'][ref]=profile;annotations['profiles'][ref]=wrapper
    structures={}
    for sid,row in source_native['structures'].items():
        changed=(native['structures'][sid]!=row or annotations['structures'][sid]['structure']!=source_annotations['structures'][sid]['structure'])
        if changed:
            digest=record_sha256(dict(native=native['structures'][sid],public=annotations['structures'][sid]['structure']))[:16]
            structures[sid]=sid+':source-version-'+digest
    native=_rewrite(native,structures);annotations=_rewrite(annotations,structures)
    # Historical annotation siblings are retained verbatim. They are not active
    # source rows and must not acquire new goals/hashes without native records.
    annotations['assets'].update(dormant_assets)
    annotations['structures'].update(dormant_structures)
    require(native['assets']==source_native['assets'],'source profile release cannot rewrite asset content or identity')
    require(annotations['assets']==source_annotations['assets'],'source profile release cannot rewrite asset annotations')
    for old,new in structures.items():
        row=native['structures'][new]
        row.update(enabled=False,calibration_status='pending',calibration_refs=[],status='candidate_only',pending_calibration_reason='Explicit source goal version changed; old task/calibration identity is not reused.')
    for mid,row in annotations['assets'].items():
        if mid in native['assets']:row['native_sha256']=record_sha256(native['assets'][mid])
    for ref,row in annotations['profiles'].items():
        records=native['assets' if row['native_kind']=='asset' else 'profiles']
        if row['native_ref'] in records:row['native_sha256']=record_sha256(records[row['native_ref']])
    for sid,row in annotations['structures'].items():
        if sid in native['structures']:row['native_sha256']=record_sha256(native['structures'][sid])
    seed_diagnostics=[]
    if spec.get('migrate_seed_capabilities',False):
        from .seed_capabilities import migrate_source_seed_capabilities
        active=copy.deepcopy(annotations)
        active['assets']={key:row for key,row in active['assets'].items() if key in native['assets']}
        migration=migrate_source_seed_capabilities(native,active)
        require(migration['status']=='prepared','source seed capability conflict blocks catalog publication')
        annotations=migration['annotations'];annotations['assets'].update(dormant_assets)
        seed_diagnostics=migration['diagnostics']
    annotations['revision']+=':source-release-v1:'+record_sha256(dict(profiles=versions,structures=structures))[:16]
    annotations=source_parameter_annotations(native,annotations)
    projection=project_catalog(native,annotations)
    require(not projection['diagnostics'],'source catalog release projection diagnostics: '+str(projection['diagnostics']))
    diagnostics=[]
    for ref,row in annotations['profiles'].items():
        p=row['profile'].get('parameters',{});assembly=p.get('source_preassembly')
        if assembly and assembly['status']=='unknown':diagnostics.append(dict(profile_ref=ref,code=assembly['reason']))
    # All input/source hashes and public consistency are checked before writes.
    manifest=seal(out/'objects',spec);catalog_ref=seal(out/'objects',native);annotation_ref=seal(out/'objects',annotations);projection_ref=seal(out/'objects',projection)
    receipt=seal(out/'objects',dict(schema_version='source_catalog_release_v1',spec_ref=manifest,input_native_catalog_ref=spec['native_catalog_ref'],input_annotations_ref=spec['annotations_ref'],native_catalog_ref=catalog_ref,annotations_ref=annotation_ref,projection_ref=projection_ref,profile_versions=versions,structure_versions=structures,source_evidence_refs=evidence,seed_capability_diagnostics=seed_diagnostics,public_source_diagnostics=diagnostics,requires_new_task_identity=bool(versions),requires_task_reverification=bool(versions),qualified=False,scope='explicit_new_source_catalog_and_public_projection_not_task_migration_or_admission'))
    return dict(status='prepared',native_catalog_ref=catalog_ref,annotations_ref=annotation_ref,projection_ref=projection_ref,receipt_ref=receipt,qualified=False)
