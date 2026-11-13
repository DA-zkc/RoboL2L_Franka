"""Assemble one common source matrix and calibration runtime, without admission."""
import copy
import hashlib
import json
import re
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref,seal,publish
from task_proposer.contracts import require
from task_proposer.identity import canonical


def project_source_initial_relations(config,catalog):
    """Project source fixed mount metadata; do not weaken dynamic support tests."""
    result=copy.deepcopy(config);changes=[]
    bindings={row['entity']:catalog['assets'][row['manifest_id']] for row in config['asset_bindings']}
    for relation in result['definition']['scene']['relations']:
        asset=bindings[relation['subject']]
        if relation['kind']!='on' or relation['target']!='workspace.table' or asset.get('native_kind')!='fixture':continue
        scalar={row['joint_ref'] for row in asset.get('scalar_joints',[])}
        require(set(asset['native_binding']['joints'])==scalar,'fixed source relation has an untyped/free root joint')
        original=copy.deepcopy(relation);relation['kind']='fixed_to'
        changes.append(dict(original_relation=original,projected_relation=copy.deepcopy(relation),source_refs=asset['source_refs'],basis='actual_source_fixed_fixture_root_and_scalar_joint_inventory'))
    return dict(config=result,changes=changes)


def project_matrix_initial_relations(matrix_ref,artifact_root,output):
    """Version source relation projection while retaining existing source bytes."""
    from .acceptance import validate_matrix
    from .catalog_projection import project_generator_inputs
    root=Path(artifact_root).resolve();out=Path(output).resolve();require(out.is_relative_to(root),'source matrix projection escapes artifact root')
    matrix=read_ref(matrix_ref,root);native=read_ref(matrix['native_catalog_ref'],root);semantic=read_ref(matrix['annotations_ref'],root);rows=[];changes=[]
    for row in matrix['cases']:
        projected=project_source_initial_relations(read_ref(row['config_ref'],root),native)
        ref=seal(out/'configs',projected['config']) if projected['changes'] else row['config_ref']
        rows.append(dict(row,config_ref=ref))
        changes.extend(dict(case_id=row['case_id'],**change) for change in projected['changes'])
        check=project_generator_inputs(projected['config']['definition'],native,semantic)
        require(not [d for d in check['diagnostics'] if d['code']!='calibration_unavailable'],'source relation projection invalidates configuration')
    value=dict(matrix,cases=rows);validate_matrix(value)
    ref=seal(out/'matrix',value)
    receipt=seal(out/'receipts',dict(schema_version='source_initial_relation_projection_v1',source_matrix=matrix_ref,matrix_ref=ref,changes=changes,qualified=False))
    return dict(matrix_ref=ref,projection_receipt_ref=receipt,changed_relations=len(changes))


def core_instance_bindings(config,catalog,scene):
    """Match exact source categories, preferring declared objects of interest."""
    selected={};used=set();interest=set(scene['objects_of_interest'])
    for binding in config['asset_bindings']:
        category=catalog['assets'][binding['manifest_id']]['category']
        matches=[row['name'] for row in scene['instances'] if row['category']==category and row['name'] not in used]
        preferred=[name for name in matches if name in interest]
        if preferred:matches=preferred
        require(len(matches)==1,'unambiguous source instance binding required for '+binding['entity'])
        selected[matches[0]]=binding['entity'];used.add(matches[0])
    return selected


def _source_scene(config,benchmark_root):
    from .source_scene import parse_source_scene
    refs=sorted({ref for row in config['definition']['references'] for ref in row['source_refs'] if '/bddl_files/' in ref and ref.endswith('.bddl')})
    if not refs:return None
    require(len(refs)==1,'one source BDDL scene required before composition')
    relative=Path(refs[0].split('/bddl_files/',1)[1]);root=Path(benchmark_root).resolve(strict=True)
    path=(root/'bddl_files'/relative).resolve(strict=True);require(path.is_relative_to(root),'source BDDL escapes declared benchmark root')
    scene=parse_source_scene(path.read_text(),refs[0]);scene['source_artifact']=file_ref(path)
    return scene


def _goal_regions(scene):
    available={row['target']+'_'+row['name'] for row in scene['regions']};found=set()
    def visit(value):
        if isinstance(value,list):
            for child in value:visit(child)
        elif value in available:found.add(value)
    visit(scene['goal']);return sorted(found)


def assemble_source_matrix(source_repository,benchmark_root,parent_model_xml,output):
    """Derive full scenes/observable regions using installed source bytes.

    Only CPU source factory/model geometry is measured. Source controls and
    composition candidates remain pending; no calibration or seed is run.
    """
    from .source_scene import inspect_source_assets,inspect_source_scene_poses,import_scene_backgrounds,bind_public_source_region
    from runtime_plugins.tg_generated_env.source_geometry import measure_source_envelope
    from .reference_variants import write_reference_matrix
    from .catalog_projection import project_generator_inputs
    from .acceptance import validate_matrix
    root=Path(source_repository).resolve(strict=True);out=Path(output).resolve();require(not out.exists(),'source assembly output must be new')
    source=root/'catalogs/unified';catalog=read_ref(file_ref(source/'native-catalog-v1.json'));annotations=read_ref(file_ref(source/'annotations-v1.json'))
    index=read_ref(file_ref(source/'reference-config-index-v1.json'))
    configs={row['family']:read_ref(file_ref(root/row['config'])) for row in index['records']}
    scenes={};imports={}
    for key,config in configs.items():
        predicates={c['predicate'] for c in config['definition']['goal']['conditions']}
        if not predicates or not predicates <= {'on_released','inside_released','pushed_to_region'}:continue
        scene=_source_scene(config,benchmark_root)
        if scene is None:continue
        # These are source relation adapters, not family-specific pipelines.
        if predicates & {'on_released','inside_released'}:
            imports[key]=core_instance_bindings(config,catalog,scene);scenes[key]=scene
        elif 'pushed_to_region' in predicates:scenes[key]=scene
    categories=sorted({r['category'] for key in imports for r in scenes[key]['instances'] if r['category'] not in ('table','floor')})
    assets=inspect_source_assets(categories) if categories else {}
    for category,asset in assets.items():
        instances=[r for key in imports for r in scenes[key]['instances'] if r['category']==category]
        kinds={'fixture' if row['kind']=='fixture' else 'object' for row in instances};require(len(kinds)==1,'source category has ambiguous fixture/object factory binding')
        asset['native_kind']=next(iter(kinds));asset['source_refs']=sorted({scene['source_ref'] for key,scene in scenes.items() if key in imports and any(r['category']==category for r in scene['instances'])})
        envelope=measure_source_envelope(asset,parent_model_xml,discover_binding=True)
        asset.update(measured_source_envelope=envelope,native_binding=envelope['measured_native_binding'],scalar_joints=envelope['measured_scalar_joints'])
    source_transforms=[]
    for key,config in list(configs.items()):
        projected=project_source_initial_relations(config,catalog);configs[key]=projected['config']
        source_transforms.extend(dict(config_key=key,kind='source_fixed_mount_relation',**row) for row in projected['changes'])
    for key,mapping in imports.items():
        config=configs[key];workspace=catalog['profiles'][config['definition']['scene']['workspace_profile']]['domain_certificate'];translation=list(workspace['table_offset_m'])
        poses=inspect_source_scene_poses(scenes[key],assets)
        result=import_scene_backgrounds(catalog,annotations,config,scenes[key],assets,core_instances=mapping,workspace_translation_m=translation,source_poses=poses)
        catalog=result['native_catalog'];annotations=result['annotations'];configs[key]=result['config']
        source_transforms.append(dict(config_key=key,kind='complete_source_scene_transplant',instance_bindings=mapping,workspace_translation_m=translation,source_poses=poses,source_sha256=scenes[key]['source_sha256']))
    for key,scene in scenes.items():
        config=configs[key];conditions=[c for c in config['definition']['goal']['conditions'] if c['predicate']=='pushed_to_region']
        if not conditions:continue
        regions=_goal_regions(scene);require(len(regions)==len(conditions)==1,'source region matching needs an unambiguous precomposition goal')
        workspace=catalog['profiles'][config['definition']['scene']['workspace_profile']]['domain_certificate'];label='blue target region'
        instruction=re.sub(r'\btarget region\b',label+' marked on the tabletop',config['definition']['instruction'],flags=re.IGNORECASE)
        if label not in instruction:instruction+=' The '+label+' marked on the tabletop is the destination.'
        result=bind_public_source_region(catalog,annotations,config,scene,condition_id=conditions[0]['id'],source_region=regions[0],label=label,color='blue',translation_m=[0,0,0],instruction=instruction,support_height_m=workspace['table_offset_m'][2])
        catalog=result['native_catalog'];annotations=result['annotations'];configs[key]=result['config']
        source_transforms.append(dict(config_key=key,kind='public_source_region',source_region=regions[0],source_sha256=scene['source_sha256']))
    matrix=write_reference_matrix(root,out,catalog_override=catalog,annotations_override=annotations,config_overrides=configs);validate_matrix(matrix)
    native=read_ref(matrix['native_catalog_ref']);semantic=read_ref(matrix['annotations_ref']);checks=[]
    for row in matrix['cases']:
        config=read_ref(row['config_ref']);projection=project_generator_inputs(config['definition'],native,semantic)
        bad=[d for d in projection['diagnostics'] if d['code']!='calibration_unavailable']
        require(not bad,'source composition input projection failed: '+canonical(dict(case_id=row['case_id'],diagnostics=bad)))
        checks.append(dict(case_id=row['case_id'],status='pending_calibration',diagnostics=projection['diagnostics']))
    # The source inventory is provenance, not a qualification receipt.
    inventory=seal(out/'provenance',dict(scenes=scenes,assets=assets,transforms=source_transforms,scope='actual_source_inventory_and_CPU_geometry_not_calibration'))
    return dict(matrix_ref=file_ref(out/'matrix.json'),inventory_ref=inventory,projection_checks=checks)


def close_source_catalog(catalog,annotations,output,*,source_roots):
    """Close declared functional references and preserve source asset bytes."""
    from .runtime_catalog import pending_runtime_catalog,stage_functional_source_closure
    from .catalog_projection import record_sha256
    roots=[Path(path).resolve(strict=True) for path in source_roots];out=Path(output).resolve()
    require(roots and not out.exists(),'new source closure destination and explicit roots required')
    pending=pending_runtime_catalog(catalog,annotations)
    closed=stage_functional_source_closure(pending['native_catalog'],pending['annotations'],out/'functional-sources',source_roots=roots)
    native=closed['native_catalog'];semantic=closed['annotations'];replacements={};copies=[]
    for index,value in enumerate(native['asset_roots']):
        source=Path(value).resolve(strict=True)
        if source.is_relative_to(out):continue
        require(any(source.is_relative_to(root) for root in roots),'asset root outside declared source roots')
        require(not out.is_relative_to(source),'asset root includes destination')
        destination=out/'source-assets'/str(index)
        for path in sorted(source.rglob('*')):
            if any(part in ('__pycache__','.git') for part in path.relative_to(source).parts) or not path.is_file():continue
            require(any(path.resolve().is_relative_to(root) for root in roots),'source asset dependency escapes authorized roots')
            raw=path.read_bytes();target=publish(destination/path.relative_to(source),raw)
            copies.append(dict(original_path=str(path),staged_path=str(target),source_sha256=hashlib.sha256(raw).hexdigest()))
        replacements[str(Path(value).absolute())]=str(destination)
        replacements[str(source)]=str(destination)
    def relocate(value):
        if isinstance(value,dict):return {relocate(k):relocate(v) for k,v in value.items()}
        if isinstance(value,list):return [relocate(v) for v in value]
        if isinstance(value,str):
            for before,after in sorted(replacements.items(),key=lambda row:-len(row[0])):
                if value==before or value.startswith(before+'/'):return after+value[len(before):]
        return value
    # seal uses numeric canonicalization; bind annotation hashes to those bytes.
    native=json.loads(canonical(relocate(native)))
    for key in list(native['runtime_lock']):
        if key.startswith('proof_'):del native['runtime_lock'][key]
    for key,row in semantic['assets'].items():row['native_sha256']=record_sha256(native['assets'][key])
    for row in semantic['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    semantic['revision']+=':source-bytes-relocated-v1'
    return dict(native_catalog=native,annotations=semantic,source_mapping=closed['source_mapping'],asset_copies=copies,historical_provenance=pending['historical_provenance'])


def bind_calibration_runtimes(matrix_ref,artifact_root,output,resources,*,registration_closure,evaluation_campaign,selection_rng_seed=None):
    """Reuse verified runtime templates; change only catalog/resource metadata."""
    from .native_worker import verify_runtime
    root=Path(artifact_root).resolve();out=Path(output).resolve();require(out.is_relative_to(root),'runtime bindings escape artifact root')
    matrix=read_ref(matrix_ref,root);catalog=read_ref(matrix['native_catalog_ref'],root)
    require(resources and all(type(row.get('slots')) is int and row['slots']>0 and 'gpu' in row for row in resources.values()),'explicit positive GPU resources required')
    read_ref(registration_closure,root);campaign=read_ref(evaluation_campaign,root)
    require(campaign.get('unseen_seeds') and len(campaign['unseen_seeds'])==len(set(campaign['unseen_seeds'])) and all(type(s) is int and s>=0 for s in campaign['unseen_seeds']),'original frozen evaluation seeds required')
    if selection_rng_seed is None:selection_rng_seed=int(evaluation_campaign['sha256'][:16],16)
    require(type(selection_rng_seed) is int and selection_rng_seed>=0,'nonnegative selection RNG seed required')
    locks={};code_ids=set()
    for name,row in sorted(resources.items()):
        template=verify_runtime(row['compile_runtime_ref'],root);code_ids.add(read_ref(template['code_manifest'],root)['code_sha256'])
        lock=dict(template,mode='calibration',catalog=matrix['native_catalog_ref'],gpu=str(row['gpu']),egl_device_id=str(row.get('egl_device_id',row['gpu'])),source_roots=sorted(set(template['source_roots'])|set(catalog['asset_roots'])))
        locks[name]=seal(out/'runtime-locks',lock);verify_runtime(locks[name],root)
    require(len(code_ids)==1,'all preparation resources must share one frozen code version')
    slots=[name for index in range(max(row['slots'] for row in resources.values())) for name,row in sorted(resources.items()) if index<row['slots']];bindings={}
    for index,case in enumerate(matrix['cases']):
        name=slots[index%len(slots)];bindings[case['case_id']]=dict(compile_runtime_ref=locks[name],resource=name,registration_closure=registration_closure)
    config=dict(artifact_root=str(root),resources={name:dict(gpu=str(row['gpu']),slots=row['slots']) for name,row in resources.items()},cases=bindings,annotations_ref=matrix['annotations_ref'],evaluation_campaign=evaluation_campaign,selection_rng_seed=selection_rng_seed)
    return seal(out/'runtime-config',config)


def seal_prepared_source_matrix(matrix,native,annotations,artifact_root,output):
    """Seal/rebind an already copied source closure without copying assets again."""
    from .catalog_projection import record_sha256,project_generator_inputs
    from .qualification import verify_tree
    root=Path(artifact_root).resolve();out=Path(output).resolve();require(out.is_relative_to(root),'prepared source output escapes artifact root')
    native=json.loads(canonical(native));semantic=copy.deepcopy(annotations)
    for key,row in semantic['assets'].items():row['native_sha256']=record_sha256(native['assets'][key])
    for row in semantic['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    catalog_ref=seal(out,native);annotations_ref=seal(out,semantic)
    matrix_ref=seal(out,dict(matrix,native_catalog_ref=catalog_ref,annotations_ref=annotations_ref))
    final_matrix=read_ref(matrix_ref,root);verify_tree(final_matrix,root)
    for row in final_matrix['cases']:
        projected=project_generator_inputs(read_ref(row['config_ref'],root)['definition'],read_ref(catalog_ref,root),read_ref(annotations_ref,root))
        require(not [d for d in projected['diagnostics'] if d['code']!='calibration_unavailable'],'closed source matrix projection failed: '+canonical(dict(case_id=row['case_id'],diagnostics=projected['diagnostics'])))
    return matrix_ref


def prepare_runtime_inputs(source_spec,runtime_spec,*,output):
    """One CPU-only preparation entry returning calibrate-ready immutable refs.

    source_spec names the existing approved source repository, benchmark root,
    parent_model_xml and authorized source_roots. runtime_spec supplies verified
    existing compile-runtime templates per resource, the original registration
    closure and frozen evaluation campaign. No new environment/venv is invented.
    """
    root=Path(runtime_spec['artifact_root']).resolve();out=Path(output).resolve()
    require(out.is_relative_to(root) and not out.exists(),'preparation needs a new output below artifact root')
    assembled=assemble_source_matrix(source_spec['source_repository'],source_spec['benchmark_root'],source_spec['parent_model_xml'],out/'source-matrix')
    original=read_ref(assembled['matrix_ref']);closed=close_source_catalog(read_ref(original['native_catalog_ref']),read_ref(original['annotations_ref']),out/'closed-sources',source_roots=source_spec['source_roots'])
    matrix_ref=seal_prepared_source_matrix(original,closed['native_catalog'],closed['annotations'],root,out/'inputs')
    # Keep historical proof paths as an archive, never a runtime dependency.
    archive=out/'source-provenance.json';publish(archive,canonical(dict(historical=closed['historical_provenance'],functional_mapping=closed['source_mapping'],asset_copies=closed['asset_copies'])).encode())
    evaluation=runtime_spec['evaluation_campaign']
    if not Path(evaluation['path']).resolve().is_relative_to(root):
        require(any(Path(evaluation['path']).resolve().is_relative_to(Path(p).resolve()) for p in source_spec['source_roots']),'evaluation campaign outside authorized source roots')
        evaluation=file_ref(publish(out/'original-evaluation'/Path(evaluation['path']).name,read_ref(evaluation,json_value=False)))
    runtime_ref=bind_calibration_runtimes(matrix_ref,root,out/'calibration',runtime_spec['resources'],registration_closure=runtime_spec['registration_closure'],evaluation_campaign=evaluation,selection_rng_seed=runtime_spec.get('selection_rng_seed'))
    receipt=seal(out/'receipts',dict(schema_version='common_runtime_preparation_v1',matrix_ref=matrix_ref,runtime_config_ref=runtime_ref,source_matrix_path=assembled['matrix_ref']['path'],source_matrix_sha256=assembled['matrix_ref']['sha256'],source_inventory_path=assembled['inventory_ref']['path'],source_inventory_sha256=assembled['inventory_ref']['sha256'],historical_archive_path=str(archive),historical_archive_sha256=file_ref(archive)['sha256'],projection_checks=assembled['projection_checks'],qualified=False,calibration_status='pending',scope='source_derivation_and_locked_runtime_preparation_no_environment_admission'))
    return dict(matrix_ref=matrix_ref,runtime_config_ref=runtime_ref,preparation_receipt_ref=receipt)
