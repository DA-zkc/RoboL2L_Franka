"""Locked, single-child native compilation callback for GeneratorWorker.

No native work occurs on import or lock creation. Calls require an outer lease
heartbeat; verification/calibration/freezing are separate real callbacks.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from task_proposer.artifacts import read_ref,seal,file_ref,publish
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical
from runtime_plugins.freeze_code import verify_code
from .importers.native_check import FIELDS
from .qualification import verify_tree,verify_build_tree


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()


def sdk_inventory(roots):
    require({'cap_harness','libero','robosuite','mujoco'}<=set(roots),'four actual native SDK module roots required')
    result={}
    for name,value in sorted(roots.items()):
        root=Path(value).resolve(strict=True);require(root.is_dir() and root!=Path('/'),'invalid SDK module root')
        for path in sorted(root.rglob('*')):
            if '__pycache__' in path.parts or '.git' in path.parts or path.suffix=='.pyc':continue
            require(not path.is_symlink(),'SDK module closure contains an untracked symlink: '+str(path))
            if path.is_file():result[name+'/'+path.relative_to(root).as_posix()]=digest(path)
    return result


def startup_inventory(runtime,isolation):
    result={}
    if isolation.get('harness_launcher') is not None:
        launcher=isolation['harness_launcher'];path=Path(launcher['path'])
        require(path.absolute()==Path(runtime).absolute()/'.venv-libero/bin/cap-harness' and
                not path.is_symlink() and digest(path)==launcher['sha256'],
                'isolated harness launcher identity changed')
        result[str(path.absolute())]=launcher['sha256']
    if isolation.get('compute_executor') is not None:
        ref=isolation['compute_executor'];path=Path(ref['path'])
        require(path.is_absolute() and not path.is_symlink() and digest(path)==ref['sha256'],
                'isolated GPU executor identity changed')
        result[str(path)]=ref['sha256']
    for root in (Path(runtime)/'.venv-libero',Path(isolation['source_root'])/'.venv-libero'):
        require(root.is_dir(),'runtime startup environment missing')
        for path in [root/'pyvenv.cfg',*root.rglob('*.pth')]:
            if path.is_file():result[str(path.absolute())]=digest(path)
    for path in (Path(runtime)/'.libero').rglob('*'):
        if path.is_file():result[str(path.absolute())]=digest(path)
    return result


def freeze_native_compile_runtime(artifact_root,*,runtime_root,frozen_code_root,helper_script,catalog,module_roots,source_roots,gpu,mode='production',seed=1001,egl_device_id=None):
    """Freeze explicit executable/helper/catalog/SDK/startup identities, CPU only."""
    root=Path(artifact_root).resolve();runtime=Path(runtime_root).resolve(strict=True);code=Path(frozen_code_root).resolve(strict=True)
    frozen=verify_code(code);isolation=read_ref(file_ref(runtime/'isolation-manifest.json'))
    require(isolation['execution_mode']=='frozen_code' and isolation['outer_code_sha256']==frozen['code_sha256'],'runtime not bound to this frozen code')
    require(mode in ('production','calibration') and type(seed) is int and seed>=0,'explicit compile mode/seed required')
    helper_raw=Path(helper_script).read_bytes();helper=publish(root/'native-helpers'/(hashlib.sha256(helper_raw).hexdigest()+'.py'),helper_raw)
    sdk=seal(root/'native-runtime-locks',dict(schema_version='native_sdk_lock_v1',module_roots={k:str(Path(v).resolve()) for k,v in module_roots.items()},files=sdk_inventory(module_roots)))
    registry=seal(root/'native-runtime-locks',dict(schema_version='generated_suite_registry_v1',suites=[]))
    lock=dict(schema_version='native_compile_runtime_v1',runtime_root=str(runtime),python=isolation['python'],python_sha256=digest(isolation['python']),isolation_manifest=file_ref(runtime/'isolation-manifest.json'),code_manifest=file_ref(code/'runtime-code-manifest.json'),helper_script=file_ref(helper),child_script=file_ref(code/'task_generator/native_compile_child.py'),sdk_lock=sdk,startup_files=startup_inventory(runtime,isolation),catalog=seal(root/'native-runtime-locks',read_ref(catalog)),bootstrap_registry=registry,source_roots=[str(Path(p).resolve(strict=True)) for p in source_roots],gpu=str(gpu),egl_device_id=str(gpu if egl_device_id is None else egl_device_id),mode=mode,seed=seed)
    ref=seal(root/'native-runtime-locks',lock);verify_runtime(ref,root);return ref


def verify_runtime(ref,root):
    lock=read_ref(ref,root);require(lock['schema_version']=='native_compile_runtime_v1','native compile runtime lock required')
    code=Path(lock['code_manifest']['path']).parent;frozen=verify_code(code)
    for name in ('code_manifest','child_script','helper_script','isolation_manifest','sdk_lock','catalog','bootstrap_registry'):read_ref(lock[name],root,json_value=False)
    require(Path(lock['child_script']['path'])==code/'task_generator/native_compile_child.py','child must belong to frozen code')
    runtime=Path(lock['runtime_root']);isolation=read_ref(lock['isolation_manifest'],root)
    require(isolation['execution_mode']=='frozen_code' and isolation['outer_code_sha256']==frozen['code_sha256'] and isolation['isolated_root']==str(runtime) and isolation['python']==lock['python'],'isolated runtime/code identity changed')
    require(Path(lock['python']).absolute().is_relative_to(runtime) and digest(lock['python'])==lock['python_sha256'],'locked interpreter changed')
    for relative,sha in isolation['source_hashes'].items():require(digest(runtime/relative)==sha,'isolated SDK source hash changed')
    sdk=read_ref(lock['sdk_lock'],root)
    require(sdk['schema_version']=='native_sdk_lock_v1' and sdk_inventory(sdk['module_roots'])==sdk['files'],'SDK source/asset closure hash changed')
    require(startup_inventory(runtime,isolation)==lock['startup_files'],'runtime startup/config hash changed')
    require(lock['source_roots'] and all(Path(p).is_dir() and Path(p)!=Path('/') for p in lock['source_roots']),'declared native dependency roots required')
    return lock


class NativeCompileCallback:
    def __init__(self,runtime_lock,artifact_root,*,popen=subprocess.Popen,sleep=time.sleep,poll_seconds=.25):
        self.runtime_lock=runtime_lock;self.root=Path(artifact_root).resolve();self.popen=popen;self.sleep=sleep
        require(type(poll_seconds) in (int,float) and 0<poll_seconds<=1,'short native heartbeat polling required');self.poll_seconds=poll_seconds

    def _failure(self,folder,reason,**details):
        from .worker import NativeSkip
        evidence=seal(folder/'diagnostics',dict(schema_version='native_compile_failure_v1',status='fail',reason=reason,qualified=False,**details))
        return NativeSkip(reason,evidence)

    def _output(self,request,*,expected=None):
        output=Path(request['output']);ref=file_ref(output/'build-manifest.json') if expected is None else expected
        manifest=verify_build_tree(ref,self.root,expected_runtime=self.runtime_lock);validate_document('build_manifest_v1',manifest)
        require(manifest['task_id']==request['task_id'] and read_ref(manifest['config'],self.root)==read_ref(request['config'],self.root),'native child task/config changed')
        runtime=read_ref(manifest['runtime_lock'],self.root)
        require(runtime.get('proof_native_compile_runtime')==self.runtime_lock,'build did not bind actual compile runtime')
        status=read_ref(file_ref(output/'native-build-status.json'),self.root)
        require(status['status']=='native_exported_verification_pending' and status['model_fidelity']=='pass','native export incomplete or comparison failed')
        require(status['calibration_only']==(request['mode']=='calibration'),'native compile mode changed')
        model=file_ref(output/'native-model/model.xml')
        require(model in manifest['native_files'] and model in status['native_files'],'actual native MJCF hash not bound')
        comparison_ref=status['model_fidelity_evidence'];comparison=read_ref(comparison_ref,self.root)
        require(comparison_ref in manifest['native_files'] and comparison_ref in status['native_files'],'actual comparison hash not bound')
        checks=comparison.get('checks',[])
        require(comparison.get('status')=='pass' and comparison.get('scope')=='actual_live_native_model_vs_exported_recompiled_model' and len(checks)==len(FIELDS) and {c['field'] for c in checks}==set(FIELDS) and all(c.get('pass') is True for c in checks),'actual native model comparison incomplete')
        report=read_ref(file_ref(output/'native-compiler-report.json'),self.root)
        require(report.get('status')=='native_compiler_smoke_pass' and report.get('qualified') is False and report['calibration_only']==(request['mode']=='calibration'),'native helper receipt incomplete')
        child_ref=file_ref(output/'child-receipt.json');receipt=read_ref(child_ref,self.root)
        require(receipt['schema_version']=='native_compile_child_receipt_v1' and receipt['runtime_lock']==self.runtime_lock and receipt['config']==request['config'] and receipt['helper_sha256']==request['helper_sha256'] and receipt.get('imports_verified') is True and receipt['build_manifest']==file_ref(output/'build-manifest.json'),'fresh-process identity receipt mismatch')
        from .native_device import validate_execution_device_record
        validate_execution_device_record(request,receipt,read_ref(self.runtime_lock,self.root))
        code=Path(read_ref(self.runtime_lock,self.root)['code_manifest']['path']).parent
        sdk=read_ref(read_ref(self.runtime_lock,self.root)['sdk_lock'],self.root)
        for name,origin in receipt.get('imports',{}).items():
            path=Path(origin['source_path']);require(digest(path)==origin['sha256'],'child import source hash changed')
            expected_root=Path(sdk['module_roots'][name]) if name in sdk['module_roots'] else code
            require(path.resolve().is_relative_to(expected_root.resolve()),'child import escaped frozen module root')
        require({'task_generator','task_generator.compiler','task_proposer','runtime_plugins',*sdk['module_roots']}<=set(receipt.get('imports',{})),'child import provenance incomplete')
        # Bind actual execution evidence without modifying the helper's native
        # manifest (the child receipt itself hashes that original manifest).
        original=read_ref(file_ref(output/'build-manifest.json'),self.root)
        sealed=dict(original,native_files=original['native_files']+[child_ref])
        if expected is not None:require(manifest==sealed,'sealed native execution bundle changed');return expected
        return seal(output/'verified-artifacts',sealed)

    @contextmanager
    def _lock(self,workdir):
        workdir.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (workdir/'attempts.lock').open('a') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(guard,fcntl.LOCK_UN)

    def __call__(self,config,workdir,heartbeat):
        from .scene_budget import cancellable_heartbeat
        heartbeat=cancellable_heartbeat(heartbeat)
        heartbeat();workdir=Path(workdir).resolve()
        require(workdir.is_relative_to(self.root),'native work escapes private root')
        workdir.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (workdir/'child-owner.lock').open('a') as owner:
            try:fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                from .worker import AwaitingNative
                return AwaitingNative('awaiting_compile','another owned native child is still active')
            try:return self._call_owned(config,workdir,heartbeat,owner.fileno())
            finally:fcntl.flock(owner,fcntl.LOCK_UN)

    def _call_owned(self,config,workdir,heartbeat,owner_fd):
        validate_document('resolved_config_v1',config);lock=verify_runtime(self.runtime_lock,self.root);heartbeat()
        workdir=Path(workdir).resolve();require(workdir.is_relative_to(self.root),'native work escapes private root')
        config_ref=seal(self.root/'native-inputs',config)
        binding=dict(config=config_ref,runtime_lock=self.runtime_lock)
        with self._lock(workdir):
            attempts=sorted(workdir.glob('attempt-*'))
            for folder in attempts:
                marker=folder/'request.json'
                if not marker.is_file():continue
                request=json.loads(marker.read_bytes())
                require(request['config']==config_ref and request['runtime_lock']==self.runtime_lock,'native attempt input/runtime changed')
                done=folder/'completed.json'
                if done.is_file():
                    saved=read_ref(file_ref(done),self.root)
                    try:return self._output(request,expected=saved['build_manifest'])
                    except (ValueError,OSError,KeyError) as error:return self._failure(folder,'finalized_native_artifact_changed',error=str(error))
                # Receipt is published only after the helper and runtime checks
                # finish. Recover the narrow process-exit/checkpoint window.
                if (Path(request['output'])/'child-receipt.json').is_file():
                    try:
                        exit_marker=folder/'exit.json'
                        if exit_marker.is_file():require(read_ref(file_ref(exit_marker),self.root)['returncode']==0,'finished child exited unsuccessfully')
                        result=self._output(request)
                    except (ValueError,OSError,KeyError):continue
                    heartbeat()
                    publish(done,canonical(dict(binding=binding,build_manifest=result)).encode())
                    return result
            number=max((int(p.name.split('-')[-1]) for p in attempts),default=0)+1
            folder=workdir/f'attempt-{number:06d}';folder.mkdir(mode=0o700)
            catalog=read_ref(lock['catalog'],self.root);catalog['runtime_lock']=dict(catalog['runtime_lock'],proof_native_compile_runtime=self.runtime_lock)
            catalog_ref=seal(folder/'inputs',catalog)
            request=dict(schema_version='native_compile_request_v1',artifact_root=str(self.root),runtime_lock=self.runtime_lock,config=config_ref,catalog=catalog_ref,helper_sha256=lock['helper_script']['sha256'],output=str(folder/'build'),mode=lock['mode'],seed=lock['seed'],suite='tg_'+hashlib.sha256(config['definition']['task_id'].encode()).hexdigest()[:20],task_id=config['definition']['task_id'],source_roots=[*lock['source_roots'],str(folder/'build')],parent_pid=os.getpid())
            from .native_device import current_execution_device
            device=current_execution_device()
            if device is not None:request['execution_device']=device
            publish(folder/'request.json',canonical(request).encode())
        env=os.environ.copy()
        for key in ('PYTHONPATH','PYTHONHOME'):env.pop(key,None)
        env.update(LIBERO_CONFIG_PATH=str(Path(lock['runtime_root'])/'.libero'),TG_BUNDLE_REGISTRY=lock['bootstrap_registry']['path'],MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1')
        from .native_device import execution_environment
        env.update(execution_environment(lock))
        from .scene_budget import ENV,current_budget_spec,runtime_scene_budget,allocate_child_scene,BorrowedSceneLease
        if ENV not in env:env[ENV]=canonical(current_budget_spec() or runtime_scene_budget({},self.root))
        stdout_path=folder/'stdout.log';stderr_path=folder/'stderr.log';child=None
        lease,env=allocate_child_scene(env,heartbeat)
        grouped=isinstance(lease,BorrowedSceneLease)
        try:
            with os.fdopen(os.open(stdout_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stdout,os.fdopen(os.open(stderr_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stderr:
                heartbeat();child=self.popen([lock['python'],'-B',lock['child_script']['path'],'--request',str(folder/'request.json')],cwd=lock['runtime_root'],env=env,pass_fds=(owner_fd,)+lease.inherited_fds(),stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,start_new_session=grouped)
                publish(folder/'process.json',canonical(dict(pid=child.pid,parent_pid=os.getpid())).encode())
                heartbeat()
                while child.poll() is None:heartbeat();self.sleep(self.poll_seconds)
                code=child.wait();heartbeat()
            publish(folder/'exit.json',canonical(dict(returncode=code,stdout=file_ref(stdout_path),stderr=file_ref(stderr_path))).encode())
            if code!=0:return self._failure(folder,'native_compile_process_failed',returncode=code,stdout=file_ref(stdout_path),stderr=file_ref(stderr_path))
            verify_runtime(self.runtime_lock,self.root);heartbeat()
            try:result=self._output(request)
            except (ValueError,OSError,KeyError) as error:return self._failure(folder,'native_compile_evidence_incomplete',error=str(error),stdout=file_ref(stdout_path),stderr=file_ref(stderr_path))
            publish(folder/'completed.json',canonical(dict(binding=binding,build_manifest=result)).encode())
            return result
        except BaseException:
            if child is not None and child.poll() is None:
                from .native_process import terminate_owned
                terminate_owned(child,grouped=grouped)
            raise
        finally:
            if lease is not None:lease.close()
