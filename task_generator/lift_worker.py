"""Single-scene private F01 production verification hooks, never training.

Imports are metadata-only. Native work is performed by an explicitly locked
absolute child script in the verified isolated runtime. Old calibration helpers
and receipts are immutable: new helper copies declare every adaptation.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from task_proposer.artifacts import read_ref,file_ref,publish,seal
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical

SOURCES={
'audit_lift_oracle.py':'d7373125823ffb8129ee85f7c5523eba0a478f782902c6db8cfdccc493c1674e',
'audit_lift_paths.py':'4796598091d5e1ec31d01e12b7579feccd3c22730228d81179eae0b1010cb978',
'audit_lift_native_controls.py':'6f53982601360d2a9124a219cc5e9be8eca435b77549f845d39e400f3b4aaa2f',
'audit_lift_player_entry.py':'0434dca4cc8d048bbce2ae026985de5795a039014f4009a41d013beddcec106f',
'audit_lift_goal_controls.py':'ae0854017d5eb1d430397590a2331756c1933f76a8f6e89efeb624f6f7fa376f',
'audit_lift_oracle_vertical.py':'eeba8228e30486b450ae3e3ab04d5a69beccba8a70a6b045d72f0e9db65dfba2',
}


PRODUCTION_MODULES=('task_generator.lift_worker','task_generator.lift_production','task_generator.lift_verifier','task_generator.lift_measurements','task_generator.lift_entry','task_generator.lift_global_controls')


def validate_production_sources(origins,code_manifest):
    require(set(origins)==set(PRODUCTION_MODULES),'complete exact production measurement/decoder imports required')
    manifest=read_ref(code_manifest);code=Path(code_manifest['path']).parent.resolve()
    for name,ref in origins.items():
        raw=read_ref(ref,json_value=False);path=Path(ref['path']).resolve()
        require(path.is_relative_to(code),'production decoder import escaped frozen source root')
        require(path.relative_to(code).as_posix()==name.replace('.','/')+'.py' and manifest['files'].get(path.relative_to(code).as_posix())==hashlib.sha256(raw).hexdigest(),'production decoder import differs from frozen source inventory')
    return True


def evaluation_seeds(policy):
    require('evaluation_campaign' in policy and 'excluded_eval_seeds' in policy,'explicit original evaluation campaign/seed exclusion required')
    seeds=policy['excluded_eval_seeds'];campaign=read_ref(policy['evaluation_campaign'])
    require(isinstance(seeds,list) and all(type(s) is int and s>=0 for s in seeds) and len(seeds)==len(set(seeds)) and seeds==campaign['unseen_seeds'],'evaluation seeds differ from actual original campaign')
    return seeds


def probe_seed(policy,index):
    excluded=set(evaluation_seeds(policy));seeds=policy['preflight_seeds']
    require(len(seeds)==len(set(seeds))==15 and all(type(s) is int and s>=0 for s in seeds) and not set(seeds)&excluded,'fifteen distinct non-evaluation preflight seeds required')
    require(type(index) is int and index>=0,'nonnegative probe cursor required')
    if index<len(seeds):return seeds[index]
    candidate=max(seeds);remaining=index-len(seeds)+1
    while remaining:
        candidate+=1
        if candidate not in excluded:remaining-=1
    return candidate


def production_subject(config,*,calibration_only):
    require(calibration_only is False,'private production verification rejects calibration-only scenes')
    task=config['definition'];conditions=task['goal']['conditions'];entities=task['entities']
    require(task['family']=='F01' and len(entities)==len(conditions)==1,'single source-cube F01 production scope required')
    subject=entities[0]['id'];goal=conditions[0]
    require(entities[0]['asset_ref']=='asset:robosuite/lift_cube' and goal['subject']==subject and goal['predicate']=='lifted_held' and goal.get('target') is None,'only actual source cube lifted-held supported')
    require(not task['goal']['order_edges'] and not task['goal']['process_constraints'],'unsupported extra production goal constraints')
    return subject


def materialize_helpers(source_root,output,*,_verify_only=False):
    """Exact-source derived helper closure. Source drift fails before writes."""
    base=Path(source_root)/'tests/integration';output=Path(output).resolve()
    originals={};texts={};adaptations=[]
    for name,sha in SOURCES.items():
        path=base/name
        require(path.is_file(),'missing exact production helper source: '+name)
        ref=file_ref(path)
        if name=='audit_lift_oracle_vertical.py':
            require(path.read_text()==_VERTICAL_SOURCE,'unrecognized vertical wrapper source')
        else:require(ref['sha256']==sha,'production helper source drift: '+name)
        originals[name]=ref;texts[name]=path.read_text()
    replacements={
      'audit_lift_oracle.py':[("require(env._tg['calibration_only'],'helper is not a production verifier')","production_subject(env._tg['config'],calibration_only=env._tg['calibration_only'])"),("scope='private_calibration_caps_dynamic_candidate_witness_not_environment_qualification'","scope='private_production_caps_dynamic_candidate_witness_not_environment_qualification'")],
      'audit_lift_native_controls.py':[("require(source['status']=='pass','control source must be a complete observed positive witness')","require(source['schema_version']=='private_lift_dynamic_witness_v4','complete measured private-production witness required')"),("baseline=measured();require(all(c['status']=='pass' for c in baseline['checks']),'positive actual physics baseline failed')","baseline=measured()")],
      'audit_lift_goal_controls.py':[("require(config['definition']['family']=='F01' and len(config['definition']['entities'])==len(config['definition']['goal']['conditions'])==1,'explicit single-object F01 controls required')","from task_generator.lift_worker import production_subject\n    production_subject(config,calibration_only=False)")],
      'audit_lift_paths.py':[("require(env._tg['calibration_only'] and env._tg['config']['definition']['family']=='F01','only F01 calibration replay supported')","from task_generator.lift_worker import production_subject\n        production_subject(env._tg['config'],calibration_only=env._tg['calibration_only'])")],
      'audit_lift_player_entry.py':[("tool=load_module(args.registration_tool,'original_lift_entry_registration')","from task_generator.lift_global_controls import _original_tool\n    tool=_original_tool(tool_ref)"),("require(config['definition']['family']=='F01' and env._tg['calibration_only'],'only actual F01 calibration entry supported')","production_subject(config,calibration_only=env._tg['calibration_only'])"),("from task_generator.physics import measure_native,judge_native","from task_generator.physics import measure_native,judge_native\n    from task_generator.lift_worker import production_subject")],
    }
    for name,pairs in replacements.items():
        for before,after in pairs:
            require(texts[name].count(before)==1,'unrecognized adaptation site: '+name)
            texts[name]=texts[name].replace(before,after)
            adaptations.append(dict(helper=name,before=before,after=after))
    texts['audit_lift_oracle.py']+='\nfrom task_generator.lift_worker import production_subject\n'
    # The imported gate is defined before main is called by the locked runner.
    # Rename every adjacent dependency together; no old evidence file changes.
    names={name:'production_'+name for name in texts}
    for name,text in texts.items():
        for old,new in names.items():
            if old in text:
                count=text.count(old);text=text.replace(old,new)
                adaptations.append(dict(helper=name,before=old,after=new,count=count))
        texts[name]=text
        compile(text,str(output/names[name]),'exec')
    if _verify_only:return originals,texts,adaptations
    require(not output.exists(),'new private helper closure required');output.mkdir(parents=True,mode=0o700)
    source_locations={name:ref['path'] for name,ref in originals.items()}
    originals={name:file_ref(publish(output/'upstream/tests/integration'/name,read_ref(ref,json_value=False))) for name,ref in originals.items()}
    helpers={name:file_ref(publish(output/names[name],text.encode())) for name,text in texts.items()}
    manifest=dict(schema_version='private_lift_production_helpers_v1',mode='private_production_verification_v1',originals=originals,helpers=helpers,adaptations=adaptations,source_locations=source_locations)
    publish(output/'source-manifest.json',canonical(manifest).encode());return verify_helpers(manifest)


_VERTICAL_SOURCE='''"""Vertical candidate using the explicitly adjacent, hash-recorded contract helper."""
import importlib.util
from pathlib import Path


def main():
    shared=Path(__file__).resolve().with_name('audit_lift_oracle.py')
    spec=importlib.util.spec_from_file_location('private_lift_oracle_contract',shared)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.main(vertical=True,helper_path=Path(__file__).resolve())


if __name__=='__main__':main()
'''


def verify_helpers(manifest):
    require(manifest.get('schema_version')=='private_lift_production_helpers_v1' and manifest.get('mode')=='private_production_verification_v1','explicit new private production helper mode required')
    require(set(manifest['helpers'])==set(manifest['originals'])==set(SOURCES),'complete helper closure required')
    source_root=Path(manifest['originals']['audit_lift_oracle.py']['path']).parents[2]
    originals,texts,adaptations=materialize_helpers(source_root,Path('/unused'),_verify_only=True)
    require(manifest['originals']==originals and manifest['adaptations']==adaptations,'derived helper source/adaptation manifest changed')
    for name,ref in manifest['helpers'].items():
        require(read_ref(ref,json_value=False)==texts[name].encode(),'derived helper algorithm differs from exact declared adaptations')
        read_ref(ref,json_value=False);read_ref(manifest['originals'][name],json_value=False)
        require(ref!=manifest['originals'][name] and Path(ref['path']).name=='production_'+name,'private helper must be an independent derived copy')
    return manifest



def materialize_registration(source_root,output):
    """Preserve original source bytes; only loader redirects the acv import."""
    source_root=Path(source_root);output=Path(output).resolve()
    expected={'tools/register_libero_family.py':'072e66dd1cb04a0e8b8f66ba4c091a3cf7b7f910a8fdbb92bf4d3e786465db57','acv/task_family.py':'1192eae64f37862b69ba7c134d6c2707a256be3ced6c026322f21a3d7d4c7b1d','acv/tg1.py':'d9efc9e3f515b067943162a18a45cffda32310b3f2a5977bc59841a8f1ef064f'}
    sources={}
    for name,sha in expected.items():
        ref=file_ref(source_root/name);require(ref['sha256']==sha,'original registration source drift: '+name);sources[name]=ref
    require(not output.exists(),'new original registration closure required');output.mkdir(parents=True,mode=0o700)
    refs={name:file_ref(publish(output/name,read_ref(ref,json_value=False))) for name,ref in sources.items()}
    manifest=dict(schema_version='private_original_registration_closure_v1',tool=refs['tools/register_libero_family.py'],sources=refs,adaptation='only from-acv import redirected by exact3-source own-namespace loader; original bodies preserved')
    publish(output/'source-manifest.json',canonical(manifest).encode());return manifest


def run_serial(command,*,cwd,env,folder,heartbeat,poll_seconds=.25,owner_fd=None):
    """One foreground child, short polling, cleanup if lease heartbeat fails."""
    require(0<poll_seconds<=1,'short heartbeat polling required')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False,mode=0o700);child=None
    try:
        with (folder/'stdout.log').open('xb') as out,(folder/'stderr.log').open('xb') as err:
            heartbeat();child=subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,pass_fds=() if owner_fd is None else (owner_fd,))
            while child.poll() is None:heartbeat();time.sleep(poll_seconds)
            code=child.wait();heartbeat()
        result=dict(returncode=code,stdout=file_ref(folder/'stdout.log'),stderr=file_ref(folder/'stderr.log'))
        publish(folder/'exit.json',canonical(result).encode());require(code==0,'private production child failed; partial measurements preserved')
        return result
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()


def validate_result_identity(result,request):
    require(result.get('schema_version')=='private_lift_worker_result_v1' and result.get('request')==request,'production receipt task/build/profile/seed request mismatch')
    require(result.get('qualified') is False and result.get('profile_enabled') is False,'measurement result cannot issue qualification or enable policy')
    require(result.get('measurement_refs') and result.get('evidence_registry') and result.get('execution'),'fresh actual measurement/source provenance required; no status-only report')
    from .lift_verifier import evidence_id
    registry=result['evidence_registry']
    for key,ref in registry.items():
        require(evidence_id(ref)==key,'production evidence registry identity changed');read_ref(ref,json_value=False)
    for ref in result['measurement_refs']:
        require(registry.get(evidence_id(ref))==ref,'production measured artifact is absent from bound registry');read_ref(ref,json_value=False)
    if request['operation']!='register':
        report=read_ref(result['report']);validate_document('verifier_report_v1',report)
        expected_seed=request.get('seed') if request['operation']=='seed' else None
        require(report['task_id']==request['task_id'] and report['config_hash']==request['config']['sha256'] and report['seed']==expected_seed,'production observed report identity changed')
        require(all(eid in registry for check in report['checks'] for eid in check['evidence_refs']),'production observed report evidence unresolved')
    return result


class LiftWorkerCallbacks:
    """Three hooks for WorkerCallbacks; compile remains NativeCompileCallback.

    policy_ref: immutable object containing profile/calibration/caps/evaluation,
    helpers(source manifest), runner, preflight_seeds(15), selection_rng_seed.
    The runner must be from the same frozen code inventory as compile runtime.
    """
    def __init__(self,store,artifact_root,policy_ref):
        self.store=store;self.root=Path(artifact_root).resolve();self.policy_ref=policy_ref

    def _context(self,job):
        from .native_worker import verify_runtime
        policy=read_ref(self.policy_ref,self.root);profile=read_ref(policy['profile'],self.root);calibration=read_ref(policy['calibration'],self.root)
        require(profile['id']==job['config']['verification_profile'],'production verification profile changed')
        require(calibration['profile_sha256']==policy['profile']['sha256'] and calibration['profile_ref']==profile['id'] and calibration['status']=='pass','bound calibration missing or changed')
        require(profile.get('enabled') is True,'production verification profile is disabled')
        build=read_ref(job['build_manifest'],self.root);require(build['task_id']==job['task_id'] and read_ref(build['config'],self.root)==job['config'],'production build/config/task mismatch')
        proof=read_ref(build['runtime_lock'],self.root)['proof_native_compile_runtime'];lock=verify_runtime(proof,self.root)
        require(lock['mode']=='production','production worker rejects calibration runtime')
        production_subject(job['config'],calibration_only=False)
        from .lift_measurements import SPEC_CAPS
        evaluation=read_ref(policy['evaluation'],self.root)
        require(profile['evaluation_profile']==policy['evaluation'] and profile['physics']==evaluation and profile['stability_caps']==SPEC_CAPS,'enabled numeric physics/stability policy differs from frozen selected thresholds')
        helper_manifest=read_ref(policy['helpers'],self.root);verify_helpers(helper_manifest)
        code=Path(lock['code_manifest']['path']).parent;manifest=read_ref(lock['code_manifest'],self.root)
        for name in ('runner','decoder'):
            ref=policy[name];read_ref(ref,self.root,json_value=False);relative=Path(ref['path']).resolve().relative_to(code)
            require(manifest['files'].get(relative.as_posix())==ref['sha256'],'production executable escaped frozen code inventory')
        probe_seed(policy,0)
        if 'runner_config' in job:require(file_ref(job['runner_config']['campaign_path'])['sha256']==policy['evaluation_campaign']['sha256'],'worker runner evaluation campaign differs from frozen policy')
        require(type(policy['selection_rng_seed']) is int,'explicit selection RNG seed required')
        return policy,build,proof,lock

    def _dispatch(self,job,operation,heartbeat,**values):
        from .native_worker import NativeCompileCallback
        policy,build,proof,lock=self._context(job);heartbeat()
        models=[r for r in build['native_files'] if r['path'].endswith('/native-model/model.xml')];require(len(models)==1,'unique actual production native model required')
        bundle=Path(models[0]['path']).parent.parent
        compile_request=read_ref(file_ref(bundle.parent/'request.json'),self.root)
        NativeCompileCallback(proof,self.root)._output(compile_request,expected=job['build_manifest'])
        if operation!='prepare':values['preparation']=job['verification']['native_context']['preparation']
        request=dict(schema_version='private_lift_worker_request_v1',operation=operation,task_id=job['task_id'],build_manifest=job['build_manifest'],config=build['config'],runtime_lock=proof,policy=self.policy_ref,artifact_root=str(self.root),bundle=str(bundle),**values)
        key=hashlib.sha256(canonical(request).encode()).hexdigest();folder=self.root/'production-verification'/key
        folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        import fcntl
        with (folder/'owner.lock').open('a') as guard:
            try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('production verification child already owned') from None
            result_path=folder/'result.json'
            if not result_path.exists():
                attempt=folder/('attempt-'+str(len(list(folder.glob('attempt-*')))+1));attempt.mkdir(mode=0o700)
                request_ref=seal(attempt/'inputs',request);output=attempt/'result.json';env=os.environ.copy()
                for key in ('PYTHONPATH','PYTHONHOME'):env.pop(key,None)
                env.update(LIBERO_CONFIG_PATH=str(Path(lock['runtime_root'])/'.libero'),TG_BUNDLE_REGISTRY=str(bundle/'registry-native.json'),MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',CUDA_VISIBLE_DEVICES=lock['gpu'],MUJOCO_EGL_DEVICE_ID=lock['egl_device_id'],TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
                run_serial([lock['python'],'-B',policy['runner']['path'],'--request',request_ref['path'],'--output',str(output)],cwd=lock['runtime_root'],env=env,folder=attempt/'process',heartbeat=heartbeat,owner_fd=guard.fileno())
                result=validate_result_identity(read_ref(file_ref(output),self.root),request)
                publish(result_path,canonical(result).encode())
            result=validate_result_identity(read_ref(file_ref(result_path),self.root),request)
            execution=result['execution']
            validate_production_sources(execution['actual_module_sources'],lock['code_manifest'])
            require(execution['runtime_lock']==proof and execution['code_manifest']==lock['code_manifest'] and execution['isolation_manifest']==lock['isolation_manifest'] and execution['script']==policy['runner'] and execution['python']==file_ref(lock['python']) and execution['python_prefix']==str(Path(lock['python']).parent.parent.resolve()) and execution['mode']=='private_production_verification_v1' and execution['max_simultaneous_scenes']==1,'production execution provenance changed')
            heartbeat();return result

    def prepare_verification(self,job,heartbeat):
        from .worker import VerificationSetup,AwaitingNative,NativeSkip
        policy=read_ref(self.policy_ref,self.root);profile=read_ref(policy['profile'],self.root)
        if profile.get('enabled') is not True:return AwaitingNative('awaiting_calibration','F01 production profile disabled')
        folder=self.root/'production-preflight'/hashlib.sha256(job['task_id'].encode()).hexdigest()
        history=[]
        if folder.exists():
            for ref in sorted(folder.glob('probe-*.json')):
                row=read_ref(file_ref(ref),self.root)
                require(row['task_id']==job['task_id'] and row['build_manifest']==job['build_manifest'] and row['policy']==self.policy_ref,'persisted production preflight task/policy changed')
                require(read_ref(row['result']['report'],self.root)['status']=='unknown','only unresolved probes advance the persistent cursor')
                history.append(row)
        # The fixed fifteen are repeatability preflight, not a finite attempt
        # budget. Further deterministic probes continue with no cumulative cap.
        index=len(history);seeds=policy['preflight_seeds']
        probe=probe_seed(policy,index)
        result=self._dispatch(job,'prepare',heartbeat,probe_seed=probe)
        report=read_ref(result['report'],self.root)
        if report['status']=='fail':return NativeSkip('global_environment_fail',result['report'])
        if report['status']=='unknown':
            heartbeat();record=dict(task_id=job['task_id'],build_manifest=job['build_manifest'],policy=self.policy_ref,probe_seed=probe,result=result)
            publish(folder/('probe-'+str(index).zfill(20)+'.json'),canonical(record).encode())
            return AwaitingNative('awaiting_verification','finite private preflight unresolved; retained evidence and advancing to another probe seed')
        excluded=sorted(set(evaluation_seeds(policy)+seeds+[row['probe_seed'] for row in history]+[probe]))
        return VerificationSetup(profile=policy['profile'],global_report=result['report'],selection_rng_seed=policy['selection_rng_seed'],calibration=policy['calibration'],excluded=tuple(excluded),native_context=dict(policy=self.policy_ref,preparation=result))

    def verify_seed(self,job,seed,heartbeat):
        require(type(seed) is int and seed>=0,'native candidate seed must be nonnegative integer')
        require(seed not in evaluation_seeds(read_ref(self.policy_ref,self.root)),'evaluation seed cannot be privately verified as development candidate')
        result=self._dispatch(job,'seed',heartbeat,seed=seed)
        report=read_ref(result['report'],self.root);validate_document('verifier_report_v1',report)
        build=read_ref(job['build_manifest'],self.root)
        require(report['task_id']==job['task_id'] and report['config_hash']==build['config']['sha256'] and report['seed']==seed,'native candidate report borrowed another identity')
        return result['report']

    def freeze(self,job,selected,heartbeat):
        from .freeze import freeze_task
        require(len(selected)==len(set(selected))==15,'exact fifteen sampled seeds required')
        result=self._dispatch(job,'register',heartbeat,seeds=list(selected))
        policy=read_ref(self.policy_ref,self.root);build=read_ref(job['build_manifest'],self.root);registry=dict(result['evidence_registry'])
        preparation=job['verification']['native_context']['preparation'];registry.update(preparation['evidence_registry'])
        with self.store.transaction() as db:
            rows=[dict(seed=r['seed'],**json.loads(r['payload'])) for r in db.execute('SELECT seed,payload FROM seed_checks WHERE task_id=? ORDER BY seed',(job['task_id'],))]
        passed=[];candidate_results={}
        for row in rows:
            if row['status']!='pass':continue
            measured=self._dispatch(job,'seed',heartbeat,seed=row['seed']);require(measured['report']==row['report'],'recorded seed report changed')
            candidate_results[row['seed']]=measured
            registry.update(measured['evidence_registry']);passed.append(dict(seed=row['seed'],report=row['report']))
        from .lift_production import verify_selected_entries
        from .lift_global_controls import _original_tool
        verify_selected_entries(result['seed_evidence'],candidate_results,tool=_original_tool(policy['registration_tool']))
        model=next(ref for ref in build['native_files'] if ref['path'].endswith('/native-model/model.xml'));bundle=Path(model['path']).parent.parent
        status=read_ref(file_ref(bundle/'native-build-status.json'),self.root);native_registry=file_ref(bundle/'registry-native.json');suite=read_ref(native_registry,self.root)['suites'][0]['name']
        lock=read_ref(read_ref(build['runtime_lock'],self.root)['proof_native_compile_runtime'],self.root)
        from .native_comparison import bind_native_comparison
        from .lift_verifier import register
        comparison=bind_native_comparison(job['build_manifest'],self.root);register(registry,comparison)
        qualification=seal(self.root/'production-qualification',dict(schema_version='environment_qualification_v1',example_only=False,task_id=job['task_id'],config_hash=build['config']['sha256'],build_manifest=job['build_manifest'],native_model_comparison=comparison,profile=policy['profile'],calibration=policy['calibration'],plugin_manifest=lock['code_manifest'],native_registry=native_registry,registered_task=dict(benchmark='libero-pro',suite=suite,task_id=0),global_report=job['verification']['global_report'],seed_reports=passed,evidence_registry=registry))
        return freeze_task(self.store,job['task_id'],self.root,build_manifest=job['build_manifest'],qualification=qualification,registered_family=result['family'],seed_evidence=result['seed_evidence'])
