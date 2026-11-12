"""Rebind reviewed configurations to active assets without replacing them.

Only explicit dedup aliases may replace an asset binding. Required matrix
profile/structure variants remain explicit overlays: a conflicting active
definition is retained and the old task gets a separate versioned reference.
No assets, thresholds, entities, goals or task domains are silently removed.
"""
import copy
import json
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .catalog_projection import record_sha256


def _strings(value):
    if isinstance(value,str):yield value
    elif isinstance(value,list):
        for row in value:yield from _strings(row)
    elif isinstance(value,dict):
        for row in value.values():yield from _strings(row)


def _rewrite(value,mapping):
    if isinstance(value,str):return mapping.get(value,value)
    if isinstance(value,list):return [_rewrite(row,mapping) for row in value]
    if isinstance(value,dict):return {key:_rewrite(row,mapping) for key,row in value.items()}
    return value


def _annotation_core(row):
    return {key:value for key,value in row.items() if key!='native_sha256'}


def _capability_equivalence(before,after,*,same_manifest,source_roots,active_roots):
    """Check identity before retaining an existing source capability claim.

    This is metadata adaptation, not a new physical qualification. An explicit
    alias needs verified actual serialized content, not category/name similarity.
    An unchanged same-manifest record needs no unrelated serialized proof type.
    """
    from .compiler import _physical
    if same_manifest and canonical(_physical(before))==canonical(_physical(after)):
        return dict(basis='same_manifest_unchanged_physical_record')
    keys=('units','native_kind','native_binding','native_parts','scalar_joints','adapter_modifications','factory','source_factory')
    require(all(canonical(_physical(before.get(key)))==canonical(_physical(after.get(key))) for key in keys),'physical mismatch cannot transfer source capabilities')
    require(before.get('factory')==after.get('factory')=='serialized_mjcf','physical byte evidence required to transfer source capabilities across asset aliases')
    from task_proposer.artifacts import read_ref
    from runtime_plugins.tg_generated_env.procedural_asset import procedural_content_digest
    digests=[]
    for asset,roots in ((before,source_roots),(after,active_roots)):
        require(roots,'declared catalog asset roots required for physical capability evidence')
        ref=asset['procedural_xml'];read_ref(ref,json_value=False)
        digest=procedural_content_digest(ref['path'],source_roots=roots)
        require(not asset.get('physical_content_sha256') or asset['physical_content_sha256']==digest,'physical content evidence changed before capability transfer')
        digests.append(digest)
    require(digests[0]==digests[1],'physical mismatch cannot transfer source capabilities')
    return dict(basis='actual_serialized_xml_and_dependency_bytes',physical_content_sha256=digests[0],source_xml=copy.deepcopy(before['procedural_xml']),active_xml=copy.deepcopy(after['procedural_xml']))


def _preserve_source_capabilities(catalog,annotations,source_catalog,source_annotations,asset_pairs):
    changes=[]
    for old,target in sorted(set(asset_pairs)):
        source=source_annotations['assets'].get(old,{});destination=annotations['assets'].get(target,{})
        original=source.get('semantics',{});semantic=destination.get('semantics',{})
        missing=set(original.get('affordances',[]))-set(semantic.get('affordances',[]))
        if not missing:continue
        before=source_catalog['assets'][old];after=catalog['assets'][target]
        require(source.get('native_sha256')==record_sha256(before) and original.get('source_ref'),'source capability claim must bind its actual source asset and provenance')
        require('semantics' in destination and semantic.get('source_ref'),'active source capability provenance missing')
        proof=_capability_equivalence(before,after,same_manifest=old==target,source_roots=source_catalog.get('asset_roots'),active_roots=catalog.get('asset_roots'))
        provenance=semantic.setdefault('affordance_sources',{})
        for capability in semantic.get('affordances',[]):
            provenance.setdefault(capability,[dict(source_manifest=target,source_asset_sha256=record_sha256(after),source_ref=semantic['source_ref'],basis='existing_active_source_annotation',qualification_reused=False)])
        for capability in sorted(missing):
            claim=dict(source_manifest=old,source_asset_sha256=record_sha256(before),source_annotation_sha256=record_sha256(source),source_ref=original['source_ref'],physical_equivalence=copy.deepcopy(proof),qualification_reused=False)
            provenance.setdefault(capability,[]).append(claim)
            changes.append(dict(source_manifest=old,active_manifest=target,capability=capability,provenance=copy.deepcopy(claim)))
        semantic['affordances']=sorted(set(semantic.get('affordances',[]))|missing)
    return changes


def rebind_compatible_configs(configs,source_catalog,source_annotations,active_catalog,active_annotations,aliases):
    require(configs and isinstance(aliases,dict),'reviewed configs and explicit aliases required')
    catalog=copy.deepcopy(active_catalog);annotations=copy.deepcopy(active_annotations);mapping={};asset_changes=[];asset_pairs=[]
    for case,config in configs.items():
        by_entity={row['id']:row for row in config['definition']['entities']}
        for binding in config['asset_bindings']:
            old=binding['manifest_id'];target=old if old in catalog['assets'] else aliases.get(old)
            require(target in catalog['assets'],'required active asset unavailable: '+str(old))
            before=source_catalog['assets'][old];after=catalog['assets'][target];asset_pairs.append((old,target))
            require(binding['asset_ref']==before['asset_ref'] and by_entity[binding['entity']]['asset_ref']==before['asset_ref'],'source task asset binding changed')
            for first,last in ((old,target),(before['asset_ref'],after['asset_ref'])):
                require(first not in mapping or mapping[first]==last,'conflicting explicit asset aliases')
                mapping[first]=last
            if old!=target or before['asset_ref']!=after['asset_ref']:
                asset_changes.append(dict(case_id=case,entity=binding['entity'],source_manifest=old,active_manifest=target,source_asset_ref=before['asset_ref'],active_asset_ref=after['asset_ref']))
    capability_changes=_preserve_source_capabilities(catalog,annotations,source_catalog,source_annotations,asset_pairs)
    needed={'profiles':set(),'structures':set(),'annotation_profiles':set()};todo=list(_strings(configs));seen=set()
    while todo:
        ref=todo.pop()
        if ref in seen:continue
        seen.add(ref)
        for section in ('profiles','structures'):
            if ref in source_catalog[section]:
                needed[section].add(ref);todo.extend(_strings(source_catalog[section][ref]))
                if ref in source_annotations[section]:todo.extend(_strings(source_annotations[section][ref]))
        if ref in source_annotations['profiles']:
            needed['annotation_profiles'].add(ref);todo.extend(_strings(source_annotations['profiles'][ref]))
    tag=record_sha256([source_catalog,active_catalog])[:12]
    # Rewriting a goal profile can require a rewritten structure/annotation.
    # Reach a fixed point before copying anything into the active tables.
    changed=True
    while changed:
        changed=False
        for section,refs in (('profiles',needed['profiles']|needed['annotation_profiles']),('structures',needed['structures'])):
            for ref in sorted(refs):
                if ref in mapping:continue
                conflict=False
                if ref in source_catalog[section] and ref in catalog[section]:
                    conflict=canonical(_rewrite(source_catalog[section][ref],mapping))!=canonical(catalog[section][ref])
                if ref in source_annotations[section] and ref in annotations[section]:
                    conflict=conflict or canonical(_annotation_core(_rewrite(source_annotations[section][ref],mapping)))!=canonical(_annotation_core(annotations[section][ref]))
                if conflict:mapping[ref]=ref+':matrix-overlay-'+tag;changed=True
    added={section:[] for section in ('profiles','structures')}
    for section in ('profiles','structures'):
        for ref in sorted(needed[section]):
            key=mapping.get(ref,ref);value=_rewrite(source_catalog[section][ref],mapping)
            if key in catalog[section]:require(canonical(catalog[section][key])==canonical(value),'conflicting derived matrix overlay')
            else:catalog[section][key]=value;added[section].append(key)
    for section,refs in (('profiles',needed['annotation_profiles']),('structures',needed['structures'])):
        for ref in sorted(refs):
            if ref not in source_annotations[section]:continue
            key=mapping.get(ref,ref);value=_rewrite(source_annotations[section][ref],mapping)
            if key in annotations[section]:
                require(canonical(_annotation_core(annotations[section][key]))==canonical(_annotation_core(value)),'conflicting active annotation')
            else:annotations[section][key]=value
    # Seal uses canonical numeric representation. Hash exactly the normalized
    # records that will be written, including integral floats becoming ints.
    catalog=json.loads(canonical(catalog));annotations=json.loads(canonical(annotations))
    for key,row in annotations['assets'].items():
        if key in catalog['assets']:row['native_sha256']=record_sha256(catalog['assets'][key])
    for key,row in annotations['profiles'].items():
        section='assets' if row['native_kind']=='asset' else 'profiles'
        if row['native_ref'] not in catalog[section]:
            require(key in active_annotations['profiles'],'overlay annotation source unavailable');continue
        row['native_sha256']=record_sha256(catalog[section][row['native_ref']])
    for key,row in annotations['structures'].items():
        if key in catalog['structures']:row['native_sha256']=record_sha256(catalog['structures'][key])
    annotations['revision']=annotations['revision']+':matrix-overlay-'+tag
    rebound={key:_rewrite(config,mapping) for key,config in configs.items()}
    require(catalog['assets']==active_catalog['assets'],'active asset records changed during rebind')
    return dict(catalog=catalog,annotations=annotations,configs=rebound,recipe=dict(
        asset_changes=asset_changes,source_capability_merges=capability_changes,reference_rebindings={key:value for key,value in mapping.items() if key!=value},
        added_records=added,active_assets_unchanged=True,active_asset_count=len(catalog['assets']),
        task_physics_and_thresholds_unchanged=True,qualification_reused=False))
