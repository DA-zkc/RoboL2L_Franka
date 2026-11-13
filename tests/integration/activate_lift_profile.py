"""Explicit, scoped F01 policy activation after the measured assembly passes.

Reassembles all evidence against the new enabled profile hash. This does not
qualify a production task, issue seeds, register a task or start training.
"""
import argparse
import importlib.util
import sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--receipt',type=Path,required=True)
    p.add_argument('--receipt-sha256',required=True)
    p.add_argument('--artifact-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reviewed-model-fields-sha256',required=True)
    args=p.parse_args()
    from task_proposer.artifacts import read_ref,file_ref,seal,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    require(args.output.resolve().is_relative_to(args.artifact_root.resolve()) and not args.output.exists(),'new private output directory required')
    receipt_ref=dict(path=str(args.receipt),sha256=args.receipt_sha256)
    receipt=read_ref(receipt_ref,args.artifact_root)
    require(receipt['schema_version']=='lift_calibration_assembly_receipt_v1' and receipt['status']=='pass' and receipt['profile_enabled'] is False and receipt['qualified'] is False,'actual disabled assembly pass required')
    lock=read_ref(receipt['input_lock'],args.artifact_root)
    require(lock['schema_version']=='lift_calibration_assembly_inputs_v1','original assembly inputs required')
    import task_generator
    for name in ('qualification','calibration'):
        ref=lock['modules'][name];read_ref(ref,args.artifact_root,json_value=False)
        full='task_generator.'+name;spec=importlib.util.spec_from_file_location(full,ref['path'])
        module=importlib.util.module_from_spec(spec);sys.modules[full]=module;setattr(task_generator,name,module);spec.loader.exec_module(module)
    from task_generator.calibration import assemble_calibration
    old=read_ref(receipt['profile'],args.artifact_root);calibration=read_ref(receipt['calibration'],args.artifact_root)
    require(old['enabled'] is False and old['activation_status']=='pending_root_review' and calibration['profile_sha256']==receipt['profile']['sha256'],'original profile/assembly binding differs')
    require(old['physics']==read_ref(lock['evaluation_profile'],args.artifact_root) and old['stability_caps']==lock['stability_caps'] and old['hold_protocol']==lock['hold_protocol'],'reviewed numeric policy differs from measured inputs')
    require(len(args.reviewed_model_fields_sha256)==64 and all(c in '0123456789abcdef' for c in args.reviewed_model_fields_sha256),'explicit reviewed native model identity required')
    profile=dict(old,enabled=True,activation_status='root_reviewed_actual_calibration_coverage',
                 native_model_fields_sha256=args.reviewed_model_fields_sha256,
                 calibration_assembly_receipt=receipt_ref,
                 activation_scope='same_source_cube_native_geometry_and_fixed_Panda_only_each_new_task_requires_fresh_seed_and_global_verification')
    profile_ref=seal(args.output/'profiles',profile)
    result=assemble_calibration(profile_ref,calibration['good_cases'],calibration['global_cases'],calibration['bad_cases'],calibration['evidence_registry'],args.artifact_root)
    calibration_ref=seal(args.output/'calibrations',result)
    output=dict(schema_version='lift_profile_activation_receipt_v1',profile=profile_ref,calibration=calibration_ref,
                source_assembly=receipt_ref,activation_script=file_ref(__file__),status=result['status'],
                profile_enabled=True,qualified=False,training_started=False,
                good_seed_reports=len(result['good_cases']),negative_controls=len(result['bad_cases']),
                python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()))
    publish(args.output/'receipt.json',canonical(output).encode());print(canonical(output))


if __name__=='__main__':main()
