"""Read-only global receipt verification plus three explicit input-fault copies.

No native model, scene, policy or solver is created. Load new validator source
explicitly while keeping the existing frozen runtime packages unchanged.
"""
import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser()
    for name in ('validator-manifest','builds','goal-dir','output','artifact-root'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    from task_proposer.artifacts import file_ref,read_ref
    from task_proposer.contracts import require
    source=read_ref(file_ref(a.validator_manifest));ref=source['module'];read_ref(ref,json_value=False)
    spec=importlib.util.spec_from_file_location('task_generator.lift_global_controls',ref['path']);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
    require(a.output.is_absolute() and not a.output.exists(),'new absolute metadata output directory required');a.output.mkdir(parents=True,mode=0o700)
    def put(name,value):
        path=a.output/name
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(value,stream,allow_nan=False,sort_keys=True)
        return file_ref(path)
    root=a.artifact_root.resolve();builds=read_ref(file_ref(a.builds));labels={}
    for label in ('source_cube','lateral'):
        entry=builds[label];build=read_ref(entry['build'],root);config=read_ref(build['config'],root);lock=read_ref(entry['runtime_lock'],root)
        goal=file_ref(a.goal_dir/(label+'.json'));reopen=file_ref(a.goal_dir/(label+'.reopen-binding.json'))
        positive={}
        for cid,fn,receipt in [('goal_checker_controls',m.validate_goal_controls,goal),('runtime_reopen',m.validate_reopen_controls,reopen)]:positive[cid]=put(label+'.'+cid+'.validation.json',fn(receipt,entry['build'],root))
        controls=[]
        bad=copy.deepcopy(config);entity=bad['asset_bindings'][0]['entity'];bad['asset_bindings'][0]['asset_ref']='asset:intentional_source_binding_mismatch';next(e for e in bad['definition']['entities'] if e['id']==entity)['asset_ref']='asset:intentional_source_binding_mismatch'
        altered=put(label+'.bad-source-config.json',bad);facts=m.config_binding_control_facts(config,bad,read_ref(lock['catalog'],root))
        c=dict(schema_version='lift_global_bad_control_v1',qualified=False,check_id='config_bindings',build_manifest=entry['build'],source_config=build['config'],native_catalog=lock['catalog'],modified_config=altered,observed_exception={k:facts[k] for k in ('exception_type','exception')})
        controls.append(put(label+'.config_bindings.control.json',c))
        r=read_ref(goal,root);cases=read_ref(r['cases'],root);bad=copy.deepcopy(cases);next(row for row in bad if row['name']=='grasped_below_clearance')['expected_success']=True
        altered=put(label+'.bad-expected-cases.json',bad);facts=m.goal_bad_control_facts(r['rows'],cases,bad,{x['id'] for x in config['definition']['goal']['conditions']},config['definition']['goal']['checker_profile'])
        controls.append(put(label+'.goal_checker_controls.control.json',dict(schema_version='lift_global_bad_control_v1',qualified=False,check_id='goal_checker_controls',build_manifest=entry['build'],source_receipt=goal,modified_cases=altered,observed_exception={k:facts[k] for k in ('exception_type','exception')})))
        r=read_ref(reopen,root);registration=read_ref(r['registration'],root);initial=registration['initial_samples'][0];original=registration['reopened_samples'][0];bad=copy.deepcopy(read_ref(original,root));subject=sorted(bad['poses'])[0];bad['poses'][subject]['position_m'][0]+=.001
        altered=put(label+'.bad-reopen-snapshot.json',bad);facts=m.reopen_bad_control_facts(read_ref(initial,root),read_ref(original,root),bad,tool=m._original_tool(r['registration_tool']))
        controls.append(put(label+'.runtime_reopen.control.json',dict(schema_version='lift_global_bad_control_v1',qualified=False,check_id='runtime_reopen',build_manifest=entry['build'],source_receipt=reopen,initial=initial,original_reopened=original,modified_reopened=altered,observed_exception={k:facts[k] for k in ('exception_type','exception')})))
        negatives=[]
        for control in controls:
            result=m.validate_global_negative(control,entry['build'],root);cid=result['case']['check_id'];full=put(label+'.'+cid+'.bad-validation.json',result);report=put(label+'.'+cid+'.bad-report.json',result['report']);negatives.append(dict(result=full,report=report,case=dict(result['case'],evidence=report)))
        labels[label]=dict(build_manifest=entry['build'],positive_validations=positive,bad_controls=controls,negative_validations=negatives)
    out=put('summary.json',dict(schema_version='lift_global_controls_audit_v1',scope='strict_receipt_validation_and_source_input_faults_only',qualified=False,profile_enabled=False,validator_source=ref,source_manifest=file_ref(a.validator_manifest),helper=file_ref(Path(__file__)),builds=file_ref(a.builds),labels=labels,execution=dict(python=file_ref(sys.executable),cwd=str(Path.cwd()),argv=sys.argv,validator_origin=file_ref(m.__file__))))
    print(json.dumps(dict(summary=out,labels=list(labels),global_positive_checks=4,negative_controls=6,qualified=False)))


if __name__=='__main__':main()
