"""CPU-only assembly of independently published native calibration reports.

Run under the locked native interpreter. No scene, activation, qualification or
delivery occurs here. Every input and the two new decoder sources are pinned
by the caller's immutable source/input lock.
"""
import argparse
import importlib.util
import sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--lock',type=Path,required=True)
    parser.add_argument('--lock-sha256',required=True)
    parser.add_argument('--artifact-root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from task_proposer.artifacts import read_ref,file_ref,seal,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    require(args.output.resolve().is_relative_to(args.artifact_root.resolve()),'assembly output escapes private artifact root')
    lock_ref=dict(path=str(args.lock),sha256=args.lock_sha256)
    lock=read_ref(lock_ref,args.artifact_root)
    require(lock['schema_version']=='lift_calibration_assembly_inputs_v1','explicit assembly input lock required')
    require(lock['script']==file_ref(__file__),'assembly script source differs')
    require(set(lock['modules'])=={'qualification','calibration'},'exact decoder source closure required')
    import task_generator
    for name in ('qualification','calibration'):
        ref=lock['modules'][name];read_ref(ref,args.artifact_root,json_value=False)
        full='task_generator.'+name;spec=importlib.util.spec_from_file_location(full,ref['path'])
        module=importlib.util.module_from_spec(spec);sys.modules[full]=module;setattr(task_generator,name,module);spec.loader.exec_module(module)
    from task_generator.calibration import assemble_calibration
    positive=read_ref(lock['positive_manifest'],args.artifact_root)
    bundle=read_ref(positive['complete_bundle'],args.artifact_root)
    require(positive['qualified'] is False and positive['profile_enabled'] is False,'calibration source cannot be a qualified task')
    registry=read_ref(positive['evidence_registry'],args.artifact_root)
    globals_summary=read_ref(lock['global_controls'],args.artifact_root)
    good=[];global_cases=[];bad=[]
    def merge(values):
        for key,ref in values.items():
            require(key not in registry or registry[key]==ref,'evidence registry collision')
            registry[key]=ref
    for item in positive['reports']:
        report=read_ref(item['report'],args.artifact_root)
        build_ref=globals_summary['labels'][item['label']]['build_manifest']
        build=read_ref(build_ref,args.artifact_root)
        case=dict(task_id=report['task_id'],config=build['config'],build_manifest=build_ref,evidence=item['report'])
        if report['seed'] is None:global_cases.append(case)
        else:good.append(dict(case,seed=report['seed']))
    for ref in lock['negative_manifests']:
        manifest=read_ref(ref,args.artifact_root)
        require(manifest['qualified'] is False and manifest['profile_enabled'] is False,'negative input cannot activate anything')
        merge(read_ref(manifest['evidence_registry'],args.artifact_root))
        bad.extend(manifest['bad_cases'])
    for label,row in globals_summary['labels'].items():
        for negative in row['negative_validations']:
            result=read_ref(negative['result'],args.artifact_root)
            require(result['qualified'] is False and result['profile_enabled'] is False,'global negative input cannot activate anything')
            merge(result['evidence_registry']);bad.append(negative['case'])
    profile=dict(bundle['draft_profile'],evaluation_profile=lock['evaluation_profile'],
                 physics=read_ref(lock['evaluation_profile'],args.artifact_root),
                 stability_caps=lock['stability_caps'],hold_protocol=lock['hold_protocol'],enabled=False,
                 scope='F01_single_source_cube_fixed_Panda_measured_checks_and_local_witnesses',
                 activation_status='pending_root_review',source_report_manifest=lock['positive_manifest'])
    require(not args.output.exists(),'new immutable assembly output required')
    profile_ref=seal(args.output/'profiles',profile)
    result=assemble_calibration(profile_ref,good,global_cases,bad,registry,args.artifact_root)
    calibration_ref=seal(args.output/'calibrations',result)
    receipt=dict(schema_version='lift_calibration_assembly_receipt_v1',input_lock=lock_ref,
                 profile=profile_ref,calibration=calibration_ref,good_seed_reports=len(good),
                 good_global_reports=len(global_cases),negative_controls=len(bad),status=result['status'],
                 profile_enabled=False,qualified=False,python=file_ref(sys.executable),
                 python_prefix=str(Path(sys.prefix).resolve()),actual_sources={name:file_ref(sys.modules['task_generator.'+name].__file__) for name in lock['modules']})
    publish(args.output/'receipt.json',canonical(receipt).encode())
    print(canonical(receipt))


if __name__=='__main__':main()
