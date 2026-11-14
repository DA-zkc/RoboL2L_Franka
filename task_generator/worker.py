"""One resumable compute block using the shared outer worker leases.

Callbacks perform actual native work and must call heartbeat during long jobs.
They run outside database transactions/locks, sequentially (one scene per lease).
Nothing here launches GPU work, models, Player or the inner learning loop.
"""
from dataclasses import dataclass,asdict
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from task_proposer.artifacts import read_ref,seal,file_ref
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical
from task_proposer.queue import DeliveryQueue
from .freeze import FrozenTask
from .qualification import verify_tree,runtime_external_refs,verify_build_tree
from .sampling import SeedSampler


class DuplicateNativeTask(ValueError):
    pass


@dataclass(frozen=True)
class VerificationSetup:
    profile: dict
    global_report: dict
    selection_rng_seed: int
    calibration: dict|None
    excluded: tuple=()
    native_context: dict|None=None
    task_verification_contract: dict|None=None


@dataclass(frozen=True)
class AwaitingNative:
    status: str
    reason: str


@dataclass(frozen=True)
class NativeSkip:
    reason: str
    evidence: dict


@dataclass(frozen=True)
class WorkerCallbacks:
    compile: object
    prepare_verification: object
    verify_seed: object
    freeze: object
    sampling_options: object = None
    seed_initial_state: object = None
    initialization_status: object = None


class GeneratorWorker:
    def __init__(self,store,artifact_root,callbacks,*,coordinator=None,lease_seconds=120):
        self.store=store;self.root=Path(artifact_root).resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        require(isinstance(callbacks,WorkerCallbacks),'explicit native callbacks required')
        self.callbacks=callbacks;self.coordinator=coordinator;self.lease_seconds=lease_seconds
        with store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS worker_jobs(task_id TEXT PRIMARY KEY,input_ref TEXT NOT NULL,payload TEXT NOT NULL)')

    def attach_result(self,result_ref,runner_config):
        result=read_ref(result_ref);validate_document('generator_result_v1',result)
        require(result['status']=='resolved','only accepted resolved generator results enter native work')
        tid=result['task_id'];config=result['config'];config_ref=seal(self.root/'worker-inputs',config)
        binding=dict(config=config_ref,generator_result=result_ref,runner_config=runner_config)
        input_ref=seal(self.root/'worker-inputs',binding)
        with self.store.transaction(write=True) as db:
            task=db.execute('SELECT family,state FROM tasks WHERE task_id=?',(tid,)).fetchone()
            require(task and task['family']==config['definition']['family'],'worker task/family mismatch')
            old=db.execute('SELECT input_ref FROM worker_jobs WHERE task_id=?',(tid,)).fetchone()
            if old:require(json.loads(old[0])==input_ref,'worker frozen input changed');return tid
            require(task['state'] in ('reserved','generating','verifying','interrupted'),'task not awaiting native work')
            db.execute('INSERT INTO worker_jobs VALUES(?,?,?)',(tid,canonical(input_ref),canonical(dict(status='awaiting_compile',build_manifest=None,verification=None,frozen_task=None))))
            self.store._event(db,'worker.input_bound',dict(task_id=tid,input_ref=input_ref))
        return tid

    def enqueue_resolved(self,batch_id,runner_config):
        require(self.coordinator is not None,'coordinator required for resolved request ingestion')
        state=self.coordinator.status(batch_id)
        return [self.attach_result(row['result'],runner_config) for row in state['resolved_tasks'] if row['status']=='awaiting_compile']

    def _job(self,tid):
        with self.store.transaction() as db:row=db.execute('SELECT * FROM worker_jobs WHERE task_id=?',(tid,)).fetchone()
        require(row,'worker input not bound')
        binding=read_ref(json.loads(row['input_ref']),self.root);config=read_ref(binding['config'],self.root)
        return dict(task_id=tid,config=config,config_ref=binding['config'],runner_config=binding['runner_config'],**json.loads(row['payload']))

    def _fence(self,db,lease):
        row=db.execute('SELECT * FROM tasks WHERE task_id=?',(lease['task_id'],)).fetchone()
        require(row and row['lease_token']==lease['token'] and row['lease_until']>self.store.clock(),'stale native worker lease')
        return row

    def _save(self,lease,*,release_state=None,release_reason=None,**updates):
        with self.store.transaction(write=True) as db:
            self._fence(db,lease)
            row=db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(lease['task_id'],)).fetchone()
            value=json.loads(row[0]);value.update(updates)
            if updates.get('build_manifest'):
                build=read_ref(updates['build_manifest'],self.root)
                prior=db.execute('SELECT resolved_fingerprint FROM tasks WHERE task_id=?',(lease['task_id'],)).fetchone()[0]
                require(prior in (None,build['task_fingerprint']),'worker physical identity changed')
                try:db.execute('UPDATE tasks SET resolved_fingerprint=? WHERE task_id=?',(build['task_fingerprint'],lease['task_id']))
                except sqlite3.IntegrityError:raise DuplicateNativeTask('exact duplicate resolved task') from None
            db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(canonical(value),lease['task_id']))
            self.store._event(db,'worker.checkpoint',dict(task_id=lease['task_id'],status=value['status']))
            if release_state is not None:self._release_db(db,lease,release_state,release_reason)

    def _release_db(self,db,lease,state,reason):
        require(state in ('generating','verifying','interrupted','skipped'),'invalid native worker release')
        seq=self.store._event(db,'worker.yielded',dict(task_id=lease['task_id'],state=state,reason=reason))
        db.execute('UPDATE tasks SET state=?,reason=?,updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?',(state,reason,seq,lease['task_id']))

    def _release(self,lease,state,*,reason=None):
        with self.store.transaction(write=True) as db:
            self._fence(db,lease)
            self._release_db(db,lease,state,reason)

    def _reconcile_terminal(self):
        """Repair legacy split checkpoints only when no live lease owns the task.

        New terminal checkpoint+release writes are atomic. This path upgrades
        interrupted stores written by earlier versions without weakening the
        queue's lease/FrozenTask checks or releasing an active successor.
        """
        deliver=[];blocked=[]
        with self.store.transaction(write=True) as db:
            rows=db.execute("SELECT j.task_id,j.payload,t.state,t.lease_token,t.lease_until,t.reason FROM worker_jobs j JOIN tasks t ON t.task_id=j.task_id WHERE json_extract(j.payload,'$.status') IN ('pending_delivery','skipped') ORDER BY t.updated_seq,j.task_id").fetchall()
            for row in rows:
                value=json.loads(row['payload']);tid=row['task_id']
                if row['lease_token'] is not None and (row['lease_until'] is None or row['lease_until']>self.store.clock()):
                    blocked.append(tid);continue
                if value['status']=='skipped':
                    # Never turn a ready/handed original task into a skip.
                    if row['state'] not in ('reserved','generating','verifying','interrupted','skipped'):
                        blocked.append(tid);continue
                    if row['state']!='skipped' or row['lease_token'] is not None:
                        reason=value.get('reason') or row['reason'] or 'recovered_native_skip'
                        seq=self.store._event(db,'worker.terminal_reconciled',dict(task_id=tid,status='skipped',expired_token=row['lease_token']))
                        db.execute("UPDATE tasks SET state='skipped',reason=?,updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?",(reason,seq,tid))
                else:
                    if row['state'] not in ('generating','verifying','interrupted','ready','delivering','delivered'):
                        blocked.append(tid);continue
                    if row['lease_token'] is not None or row['state'] in ('generating','interrupted'):
                        seq=self.store._event(db,'worker.terminal_reconciled',dict(task_id=tid,status='pending_delivery',expired_token=row['lease_token']))
                        state='verifying' if row['state'] in ('generating','verifying','interrupted') else row['state']
                        db.execute("UPDATE tasks SET state=?,updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?",(state,seq,tid))
                    deliver.append(tid)
        return deliver,blocked

    def _defer(self,result,lease,stage):
        if isinstance(result,AwaitingNative):
            require(result.status in ('awaiting_compile','awaiting_calibration','awaiting_verification') and result.reason,'explicit native wait required')
            self._save(lease,release_state=stage,release_reason=result.reason,status=result.status)
            return dict(status=result.status,task_id=lease['task_id'],reason=result.reason)
        if isinstance(result,NativeSkip):
            require(result.reason,'native global failure reason required');read_ref(result.evidence,self.root,json_value=False)
            self._save(lease,release_state='skipped',release_reason=result.reason,status='skipped',failure_evidence=result.evidence,reason=result.reason)
            return dict(status='skipped',task_id=lease['task_id'],reason=result.reason)
        return None

    def _deliver(self,tid):
        job=self._job(tid);frozen=FrozenTask(Path(job['frozen_task']['artifact_root']),job['frozen_task']['index_ref']);frozen.revalidate()
        if self.coordinator:
            result=self.coordinator.qualify(tid,lambda task:frozen,job['runner_config'])
        else:result=dict(status='ready',delivery=DeliveryQueue(self.store).mark_ready(frozen,job['runner_config']))
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(tid,)).fetchone();payload=json.loads(row[0]);payload['status']='ready'
            db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(canonical(payload),tid))
        return dict(result,task_id=tid)

    def resume_after_calibration(self,task_id,binding_ref):
        """Wake only a parked task; admission still requires a fresh native build.

        The caller verifies the measured promotion and chooses its production
        runtime. This receipt is a versioned dependency, never qualification.
        A new output directory preserves all previous build/failure evidence.
        """
        read_ref(binding_ref,self.root)
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT j.payload,t.state,t.lease_token,t.lease_until FROM worker_jobs j JOIN tasks t ON t.task_id=j.task_id WHERE j.task_id=?',(task_id,)).fetchone()
            require(row,'calibration wake task is not bound')
            value=json.loads(row['payload'])
            if value.get('calibration_binding')==binding_ref:return False
            require(value['status']=='awaiting_calibration' and row['state'] in ('generating','verifying','interrupted'),'only parked calibration tasks can be woken')
            require(row['lease_token'] is None or row['lease_until']<=self.store.clock(),'cannot wake a live native worker')
            value.update(status='awaiting_compile',calibration_binding=binding_ref,build_manifest=None,verification=None,frozen_task=None)
            seq=self.store._event(db,'worker.calibration_woken',dict(task_id=task_id,binding_ref=binding_ref))
            db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(canonical(value),task_id))
            db.execute("UPDATE tasks SET state='generating',reason=NULL,updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?",(seq,task_id))
        return True

    def run_once(self,worker_id,*,excluded_task_ids=()):
        # Crash between releasing compute and marking ready needs no second native
        # run: the frozen capability is already persisted and revalidated here.
        pending,blocked=self._reconcile_terminal()
        for tid in pending:
            try:return self._deliver(tid)
            except ValueError:
                with self.store.transaction() as db:owner=db.execute('SELECT lease_token,lease_until FROM tasks WHERE task_id=?',(tid,)).fetchone()
                if owner and owner['lease_token'] is not None and (owner['lease_until'] is None or owner['lease_until']>self.store.clock()):blocked.append(tid)
                else:raise
        with self.store.transaction() as db:
            eligible=[r[0] for r in db.execute("SELECT task_id FROM worker_jobs WHERE json_extract(payload,'$.status') NOT IN ('ready','skipped','pending_delivery','awaiting_calibration') ORDER BY task_id")]
        eligible=[tid for tid in eligible if tid not in set(excluded_task_ids)]
        try:lease=self.store.take_worker(worker_id,lease_seconds=self.lease_seconds,eligible_task_ids=eligible)
        except ValueError as error:
            if str(error)!='worker already holds an active lease':raise
            return dict(status='awaiting_worker_lease',task_ids=blocked,reason=str(error))
        if lease is None:return dict(status='awaiting_worker_lease',task_ids=blocked) if blocked else dict(status='idle')
        renewal_lock=threading.RLock();renewal_errors=[];stop_renewal=threading.Event()
        def heartbeat():
            nonlocal lease
            with renewal_lock:
                if renewal_errors:raise renewal_errors[0]
                lease=self.store.renew_worker(lease,lease_seconds=self.lease_seconds)
                return lease['expires_at']
        def keep_lease():
            while not stop_renewal.wait(min(20,self.lease_seconds/3)):
                try:heartbeat()
                except Exception as error:
                    with renewal_lock:renewal_errors.append(error)
                    return
        keeper=threading.Thread(target=keep_lease,name='native-lease-heartbeat',daemon=True)
        keeper.start()
        tid=lease['task_id']
        try:
            job=self._job(tid);heartbeat()
            check=self.callbacks.initialization_status
            if callable(check):
                variation=check(job)
                require(isinstance(variation,dict) and variation.get('status') in ('variable','needs_generator_revision'),
                        'explicit initialization sampling status required')
                if variation['status']=='needs_generator_revision':
                    evidence=seal(self.root/'worker-errors',dict(variation,task_id=tid,config_ref=job['config_ref']))
                    return self._defer(NativeSkip('degenerate_initialization_requires_generator_revision',evidence),lease,'generating')
            if job['build_manifest'] is None:
                workdir=self.root/'native-work'/hashlib.sha256(str(self.store.path.resolve()).encode()).hexdigest()/hashlib.sha256(tid.encode()).hexdigest()
                if job.get('calibration_binding'):workdir=workdir/job['calibration_binding']['sha256']
                recovered=workdir/'build-manifest.json'
                cached=file_ref(recovered) if recovered.is_file() else None
                finalized=cached and any(Path(ref['path']).suffix=='.xml' for ref in read_ref(cached,self.root).get('native_files',[]))
                build_ref=cached if finalized else self.callbacks.compile(job['config'],workdir,heartbeat)
                heartbeat();waiting=self._defer(build_ref,lease,'generating')
                if waiting:return waiting
                build=verify_build_tree(build_ref,self.root);validate_document('build_manifest_v1',build)
                require(build['task_id']==tid and read_ref(build['config'],self.root)==job['config'],'native compiler changed resolved task')
                if not any(Path(ref['path']).suffix=='.xml' for ref in build['native_files']):
                    return self._defer(AwaitingNative('awaiting_compile','actual native model export pending'),lease,'generating')
                try:self._save(lease,release_state='verifying',status='awaiting_verification',build_manifest=build_ref)
                except DuplicateNativeTask:
                    evidence=seal(self.root/'worker-errors',dict(schema_version='generator_identity_rejection_v1',status='fail',task_id=tid,task_fingerprint=build['task_fingerprint'],build_manifest=build_ref,reason='exact_duplicate_resolved_task'))
                    return self._defer(NativeSkip('exact_duplicate_resolved_task',evidence),lease,'generating')
                return dict(status='awaiting_verification',task_id=tid)
            verify_build_tree(job['build_manifest'],self.root)
            if job['verification'] is None:
                setup=self.callbacks.prepare_verification(job,heartbeat);heartbeat()
                waiting=self._defer(setup,lease,'verifying')
                if waiting:return waiting
                require(isinstance(setup,VerificationSetup),'actual VerificationSetup required')
                external=runtime_external_refs(job['build_manifest'],self.root)
                for ref in (setup.profile,setup.global_report,setup.calibration,setup.task_verification_contract):
                    if ref is not None:verify_tree(ref,self.root,allowed_external_refs=external)
                profile=read_ref(setup.profile,self.root);global_report=read_ref(setup.global_report,self.root)
                require(profile['id']==job['config']['verification_profile'],'verification profile changed')
                if not profile.get('enabled'):
                    return self._defer(AwaitingNative('awaiting_calibration','verification profile disabled'),lease,'verifying')
                if global_report['status']!='pass':
                    return self._defer(NativeSkip('global_environment_'+global_report['status'],setup.global_report),lease,'verifying')
                self._save(lease,status='verifying',verification=asdict(setup));job=self._job(tid)
            setup=job['verification'];profile=read_ref(setup['profile'],self.root);build=read_ref(job['build_manifest'],self.root)
            sampler=SeedSampler(self.store,tid,self.root,config_hash=build['config']['sha256'],profile_ref=profile['id'],required_checks=profile['required_checks'],global_report=setup['global_report'],selection_rng_seed=setup['selection_rng_seed'],excluded=setup['excluded'],chunk_size=20,lease=lease,**(self.callbacks.sampling_options(job) if callable(getattr(self.callbacks,'sampling_options',None)) else {}))
            variation=sampler.initialization_status()
            if variation['status']=='needs_generator_revision':
                evidence=seal(self.root/'worker-errors',dict(variation,task_id=tid,config_ref=job['config_ref']))
                return self._defer(NativeSkip('degenerate_initialization_requires_generator_revision',evidence),lease,'verifying')
            with self.store.transaction() as db:
                sample=db.execute('SELECT selected FROM seed_samplers WHERE task_id=?',(tid,)).fetchone()
                recorded={r[0] for r in db.execute('SELECT seed FROM seed_checks WHERE task_id=?',(tid,))}
            selected=json.loads(sample['selected']) if sample['selected'] else None
            if selected is None:
                seeds=sampler.next_block(lease=lease)
                for seed in seeds:
                    if sampler.remaining_seed_demand()==0:break
                    if seed in recorded:continue
                    heartbeat();ref=self.callbacks.verify_seed(job,seed,heartbeat);heartbeat()
                    waiting=self._defer(ref,lease,'verifying')
                    if waiting:return waiting
                    # File bytes, schema and exact task/config/seed/profile are
                    # validated by the existing sampler before durable ingestion.
                    sampler.record(ref,lease=lease,**(dict(initial_state=self.callbacks.seed_initial_state(job,seed,heartbeat)) if callable(getattr(self.callbacks,'seed_initial_state',None)) else {}))
                result=sampler.finish_block(lease=lease);heartbeat()
                if result['status']!='selected':
                    self._save(lease,release_state='verifying',status=result['status'])
                    return dict(result,task_id=tid)
                selected=result['selected']
            frozen=self.callbacks.freeze(job,selected,heartbeat);heartbeat()
            waiting=self._defer(frozen,lease,'verifying')
            if waiting:return waiting
            require(isinstance(frozen,FrozenTask),'freeze callback must return actual FrozenTask')
            facts=frozen.revalidate()
            require(facts['task_id']==tid and facts['seeds']==selected and facts['build']==build,'freeze callback changed compiled task or sampled seeds')
            self._save(lease,release_state='verifying',status='pending_delivery',frozen_task=dict(artifact_root=str(frozen.artifact_root),index_ref=frozen.index_ref))
            return self._deliver(tid)
        except BaseException:
            try:self._release(lease,'interrupted',reason='native_worker_interrupted')
            except ValueError:pass  # A stale worker never releases its successor.
            raise
        finally:
            stop_renewal.set();keeper.join()
