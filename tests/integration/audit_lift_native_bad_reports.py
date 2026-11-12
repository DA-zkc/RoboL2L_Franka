"""Locked CPU-only mapping of existing native physics/search controls."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser()
    for key in ('source-manifest','source-run','dynamic','path','path-helper','evaluation-profile','native-binding','search-controls','artifact-root','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--source-manifest-sha256',required=True);p.add_argument('--label',required=True);p.add_argument('--seed',type=int,required=True);a=p.parse_args()
    raw=a.source_manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=a.source_manifest_sha256:raise ValueError('explicit native bad-control source lock changed')
    lock=json.loads(raw);names=('lift_measurements','lift_verifier','lift_entry','lift_native_bad_controls')
    if lock['schema_version']!='lift_native_bad_producer_sources_v1' or set(lock['modules'])!=set(names):raise ValueError('exact four-module native bad-control closure required')
    def verify():
        if Path(lock['script']['path']).resolve()!=Path(__file__).resolve():raise ValueError('actual mapper script differs from source lock')
        for ref in [lock['script'],lock['publisher'],*lock['modules'].values()]:
            path=Path(ref['path'])
            if not path.is_absolute() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('actual native mapper source bytes changed')
    verify();import task_generator
    for name in names:
        full='task_generator.'+name;spec=importlib.util.spec_from_file_location(full,lock['modules'][name]['path']);module=importlib.util.module_from_spec(spec);sys.modules[full]=module;setattr(task_generator,name,module);spec.loader.exec_module(module)
    from task_proposer.artifacts import file_ref
    from task_generator.lift_verifier import LiftReportProducer
    from task_generator.lift_native_bad_controls import native_fault_reports
    producer=LiftReportProducer(file_ref(a.source_run),a.artifact_root)
    sample=producer.load_sample(a.label,a.seed,file_ref(a.dynamic),file_ref(a.path),supplemental_native_binding_ref=file_ref(a.native_binding),path_helper_ref=file_ref(a.path_helper))
    bundle=native_fault_reports(producer,sample,file_ref(a.native_binding),file_ref(a.search_controls),evaluation_profile_ref=file_ref(a.evaluation_profile));verify()
    spec=importlib.util.spec_from_file_location('_locked_bad_report_publisher',lock['publisher']['path']);publisher=importlib.util.module_from_spec(spec);spec.loader.exec_module(publisher)
    binding=dict(schema_version='lift_native_bad_report_execution_v1',source_manifest=file_ref(a.source_manifest),python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),mode='CPU_existing_artifacts_only_no_native_scene',input_refs=[file_ref(path) for path in (a.source_run,a.dynamic,a.path,a.path_helper,a.evaluation_profile,a.native_binding,a.search_controls)],actual_module_sources={name:file_ref(sys.modules['task_generator.'+name].__file__) for name in names},qualified=False,normal_entry_eligible=False)
    manifest=publisher.publish_bad_reports(a.output,bundle,binding)
    print(json.dumps(dict(manifest=file_ref(a.output/'manifest.json'),bad_cases=[{key:case[key] for key in ('kind','check_id','expected_status','observed_status','status')} for case in manifest['bad_cases']],diagnostics=bundle['diagnostics'],qualified=False,profile_enabled=False,normal_entry_eligible=False),sort_keys=True,allow_nan=False))


if __name__=='__main__':main()
