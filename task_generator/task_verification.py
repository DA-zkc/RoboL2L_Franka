"""Exact per-task verification inputs, independent of development calibration."""
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require


def validate_task_contract(contract_ref,build_ref,root,*,policy=None):
    """Reopen actual production preparation and its frozen source identity.

    This contract authorizes measurement only. Admission still requires passing
    global and seed reports, original registration and independent reopen.
    """
    from .business_runtime import _verify_prepared_origin,_build_runtime_identity
    from .oracle_scope import validate_profile_protocol
    contract=read_ref(contract_ref,root);build=read_ref(build_ref,root);config=read_ref(build['config'],root)
    require(contract.get('schema_version')=='task_verification_contract_v1','unknown task verification contract')
    require(contract.get('qualified') is False and contract.get('scope')=='per_task_environment_verification_not_development_calibration','verification inputs cannot assert qualification')
    require(contract['build_manifest']==build_ref and contract['config']==build['config'] and contract['task_id']==build['task_id']==config['definition']['task_id'],'task verification contract build/config mismatch')
    prepared=read_ref(contract['prepared_inputs'],root)
    for key in ('profile','goal_controls','source_derivation'):
        require(contract[key]==prepared[key],'task verification contract differs from actual prepared '+key)
    profile=read_ref(contract['profile'],root);controls=read_ref(contract['goal_controls'],root);derivation=read_ref(contract['source_derivation'],root)
    require(profile['id']==config['verification_profile'] and profile.get('enabled') is True,'task verification profile mismatch or disabled')
    validate_profile_protocol(profile)
    require(controls['config_hash']==build['config']['sha256'] and controls['profile']==contract['profile'],'task verification control/config mismatch')
    require(derivation['build_manifest']==build_ref,'task verification source derivation/build mismatch')
    _build_runtime_identity(build_ref,root);_verify_prepared_origin(prepared,build,build_ref,root)
    read_ref(contract['registration_closure'],root)
    evaluation=read_ref(contract['evaluation_campaign'],root)['unseen_seeds']
    require(isinstance(evaluation,list) and evaluation and all(type(seed) is int and seed>=0 for seed in evaluation) and len(evaluation)==len(set(evaluation)) and evaluation==contract['excluded_eval_seeds'],'task verification evaluation campaign changed')
    excluded=contract['excluded_seeds']
    require(isinstance(excluded,list) and all(type(seed) is int and seed>=0 for seed in excluded) and excluded==sorted(set(excluded)) and prepared['preflight_seed'] in excluded and not set(excluded)&set(evaluation),'task verification seed exclusions changed')
    require(type(contract['selection_rng_seed']) is int,'task verification selection seed required')
    if policy is not None:
        require(policy.get('schema_version')=='task_verification_policy_v1' and policy.get('task_verification_contract')==contract_ref,'unknown task verification policy')
        for key in ('profile','goal_controls','registration_closure','evaluation_campaign','selection_rng_seed','excluded_seeds','excluded_eval_seeds'):
            require(policy[key]==contract[key],'task verification policy differs from contract '+key)
        require(policy['source_build']==build_ref and policy['preflight_seed']==prepared['preflight_seed'],'task verification policy build/preflight mismatch')
    return contract


def validate_task_sampling(contract,settings):
    """Frozen sampling retains the contract's RNG and held-out seed boundary."""
    require(settings['selection_rng_seed']==contract['selection_rng_seed'],'sampler selection differs from task verification contract')
    require(sorted(settings['excluded'])==sorted(set(contract['excluded_seeds']+contract['excluded_eval_seeds'])),'sampler exclusions differ from task verification contract')
    return True
