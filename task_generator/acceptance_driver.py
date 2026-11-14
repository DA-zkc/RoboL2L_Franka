"""Native acceptance orchestration, separate from normal proposal reservations."""
from task_generator.worker import AwaitingNative, NativeSkip


def native_wait_result(value):
    if isinstance(value, AwaitingNative):
        return dict(status='pending', phase=value.status, reason=value.reason)
    if isinstance(value, NativeSkip):
        return dict(status='skip', reason=value.reason, evidence=value.evidence)
    return None


def initial_jobs(cases, bindings):
    from task_proposer.contracts import require
    require(set(bindings)=={case['case_id'] for case in cases},'runtime bindings must cover every case')
    return [dict(case_id=case['case_id']+':compile', task_case=case['case_id'],
                 stage='compile', dependencies=[], resource=bindings[case['case_id']]['resource'])
            for case in cases]


def expand_stage(job, result):
    """Expand a completed task stage; no batch/family completion barrier."""
    if result['status'] != 'pass':return []
    case=job['task_case'];resource=job['resource'];parent=job['case_id']
    def node(stage,suffix='',dependencies=None,**values):
        return dict(case_id=case+':'+stage+suffix,task_case=case,resource=resource,input_versions=job.get('input_versions',{}),
                    stage=stage,dependencies=[parent] if dependencies is None else dependencies,**values)
    if job['stage']=='compile':return [node('prepare')]
    if job['stage'] in ('prepare','finish_block'):
        if result.get('selected'):
            from .acceptance import registration_jobs
            rows=registration_jobs(case,result['selected'],dependency=parent)
            return [dict(row,task_case=case,resource=resource,input_versions=job.get('input_versions',{})) for row in rows]
        seeds=result.get('seeds',[])
        if not seeds:return []
        rows=[node('seed',':'+str(seed),seed=seed) for seed in seeds]
        rows.append(node('finish_block',':'+str(seeds[0]),dependencies=[row['case_id'] for row in rows]))
        return rows
    if job['stage']=='assemble_registration':return [node('freeze')]
    return []


class NativeStageDriver:
    """One native implementation for every matrix case, using original callbacks."""
    def __init__(self, root, cases, *, store):
        from pathlib import Path
        self.root=Path(root).resolve();self.cases=cases;self.store=store
        self.contexts={};self.samplers={};self.captures={};self.registrations={}

    def remaining_seed_demand(self,node):
        if node.get("stage")!="seed":return None
        sampler=self.samplers.get(node["task_case"])
        return None if sampler is None else sampler.remaining_seed_demand()

    def input_versions(self,key):
        from task_proposer.identity import canonical
        import hashlib
        spec=self.cases[key]
        runtime=spec.get('compile_runtime_ref',getattr(spec['compiler'],'runtime_lock',None))
        policy=spec.get('verification_policy_ref',getattr(spec['verifier'],'policy_ref',None))
        return dict(config=spec.get('config_ref'),config_content_sha256=hashlib.sha256(canonical(spec['config']).encode()).hexdigest(),runtime=runtime,policy=policy)

    def prepare_jobs(self,jobs):
        return [dict(job,input_versions=self.input_versions(job['task_case'])) for job in jobs]

    def _journal(self,node):
        import hashlib
        from task_proposer.identity import canonical
        versions=self.input_versions(node['task_case'])
        # Generic unit callbacks lack native runtime/policy references and are
        # intentionally not eligible for durable native-result reuse.
        if not all(isinstance(versions[k],dict) and 'sha256' in versions[k] for k in ('config','runtime','policy')):return None
        key=hashlib.sha256(canonical(dict(node=node,inputs=versions)).encode()).hexdigest()
        return self.root/'acceptance-stage-journal'/(key+'.json')

    def _sampling_options(self,key):
        verifier=self.cases[key]['verifier']
        return verifier.sampling_options(self.contexts[key]) if hasattr(verifier,'sampling_options') else {}

    def _record_seed(self,key,seed,report):
        verifier=self.cases[key]['verifier']
        kwargs={}
        if hasattr(verifier,'seed_initial_state'):
            kwargs['initial_state']=verifier.seed_initial_state(self.contexts[key],seed,lambda:None)
        self.samplers[key].record(report,**kwargs)

    def _sampler(self,key,setup):
        from task_proposer.artifacts import read_ref
        from .sampling import SeedSampler
        job=self.contexts[key];profile=read_ref(setup['profile'],self.root);build=read_ref(job['build_manifest'],self.root)
        self.samplers[key]=SeedSampler(self.store,job['task_id'],self.root,config_hash=build['config']['sha256'],profile_ref=profile['id'],required_checks=profile['required_checks'],global_report=setup['global_report'],selection_rng_seed=setup['selection_rng_seed'],excluded=setup['excluded'],**self._sampling_options(key))
        return self.samplers[key]

    def _restore(self,node,result):
        from task_proposer.artifacts import read_ref
        from task_proposer.contracts import require
        key=node['task_case'];stage=node['stage'];spec=self.cases[key]
        if stage=='compile':
            build=read_ref(result['build_manifest'],self.root)
            require(read_ref(build['config'],self.root)==spec['config'],'cached compile differs from current configuration')
            self.contexts[key]=dict(task_id=spec['config']['definition']['task_id'],config=spec['config'],config_ref=build['config'],source_config_ref=spec['config_ref'],build_manifest=result['build_manifest'])
        elif stage=='prepare':
            setup=result['driver_setup'];self.contexts[key]['verification']=setup;sampler=self._sampler(key,setup)
            with self.store.transaction() as db:row=db.execute('SELECT pending,selected FROM seed_samplers WHERE task_id=?',(self.contexts[key]['task_id'],)).fetchone()
            if row['pending'] is None and row['selected'] is None and result.get('seeds'):require(sampler.next_block()==result['seeds'],'cached seed block differs from recovered sampler')
        elif stage=='seed':
            import json
            with self.store.transaction() as db:row=db.execute('SELECT payload FROM seed_checks WHERE task_id=? AND seed=?',(self.contexts[key]['task_id'],node['seed'])).fetchone()
            if row is None:self._record_seed(key,node['seed'],result['report'])
            else:require(json.loads(row['payload'])['report']==result['report'],'cached seed differs from durable sampler evidence')
        elif stage=='finish_block':
            import json
            sampler=self.samplers[key]
            with self.store.transaction() as db:
                row=db.execute('SELECT pending,selected FROM seed_samplers WHERE task_id=?',(self.contexts[key]['task_id'],)).fetchone()
                checked={item['seed'] for item in db.execute('SELECT seed FROM seed_checks WHERE task_id=?',(self.contexts[key]['task_id'],))}
            selected=json.loads(row['selected']) if row['selected'] is not None else None
            pending=json.loads(row['pending']) if row['pending'] is not None else None
            if result.get('selected'):
                if selected is None:
                    measured=sampler.finish_block();require(measured['status']=='selected','cached selection has incomplete recovered block');selected=measured['selected']
                require(selected==result['selected'],'cached selection differs from recovered sampler evidence')
            else:
                expected=result['seeds']
                # A retained database may already be beyond this historical
                # transition. A fresh database must replay the block boundary.
                if selected is not None or set(expected)<=checked:
                    require(set(expected)<=checked,'cached continuation missing durable seed evidence')
                elif pending!=expected:
                    if pending is not None:require(sampler.finish_block()['status']=='continue_sampling','cached continuation contradicts recovered block')
                    require(sampler.next_block()==expected,'cached next block differs from recovered sampler')
        elif stage=='capture_entry':self.captures.setdefault(key,{})[(node['seed'],node['capture_role'])]=result['capture']
        elif stage=='assemble_registration':self.registrations[key]=(list(node['seeds']),result['registration'])
        elif stage=='freeze':
            from .freeze import FrozenTask
            FrozenTask(self.root,result['frozen_index']).revalidate()

    def validate_cached(self,node,result):
        from .qualification import verify_tree,runtime_external_refs
        from task_proposer.contracts import require
        versions=self.input_versions(node['task_case'])
        if self._journal(node) is None:return False
        require(node.get('input_versions')==versions,'acceptance input versions changed')
        build=result.get('build_manifest',self.contexts.get(node['task_case'],{}).get('build_manifest'))
        external=runtime_external_refs(build,self.root) if build else []
        verify_tree(result,self.root,allowed_external_refs=external)
        # Recheck explicit immutable inputs too, not only their declared digest.
        from task_proposer.artifacts import read_ref
        for key in ('config','runtime','policy'):read_ref(versions[key],json_value=False)
        self._restore(node,result)
        return True

    def execute(self,node):
        import json,os,uuid
        from task_proposer.identity import canonical
        from task_proposer.contracts import require
        node=dict(node,input_versions=self.input_versions(node['task_case']))
        journal=self._journal(node)
        if journal is None:return self._execute_stage(node)
        journal.parent.mkdir(parents=True,exist_ok=True)
        import fcntl
        with journal.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            prior=json.loads(journal.read_text()) if journal.exists() else {}
            if prior.get('result',{}).get('status')=='pass':
                try:
                    if self.validate_cached(node,prior['result']):return prior['result']
                except Exception:pass
            attempt=prior.get('attempt',0)+1
            def save(value):
                temp=journal.with_name(journal.name+'.'+uuid.uuid4().hex+'.tmp')
                with temp.open('w') as stream:stream.write(canonical(value));stream.flush();os.fsync(stream.fileno())
                temp.replace(journal)
            state=dict(schema_version='native_acceptance_stage_journal_v1',node=node,input_versions=node['input_versions'],attempt=attempt,producer_state='entered',recovery='native_producer_reconcile_or_reversible_attempt' if prior else 'first_attempt')
            save(state)
            # Native producers own active-child locks and immutable receipts.
            # Reentry reconciles receipts/waits for live owners before a fresh
            # reversible computation; no original-loop delivery is invoked here.
            result=self._execute_stage(node)
            save(dict(state,producer_state='returned',result=result))
            return result

    def _execute_stage(self, node):
        from dataclasses import asdict
        from task_proposer.artifacts import read_ref
        from task_proposer.contracts import require
        from .sampling import SeedSampler
        from .worker import VerificationSetup
        key=node['task_case'];spec=self.cases[key];stage=node['stage'];heartbeat=lambda:None
        verifier=spec['verifier']
        if stage=='compile':
            import hashlib
            from task_proposer.identity import canonical
            versions=self.input_versions(key)
            compile_version=hashlib.sha256(canonical({k:versions[k] for k in ('config_content_sha256','runtime')}).encode()).hexdigest()
            result=spec['compiler'](spec['config'],self.root/'cases'/key/compile_version,heartbeat)
            waiting=native_wait_result(result)
            if waiting:return waiting
            build=read_ref(result,self.root)
            require(read_ref(build['config'],self.root)==spec['config'],'compiled configuration differs from matrix input')
            self.contexts[key]=dict(task_id=spec['config']['definition']['task_id'],config=spec['config'],
                                   config_ref=build['config'],source_config_ref=spec['config_ref'],build_manifest=result)
            return dict(status='pass',build_manifest=result)
        job=self.contexts[key]
        if stage=='prepare':
            setup=verifier.prepare_verification(job,heartbeat)
            waiting=native_wait_result(setup)
            if waiting:return waiting
            require(isinstance(setup,VerificationSetup),'actual verification setup required')
            job['verification']=asdict(setup)
            profile=read_ref(setup.profile,self.root);build=read_ref(job['build_manifest'],self.root)
            sampler=SeedSampler(self.store,job['task_id'],self.root,config_hash=build['config']['sha256'],
                profile_ref=profile['id'],required_checks=profile['required_checks'],global_report=setup.global_report,
                selection_rng_seed=setup.selection_rng_seed,excluded=setup.excluded,**self._sampling_options(key))
            self.samplers[key]=sampler
            variation=sampler.initialization_status()
            if variation['status']=='needs_generator_revision':return dict(status='pending',reason=variation['status'],seed_selection=variation)
            with self.store.transaction() as db:
                row=db.execute('SELECT selected FROM seed_samplers WHERE task_id=?',(job['task_id'],)).fetchone()
            if row['selected'] is not None:
                import json
                return dict(status='pass',selected=json.loads(row['selected']),driver_setup=job['verification'])
            return dict(status='pass',seeds=sampler.next_block(),driver_setup=job['verification'])
        if stage=='seed':
            ref=verifier.verify_seed(job,node['seed'],heartbeat)
            waiting=native_wait_result(ref)
            if waiting:return waiting
            self._record_seed(key,node['seed'],ref)
            report=read_ref(ref,self.root)
            # The job ran; environment pass/fail is separately reported and is
            # consumed only by the unchanged seed sampler, never inferred here.
            return dict(status='pass',environment_status=report['status'],report=ref)
        if stage=='finish_block':
            result=self.samplers[key].finish_block()
            if result['status']=='selected':return dict(status='pass',selected=result['selected'])
            if result['status']=='continue_sampling':return dict(status='pass',seeds=self.samplers[key].next_block())
            return dict(status='pending',reason=result['status'],seed_selection=result)
        if stage=='capture_entry':
            ref=verifier.capture_entry(job,node['seed'],node['capture_role'],heartbeat)
            self.captures.setdefault(key,{})[(node['seed'],node['capture_role'])]=ref
            return dict(status='pass',capture=ref)
        if stage=='assemble_registration':
            captures=[self.captures[key][(seed,role)] for seed in node['seeds'] for role in ('initial','reopen')]
            result=verifier.assemble_registration(job,node['seeds'],captures,heartbeat)
            self.registrations[key]=(list(node['seeds']),result['result_ref'])
            return dict(status='pass',registration=result['result_ref'])
        if stage=='freeze':
            from .freeze import FrozenTask
            selected,registration=self.registrations[key]
            frozen=verifier.freeze(job,selected,heartbeat,registration_result=registration)
            waiting=native_wait_result(frozen)
            if waiting:return waiting
            require(isinstance(frozen,FrozenTask),'actual FrozenTask required')
            frozen.revalidate()
            return dict(status='pass',qualified=True,frozen_index=frozen.index_ref)
        raise ValueError('unknown common acceptance stage: '+stage)
