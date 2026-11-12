"""Locked CPU-only entry known-fault conversion; creates no native scene."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def publish_bad_reports(output,bundle,producer_binding):
    from task_proposer.artifacts import publish,file_ref
    from task_proposer.contracts import require,validate_document
    from task_proposer.identity import canonical
    output=Path(output);require(not output.exists(),'new immutable bad-report directory required')
    require(bundle['qualified'] is False and bundle['normal_entry_eligible'] is False,'negative controls cannot become normal eligible seeds')
    by_kind={item['kind']:item for item in bundle['reports']};require(len(by_kind)==len(bundle['reports'])==len(bundle['bad_cases']),'unique complete control-report mapping required')
    for case in bundle['bad_cases']:
        report=by_kind[case['kind']]['report'];validate_document('verifier_report_v1',report)
        target=[c for c in report['checks'] if c['check_id']==case['check_id']]
        require(len(target)==1 and target[0]['status']==case['observed_status'] and case['expected_status'] in ('fail','unknown'),'bad-case outcome differs from its actual verifier check')
        require(case['status']==('detected' if case['observed_status']==case['expected_status'] else 'not_detected'),'bad-case detection summary changed')
        require(all(key in bundle['evidence_registry'] for check in report['checks'] for key in check['evidence_refs']),'bad-report evidence reference unresolved')
    output.mkdir(parents=True,mode=0o700);cases=[]
    for case in bundle['bad_cases']:
        item=by_kind[case['kind']];name=item['label']+'-'+item['kind']
        require(name and all(c.isalnum() or c in '_-' for c in name),'safe typed control filename required')
        ref=file_ref(publish(output/'reports'/(name+'.json'),canonical(item['report']).encode()))
        cases.append(dict(case,evidence=ref))
    registry=file_ref(publish(output/'evidence-registry.json',canonical(bundle['evidence_registry']).encode()))
    raw=file_ref(publish(output/'complete-bundle.json',canonical(bundle).encode()))
    execution=file_ref(publish(output/'producer-execution.json',canonical(producer_binding).encode()))
    manifest=dict(schema_version='lift_bad_control_artifacts_v1',bad_cases=cases,evidence_registry=registry,complete_bundle=raw,producer_execution=execution,qualified=False,profile_enabled=False,normal_entry_eligible=False)
    publish(output/'manifest.json',canonical(manifest).encode());return manifest


def main():
    parser=argparse.ArgumentParser()
    for key in ('source-manifest','source-run','dynamic','path','path-helper','evaluation-profile','native-binding','entry-run','fault-index','fault-helper','artifact-root','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    parser.add_argument('--source-manifest-sha256',required=True);parser.add_argument('--label',required=True);parser.add_argument('--seed',type=int,required=True)
    args=parser.parse_args();raw=args.source_manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=args.source_manifest_sha256:raise ValueError('explicit bad-control producer source lock changed')
    lock=json.loads(raw);names=('lift_measurements','lift_verifier','lift_entry','lift_bad_controls')
    if lock.get('schema_version')!='lift_report_producer_sources_v1' or set(lock['modules'])!=set(names):raise ValueError('complete explicit four-module bad-control closure required')
    def verify_sources():
        if Path(lock['script']['path']).resolve()!=Path(__file__).resolve():raise ValueError('actual bad-control script differs from source lock')
        for ref in [lock['script'],*lock['modules'].values()]:
            path=Path(ref['path'])
            if not path.is_absolute() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('actual bad-control source bytes changed')
    verify_sources();import task_generator
    for name in names:
        full='task_generator.'+name;spec=importlib.util.spec_from_file_location(full,lock['modules'][name]['path']);module=importlib.util.module_from_spec(spec);sys.modules[full]=module;setattr(task_generator,name,module);spec.loader.exec_module(module)
    from task_proposer.artifacts import file_ref
    from task_generator.lift_verifier import LiftReportProducer
    from task_generator.lift_bad_controls import entry_fault_reports
    producer=LiftReportProducer(file_ref(args.source_run),args.artifact_root)
    sample=producer.load_sample(args.label,args.seed,file_ref(args.dynamic),file_ref(args.path),supplemental_native_binding_ref=file_ref(args.native_binding),path_helper_ref=file_ref(args.path_helper))
    bundle=entry_fault_reports(producer,sample,file_ref(args.fault_index),entry_run_ref=file_ref(args.entry_run),expected_fault_helper_ref=file_ref(args.fault_helper),evaluation_profile_ref=file_ref(args.evaluation_profile))
    verify_sources()
    binding=dict(schema_version='lift_bad_report_execution_v1',source_manifest=file_ref(args.source_manifest),python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),mode='CPU_existing_artifacts_only_no_native_scene',input_refs=[file_ref(path) for path in (args.source_run,args.dynamic,args.path,args.path_helper,args.evaluation_profile,args.native_binding,args.entry_run,args.fault_index,args.fault_helper)],actual_module_sources={name:file_ref(sys.modules['task_generator.'+name].__file__) for name in names},qualified=False,normal_entry_eligible=False)
    manifest=publish_bad_reports(args.output,bundle,binding)
    print(json.dumps(dict(manifest=file_ref(args.output/'manifest.json'),bad_cases=[dict(kind=case['kind'],check_id=case['check_id'],expected_status=case['expected_status'],observed_status=case['observed_status'],status=case['status']) for case in manifest['bad_cases']],diagnostics=bundle['diagnostics'],qualified=False,profile_enabled=False,normal_entry_eligible=False),sort_keys=True,allow_nan=False))


if __name__=='__main__':main()
