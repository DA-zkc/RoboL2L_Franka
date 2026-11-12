"""Explicit immutable observations of independent calibration campaigns.

This outer-only handoff never edits a campaign, synthesizes its completion, or
substitutes calibration for fresh production qualification.
"""
import hashlib
import json
from pathlib import Path
from task_proposer.artifacts import read_ref,seal,file_ref
from task_proposer.contracts import require
from task_proposer.identity import canonical


def snapshot_calibration_checkpoint(path,artifact_root,output):
    root=Path(artifact_root).resolve();path=Path(path).resolve();out=Path(output).resolve()
    require(path.is_relative_to(root) and out.is_relative_to(root),'checkpoint snapshot escapes artifact root')
    raw=path.read_bytes();before=hashlib.sha256(raw).hexdigest();document=json.loads(raw)
    require(document.get('schema_version')=='acceptance_checkpoint_v2' and all(isinstance(document.get(k),dict) for k in ('jobs','results','fingerprints')),'actual calibration checkpoint required')
    after=hashlib.sha256(path.read_bytes()).hexdigest()
    require(before==after,'checkpoint changed while snapshotting; retry observation')
    out.mkdir(parents=True,exist_ok=True);frozen=out/(before+'.json')
    if frozen.exists():require(frozen.read_bytes()==raw,'immutable checkpoint collision')
    else:frozen.write_bytes(raw)
    return seal(out,dict(schema_version='calibration_checkpoint_observation_v1',source_path=str(path),source_sha256_before=before,source_sha256_after=after,checkpoint=file_ref(frozen),campaign_complete_claimed=False))


def require_catalog_extension(original,extended):
    for group in ('assets','profiles','structures'):
        for key,row in original.get(group,{}).items():
            require(key in extended.get(group,{}) and extended[group][key]==row,'compatible catalog changed or removed original record: '+group+'/'+key)


def select_completed_scopes(checkpoint,source_configs,target_configs,selection):
    """Return entire measured scopes, even if only some members are delivered."""
    require(len(set(selection.values()))==len(selection),'duplicate source case mapping')
    for target,source in selection.items():
        require(target in target_configs and source in source_configs,'unknown selected case')
        require(target_configs[target]==source_configs[source],'selected configuration differs from final matrix')
    found=[]
    for key,scope in checkpoint['results'].items():
        if not key.endswith(':calibration_scope') or scope.get('status')!='pass':continue
        members=scope.get('keys',[])
        if not set(members).intersection(selection.values()):continue
        require(members and len(members)==len(set(members)) and set(members)==set(scope['policies']),'scope member/policy coverage differs')
        assembled=checkpoint['results'].get(key.removesuffix(':calibration_scope')+':calibration_assemble')
        if assembled and assembled.get('status')=='pass' and assembled.get('promotion_receipt_ref'):found.append((scope,assembled))
    return found


def _verify_checkpoint_node(checkpoint,key,seen=None,active=None):
    seen={} if seen is None else seen;active=set() if active is None else active
    if key in seen:return seen[key]
    require(key not in active and key in checkpoint['jobs'],'invalid checkpoint dependency graph');active.add(key)
    job=checkpoint['jobs'][key];require(job['case_id']==key,'checkpoint job identity differs')
    deps={d:_verify_checkpoint_node(checkpoint,d,seen,active) for d in job.get('dependencies',[])}
    digest=hashlib.sha256(canonical(dict(job=job,dependencies=deps)).encode()).hexdigest()
    require(checkpoint['fingerprints'].get(key)==digest,'checkpoint job fingerprint differs')
    active.remove(key);seen[key]=digest;return digest


def _runtime_identity(lock):
    return {key:lock[key]['sha256'] if isinstance(lock[key],dict) else lock[key]
            for key in ('python_sha256','code_manifest','sdk_lock','helper_script','child_script')}


def merge_calibration_campaigns(manifest_ref,output):
    from .acceptance import validate_matrix
    from .calibration_handoff import production_policy,calibration_used_seeds
    from .native_worker import verify_runtime
    from .qualification import verify_build_tree
    from .promotion import promote_calibrated_catalog
    manifest=read_ref(manifest_ref);require(manifest.get('schema_version')=='cross_campaign_calibration_inputs_v1','explicit cross-campaign manifest required')
    root=Path(manifest['artifact_root']).resolve();out=Path(output).resolve();require(out.is_relative_to(root),'handoff output escapes artifact root');read_ref(manifest_ref,root)
    target_rows=validate_matrix(read_ref(manifest['target_matrix_ref'],root));targets={r['case_id']:r['config_ref'] for r in target_rows}
    choices=manifest['case_sources'];require(set(choices)==set(targets),'final matrix case mapping incomplete')
    require(len({(v['campaign_id'],v['source_case_id']) for v in choices.values()})==len(choices),'duplicate source case mapping')
    campaigns=manifest['campaigns'];require(len({c['id'] for c in campaigns})==len(campaigns),'duplicate campaign identity')
    require({v['campaign_id'] for v in choices.values()}<=set(c['id'] for c in campaigns),'unknown selected campaign')
    base_catalog=read_ref(manifest['catalog_ref'],root);base_annotations=read_ref(manifest['annotations_ref'],root)
    contexts={};identities=[];protocols=[];excluded=set();code_ids=set()
    for campaign in campaigns:
        runtime=read_ref(campaign['runtime_config_ref'],root);matrix=read_ref(campaign['matrix_ref'],root)
        require(Path(runtime['artifact_root']).resolve()==root,'campaign artifact root differs')
        configs={r['case_id']:r['config_ref'] for r in matrix['cases']};require(len(configs)==len(matrix['cases']) and set(configs)==set(runtime['cases']),'campaign case coverage differs')
        observation=read_ref(campaign['checkpoint_snapshot_ref'],root)
        require(observation.get('schema_version')=='calibration_checkpoint_observation_v1' and observation['source_sha256_before']==observation['source_sha256_after']==observation['checkpoint']['sha256'],'checkpoint observation identity differs')
        checkpoint=read_ref(observation['checkpoint'],root);require(checkpoint.get('schema_version')=='acceptance_checkpoint_v2','actual checkpoint required')
        locks={k:verify_runtime(v['compile_runtime_ref'],root) for k,v in runtime['cases'].items()}
        for key,lock in locks.items():
            require(lock['mode']=='calibration','original calibration runtime required');identities.append(_runtime_identity(lock));code_ids.add(read_ref(lock['code_manifest'],root)['code_sha256'])
            require_catalog_extension(read_ref(lock['catalog'],root),base_catalog)
            binding=runtime['cases'][key];resource=binding['resource'];require(resource in manifest['resources'] and str(manifest['resources'][resource]['gpu'])==str(lock['gpu']),'case GPU resource differs')
        require_catalog_extension(read_ref(runtime['annotations_ref'],root),base_annotations)
        for key,node in checkpoint['jobs'].items():
            versions=node['input_versions'];protocols.append(versions['protocol']['sha256']);read_ref(versions['protocol'],root)
            require(versions['annotations']==runtime['annotations_ref'],'checkpoint annotation version differs')
            require(set(versions['cases'])==set(configs),'checkpoint input case coverage differs')
            for case,config in configs.items():
                version=versions['cases'][case]
                require(version['config']==config and version['runtime']==runtime['cases'][case]['compile_runtime_ref'] and version.get('registration_closure')==runtime['cases'][case].get('registration_closure'),'checkpoint case input version differs')
                require(versions['catalog']==locks[case]['catalog'],'checkpoint catalog version differs')
            if node.get('seed') is not None:excluded.add(node['seed'])
        for result in checkpoint['results'].values():
            if result.get('native_result'):
                native=read_ref(result['native_result'],root)
                if native.get('request'):
                    request=native['request'];require(isinstance(request,dict) and request.get('schema_version')=='native_verifier_request_v1','inline native verifier request required');seed=request.get('seed')
                    if seed is not None:excluded.add(seed)
                excluded.update(calibration_used_seeds(dict(evidence_registry=native.get('evidence_registry',{})),root))
        selection={target:v['source_case_id'] for target,v in choices.items() if v['campaign_id']==campaign['id']}
        scopes=select_completed_scopes(checkpoint,configs,targets,selection)
        for _,assembled in scopes:
            excluded.update(calibration_used_seeds(read_ref(assembled['calibration_ref'],root),root))
        contexts[campaign['id']]=dict(runtime=runtime,configs=configs,checkpoint=checkpoint,locks=locks,selection=selection,scopes=scopes)
    require(identities and all(v==identities[0] for v in identities) and len(code_ids)==1,'campaign native implementation or SDK identity differs')
    require(protocols and len(set(protocols))==1,'campaign calibration protocol differs')
    require(all(type(seed) is int and seed>=0 for seed in excluded),'invalid observed calibration seed')
    catalog=manifest['catalog_ref'];annotations=manifest['annotations_ref'];production={};receipts=[];sources=[]
    for campaign_id,context in contexts.items():
        runtime=context['runtime'];checkpoint=context['checkpoint'];locks=context['locks']
        for scope,assembled in context['scopes']:
            for row in (scope,assembled):
                key=row['case_id'];require(checkpoint['results'].get(key)==row,'checkpoint result identity differs');_verify_checkpoint_node(checkpoint,key)
            receipt=read_ref(assembled['promotion_receipt_ref'],root);members=scope['keys'];binding=runtime['cases'][members[0]];source_catalog=locks[members[0]]['catalog']
            require(receipt['source_catalog']==source_catalog and receipt['source_annotations']==runtime['annotations_ref'] and receipt['profile']==scope['profile'] and receipt['calibration']==assembled['calibration_ref'],'original promotion source versions differ')
            for case in members:
                require(case in context['configs'],'scope contains unknown case');compile_result=checkpoint['results'][case+':calibration_compile'];_verify_checkpoint_node(checkpoint,case+':calibration_compile')
                build=verify_build_tree(compile_result['build_manifest'],root);require(build['config']==context['configs'][case],'actual build configuration differs')
                require(read_ref(build['runtime_lock'],root)['proof_native_compile_runtime']==runtime['cases'][case]['compile_runtime_ref'],'actual build runtime differs')
                prepared=read_ref(scope['policies'][case],root);controls=read_ref(prepared['goal_controls'],root)
                require(prepared['profile']==scope['profile'] and controls['profile']==scope['profile'] and controls['config_hash']==build['config']['sha256'],'prepared policy or control configuration differs')
                require(prepared['registration_closure']==runtime['cases'][case]['registration_closure'],'registration closure differs')
            original=promote_calibrated_catalog(source_catalog,runtime['annotations_ref'],scope['profile'],assembled['calibration_ref'],binding['compile_runtime_ref'],root,out/'verified-source-scopes'/assembled['calibration_ref']['sha256'])
            require(read_ref(original['catalog_ref'],root)==read_ref(receipt['catalog'],root) and read_ref(original['annotations_ref'],root)==read_ref(receipt['annotations'],root),'original promotion differs from reassembled evidence')
            merged=promote_calibrated_catalog(catalog,annotations,scope['profile'],assembled['calibration_ref'],binding['compile_runtime_ref'],root,out/'merged-scopes'/assembled['calibration_ref']['sha256'])
            catalog=merged['catalog_ref'];annotations=merged['annotations_ref'];receipts.append(merged['promotion_receipt_ref'])
            for target,case in context['selection'].items():
                if case not in members:continue
                require(target not in production,'case covered by multiple calibration scopes')
                b=runtime['cases'][case];evaluation=b.get('evaluation_campaign',runtime.get('evaluation_campaign'));selection=b.get('selection_rng_seed',runtime.get('selection_rng_seed'))
                require(evaluation and selection is not None,'original evaluation campaign and selection seed required')
                all_excluded=excluded|set(runtime.get('excluded_seeds',[]))|set(b.get('excluded_seeds',[]))
                require(not excluded.intersection(read_ref(evaluation,root)['unseen_seeds']),'observed or scheduled calibration overlaps evaluation seeds')
                policy=production_policy(scope['policies'][case],assembled['calibration_ref'],evaluation,root,selection_rng_seed=selection,excluded_seeds=sorted(all_excluded))
                lock=seal(out/'production-runtime-locks',dict(locks[case],mode='production',catalog=original['catalog_ref']));verify_runtime(lock,root)
                production[target]=dict(resource=b['resource'],compile_runtime_ref=lock,verification_policy_ref=policy)
                sources.append(dict(target_case=target,campaign_id=campaign_id,source_case=case,scope=scope['case_id'],calibration=assembled['calibration_ref'],original_promotion=assembled['promotion_receipt_ref']))
    for target in targets:
        if target not in production:
            campaign=contexts[choices[target]['campaign_id']];case=choices[target]['source_case_id']
            production[target]=dict(resource=campaign['runtime']['cases'][case]['resource'],status='awaiting_calibration',reason='selected_scope_has_no_completed_reassembled_calibration')
    ready=sum('compile_runtime_ref' in v for v in production.values())
    return seal(out/'runtime-config',dict(schema_version='cross_campaign_calibration_handoff_v1',artifact_root=str(root),cases=production,resources=manifest['resources'],catalog_ref=catalog,annotations_ref=annotations,source_code_sha256=next(iter(code_ids)),input_manifest=manifest_ref,source_scopes=sources,promotion_receipts=receipts,excluded_calibration_seeds=sorted(excluded),status='calibration_ready' if ready==len(targets) else 'awaiting_calibration',qualified=False,target_matrix_ref=manifest['target_matrix_ref'],ready_case_count=ready))
