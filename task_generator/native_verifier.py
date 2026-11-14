"""Shared worker facade for source-scoped native verification.

Global controls are immutable outputs of the common preflight/acceptance stage;
missing controls wait explicitly instead of retrying endless candidate seeds.
Seed measurement and original registration run in a fresh frozen native child.
"""
import hashlib
import json
import os
from pathlib import Path
from task_proposer.artifacts import read_ref,seal,file_ref,publish
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical
from .oracle_checks import MissingChecker


class NativeCacheMiss(ValueError):
    """A recovery reader cannot replace missing native evidence with a run."""
    def __init__(self,operation,seed,path):
        self.operation=operation;self.seed=seed;self.path=str(path)
        super().__init__('native cache missing: '+self.path)


def acquire_native_owner(owner, heartbeat, *, poll_seconds=.25):
    """Wait for an identical live request while preserving lease cancellation."""
    import fcntl
    import time
    while True:
        heartbeat()
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            time.sleep(poll_seconds)


GLOBAL_CHECKS=('config_bindings','native_model_fidelity','goal_checker_controls','runtime_reopen')


def validate_measurement_plan(plan,inputs):
    """Data absence is global, distinct from a finite native search miss."""
    if inputs.get('schema_version') in ('automatic_native_v1','automatic_native_v2'):
        from task_generator.native_auto import validate_automatic_plan
        return validate_automatic_plan(plan,inputs)
    geometry={'grasp','support','cavity','fit','thread','hang','push','clearance'}
    for spec in plan:
        row=inputs.get(spec.condition_id if spec.condition_id is not None else 'shared_scene')
        if not isinstance(row,dict):raise MissingChecker('source-bound native measurement plan missing: '+spec.check_id)
        key='geometry_ref' if spec.kind in geometry else 'poses' if spec.kind in ('key_poses','local_path') else 'object_paths' if spec.kind=='object_sweep' else 'joint' if spec.kind in ('joint','mechanism_sweep') else spec.kind
        if key not in row:raise MissingChecker('source-bound native measurement plan missing '+key+': '+spec.check_id)
    return True


def evaluation_seeds(policy):
    require('evaluation_campaign' in policy and 'excluded_eval_seeds' in policy,'explicit original evaluation campaign and excluded seeds required')
    campaign=read_ref(policy['evaluation_campaign']);seeds=policy['excluded_eval_seeds']
    require(isinstance(seeds,list) and all(type(s) is int and s>=0 for s in seeds) and len(seeds)==len(set(seeds)) and seeds==campaign['unseen_seeds'],'evaluation seeds differ from original campaign')
    return seeds


class NativeVerifierCallbacks:
    def __init__(self,store,artifact_root,policy_ref):
        self.store=store;self.root=Path(artifact_root).resolve();self.policy_ref=policy_ref

    def prepare_verification(self,job,heartbeat):
        from .worker import VerificationSetup,AwaitingNative,NativeSkip
        heartbeat();policy=read_ref(self.policy_ref,self.root);profile=read_ref(policy['profile'],self.root)
        require(profile['id']==job['config']['verification_profile'],'verification profile/config mismatch')
        if profile.get('enabled') is not True:return AwaitingNative('awaiting_calibration','source-scoped profile requires measured calibration')
        from .oracle_scope import validate_profile_protocol,validate_calibration_protocol
        validate_profile_protocol(profile)
        from .oracle_registry import OracleContext,create_registry
        build=read_ref(job['build_manifest'],self.root)
        require(read_ref(build['config'],self.root)==job['config'],'native verification build/config mismatch')
        descriptor=next(read_ref(r,self.root) for r in build['native_files'] if r['path'].endswith('/native-task.json'))
        plan=create_registry().plan(OracleContext(job['config'],descriptor['profiles'],{}))
        try:validate_measurement_plan(plan,profile.get('native_measurement_plan',{}))
        except MissingChecker as exc:
            ref=seal(self.root/'native-verification-diagnostics',dict(status='fail',scope='global',reason=str(exc),build_manifest=job['build_manifest']))
            return NativeSkip(str(exc),ref)
        contract=policy.get('task_verification_contract')
        if contract is not None:
            from .task_verification import validate_task_contract
            validate_task_contract(contract,job['build_manifest'],self.root,policy=policy)
        else:
            if not policy.get('calibration'):return AwaitingNative('awaiting_verification','task verification contract or legacy calibration evidence required')
            calibration=read_ref(policy['calibration'],self.root)
            validate_calibration_protocol(profile,calibration)
            require(calibration['profile_sha256']==policy['profile']['sha256'] and calibration['profile_ref']==profile['id'] and calibration['status']=='pass','profile calibration changed or failed')
        if contract is None and policy.get('global_report'):
            global_result=dict(report=policy['global_report'],evidence_registry=policy.get('evidence_registry',{}))
        elif policy.get('goal_controls'):
            global_result=self._dispatch(job,'global',heartbeat)
        else:return AwaitingNative('awaiting_verification','source-backed common checker-control fixtures not yet supplied')
        if global_result.get('status') in ('awaiting_calibration','awaiting_verification'):return AwaitingNative(global_result['status'],global_result['reason'])
        report=read_ref(global_result['report'],self.root);validate_document('verifier_report_v1',report)
        require(report['task_id']==job['task_id'] and report['config_hash']==build['config']['sha256'] and report['seed'] is None,'global verification evidence belongs to another task/build')
        found={c['check_id']:c for c in report['checks']}
        require(set(GLOBAL_CHECKS)<=set(profile['required_checks']['global_checks']),'required global checks omitted')
        for cid in profile['required_checks']['global_checks']:
            c=found.get(cid,{})
            require(c.get('required') is True and c.get('profile_ref')==profile['id'],'required global check missing')
            for eid in c.get('evidence_refs',[]):read_ref(global_result['evidence_registry'][eid],self.root,json_value=False)
            if report['status']=='pass':require(c.get('status')=='pass' and c.get('evidence_refs'),'global pass lacks required measured check')
        if report['status']=='fail':return NativeSkip('global_environment_fail',global_result['report'])
        if report['status']!='pass':return AwaitingNative('awaiting_verification','global control evidence incomplete')
        return VerificationSetup(policy['profile'],global_result['report'],policy['selection_rng_seed'],policy.get('calibration'),
                                 tuple(sorted(set(policy.get('excluded_seeds',[])+evaluation_seeds(policy)))),dict(policy=self.policy_ref,global_result=global_result),task_verification_contract=contract)

    def _dispatch(self,job,operation,heartbeat,*,cache_only=False,**values):
        from .scene_budget import cancellable_heartbeat
        heartbeat=cancellable_heartbeat(heartbeat)
        from .native_worker import verify_runtime
        from .native_process import run_serial
        # Reuse the generic owned-process lifecycle only, never lift producers,
        # helper rewrites, globals mutations, or family-specific report schemas.
        policy=read_ref(self.policy_ref,self.root);build=read_ref(job['build_manifest'],self.root)
        proof=read_ref(build['runtime_lock'],self.root)['proof_native_compile_runtime'];lock=verify_runtime(proof,self.root)
        from .qualification import verify_build_tree
        verify_build_tree(job['build_manifest'],self.root,expected_runtime=proof)
        collection_mode=values.pop('collection_mode','production')
        require(collection_mode in ('production','calibration') and lock['mode']==collection_mode,'native collector/build mode mismatch')
        code=Path(lock['code_manifest']['path']).parent;script=file_ref(code/'task_generator/native_verifier_child.py')
        require(read_ref(lock['code_manifest'])['files'].get('task_generator/native_verifier_child.py')==script['sha256'],'common verifier child absent from frozen code')
        request=dict(schema_version='native_verifier_request_v1',collection_mode=collection_mode,operation=operation,task_id=job['task_id'],build_manifest=job['build_manifest'],config=build['config'],runtime_lock=proof,policy=self.policy_ref,artifact_root=str(self.root),**values)
        from .native_device import current_execution_device, semantic_native_request, execution_environment, validate_execution_device_record
        device=current_execution_device()
        if device is not None:request['execution_device']=device
        folder=self.root/'native-verification'/hashlib.sha256(canonical(semantic_native_request(request)).encode()).hexdigest();folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (folder/'owner.lock').open('a') as owner:
            acquire_native_owner(owner,heartbeat)
            result_path=folder/'result.json'
            if not result_path.exists():
                if cache_only:raise NativeCacheMiss(operation,values.get('seed'),result_path)
                attempt=folder/('attempt-'+str(len(list(folder.glob('attempt-*')))+1));attempt.mkdir(mode=0o700)
                request_ref=seal(attempt/'inputs',dict(request,parent_pid=os.getpid()));output=attempt/'result.json';env=os.environ.copy()
                for key in ('PYTHONPATH','PYTHONHOME'):env.pop(key,None)
                registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'))
                env.update(LIBERO_CONFIG_PATH=str(Path(lock['runtime_root'])/'.libero'),TG_BUNDLE_REGISTRY=registry['path'],MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1')
                env.update(execution_environment(lock))
                from .scene_budget import ENV,current_budget_spec,runtime_scene_budget
                if ENV not in env:env[ENV]=canonical(current_budget_spec() or runtime_scene_budget({},self.root))
                command=[lock['python'],'-B',script['path'],'--request',request_ref['path'],'--output',str(output)]
                if operation=='assemble_registration':
                    # Pure assembly otherwise never imports the SDK roots that
                    # the unchanged child correctly requires in its inventory.
                    # This is an outer adapter, not part of the old native lock.
                    source=file_ref(Path(__file__).with_name('native_verifier_launch.py'))
                    launcher=file_ref(publish(self.root/'native-launchers'/(source['sha256']+'.py'),read_ref(source,json_value=False)))
                    preflight=attempt/'launch-preflight.json'
                    command=[lock['python'],'-B',launcher['path'],'--child-script',script['path'],'--request',request_ref['path'],
                             '--output',str(output),'--preflight-output',str(preflight)]
                process=run_serial(command,cwd=lock['runtime_root'],env=env,folder=attempt/'process',heartbeat=heartbeat,owner_fd=owner.fileno())
                value=read_ref(file_ref(output),self.root)
                require(value['request']==request and value['execution']['script']==script,'native child result binding changed')
                validate_execution_device_record(value['request'],value['execution'],lock)
                if operation=='assemble_registration':
                    value['parent_launch']=seal(attempt/'launch-receipts',dict(schema_version='native_verifier_parent_launch_v1',
                        launcher=launcher,child_script=script,request=request_ref,runtime_lock=proof,python=file_ref(lock['python']),
                        command=command,preflight=file_ref(preflight),process=process,child_result=file_ref(output)))
                    validate_parent_launch(value,self.root,script,proof,lock)
                publish(result_path,canonical(value).encode())
            value=read_ref(file_ref(result_path),self.root)
            require(semantic_native_request(value['request'])==semantic_native_request(request) and value['execution']['script']==script,'native cached result identity changed')
            validate_execution_device_record(value['request'],value['execution'],lock)
            validate_execution_origins(value['execution']['origins'],lock)
            require(value['execution']['python']==file_ref(lock['python']) and value['execution']['runtime_lock']==proof,'native execution interpreter/runtime changed')
            if 'parent_launch' in value:validate_parent_launch(value,self.root,script,proof,lock)
            verify_runtime(proof,self.root);heartbeat();return dict(value,result_ref=file_ref(result_path))

    def collect_calibration(self,job,*,stage,heartbeat,seed=None,fault=None):
        """Use identical collectors before profile activation; never qualify."""
        require(stage in ('global','seed'),'calibration stage must be global or seed')
        values=dict(collection_mode='calibration')
        if stage=='seed':
            require(type(seed) is int and seed>=0,'calibration requires an explicit seed');values['seed']=seed
        else:require(seed is None,'global calibration uses the profile preflight seed')
        if fault is not None:
            if stage=='global':
                from .native_global import validate_global_fault
                validate_global_fault(dict(collection_mode='calibration',operation='global',fault=fault))
            values['fault']=fault
        return self._dispatch(job,stage,heartbeat,**values)['result_ref']

    def prepare_inputs(self,job,protocol_ref,heartbeat):
        """Generate frozen input definitions from the actual calibration entry.

        Returns an immutable result Ref, not a calibrated/qualified profile.
        No enabled/calibration gate is consulted by this preparatory operation.
        """
        return self._dispatch(job,'prepare_inputs',heartbeat,collection_mode='calibration',protocol=protocol_ref)['result_ref']

    def prepare_production_inputs(self,job,protocol_ref,heartbeat):
        """Measure this production build's input definitions, not qualification.

        Uses the identical native preparatory operation while preserving the
        production build/runtime identity. Actual task verification follows
        under a separate, exact input contract.
        """
        return self._dispatch(job,'prepare_inputs',heartbeat,collection_mode='production',protocol=protocol_ref)['result_ref']

    def _compiled_config_ref(self,job):
        build=read_ref(job['build_manifest'],self.root)
        require(read_ref(build['config'],self.root)==job['config'],'sampling configuration differs from compiled task')
        return build['config']

    def sampling_options(self,job):
        from .native_registration import load_registration
        from .initial_state_diversity import registration_state_resolution
        policy=read_ref(self.policy_ref,self.root)
        tool=load_registration(policy['registration_closure'])
        return dict(config_ref=self._compiled_config_ref(job),state_resolution=registration_state_resolution(tool.verify_reopen))

    def seed_initial_state(self,job,seed,heartbeat):
        # Reconcile the original immutable seed receipt; never invent a layout
        # from a different reset or count robot integration noise as diversity.
        result=self._dispatch(job,'seed',heartbeat,cache_only=True,seed=seed)
        report=read_ref(result['report'],self.root)
        require(report['seed']==seed and report['task_id']==job['task_id'] and report['config_hash']==self._compiled_config_ref(job)['sha256'],'initial-state receipt identity mismatch')
        return result['entry_snapshot']

    def capture_entry(self,job,seed,capture_role,heartbeat):
        require(type(seed) is int and seed>=0 and capture_role in ('initial','reopen'),'explicit capture seed and role required')
        return self._dispatch(job,'capture',heartbeat,seed=seed,capture_role=capture_role)['result_ref']

    def assemble_registration(self,job,seeds,captures,heartbeat):
        return self._dispatch(job,'assemble_registration',heartbeat,seeds=sorted(seeds),captures=list(captures))

    def verify_seed(self,job,seed,heartbeat):
        require(type(seed) is int and seed>=0,'explicit nonnegative seed required')
        policy=read_ref(self.policy_ref,self.root);require(seed not in set(policy.get('excluded_seeds',[])+evaluation_seeds(policy)),'excluded seed cannot be verified')
        result=self._dispatch(job,'seed',heartbeat,seed=seed)
        if result.get('status') in ('awaiting_calibration','awaiting_verification'):
            from .worker import AwaitingNative
            return AwaitingNative(result['status'],result['reason'])
        report=read_ref(result['report'],self.root);validate_document('verifier_report_v1',report)
        require(report['task_id']==job['task_id'] and report['config_hash']==self._compiled_config_ref(job)['sha256'] and report['seed']==seed,'native seed report identity mismatch')
        return result['report']

    def freeze(self,job,selected,heartbeat,*,registration_result=None):
        from .freeze import freeze_task
        from .native_comparison import bind_native_comparison
        require(len(selected)==len(set(selected))==15,'exact fifteen selected seeds required')
        result=self._dispatch(job,'register',heartbeat,seeds=list(selected)) if registration_result is None else read_ref(registration_result,self.root)
        if registration_result is not None:
            require(result['request']['operation']=='assemble_registration' and result['request']['build_manifest']==job['build_manifest'] and result['request']['policy']==self.policy_ref and result['request']['seeds']==list(selected),'registration assembly belongs to another task or selection')
        policy=read_ref(self.policy_ref,self.root);build=read_ref(job['build_manifest'],self.root)
        registry=dict(job['verification']['native_context']['global_result']['evidence_registry']);registry.update(result['evidence_registry']);passed=[]
        with self.store.transaction() as db:
            rows=[dict(seed=r['seed'],**json.loads(r['payload'])) for r in db.execute('SELECT seed,payload FROM seed_checks WHERE task_id=? ORDER BY seed',(job['task_id'],))]
        from .native_registration import load_registration
        verify_reopen=load_registration(policy['registration_closure']).verify_reopen
        for row in rows:
            if row['status']!='pass':continue
            measured=self._dispatch(job,'seed',heartbeat,seed=row['seed'])
            require(measured['report']==row['report'],'stored seed report changed')
            registry.update(measured['evidence_registry']);passed.append(dict(seed=row['seed'],report=row['report']))
            if row['seed'] in selected:
                final=next(s for s in result['seed_evidence'] if s['seed']==row['seed'])
                verify_reopen(read_ref(measured['entry_snapshot']),read_ref(final['initial_state']))
        native_registry=next(r for r in build['native_files'] if r['path'].endswith('/registry-native.json'))
        suite=read_ref(native_registry)['suites'][0]['name'];proof=read_ref(build['runtime_lock'])['proof_native_compile_runtime'];lock=read_ref(proof)
        qualification=seal(self.root/'native-qualifications',dict(schema_version='environment_qualification_v1',example_only=False,task_id=job['task_id'],config_hash=build['config']['sha256'],build_manifest=job['build_manifest'],native_model_comparison=bind_native_comparison(job['build_manifest'],self.root),profile=policy['profile'],**({'task_verification_contract':policy['task_verification_contract']} if policy.get('task_verification_contract') else {'calibration':policy['calibration']}),plugin_manifest=lock['code_manifest'],registration_closure=policy['registration_closure'],native_registry=native_registry,registered_task=dict(benchmark='libero-pro',suite=suite,task_id=0),global_report=job['verification']['global_report'],seed_reports=passed,evidence_registry=registry))
        return freeze_task(self.store,job['task_id'],self.root,build_manifest=job['build_manifest'],qualification=qualification,registered_family=result['family'],seed_evidence=result['seed_evidence'])


def validate_parent_launch(value,root,script,proof,lock):
    """Recheck outer launch evidence without attributing it to native code."""
    receipt=read_ref(value['parent_launch'],root);preflight=read_ref(receipt['preflight'],root)
    require(receipt.get('schema_version')=='native_verifier_parent_launch_v1'
            and receipt['child_script']==script and receipt['runtime_lock']==proof and receipt['python']==file_ref(lock['python']),
            'outer native launcher binding changed')
    for key in ('launcher','child_script','request','runtime_lock','python'):
        require(preflight[key]==receipt[key],'outer native launcher preflight binding changed')
        # The exact locked interpreter can resolve outside the artifact root;
        # runtime_external_refs already grants this same hashed capability.
        read_ref(receipt[key],None if key=='python' else root,json_value=False)
    require(preflight.get('schema_version')=='native_verifier_launch_preflight_v1','outer native launcher preflight required')
    request=read_ref(receipt['request'],root);request.pop('parent_pid')
    require(request==value['request'] and read_ref(receipt['child_result'],root)=={k:v for k,v in value.items() if k!='parent_launch'},
            'outer native launcher child result changed')
    expected=[lock['python'],'-B',receipt['launcher']['path'],'--child-script',script['path'],'--request',receipt['request']['path'],
              '--output',receipt['child_result']['path'],'--preflight-output',receipt['preflight']['path']]
    require(receipt['command']==expected and preflight['argv']==expected[2:],'outer native launcher command changed')
    validate_execution_origins(preflight['origins'],lock)
    return True


def validate_execution_origins(origins,lock,*,required=None):
    """Verify actual imports, not merely the existence of a frozen code tree."""
    manifest=read_ref(lock['code_manifest']);code=Path(lock['code_manifest']['path']).parent.resolve();sdk=read_ref(lock['sdk_lock'])
    required={'task_generator','task_proposer','runtime_plugins',*sdk['module_roots']} if required is None else required
    require(set(required)<=set(origins),'actual native import origins incomplete')
    for name,ref in origins.items():
        read_ref(ref,json_value=False);path=Path(ref['path']).resolve()
        owners=[key for key in sdk['module_roots'] if name==key or name.startswith(key+'.')]
        if owners:
            owner=max(owners,key=len);root=Path(sdk['module_roots'][owner]).resolve();require(path.is_relative_to(root),'native SDK import escaped locked root')
            require(sdk['files'].get(owner+'/'+path.relative_to(root).as_posix())==ref['sha256'],'actual SDK import differs from locked inventory')
        else:
            require(any(name==key or name.startswith(key+'.') for key in ('task_generator','task_proposer','runtime_plugins')) and path.is_relative_to(code),'native core import escaped frozen root')
            require(manifest['files'].get(path.relative_to(code).as_posix())==ref['sha256'],'actual core import differs from frozen inventory')
    return True
