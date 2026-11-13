"""Deterministic native descriptor compiler; simulation export is a separate gate."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from task_proposer.contracts import require, validate_document
from task_proposer.identity import canonical, task_identity
from .config import resolve_bindings

VERSION='native-tabletop-v2'


def _physical(value,entities=()):
    """Strip transport/proof metadata while retaining checker/physics parameters."""
    excluded={'enabled','path','source_refs','geometry_refs','calibration_refs','calibration_status','status',
              'pending_calibration_reason','display_name','description','explanation','license_ref',
              'runtime_compatibility_evidence','source_xml','exported_xml','entity','manifest_id','asset_ref',
              'category','state_label','source_factory','unit_source_ref','source_definition','source_seed','source_rotation',
              'source_rotation_axis','source_joint_xml','source_compiler','measured_source_geometry','physical_geom_binding_source','adapter_modifications','preassembled_evidence','source_compiler_context','native_parts','source_definition_closure','source_native_pose','base_support_condition_id','semantic_lineage','generation_limits','quantity_policy','semantic_parts'}
    if isinstance(value,dict):
        if value and all(isinstance(k,str) and ('/' in k) and isinstance(v,str) and len(v)==64 for k,v in value.items()):return sorted(set(value.values()))
        if set(value)=={'path','sha256'}:return {'sha256':value['sha256']}
        result={}
        for key,item in value.items():
            if key in excluded or key.startswith(('calibration_','proof_','evidence_','display_','measured_','source_preassembled_')) or key.endswith(('_path','_root','_directory')):continue
            if isinstance(item,str) and Path(item).is_absolute():continue
            if key=='source_hashes':result[key]=sorted(set(item.values()))
            else:result[key]=_physical(item,entities)
        return result
    if isinstance(value,list):return [_physical(x,entities) for x in value]
    if isinstance(value,str):
        for entity in sorted(entities,key=len,reverse=True):
            if value.startswith(entity+'_'):return '{entity}'+value[len(entity):]
        return value
    return value


def physical_identity(config,resolved,catalog):
    """Canonical physical content, independent of bundle and evidence locations."""
    import copy
    task=copy.deepcopy(config['definition']);identity_config=copy.deepcopy(config)
    entities=[e['id'] for e in task['entities']]
    aliases={}
    from runtime_plugins.tg_generated_env.parts import target_state_name
    for condition in task['goal']['conditions']:
        if condition['predicate']=='joint_in_state':
            entity=condition['subject'].split('.')[0];profile=condition_profile(resolved['profiles'],condition)
            asset=next(a for a in resolved['assets'] if a['entity']==entity);joint=profile['joint_ref']
            require(joint in [name.format(entity=entity) for name in asset['native_binding']['joints']] and joint.startswith(entity+'_'),'joint goal needs its actual source joint binding')
            condition['target']=entity+'.'+joint.removeprefix(entity+'_')
            continue
        if condition['target'] and condition['target'].split('.')[0]!='workspace':
            entity=condition['target'].split('.')[0];native=target_state_name(condition['target'],resolved['assets'])
            condition['target']=entity+'.'+native.removeprefix(entity+'_') if native!=entity else entity
    for initialization in identity_config['initialization_parameters']:
        for joint in initialization['joints']:
            joint['joint_ref']=_physical(joint['joint_ref'],entities)
    for binding,asset in zip(identity_config['asset_bindings'],resolved['assets']):
        physical=_physical(asset,entities)
        if asset.get('factory')=='serialized_mjcf':
            from runtime_plugins.tg_generated_env.procedural_asset import procedural_content_digest
            physical['physical_content_sha256']=procedural_content_digest(asset['procedural_xml']['path'],source_roots=catalog['asset_roots'])
            for key in ('source_hashes','procedural_xml','realized_source_sha256'):physical.pop(key,None)
        digest=hashlib.sha256(canonical(physical).encode()).hexdigest()
        binding['manifest_id']=digest;aliases[binding['asset_ref']]=digest
    for ref,p in resolved['profiles'].items():
        content=_physical(p,entities)
        if p.get('process_profile'):
            content['process_profile']=_physical(resolved['profiles'][p['process_profile']],entities)
        if ref==config['runtime_profile']:content=dict(profile=content,runtime_lock=_physical(catalog['runtime_lock'],entities),compiler_version=VERSION)
        aliases[ref]=hashlib.sha256(canonical(content).encode()).hexdigest()
    for reference in task['references']:
        sid=reference['structure_id']
        aliases[sid]=hashlib.sha256(canonical(_physical(catalog['structures'][sid],entities)).encode()).hexdigest()
    return task_identity(task,identity_config,aliases=aliases)['resolved_fingerprint']


def artifact(path):
    path=Path(path).resolve(strict=True)
    return dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def build(config,destination,catalog,*,mode="production"):
    resolved=resolve_bindings(config,catalog,mode=mode)
    fingerprint=physical_identity(config,resolved,catalog)
    destination=Path(destination).resolve()
    require(not destination.exists(),'build destination already exists')
    destination.mkdir(parents=True)
    def write(name,value):
        path=destination/name;path.write_text(canonical(value)+'\n');return artifact(path)
    config_ref=write('resolved-config.json',config)
    # Source procedural objects have been serialized without invented physics.
    # Rebase their actual dependency closure inside this build before binding.
    for i,asset in enumerate(resolved['assets']):
        if asset.get('factory')=='serialized_mjcf':
            from runtime_plugins.tg_generated_env.native_export import export_native_model
            source=Path(asset['procedural_xml']['path']).resolve(strict=True)
            require(artifact(source)['sha256']==asset['procedural_xml']['sha256'],'procedural XML hash changed')
            raw=source.read_text()
            refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw)),destination/f'procedural-{i}',catalog['asset_roots'],source_base=source.parent)
            asset['procedural_xml']=refs[0]
            asset['source_hashes'].update({r['path']:r['sha256'] for r in refs})
    profile_refs=[write(f'profile-{i}.json',dict(ref=ref,profile=p)) for i,(ref,p) in enumerate(resolved['profiles'].items())]
    asset_refs=[write(f'asset-{i}.json',a) for i,a in enumerate(resolved['assets'])]
    task=config['definition']
    # No native rectangle initializers: the subclass samples the declared disk directly.
    def declarations(fixed):
        groups={}
        for asset in resolved['assets']:
            if (asset.get('native_kind')=='fixture')==fixed:groups.setdefault(asset['category'],[]).append(asset['entity'])
        # Official BDDL parser assigns by category; repeated declarations would
        # overwrite earlier instances instead of preserving their multiplicity.
        return '\n'.join('    '+' '.join(names)+' - '+category for category,names in groups.items())
    objects=declarations(False);fixtures=declarations(True)
    native_goals=[];regions=set()
    from runtime_plugins.tg_generated_env.parts import target_state_name
    for c in task['goal']['conditions']:
        subject=c['subject'].split('.')[0];target=(c['target'] or '').split('.')[0]
        if c['predicate']!='joint_in_state' and c['target'] and target!='workspace':
            native_target=target_state_name(c['target'],resolved['assets'])
            if native_target!=target:
                short=native_target.removeprefix(target+'_');require(short!=native_target,'native source region naming mismatch')
                regions.add('('+short+' (:target '+target+'))');target=native_target
        predicate={'lifted_held':'Grasp','on_released':'On','inside_released':'In','stack_stable':'StackStable','pushed_to_region':'PushedToRegion','inserted':'Inserted','threaded':'Threaded','hung':'Hung','joint_in_state':'JointInState'}[c['predicate']]
        native_goals.append('('+predicate+' '+subject+(' '+target if target and c['predicate']!='joint_in_state' else '')+')')
    for relation in resolved['initial_relations']:
        target=relation['target'].split('.')[0]
        if target!='workspace':
            native_target=target_state_name(relation['target'],resolved['assets'])
            if native_target!=target:
                short=native_target.removeprefix(target+'_');require(short!=native_target,'native initial region naming mismatch')
                regions.add('('+short+' (:target '+target+'))')
    # The authoritative generated semantics live in the hash-bound native descriptor.
    language=' '.join(task['instruction'].translate(str.maketrans({'(':' ',')':' ',';':' '})).split())
    bddl='(define (problem tg_generated_tabletop)\n  (:domain robosuite)\n  (:language '+language +')\n  (:regions '+ ' '.join(sorted(regions))+')\n  (:fixtures main_table - table\n'+fixtures+'\n  )\n  (:objects\n'+objects+'\n  )\n  (:obj_of_interest '+' '.join(a['entity'] for a in resolved['assets'])+')\n  (:init)\n  (:goal (And '+' '.join(native_goals)+'))\n)\n'
    path=destination/'task.bddl';path.write_text(bddl)
    descriptor=dict(schema_version='native_task_v2',compiler_version=VERSION,calibration_only=mode=='calibration',config=config,**resolved,
                    profile_artifacts=profile_refs,asset_artifacts=asset_refs)
    native=write('native-task.json',descriptor)
    source_root=Path(__file__).resolve().parents[1]
    checker_sources=[]
    for relative in ('runtime_plugins/tg_generated_env/native_domain.py','runtime_plugins/tg_generated_env/profile_binding.py','runtime_plugins/tg_generated_env/native_workspace.py','runtime_plugins/tg_generated_env/native_source_frame.py','runtime_plugins/tg_generated_env/native_file_dependencies.py','runtime_plugins/tg_generated_env/source_constraints.py','runtime_plugins/tg_generated_env/procedural_asset.py','runtime_plugins/tg_generated_env/articulated.py','runtime_plugins/tg_generated_env/stack_push.py','runtime_plugins/tg_generated_env/apertures.py','runtime_plugins/tg_generated_env/composition.py','runtime_plugins/tg_generated_env/parts.py','runtime_plugins/tg_generated_env/initialization.py','runtime_plugins/tg_generated_env/functional_geometry.py','runtime_plugins/tg_generated_env/goal_regions.py','task_generator/placement.py','task_generator/source_scene.py','task_generator/capabilities.py','task_generator/goals.py','task_generator/geometry.py'):
        target=destination/'checker-source'/relative;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes((source_root/relative).read_bytes());checker_sources.append(artifact(target))
    checker=write('checker-version.json',dict(version=VERSION,profiles=profile_refs,implementations=checker_sources))
    runtime=write('runtime-lock.json',catalog['runtime_lock'])
    manifest=dict(schema_version='build_manifest_v1',example_only=False,task_id=task['task_id'],task_fingerprint=fingerprint,config=config_ref,runtime_lock=runtime,compiler_version=VERSION,native_files=[artifact(path),native],asset_manifests=asset_refs,binding_map=resolved['binding_map'],checker_implementation=checker)
    validate_document('build_manifest_v1',manifest)
    write('build-manifest.json',manifest)
    write('native-build-status.json',dict(status='pending_native_export',calibration_only=mode=='calibration',required=['compiled_mjcf','dependency_closure','native_binding_fidelity']))
    return manifest
