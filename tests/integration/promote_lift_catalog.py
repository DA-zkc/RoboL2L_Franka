"""CPU-only source-locked promotion of the measured F01 catalog slice."""
import argparse,importlib.util,sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    for key in ('lock','artifact-root','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--lock-sha256',required=True);args=p.parse_args()
    from task_proposer.artifacts import read_ref,file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    lock_ref=dict(path=str(args.lock),sha256=args.lock_sha256);lock=read_ref(lock_ref,args.artifact_root)
    require(lock['schema_version']=='lift_catalog_promotion_inputs_v1' and lock['script']==file_ref(__file__),'exact catalog publisher source required')
    require(set(lock['modules'])=={'task_proposer.bindings','task_generator.catalog_projection','task_generator.lift_catalog'},'complete exact catalog source closure required')
    for name in ('task_proposer.bindings','task_generator.catalog_projection','task_generator.lift_catalog'):
        ref=lock['modules'][name];read_ref(ref,args.artifact_root,json_value=False)
        owner,leaf=name.rsplit('.',1);importlib.import_module(owner)
        spec=importlib.util.spec_from_file_location(name,ref['path']);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
        setattr(sys.modules[owner],leaf,module)
    from task_generator.lift_catalog import promote_lift_catalog
    from task_generator.catalog_projection import project_generator_inputs
    activation=read_ref(lock['activation'],args.artifact_root);calibration=read_ref(activation['calibration'],args.artifact_root)
    binding=read_ref(lock['geometry'],args.artifact_root);case=next(c for c in calibration['good_cases'] if c['config']==binding['config'])
    build=read_ref(case['build_manifest'],args.artifact_root);runtime=read_ref(build['runtime_lock'],args.artifact_root);proof=read_ref(runtime['proof_native_compile_runtime'],args.artifact_root)
    native=read_ref(proof['catalog'],args.artifact_root);annotations=read_ref(lock['annotations'],args.artifact_root)
    out=promote_lift_catalog(native,annotations,lock['activation'],lock['geometry'],args.artifact_root)
    require(args.output.resolve().is_relative_to(args.artifact_root.resolve()) and not args.output.exists(),'new private catalog output required')
    refs={}
    for key in ('native_catalog','annotations','projection'):
        refs[key]=file_ref(publish(args.output/(key+'.json'),canonical(out[key]).encode()))
    example_definition=read_ref(binding['config'],args.artifact_root)['definition']
    projected=project_generator_inputs(example_definition,out['native_catalog'],out['annotations'])
    require(projected['status']=='projected','actual source task cannot bind the promoted generator catalog')
    receipt=dict(schema_version='lift_catalog_promotion_receipt_v1',input_lock=lock_ref,artifacts=refs,
                 status='pass',capability_status=out['projection']['capability_status'],
                 generator_binding_probe='projected_using_existing_calibration_definition_only_not_a_new_proposal',qualified=False,training_started=False)
    publish(args.output/'receipt.json',canonical(receipt).encode());print(canonical(receipt))


if __name__=='__main__':main()
