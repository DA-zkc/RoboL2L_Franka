"""Assemble already measured calibration evidence; never activates a profile."""
from pathlib import Path
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require,unique,validate_document
from task_proposer.identity import task_identity
from .qualification import verify_tree,runtime_external_refs


def assemble_calibration(profile_ref,good_cases,global_cases,bad_cases,evidence_registry,artifact_root):
    """Require two physical tasks, twenty seeds each and every known-bad check.

    This pure function does not measure a simulator, write files, set enabled,
    issue a FrozenTask or replace final validate_qualification. The caller must
    supply reports from the independent native producers and source controls.
    """
    root=Path(artifact_root).resolve();profile=read_ref(profile_ref,root)
    if profile.get('oracle_protocol')=='necessary_local_v2':
        from .oracle_scope import validate_profile_protocol
        validate_profile_protocol(profile)
    required=profile['required_checks'];pid=profile['id']
    for scope in ('global_checks','seed_checks'):
        require(required[scope],'empty required calibration scope');unique(required[scope],'required calibration check')
    require('native_model_fidelity' in required['global_checks'],'native fidelity required')
    require(good_cases and global_cases and bad_cases and evidence_registry,'complete positive/global/negative calibration evidence required')
    # Permission comes from build runtime proofs, never a self-declared path in
    # a measurement or the evidence registry. Exact SDK hashes remain checked.
    external=[];seen_builds=set()
    for case in [*good_cases,*global_cases]:
        ref=case['build_manifest'];key=(ref['path'],ref['sha256'])
        if key not in seen_builds:external.extend(runtime_external_refs(ref,root));seen_builds.add(key)
    verify_tree(profile_ref,root,allowed_external_refs=external)
    verify_tree(evidence_registry,root,allowed_external_refs=external)

    families=set();identities={};physical=set();resolved=set();seeds={}
    def config_and_report(case,scope):
        config=read_ref(case['config'],root);validate_document('resolved_config_v1',config)
        report=read_ref(case['evidence'],root);validate_document('verifier_report_v1',report)
        require(config['definition']['task_id']==case['task_id']==report['task_id'] and report['config_hash']==case['config']['sha256'],'calibration report/config/task mismatch')
        require(config['verification_profile']==pid and report['scope']==scope,'calibration profile/scope mismatch')
        require(report['seed']==(case['seed'] if scope=='seed' else None),'calibration seed mismatch')
        unique([c['check_id'] for c in report['checks']],'calibration measured check')
        found={c['check_id']:c for c in report['checks']}
        for check in report['checks']:
            require(check['profile_ref']==pid and all(e in evidence_registry for e in check['evidence_refs']),'calibration check evidence/profile missing')
            require(check['status']=='unknown' or check['evidence_refs'],'observed pass/fail requires calibration evidence')
        verify_tree(case,root,allowed_external_refs=external)
        families.add(config['definition']['family'])
        return config,report,found
    def positive(case,scope):
        config,report,found=config_and_report(case,scope)
        ids=required['seed_checks' if scope=='seed' else 'global_checks']
        require(report['status']=='pass' and all(cid in found and found[cid]['status']=='pass' and found[cid]['required'] is True for cid in ids),'calibration positive missing required measurement')
        build=read_ref(case['build_manifest'],root);validate_document('build_manifest_v1',build)
        if scope=='seed' and profile.get('oracle_protocol') in ('necessary_local_v1','necessary_local_v2'):
            from .qualification import validate_report_oracle_coverage
            validate_report_oracle_coverage(report,config,build,profile,evidence_registry,root)
        require(build['config']==case['config'] and build['task_id']==case['task_id'],'calibration build/config mismatch')
        binding=(case['config']['sha256'],build['task_fingerprint'])
        require(identities.get(case['task_id'],binding)==binding,'calibration task/config changed across cases')
        identities[case['task_id']]=binding
        return config,build
    for case in good_cases:
        require(type(case.get('seed')) is int and case['seed']>=0,'explicit calibration seed required')
        config,build=positive(case,'seed');seeds.setdefault(case['task_id'],[]).append(case['seed'])
        physical.add(build['task_fingerprint']);resolved.add(task_identity(config['definition'],config)['resolved_fingerprint'])
    require(len(seeds)>=2 and all(len(ids)>=20 and len(ids)==len(set(ids)) for ids in seeds.values()),'two tasks and twenty unique seeds each required')
    require(len(physical)>=2 and len(resolved)>=2,'two genuinely distinct physical configurations required')
    unique([case['task_id'] for case in global_cases],'calibration global task')
    require({case['task_id'] for case in global_cases}==set(seeds),'global positives required for every calibration task')
    for case in global_cases:positive(case,'global')
    detected=set();search=set();verified_bad=[];local_faults=set()
    all_ids=set(required['global_checks']+required['seed_checks'])
    for case in bad_cases:
        # Older producer records can omit derived task/seed fields; normalize
        # only from the immutable measured report, never from an expectation.
        report=read_ref(case['evidence'],root)
        normalized=dict(case,task_id=case.get('task_id',report['task_id']),seed=case.get('seed',report['seed']))
        config,report,found=config_and_report(normalized,report['scope'])
        cid=case['check_id'];expected=case['expected_status']
        require(cid in all_ids and expected in ('fail','unknown'),'unknown negative check or expected state')
        measured=found.get(cid,{})
        require(measured.get('status')==expected and measured.get('required') is True and measured.get('evidence_refs'),'negative expectation does not match measured check')
        require(case.get('observed_status',expected)==expected,'negative diagnostic contradicts measured status')
        if profile.get('oracle_protocol')=='necessary_local_v2' and cid.startswith('oracle.'):
            from .oracle_scope import validate_local_negative
            injected=[]
            for eid in measured['evidence_refs']:
                ref=evidence_registry[eid]
                if Path(ref['path']).suffix!='.json':continue
                value=read_ref(ref,root)
                if isinstance(value,dict) and value.get('schema_version')=='native_injected_fault_v2':injected.append(value)
            require(len(injected)==1,'new local calibration requires exact versioned negative evidence')
            validate_local_negative(injected[0],profile_sha256=profile_ref['sha256'],case=normalized)
            local_faults.add(injected[0]['fault']['kind'])

        if case.get('kind') in ('ik_search_miss','path_search_miss'):
            require(expected=='unknown','finite search miss is not an impossibility proof');search.add(case['kind'])
        detected.add(cid);verified_bad.append(dict(normalized,status='detected',observed_status=expected))
    require(len(families)==1,'calibration cannot mix operation families')
    require(all_ids-{'native_model_fidelity'}<=detected,'required negative controls missing')
    require(search=={'ik_search_miss','path_search_miss'},'separate finite IK and path miss controls required')
    if profile.get('oracle_protocol')=='necessary_local_v2':
        if 'oracle.local_path' in all_ids:require('oracle_path_blocked' in local_faults,'actual necessary local-path collision negative required')
        if 'oracle.object_sweep' in all_ids:require('oracle_object_corridor_blocked' in local_faults,'actual payload collision negative required')

    refs=list(evidence_registry.values())+[profile_ref]+[case['evidence'] for case in [*good_cases,*global_cases,*bad_cases]]
    unique_refs={(ref['path'],ref['sha256']):ref for ref in refs}
    record=dict(schema_version='environment_calibration_v1',profile_ref=pid,profile_sha256=profile_ref['sha256'],status='pass',required_checks=required,evidence_refs=[unique_refs[key] for key in sorted(unique_refs)],evidence_registry=evidence_registry,good_cases=good_cases,global_cases=global_cases,bad_cases=verified_bad,scope='validated_measurement_and_control_coverage_not_profile_activation_or_task_qualification')
    if profile.get('oracle_protocol')=='necessary_local_v2':record.update(oracle_protocol='necessary_local_v2',full_solution_validated=False)
    return record


from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ProfileScopeMatch:
    applicable: bool
    reason: str
    action: str
    product_unsupported: bool=False


def profile_scope_match(profile, facts):
    """Calibration scope is evidence coverage, never the allowed product range."""
    scope=profile.get('calibration_scope')
    def missing(reason):return ProfileScopeMatch(False,reason,'awaiting_calibration')
    if not isinstance(scope,dict) or not scope:return missing('explicit_calibration_scope_missing')
    for name in ('asset_hashes','controller_hash'):
        if name not in scope or name not in facts:return missing('scope_identity_missing:'+name)
    if not facts['asset_hashes'] or not set(facts['asset_hashes'])<=set(scope['asset_hashes']):return missing('asset_scope_not_calibrated')
    if scope['controller_hash']!=facts['controller_hash']:return missing('controller_scope_not_calibrated')
    for name in ('source_hashes','pair_ids','mechanisms','robot_hash','geometry_version'):
        if name in scope and scope[name]!=facts.get(name):return missing('scope_not_calibrated:'+name)
    ranges=scope.get('scale_intervals')
    if not isinstance(ranges,dict) or not facts.get('scales') or not set(facts['scales'])<=set(ranges):return missing('scale_scope_missing')
    for key in facts['scales']:
        lo,hi=ranges[key]
        value=facts['scales'][key];values=value if isinstance(value,(list,tuple)) else [value]
        require(values and all(type(x) in (int,float) and math.isfinite(x) for x in (lo,hi,*values)) and 0<lo<=hi,'invalid calibration scale interval')
        if not all(lo<=v<=hi for v in values):return missing('scale_scope_not_calibrated:'+key)
    return ProfileScopeMatch(True,'measured_scope_matches','verify')


def bind_contact_allowances(profile,geom_name_to_id):
    """Rebind only source-named pairs for the current model, never reuse IDs."""
    result={}
    for row in profile.get('named_contact_allowances',[]):
        names=row['geoms'];depth=row['max_depth_m']
        require(len(names)==2 and names[0]!=names[1] and all(n in geom_name_to_id for n in names),'calibrated contact geom binding missing')
        require(type(depth) in (int,float) and math.isfinite(depth) and depth>=0,'invalid named contact tolerance')
        key=':'.join(map(str,sorted(geom_name_to_id[n] for n in names)))
        require(key not in result,'duplicate calibrated contact pair');result[key]=depth
    return result
