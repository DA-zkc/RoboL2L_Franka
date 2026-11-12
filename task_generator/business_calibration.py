"""On-demand two-configuration calibration through the common native job graph.

This is outer orchestration, not a native checker or an admission shortcut.
Only the common collector/assembler/promoter can return measured promotion.
"""
import hashlib
from pathlib import Path
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical


def run_business_calibration(*,config_ref,catalog_ref,annotations_ref,compile_runtime_ref,
                             protocol_ref,registration_closure,evaluation_campaign,
                             selection_rng_seed,artifact_root,output,store,
                             excluded_seeds=(),heartbeat=lambda:None):
    from .native_worker import verify_runtime,NativeCompileCallback
    from .config import resolve_bindings
    from .catalog_projection import project_generator_inputs
    from .proposal_inputs import source_parameter_annotations
    from .calibration_variants import derive_calibration_variant
    from .calibration_driver import run_calibration_matrix
    from .calibration_handoff import production_policy
    root=Path(artifact_root).resolve();out=Path(output).resolve()
    require(out.is_relative_to(root),'business calibration output escapes artifact root')
    out.mkdir(parents=True,exist_ok=True,mode=0o700);heartbeat()
    lock=verify_runtime(compile_runtime_ref,root)
    require(lock['mode']=='calibration' and lock['catalog']==catalog_ref,'actual calibration runtime/catalog required')
    config=read_ref(config_ref,root);validate_document('resolved_config_v1',config)
    catalog=read_ref(catalog_ref,root);annotations=read_ref(annotations_ref,root)
    resolve_bindings(config,catalog,mode='calibration')
    projected=project_generator_inputs(config['definition'],catalog,source_parameter_annotations(catalog,annotations),mode='calibration')
    if projected['status']!='projected':return dict(status='unavailable',reason='source_bound_candidate_projection_unavailable',diagnostics=projected['diagnostics'],product_unsupported=False,qualified=False)
    variant=derive_calibration_variant(config,projected['generator_inputs'])
    if variant['status']!='derived':return variant
    second=variant['config'];validate_document('resolved_config_v1',second);resolve_bindings(second,catalog,mode='calibration')
    second_ref=seal(out/'inputs',second);derivation_ref=seal(out/'inputs',dict(source_config=config_ref,variant=second_ref,derivation=variant['derivation'],qualified=False))
    read_ref(registration_closure,root);protocol=read_ref(protocol_ref,root);campaign=read_ref(evaluation_campaign,root)
    excluded=sorted(set(excluded_seeds)|set(campaign['unseen_seeds'])|set(campaign.get('dev_seeds',[])))
    require(all(type(seed) is int and seed>=0 for seed in excluded),'nonnegative excluded calibration seeds required')
    source_protocol_ref=protocol_ref
    preflight=protocol['preflight_seed']
    require(type(preflight) is int and preflight>=0,'nonnegative calibration preflight seed required')
    while preflight in excluded:preflight+=1
    protocol_ref=seal(out/'inputs',dict(protocol,preflight_seed=preflight))
    protocol_derivation=seal(out/'inputs',dict(schema_version='calibration_protocol_seed_derivation_v1',source_protocol=source_protocol_ref,derived_protocol=protocol_ref,excluded_seeds=excluded,changed_fields=['preflight_seed'] if preflight!=protocol['preflight_seed'] else [],rule='first non-excluded integer at or above source preflight; physical and search protocol unchanged'))
    require(type(selection_rng_seed) is int and selection_rng_seed>=0,'nonnegative selection RNG seed required')
    versions=dict(source=config_ref,variant=second_ref,catalog=catalog_ref,annotations=annotations_ref,runtime=compile_runtime_ref,protocol=protocol_ref,protocol_derivation=protocol_derivation,registration_closure=registration_closure,evaluation_campaign=evaluation_campaign,excluded_seeds=excluded)
    key=hashlib.sha256(canonical(versions).encode()).hexdigest();source_key='business-'+key[:16]+'-source';variant_key='business-'+key[:16]+'-variation'
    cases={};rows=[]
    for case_id,value,ref in ((source_key,config,config_ref),(variant_key,second,second_ref)):
        cases[case_id]=dict(config=value,config_ref=ref,compiler=NativeCompileCallback(compile_runtime_ref,root),compile_runtime_ref=compile_runtime_ref,resource='business',registration_closure=registration_closure,excluded_seeds=excluded)
        rows.append(dict(case_id=case_id,family=value['definition']['family'],config_ref=ref))
    matrix=dict(schema_version='business_scope_calibration_matrix_v1',native_catalog_ref=catalog_ref,annotations_ref=annotations_ref,cases=rows,variation_derivation=derivation_ref)
    matrix_ref=seal(out/'inputs',matrix);heartbeat()
    # Explicit partial-scope entry: no all-13 reference-matrix validator and no
    # nested scene pool. The caller already owns one of three outer leases.
    report=run_calibration_matrix(matrix,cases,root,store=store,slots=1,resources={'business':1},protocol_ref=protocol_ref,resume=True,checkpoint=out/('jobs-'+key+'.json'),heartbeat=heartbeat)
    heartbeat();report_ref=seal(out/'reports',dict(report,matrix=matrix_ref,input_versions=versions,qualified=False))
    if report['status']!='pass':return dict(status=report['status'],reason='actual_common_calibration_'+report['status'],report_ref=report_ref,variation_derivation=derivation_ref,qualified=False)
    require(len(report['promotions'])==1,'one actual proposed calibration scope required')
    promotion=report['promotions'][0]
    scopes=[row for row in report['results'] if row['status']=='pass' and source_key in row.get('policies',{})]
    require(len(scopes)==1,'actual prepared source policy missing or ambiguous')
    # This policy is a reusable measured calibration source. The resumed task
    # still prepares new production controls/global evidence after recompile.
    policy=production_policy(scopes[0]['policies'][source_key],promotion['calibration_ref'],evaluation_campaign,root,selection_rng_seed=selection_rng_seed,excluded_seeds=excluded)
    production_runtime=seal(out/'runtimes',dict(lock,mode='production',catalog=promotion['catalog_ref']))
    verify_runtime(production_runtime,root)
    return dict(status='pass',promoted_refs=dict(promotion,compile_runtime_ref=production_runtime,policy_refs=[policy]),report_ref=report_ref,variation_derivation=derivation_ref,qualified=False,scope='actual_scope_calibration_only_resume_fresh_production_verification')
