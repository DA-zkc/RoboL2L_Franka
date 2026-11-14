"""Fail-closed private environment qualification; never a Player input."""
from pathlib import Path
import math
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require, validate_document, unique


def verify_tree(value, root, seen=None, *, allowed_external_refs=()):
    """Hash-check the graph; foreign dependencies require exact caller authority.

    An allowlist inside an artifact grants no permission. Production callers
    derive the small foreign file capability from the native runtime lock.
    """
    seen=set() if seen is None else seen;root=Path(root).resolve()
    allowed={(ref['path'],ref['sha256']) for ref in allowed_external_refs}
    def visit(item):
        if isinstance(item,dict):
            require(item.get('example_only') is not True,'example evidence cannot qualify')
            if 'path' in item and 'sha256' in item:
                key=(item['path'],item['sha256']);path=Path(item['path'])
                inside=path.resolve().is_relative_to(root)
                require(inside or key in allowed,'artifact escapes root without an exact runtime dependency lock')
                raw=read_ref(item,root if inside else None,json_value=False)
                if key in seen:return
                seen.add(key)
                if path.suffix=='.json':
                    from task_proposer.contracts import parse_json
                    visit(parse_json(raw))
            else:
                for child in item.values():visit(child)
        elif isinstance(item,list):
            for child in item:visit(child)
        elif type(item) is float:require(math.isfinite(item),'nonfinite private evidence')
    visit(value)


def catalog_external_refs(lock,root):
    """Derive exact source-file capabilities only from a verified runtime catalog."""
    from task_proposer.contracts import parse_json
    root=Path(root).resolve();roots=[Path(p).resolve(strict=True) for p in lock['source_roots']]
    require(roots and all(p.is_dir() and p!=Path('/') for p in roots),'invalid catalog source roots')
    seen=set();refs=[]
    def visit(value):
        if isinstance(value,dict):
            if 'path' in value and 'sha256' in value:
                key=(value['path'],value['sha256']);path=Path(value['path']).resolve(strict=True)
                inside=path.is_relative_to(root)
                require(inside or any(path.is_relative_to(p) for p in roots),'catalog dependency outside locked source roots: '+str(path))
                if key in seen:return
                raw=read_ref(value,root if inside else None,json_value=False);seen.add(key)
                if not inside:refs.append(dict(path=value['path'],sha256=value['sha256']))
                if path.suffix=='.json':visit(parse_json(raw))
            else:
                for child in value.values():visit(child)
        elif isinstance(value,list):
            for child in value:visit(child)
    visit(lock['catalog'])
    return refs


def runtime_external_refs(build_ref,root):
    """Only pinned catalog sources, SDK files/interpreter and native NumPy escape.

    File contents remain hash checked on every graph walk. A different current
    NumPy installation cannot authorize a recorded reference to another one.
    """
    from task_proposer.artifacts import file_ref
    build=read_ref(build_ref,root);runtime=read_ref(build['runtime_lock'],root)
    proof=runtime.get('proof_native_compile_runtime')
    if proof is None:return []
    from .native_worker import verify_runtime
    lock=verify_runtime(proof,root);sdk=read_ref(lock['sdk_lock'],root)
    refs=catalog_external_refs(lock,root)
    for key,digest in sdk['files'].items():
        module,relative=key.split('/',1);base=Path(sdk['module_roots'][module]).resolve()
        path=(base/relative).resolve();require(path.is_relative_to(base),'SDK dependency escapes locked module')
        refs.append(dict(path=str(path),sha256=digest))
    interpreter=file_ref(lock['python'])
    require(interpreter['sha256']==lock['python_sha256'],'native interpreter content differs')
    refs.append(interpreter)
    import sys,importlib.util
    native_prefix=Path(lock['python']).parent.parent.resolve()
    if Path(sys.prefix).resolve()==native_prefix and file_ref(sys.executable)['sha256']==lock['python_sha256']:
        spec=importlib.util.find_spec('numpy')
        if spec is not None and spec.origin is not None:
            origin=Path(spec.origin).resolve()
            require(origin.name=='__init__.py' and origin.parent.name=='numpy','unexpected native NumPy origin')
            refs.append(file_ref(origin))
    return refs


def verify_build_tree(build_ref,root,*,expected_runtime=None):
    """Build provenance may contain calibrated exact-runtime SDK references.

    Compilation callers first bind the expected runtime before deriving any
    foreign-file capability. All other paths and every hash stay checked.
    """
    build=read_ref(build_ref,root);runtime=read_ref(build['runtime_lock'],root)
    if expected_runtime is not None:
        require(runtime.get('proof_native_compile_runtime')==expected_runtime,'build did not bind actual compile runtime')
    external=runtime_external_refs(build_ref,root)
    verify_tree(build_ref,root,allowed_external_refs=external)
    return build


def validate_qualification(index_ref,build_ref,root):
    external=runtime_external_refs(build_ref,root)
    verify_tree(index_ref,root,allowed_external_refs=external);verify_tree(build_ref,root,allowed_external_refs=external)
    q=read_ref(index_ref,root);build=read_ref(build_ref,root)
    validate_document('build_manifest_v1',build)
    config=read_ref(build['config'],root);validate_document('resolved_config_v1',config)
    tid=config['definition']['task_id'];config_hash=build['config']['sha256']
    require(q.get('schema_version')=='environment_qualification_v1' and q.get('example_only') is False,'explicit qualification index required')
    require(q['task_id']==build['task_id']==tid and q['config_hash']==config_hash,'qualification task/config mismatch')
    require(q['build_manifest']==build_ref,'qualification build mismatch')
    descriptors=[]
    for ref in build['native_files']:
        if Path(ref['path']).suffix=='.json':
            descriptor=read_ref(ref,root)
            # Native state files are numeric arrays, not task descriptors.
            # Their registry binding and numeric shape are checked below.
            if not isinstance(descriptor,dict):continue
            if descriptor.get('schema_version')=='native_task_v2':
                require(descriptor.get('config')==config,'native descriptor config mismatch');descriptors.append(ref)
            require(not descriptor.get('calibration_only') and descriptor.get('mode')!='calibration','calibration-only build cannot deliver')
    xmls=[r for r in build['native_files'] if Path(r['path']).suffix=='.xml']
    require(xmls,'native compiled MJCF export missing')
    comparison=read_ref(q['native_model_comparison'],root)
    comparison_source=q['native_model_comparison']
    if comparison.get('schema_version')=='bound_native_model_comparison_v1':
        from .native_comparison import validate_bound_comparison
        comparison_source=validate_bound_comparison(q['native_model_comparison'],build_ref,root)
    from .importers.native_check import FIELDS
    require(comparison.get('status')=='pass' and comparison.get('exported_mjcf') in xmls,'native model comparison missing')
    checks=comparison.get('checks',[])
    require(len(checks)==len(FIELDS) and {c['field'] for c in checks}==set(FIELDS) and all(c.get('pass') is True for c in checks),'native model fields not faithfully exported')
    profile=read_ref(q['profile'],root)
    require(profile['id']==config['verification_profile'] and profile.get('enabled') is True,'profile not enabled for this config')
    required=profile['required_checks']
    for scope in ('global_checks','seed_checks'):
        require(bool(required[scope]),'empty required checks');unique(required[scope],'required check')
    require('native_model_fidelity' in required['global_checks'],'native model fidelity is required')
    if q.get('task_verification_contract') is not None:
        from .task_verification import validate_task_contract
        contract=validate_task_contract(q['task_verification_contract'],build_ref,root)
        require(q['profile']==contract['profile'] and q.get('registration_closure')==contract['registration_closure'],'qualification task contract profile/registration mismatch')
    else:
        require(q.get('calibration') is not None,'task verification contract or legacy calibration required')
        calibration=read_ref(q['calibration'],root)
        require(calibration.get('schema_version')=='environment_calibration_v1' and calibration.get('status')=='pass','calibration missing or failed')
        require(calibration['profile_ref']==profile['id'] and calibration['profile_sha256']==q['profile']['sha256'],'calibration profile hash mismatch')
        require(calibration.get('required_checks')==required,'calibration check coverage mismatch')
        require(calibration.get('evidence_refs') and calibration.get('good_cases'),'calibration measurements missing')
        require(all(c.get('task_id') and type(c.get('seed')) is int and c.get('evidence') for c in calibration['good_cases']),'calibration good-case evidence missing')
        calibration_registry=calibration.get('evidence_registry',{})
        require(calibration_registry,'calibration raw evidence registry missing')
        cases={}
        for case in calibration['good_cases']:
            cases.setdefault(case['task_id'],[]).append(case['seed'])
        require(len(cases)>=2 and all(len(ids)>=20 and len(ids)==len(set(ids)) for ids in cases.values()),'calibration requires two tasks and twenty distinct seeds each')
        bad=calibration.get('bad_cases',[])
        physical=set();resolved_physical=set();case_identities={}
        for case in calibration['good_cases']:
            measured=read_ref(case['evidence'],root);validate_document('verifier_report_v1',measured)
            case_config=read_ref(case['config'],root);validate_document('resolved_config_v1',case_config)
            require(measured['config_hash']==case['config']['sha256'] and case_config['definition']['task_id']==measured['task_id'] and case_config['verification_profile']==profile['id'] and case_config['definition']['family']==config['definition']['family'],'calibration case config mismatch')
            case_build=read_ref(case['build_manifest'],root);validate_document('build_manifest_v1',case_build)
            require(case_build['task_id']==case['task_id'] and case_build['config']==case['config'],'calibration build/config mismatch')
            from task_proposer.identity import task_identity
            identity=task_identity(case_config['definition'],case_config)['resolved_fingerprint']
            physical.add(case_build['task_fingerprint']);resolved_physical.add(identity)
            binding=(case['config']['sha256'],case_build['task_fingerprint'])
            require(case_identities.get(case['task_id'],binding)==binding,'calibration task config changed across seeds')
            case_identities[case['task_id']]=binding
            require(measured['task_id']==case['task_id'] and measured['seed']==case['seed'] and measured['status']=='pass','calibration good-case measurement identity mismatch')
            found={c['check_id']:c for c in measured['checks']}
            for cid in required['seed_checks']:
                c=found.get(cid,{})
                require(c.get('status')=='pass' and c.get('profile_ref')==profile['id'] and c.get('evidence_refs'),'calibration good case missing required measurement')
            require(all(eid in calibration_registry for c in measured['checks'] for eid in c['evidence_refs']),'calibration evidence ID unresolved')
        require(len(physical)>=2 and len(resolved_physical)>=2,'calibration requires two distinct physical configs')
        for case in bad:
            measured=read_ref(case['evidence'],root);validate_document('verifier_report_v1',measured)
            case_config=read_ref(case['config'],root);validate_document('resolved_config_v1',case_config)
            require(measured['config_hash']==case['config']['sha256'] and case_config['definition']['task_id']==measured['task_id'] and case_config['verification_profile']==profile['id'] and case_config['definition']['family']==config['definition']['family'],'calibration case config mismatch')
            found=[c for c in measured['checks'] if c['check_id']==case['check_id']]
            require(len(found)==1 and found[0]['status']==case.get('observed_status') and found[0]['profile_ref']==profile['id'] and found[0]['evidence_refs'],'bad-case observed measurement mismatch')
            require(all(eid in calibration_registry for c in measured['checks'] for eid in c['evidence_refs']),'calibration evidence ID unresolved')
        detected={c['check_id'] for c in bad if c.get('status')=='detected' and c.get('evidence') and c.get('expected_status') in ('fail','unknown') and c.get('observed_status')==c['expected_status']}
        for kind in ('ik_search_miss','path_search_miss'):
            require(any(c.get('kind')==kind and c.get('expected_status')==c.get('observed_status')=='unknown' and c.get('evidence') for c in bad),'finite-search miss calibration missing')
        require(set(required['global_checks']+required['seed_checks'])-{'native_model_fidelity'}<=detected,'calibration negative controls missing')
    require(q.get('plugin_manifest'),'frozen plugin lock missing')
    from runtime_plugins.freeze_code import verify_code
    plugin=verify_code(Path(q['plugin_manifest']['path']).parent)
    require(read_ref(q['plugin_manifest'],root)['code_sha256']==plugin['code_sha256'],'plugin code lock mismatch')
    registry=read_ref(q['native_registry'],root)
    require(registry.get('schema_version')=='generated_suite_registry_v2' and len(descriptors)==1,'generated native registry/descriptor required')
    task=q['registered_task']
    require(task.get('benchmark')=='libero-pro' and task.get('task_id')==0,'generated task identity invalid')
    rows=[r for r in registry['suites'] if r['name']==task['suite']]
    require(len(rows)==1,'registered suite missing or ambiguous')
    base=Path(q['native_registry']['path']).parent
    row=rows[0]
    for pathkey,hashkey in [('native_task_path','native_task_sha256'),('bddl_path','bddl_sha256'),('init_states_path','init_states_sha256')]:
        require(not Path(row[pathkey]).is_absolute(),'registry path must be relative')
        path=(base/row[pathkey]).resolve()
        require(path.is_relative_to(base),'registry path escapes bundle')
        ref=dict(path=str(path),sha256=row[hashkey]);read_ref(ref,root,json_value=False)
        if pathkey=='native_task_path':require(ref==descriptors[0],'registry native descriptor mismatch')
        if pathkey=='bddl_path':require(ref in build['native_files'],'registry BDDL differs from build')
        if pathkey=='init_states_path':
            states=read_ref(ref,root)
            require(isinstance(states,list) and states and all(isinstance(v,list) and v and all(type(x) in (int,float) and math.isfinite(x) for x in v) for v in states),'native initial states missing')
    registry=q.get('evidence_registry',{})
    require(bool(registry),'qualification evidence registry missing')
    def report(ref,seed):
        r=read_ref(ref,root);validate_document('verifier_report_v1',r)
        require(r['task_id']==tid and r['config_hash']==config_hash and r['seed']==seed,'qualification report identity mismatch')
        require(r['status']=='pass','environment checks incomplete or failed')
        unique([c['check_id'] for c in r['checks']],'check ID')
        found={c['check_id']:c for c in r['checks']}
        for cid in required['global_checks' if seed is None else 'seed_checks']:
            c=found.get(cid,{})
            require(c.get('status')=='pass' and c.get('profile_ref')==profile['id'] and c.get('required') is True and c.get('evidence_refs'),'required task evidence missing')
            refs=[registry.get(eid) for eid in c['evidence_refs']]
            require(all(ref is not None for ref in refs),'unresolved check evidence ID')
            if cid=='native_model_fidelity':
                require(any(ref in refs for ref in xmls) and comparison_source in refs,'model fidelity does not bind exported MJCF/comparison')
        if seed is not None and profile.get('oracle_protocol') in ('necessary_local_v1','necessary_local_v2'):
            validate_report_oracle_coverage(r,config,build,profile,registry,root)
        return r
    report(q['global_report'],None)
    unique([s['seed'] for s in q['seed_reports']],'qualification seed')
    reports={s['seed']:s['report'] for s in q['seed_reports']}
    # Candidate failures/unknowns belong in the sampler, not qualified reports.
    if q.get('task_verification_contract') is not None:
        require(not set(reports)&set(contract['excluded_seeds']+contract['excluded_eval_seeds']),'qualification includes excluded preparatory/evaluation seeds')
    for seed,ref in reports.items():report(ref,seed)
    return dict(index=q,build=build,config=config,profile=profile,reports=reports)


def validate_oracle_coverage(coverage,context,*,config_hash,seed,evidence_ids):
    """A fixed-kind pass cannot hide an unmeasured object or Mix stage."""
    from .oracle_registry import create_registry
    plan=create_registry().plan(context)
    from .oracle_scope import ORACLE_PROTOCOL,COVERAGE_SCHEMA,COVERAGE_SCOPE,validate_local_claim
    local_v2=getattr(context,'profile',{}).get('oracle_protocol')==ORACLE_PROTOCOL
    require(coverage.get('schema_version')==(COVERAGE_SCHEMA if local_v2 else 'oracle_condition_coverage_v1'),'typed condition coverage/profile protocol mismatch')
    require(coverage.get('scope')==COVERAGE_SCOPE,'necessary-local coverage scope required')
    if local_v2:require(coverage.get('oracle_protocol')==ORACLE_PROTOCOL and coverage.get('full_solution_validated') is False,'local coverage cannot certify a full solution')
    require(coverage.get('task_id')==context.config['definition'].get('task_id') and coverage.get('config_hash')==config_hash and coverage.get('seed')==seed,'condition coverage identity mismatch')
    rows=coverage.get('checks',[]);found={r['check_id']:r for r in rows}
    require(len(found)==len(rows) and set(found)=={s.check_id for s in plan},'complete exact per-condition required coverage missing')
    for spec in plan:
        row=found[spec.check_id]
        require(row.get('condition_id')==spec.condition_id and row.get('kind')==spec.kind,'condition coverage binding mismatch')
        require(row.get('status')=='pass' and row.get('evidence_refs') and set(row['evidence_refs'])<=set(evidence_ids),'required measured condition evidence missing')
        if local_v2:validate_local_claim(row.get('claim'),check_id=spec.check_id,condition_id=spec.condition_id,task_id=context.config['definition'].get('task_id'),config_hash=config_hash,seed=seed,status=row['status'])
    return True


def validate_report_oracle_coverage(report,config,build,profile,registry,root):
    from .oracle_registry import OracleContext,create_registry
    descriptors=[read_ref(r,root) for r in build['native_files'] if r['path'].endswith('/native-task.json')]
    require(len(descriptors)==1 and descriptors[0]['config']==config,'unique bound native descriptor required for Oracle coverage')
    context=OracleContext(config,descriptors[0]['profiles'],{});context.profile=profile
    plan=create_registry().plan(context)
    expected={'oracle.'+s.kind for s in plan}
    require(expected<=set(profile['required_checks']['seed_checks']),'profile omits required Oracle kind')
    found={c['check_id']:c for c in report['checks']}
    require(expected<=set(found),'required Oracle kind report missing')
    common=None
    for cid in expected:
        c=found[cid];candidates=[]
        for eid in c['evidence_refs']:
            ref=registry.get(eid);require(ref is not None,'unresolved Oracle evidence')
            if Path(ref['path']).suffix!='.json':continue
            value=read_ref(ref,root)
            if isinstance(value,dict) and value.get('schema_version') in ('oracle_condition_coverage_v1','oracle_condition_coverage_v2'):candidates.append((eid,value))
        require(len(candidates)==1,'one exact per-condition coverage artifact required per Oracle kind')
        eid,coverage=candidates[0]
        if common is None:common=eid
        require(eid==common,'Oracle kinds refer to different condition coverage')
        validate_oracle_coverage(coverage,context,config_hash=report['config_hash'],seed=report['seed'],evidence_ids=registry)
        if profile.get('oracle_protocol')=='necessary_local_v2':
            from .oracle_scope import validate_measurement_claim
            for row in coverage['checks']:
                measured=[]
                for raw_id in row['evidence_refs']:
                    raw_ref=registry[raw_id]
                    if Path(raw_ref['path']).suffix!='.json':continue
                    raw=read_ref(raw_ref,root)
                    if isinstance(raw,dict) and raw.get('check_id')==row['check_id'] and 'measurement' in raw:measured.append(raw)
                require(len(measured)==1,'exact source measurement required for each local claim')
                raw=measured[0]
                require(raw.get('config_hash')==report['config_hash'] and raw.get('seed')==report['seed'] and raw['measurement'].get('claim')==row['claim'],'coverage claim differs from actual seed measurement')
                validate_measurement_claim(raw['measurement'],check_id=row['check_id'],condition_id=row['condition_id'],task_id=config['definition']['task_id'],config_hash=report['config_hash'],seed=report['seed'],status=row['status'])

    return True
