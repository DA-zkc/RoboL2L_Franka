"""Locked CPU-only report publication from existing native measurements."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def validate_source_lock(lock,script_path):
    if lock['schema_version']!='lift_report_producer_sources_v1':raise ValueError('explicit producer source schema required')
    required={'lift_measurements','lift_verifier','lift_entry'}
    if not required<=set(lock['modules'])<=required|{'lift_global_controls'}:raise ValueError('complete explicit report source closure required')
    sources=[lock['script'],*lock['modules'].values()]
    if Path(lock['script']['path']).resolve()!=Path(script_path).resolve():raise ValueError('actual producer script path differs from source lock')
    for ref in sources:
        path=Path(ref['path'])
        if not path.is_absolute() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('actual producer module hash differs from source lock')
    return True


def publish_reports(output,bundle,producer_binding):
    from task_proposer.artifacts import publish,file_ref
    from task_proposer.contracts import require,validate_document
    from task_proposer.identity import canonical
    output=Path(output)
    require(not output.exists(),'new immutable report directory required')
    require(bundle['qualified'] is False and bundle['profile_enabled'] is False,'report publication cannot enable or qualify')
    output.mkdir(parents=True,mode=0o700);reports=[]
    for item in bundle['reports']:
        report=item['report'];validate_document('verifier_report_v1',report)
        label=item['label'];require(label and all(c.isalnum() or c in '_-' for c in label),'safe exact report label required')
        name=label+('-global' if report['seed'] is None else '-'+str(report['seed']))+'.json'
        ref=file_ref(publish(output/'reports'/name,canonical(report).encode()))
        reports.append(dict(label=label,seed=report['seed'],report=ref))
    registry=file_ref(publish(output/'evidence-registry.json',canonical(bundle['evidence_registry']).encode()))
    raw=file_ref(publish(output/'complete-bundle.json',canonical(bundle).encode()))
    execution=file_ref(publish(output/'producer-execution.json',canonical(producer_binding).encode()))
    manifest=dict(schema_version='lift_offline_report_artifacts_v2',reports=reports,evidence_registry=registry,complete_bundle=raw,producer_execution=execution,qualified=False,profile_enabled=False)
    publish(output/'manifest.json',canonical(manifest).encode())
    return manifest


def main():
    parser=argparse.ArgumentParser()
    for key in ('source-manifest','source-run','source-index','evaluation-profile','path-index','player-entry-index','entry-run','artifact-root','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    parser.add_argument('--source-manifest-sha256',required=True)
    parser.add_argument('--native-binding',action='append',required=True,help='label=absolute_native_sidecar_path')
    parser.add_argument('--global-controls',type=Path)
    args=parser.parse_args()
    raw=args.source_manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=args.source_manifest_sha256:raise ValueError('explicit producer source lock changed')
    lock=json.loads(raw)
    validate_source_lock(lock,__file__)
    import task_generator
    for name in ('lift_measurements','lift_verifier','lift_entry','lift_global_controls'):
        if name not in lock['modules']:continue
        path=lock['modules'][name]['path'];full='task_generator.'+name
        spec=importlib.util.spec_from_file_location(full,path);module=importlib.util.module_from_spec(spec)
        sys.modules[full]=module;setattr(task_generator,name,module);spec.loader.exec_module(module)
    from task_proposer.artifacts import file_ref,read_ref
    from task_generator.lift_verifier import LiftReportProducer
    native={}
    for item in args.native_binding:
        label,path=item.split('=',1)
        if label in native:raise ValueError('duplicate native sidecar label')
        native[label]=file_ref(path)
    producer=LiftReportProducer(file_ref(args.source_run),args.artifact_root)
    controls={}
    if args.global_controls is not None:
        if 'lift_global_controls' not in lock['modules']:raise ValueError('global controls require explicit locked producer module')
        controls=read_ref(file_ref(args.global_controls))
        if controls.get('schema_version')!='lift_global_control_inputs_v1' or controls.get('source_run')!=file_ref(args.source_run) or controls.get('qualified') is not False:raise ValueError('explicit exact-source global control inputs required')
        controls=controls['labels']
    bundle=producer.batch_reports(file_ref(args.source_index),evaluation_profile_ref=file_ref(args.evaluation_profile),supplemental_native_binding_refs=native,path_evaluation_index_ref=file_ref(args.path_index),player_entry_index_ref=file_ref(args.player_entry_index),entry_run_ref=file_ref(args.entry_run),global_controls_refs=controls)
    if args.global_controls is not None:bundle['source_refs'].append(file_ref(args.global_controls))
    validate_source_lock(lock,__file__)
    binding=dict(schema_version='lift_report_execution_v1',source_manifest=file_ref(args.source_manifest),python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),mode='CPU_existing_artifacts_only_no_native_scene',input_refs=bundle['source_refs'],actual_module_sources={name:file_ref(sys.modules['task_generator.'+name].__file__) for name in lock['modules']},qualified=False,profile_enabled=False)
    manifest=publish_reports(args.output,bundle,binding)
    print(json.dumps(dict(manifest=file_ref(args.output/'manifest.json'),aggregation=bundle['aggregation'],diagnostics=[dict(label=r['label'],seed=r['report']['seed'],errors=r['diagnostics']) for r in bundle['reports'] if r['diagnostics']],reports=len(manifest['reports']),registry_count=len(bundle['evidence_registry']),qualified=False,profile_enabled=False),sort_keys=True,allow_nan=False))


if __name__=='__main__':main()
