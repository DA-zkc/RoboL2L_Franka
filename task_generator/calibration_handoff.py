"""Preserve measured versions and seed separation at the production handoff.

Policy construction is metadata only. The catalog promotion must independently
reassemble actual calibration evidence before any production runtime is issued.
"""
from pathlib import Path
from task_proposer.artifacts import read_ref, seal
from task_proposer.contracts import require


def calibration_used_seeds(calibration, artifact_root):
    """Isolate all measured candidates, negative resets and reopen seeds."""
    import json
    seeds = []
    for group in ('good_cases', 'bad_cases', 'global_cases'):
        for case in calibration.get(group, []):
            if case.get('seed') is not None:
                seeds.append(case['seed'])
    for ref in calibration.get('evidence_registry', {}).values():
        raw = read_ref(ref, artifact_root, json_value=False)
        try:
            record = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue  # Binary observations carry no reset metadata.
        if isinstance(record, dict) and record.get('schema_version') in (
                'native_global_reopen_v1', 'native_calibration_sampling_history_v1'):
            seeds.extend(sample['seed'] for sample in record['samples'])
    require(all(type(seed) is int and seed >= 0 for seed in seeds),
            'invalid measured calibration seed')
    return set(seeds)


def production_policy(prepared_ref, calibration_ref, evaluation_campaign,
                      artifact_root, *, selection_rng_seed, excluded_seeds=()):
    artifact_root = Path(artifact_root).resolve()
    prepared = read_ref(prepared_ref, artifact_root)
    calibration = read_ref(calibration_ref, artifact_root)
    profile = read_ref(prepared['profile'], artifact_root)
    require(calibration.get('status') == 'pass' and
            calibration.get('profile_sha256') == prepared['profile']['sha256'] and
            calibration.get('profile_ref') == profile['id'],
            'production policy requires matching passed calibration/profile')
    require(profile.get('enabled') is True, 'calibrated profile is not enabled')
    controls = read_ref(prepared['goal_controls'], artifact_root)
    require(controls['profile'] == prepared['profile'], 'goal control profile differs')
    require(prepared.get('registration_closure'), 'original registration closure required')
    read_ref(prepared['registration_closure'], artifact_root)
    evaluation = read_ref(evaluation_campaign, artifact_root)['unseen_seeds']
    measured = [prepared['preflight_seed']] + list(calibration_used_seeds(calibration, artifact_root))
    require(all(type(seed) is int and seed >= 0 for seed in
                measured + list(excluded_seeds) + evaluation), 'nonnegative integer seeds required')
    require(len(evaluation) == len(set(evaluation)), 'duplicate evaluation seeds')
    require(not set(measured).intersection(evaluation), 'calibration/evaluation seeds overlap')
    require(type(selection_rng_seed) is int and selection_rng_seed >= 0,
            'explicit nonnegative selection RNG seed required')
    return seal(artifact_root / 'production-policies', dict(
        prepared, calibration=calibration_ref,
        evaluation_campaign=evaluation_campaign, excluded_eval_seeds=evaluation,
        excluded_seeds=sorted(set(measured).union(excluded_seeds)),
        selection_rng_seed=selection_rng_seed))


def prepare_production_runtime(calibration_report_ref, calibration_runtime_config, output):
    """Reassemble each measured scope, merge promotion, and bind per-case policies.

    This is CPU-only. It neither qualifies environments nor starts training.
    """
    from pathlib import Path
    from .acceptance import validate_matrix
    from .calibration_driver import validate_calibration_bindings
    from .promotion import promote_calibrated_catalog
    from .native_worker import verify_runtime

    report = read_ref(calibration_report_ref)
    require(report.get('phase') == 'calibration' and report.get('status') in ('pass', 'pending', 'fail') and isinstance(report.get('results'), list),
            'complete calibration report metadata is required before production handoff')
    root = Path(calibration_runtime_config['artifact_root']).resolve()
    out = Path(output).resolve()
    require(out.is_relative_to(root), 'production handoff output escapes artifact root')
    read_ref(calibration_report_ref, root)
    matrix = read_ref(report['matrix'], root)
    rows = validate_matrix(matrix)
    bindings = calibration_runtime_config['cases']
    require(set(bindings) == {row['case_id'] for row in rows}, 'handoff case coverage differs')
    code = validate_calibration_bindings(bindings, calibration_runtime_config['resources'])
    require(code == report['code_sha256'], 'calibration report code differs')
    locks = {key: verify_runtime(binding['compile_runtime_ref'], root)
             for key, binding in bindings.items()}
    catalogs = [lock['catalog'] for lock in locks.values()]
    require(len({ref['sha256'] for ref in catalogs}) == 1, 'calibration source catalogs differ')
    catalog = catalogs[0]
    annotations = calibration_runtime_config['annotations_ref']
    compiled = {row['task_case']: row['build_manifest'] for row in report['results'] if row.get('build_manifest')}
    require(set(compiled) <= set(bindings), 'calibration compiled case coverage differs')
    matrix_configs = {row['case_id']: row['config_ref'] for row in rows}
    for case, build_ref in compiled.items():
        build = read_ref(build_ref, root)
        require(read_ref(build['config'], root) == read_ref(matrix_configs[case], root),
                'matrix configuration differs from actual calibration build')
        proof = read_ref(build['runtime_lock'], root)['proof_native_compile_runtime']
        require(proof == bindings[case]['compile_runtime_ref'], 'case runtime differs from actual calibration build')
    assembled = {row['case_id']: row for row in report['results'] if row.get('promotion_receipt_ref') and row['status'] == 'pass'}
    scope_rows = [row for row in report['results'] if row.get('policies') and row['status'] == 'pass' and
                  row['case_id'].removesuffix(':calibration_scope') + ':calibration_assemble' in assembled]
    policy_refs = {}
    merged_receipts = []
    case_catalogs = {}
    for scope in scope_rows:
        require(scope['status'] == 'pass', 'calibration scope did not pass')
        key = scope['case_id'].removesuffix(':calibration_scope')
        result = assembled[key + ':calibration_assemble']
        require(result['status'] == 'pass', 'calibration assembly did not pass')
        receipt = read_ref(result['promotion_receipt_ref'], root)
        require(receipt['source_catalog'] == catalogs[0] and
                receipt['source_annotations'] == calibration_runtime_config['annotations_ref'],
                'promotion source versions differ from runtime input')
        require(receipt['profile'] == scope['profile'] and
                receipt['calibration'] == result['calibration_ref'],
                'calibration scope/receipt versions differ')
        case_keys = scope['keys']
        require(case_keys and set(case_keys) == set(scope['policies']) and set(case_keys) <= set(compiled), 'scope policy/build coverage differs')
        require(not set(case_keys).intersection(policy_refs), 'case belongs to multiple calibration scopes')
        for case in case_keys:
            require(case in bindings, 'unknown calibration case')
            prepared = read_ref(scope['policies'][case], root)
            require(prepared['profile'] == scope['profile'], 'case policy profile differs from scope')
            require(prepared['registration_closure'] == bindings[case]['registration_closure'],
                    'original registration closure changed')
            evaluation = bindings[case].get('evaluation_campaign', calibration_runtime_config.get('evaluation_campaign'))
            require(evaluation, 'original evaluation campaign required for production handoff')
            selection = bindings[case].get('selection_rng_seed', calibration_runtime_config.get('selection_rng_seed'))
            require(selection is not None, 'explicit selection RNG seed required for production handoff')
            excluded = (list(calibration_runtime_config.get('excluded_seeds', [])) +
                        list(bindings[case].get('excluded_seeds', [])))
            policy_refs[case] = production_policy(scope['policies'][case], result['calibration_ref'],
                evaluation, root, selection_rng_seed=selection, excluded_seeds=excluded)
        # Keep each case's verified scope catalog stable when another scope becomes
        # ready. The combined catalog is also published for common retrieval.
        isolated = promote_calibrated_catalog(catalogs[0], calibration_runtime_config['annotations_ref'],
            scope['profile'], result['calibration_ref'], bindings[case_keys[0]]['compile_runtime_ref'],
            root, root / 'verified-calibration-scopes' / result['calibration_ref']['sha256'])
        require(read_ref(isolated['catalog_ref'], root) == read_ref(receipt['catalog'], root),
                'published scope catalog differs from reassembled calibration')
        for case in case_keys:case_catalogs[case] = isolated['catalog_ref']
        # Reassemble the actual evidence again; append only its source/checker
        # capabilities to the accumulated catalog, never merge unverified flags.
        merged = promote_calibrated_catalog(catalog, annotations, scope['profile'],
            result['calibration_ref'], bindings[case_keys[0]]['compile_runtime_ref'],
            root, out / 'promotions' / key)
        catalog, annotations = merged['catalog_ref'], merged['annotations_ref']
        merged_receipts.append(merged['promotion_receipt_ref'])
    production = {}
    for case, binding in bindings.items():
        if case not in policy_refs:
            production[case] = dict(resource=binding['resource'], status='awaiting_calibration',
                                    reason='scope_has_no_passed_calibration', calibration_report=calibration_report_ref)
            continue
        lock = dict(locks[case], mode='production', catalog=case_catalogs[case])
        ref = seal(root / 'production-runtime-locks', lock)
        verify_runtime(ref, root)
        production[case] = dict(resource=binding['resource'], compile_runtime_ref=ref,
                                verification_policy_ref=policy_refs[case])
    config = dict(artifact_root=str(root), resources=calibration_runtime_config['resources'],
                  cases=production, annotations_ref=annotations, catalog_ref=catalog, source_code_sha256=code,
                  calibration_report=calibration_report_ref, promotion_receipts=merged_receipts)
    return seal(out / 'runtime-config', config)
