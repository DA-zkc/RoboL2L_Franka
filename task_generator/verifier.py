"""Three-valued environment evidence, separate from the unchanged learning V."""
from task_proposer.contracts import require, unique, validate_document


def combine_checks(task_id,config_hash,seed,profile_ref,required_ids,checks,*,example_only=False):
    """required_ids is frozen by the calibrated profile, never by model output.

    Missing required measurements become explicit unknown entries. A search miss
    is supplied as unknown by the corresponding native checker, not as fail.
    This aggregator does not execute physics or establish solvability by itself.
    """
    unique(required_ids,'required check');require(required_ids,'required profile checks absent')
    unique([c['check_id'] for c in checks],'verifier check')
    found={c['check_id']:dict(c) for c in checks}
    for check_id in required_ids:
        if check_id not in found:
            found[check_id]=dict(check_id=check_id,status='unknown',required=True,profile_ref=profile_ref,
                                measurements=[],evidence_refs=[],reason='required_native_measurement_missing')
        c=found[check_id]
        require(c['required'] and c['status']!='not_applicable','caller downgraded required check')
        require(c['profile_ref']==profile_ref,'check uses a different calibrated profile')
    ordered=[found[k] for k in sorted(found)]
    statuses=[c['status'] for c in ordered if c['required']]
    status='fail' if any(c['status']=='fail' for c in ordered) else 'unknown' if 'unknown' in statuses else 'pass'
    result=dict(schema_version='verifier_report_v1',example_only=example_only,task_id=task_id,config_hash=config_hash,
        scope='global' if seed is None else 'seed',seed=seed,status=status,checks=ordered,
        evidence_scope='necessary_conditions_and_local_witnesses_only')
    validate_document('verifier_report_v1',result,allow_examples=example_only)
    return result


def classify_outcome(report):
    if report['status']=='pass':return 'qualified'
    return 'skip_task' if report['scope']=='global' else 'resample_seed'
