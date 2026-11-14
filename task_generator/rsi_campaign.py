"""Persistent production RSI dispatcher. Model execution requires an explicit flag."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import time
import threading
import signal
import uuid

from task_proposer.artifacts import file_ref, read_ref, seal
from task_proposer.contracts import require
from task_proposer.identity import canonical


def validate_settings(settings):
    m=settings['model']; s=settings['schedule']; r=settings['resources']['native_parallel']
    require(m['model']=='gpt-6-astra' and m['reasoning_effort']=='high' and all(v=='high' for v in m['roles'].values()), 'campaign requires Astra/high for every role')
    require((s['total_batches'],s['proposals_per_batch'],s['total_proposal_slots'],s['warmup_proposal_count'],s['warmup_batches'])==(12,3,36,12,4),'campaign must use 12 batches of 3 and four warmup batches')
    require(s['warmup_wait_for_training'] is False and s['replace_failed_proposals'] is False,'warmup/replacement policy changed')
    require(s['after_warmup']=='wait_for_previous_batch_terminal_outcomes_then_snapshot_latest_meta','feedback boundary changed')
    require(r['max_gpu_scenes']==28 and r['max_cpu_tokens']==72 and r['max_memory_mib']==131072,'campaign resource limit changed')
    require(r['gpu_limits']=={str(i):4 for i in range(1,8)},'GPU 0 is reserved; GPUs 1..7 each have four slots')
    require(settings['seeds']==dict(candidate_block_size=20,required_distinct_passes=15,early_stop=True),'seed policy changed')
    return settings



def validate_execution_spec(spec,settings,runtime):
    from .training_runner import ExistingCodexHost
    expected=settings['resources']
    for key in ('resources','resource_policy','gpu_memory_policy'):
        require(spec[key]==expected[key],'execution resource configuration differs: '+key)
    native={k:v for k,v in spec['native_parallel'].items() if k!='budget_directory'}
    require(native==expected['native_parallel'],'execution native budget differs from approved settings')
    require(spec.get('unhanded_limit')==runtime.store.unhanded_limit==12,'execution queue must fit twelve warmup tasks')
    require(len(spec['workers'])==3 and len({r['worker_id'] for r in spec['workers']})==3,'three unique native worker identities required')
    for model in (read_ref(file_ref(spec['model_config'])),read_ref(spec['runner_config_ref'],runtime.root)):
        require(model['model']=='gpt-6-astra' and model.get('reasoning_effort',model.get('effort'))=='high','actual execution model differs from approved settings')
    ExistingCodexHost(spec['host_lock_ref'],runtime.root)._locked(dict(id='gpt-6-astra',reasoning_effort='high'))

def next_batch_allowed(begun, prior_proposals_finished, prior_training_terminal):
    return begun<12 and prior_proposals_finished and (begun<4 or prior_training_terminal)


@contextmanager
def campaign_owner(path):
    with Path(path).open('a') as stream:
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('campaign dispatcher is already running') from None
        try:yield
        finally:fcntl.flock(stream,fcntl.LOCK_UN)


class CampaignDriver:
    def __init__(self,spec,settings,*,runtime=None):
        from .business_runtime import BusinessRuntime
        from .scene_budget import runtime_scene_budget
        self.spec=spec;self.settings=validate_settings(settings)
        self.runtime=runtime or BusinessRuntime(spec)
        if runtime is None:validate_execution_spec(spec,self.settings,self.runtime)
        self.root=Path(spec['campaign_root']).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.budget_spec=runtime_scene_budget(spec,self.runtime.root)
        self.running={};self.errors={};self.native_wait={}
        self.cancel=threading.Event()
        self.pool=ThreadPoolExecutor(max_workers=11)
        self.binding=canonical(dict(spec=spec,settings=settings))
        with self.runtime.store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS rsi_campaign_binding(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS rsi_campaign_batches(number INTEGER PRIMARY KEY,batch_id TEXT UNIQUE NOT NULL,proposals_finished INTEGER NOT NULL DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS rsi_campaign_errors(job TEXT PRIMARY KEY,error TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS rsi_native_pending(task_id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            old=db.execute('SELECT payload FROM rsi_campaign_binding WHERE id=1').fetchone()
            require(old is None or old[0]==self.binding,'campaign settings changed on resume')
            if old is None:db.execute('INSERT INTO rsi_campaign_binding VALUES(1,?)',(self.binding,))
            self.errors={r['job']:r['error'] for r in db.execute('SELECT * FROM rsi_campaign_errors')}

    def batches(self):
        with self.runtime.store.transaction() as db:return [dict(r) for r in db.execute('SELECT * FROM rsi_campaign_batches ORDER BY number')]

    def training_terminal(self,batch_id):
        with self.runtime.store.transaction() as db:
            tasks=[dict(r) for r in db.execute('SELECT task_id,state FROM tasks WHERE batch_id=?',(batch_id,))]
            deliveries={json.loads(r[0])['bundle']['document']['task_id']:json.loads(r[0])['bundle']['document']['branch_id'] for r in db.execute('SELECT payload FROM deliveries')}
        for task in tasks:
            if task['state']=='skipped':continue
            branch=deliveries.get(task['task_id'])
            if not branch or task['state']!='delivered':return False
            if self.runtime.original.status(branch)['phase'] not in ('accepted','discarded'):return False
        return bool(tasks)

    def capacity(self):
        return dict(snapshot_id='rsi-'+uuid.uuid4().hex,available_slots=7,expires_at=time.time()+60)

    def _start_batch(self,number):
        batch_id=f'rsi-{number:02d}'
        # A begin interrupted before campaign bookkeeping is reconciled by ID.
        with self.runtime.store.transaction() as db:existing=db.execute('SELECT 1 FROM coordinator_batches WHERE id=?',(batch_id,)).fetchone()
        if not existing:
            for attempt in range(5):
                try:
                    snapshot=self.runtime.snapshot(self.capacity)
                    state=self.runtime.begin(snapshot,batch_id)
                except ValueError as error:
                    if str(error) not in ('stale outer snapshot','accepted branch has no final library entry; retry snapshot','accepted branch admission is missing; retry snapshot'):raise
                    continue
                break
            else:return dict(status='waiting_for_stable_snapshot')
            if state['status'].startswith('waiting_'):return state
        with self.runtime.store.transaction(write=True) as db:
            db.execute('INSERT OR IGNORE INTO rsi_campaign_batches(number,batch_id) VALUES(?,?)',(number,batch_id))
        return dict(status='batch_started',batch_id=batch_id)

    def _native_worker(self,worker_id):
        from .business_runtime import BusinessNativeCallbacks
        from .worker import GeneratorWorker, WorkerCallbacks
        from .native_device import execution_device_scope
        from .scene_budget import budget_scope,budget_from_spec
        row=next(r for r in self.spec['workers'] if r['worker_id']==worker_id)
        native=BusinessNativeCallbacks(self.runtime.store,self.runtime.root,row['compile_runtime_ref'],self.spec['protocol_ref'],self.spec.get('calibrated_policy_refs',[]),catalog_ref=self.spec['catalog_ref'],task_verification=self.runtime.task_verification_options())
        worker=GeneratorWorker(self.runtime.store,self.runtime.root,WorkerCallbacks(native.compile,native.prepare_verification,native.verify_seed,native.freeze,native.sampling_options,native.seed_initial_state,initialization_status=native.initialization_status),coordinator=self.runtime.coordinator)
        # Only already-resolved immutable tasks are attached; GPU assignment is
        # derived from persistent proposal order, never from racing free slots.
        for batch in self.batches():
            state=self.runtime.coordinator.status(batch['batch_id'])
            for resolved in state['resolved_tasks']:
                if resolved['status']!='awaiting_compile':continue
                runner=read_ref(self.spec['runner_config_ref'],self.runtime.root)
                with self.runtime.store.transaction() as db:
                    slot=db.execute('SELECT slot_id FROM coordinator_slots WHERE task_id=?',(resolved['task_id'],)).fetchone()
                require(slot is not None and slot[0] in ('slot-1','slot-2','slot-3'),'resolved task lacks immutable proposal slot')
                ordinal=(batch['number']-1)*3+int(slot[0].split('-')[1])-1
                runner=dict(runner,gpu=str(1+ordinal%7))
                worker.attach_result(resolved['result'],runner)
        usage=budget_from_spec(self.budget_spec).usage()
        gpu=min(usage['gpus'],key=lambda k:(usage['gpus'][k],int(k)))
        with budget_scope(self.budget_spec),execution_device_scope(dict(gpu=gpu,egl_device_id=gpu)):
            with self.runtime.store.transaction() as db:blocked=[r[0] for r in db.execute('SELECT task_id FROM rsi_native_pending')]
            return worker.run_once(worker_id,excluded_task_ids=blocked)

    def _training(self,record):
        from .training_runner import ExistingCodexHost,OriginalMainRunner
        from task_proposer.queue import DeliveryQueue
        envelope=DeliveryQueue._envelope(read_ref(record,self.runtime.root))
        host=ExistingCodexHost(self.spec['host_lock_ref'],self.runtime.root)
        return OriginalMainRunner(envelope,self.runtime.original,host,queue=self.runtime.coordinator.queue,budget_spec=self.budget_spec).run()

    def _deliveries(self):
        # Recover delivered active branches too; take_ready/pending alone omits
        # a Player which started before the dispatcher process died.
        self.runtime.take_deliveries(self.capacity())
        with self.runtime.store.transaction() as db:
            rows=[json.loads(r[0]) for r in db.execute("SELECT d.payload FROM deliveries d JOIN tasks t ON json_extract(d.payload,'$.bundle.document.task_id')=t.task_id WHERE t.state IN ('delivering','delivered') ORDER BY t.proposal_seq,t.task_id")]
        for row in rows:
            doc=row['bundle']['document'];branch=doc['branch_id']
            if row['handoff'] is not None and self.runtime.original.status(branch)['phase'] in ('accepted','discarded'):continue
            yield branch,seal(self.runtime.root/'business-deliveries',row['bundle'])

    def _submit(self,key,fn,*args,**kwargs):
        from .scene_budget import cancellation_scope,cancellable_heartbeat
        def execute():
            with cancellation_scope(self.cancel):
                cancellable_heartbeat(lambda:None)()
                return fn(*args,**kwargs)
        if key not in self.running and key not in self.errors:self.running[key]=self.pool.submit(execute)

    def _recover_known_model_results(self):
        for key in list(self.errors):
            if not key.startswith('model:'):continue
            batch=key.split(':',1)[1]
            state=self.runtime.coordinator.status(batch)
            if state['requests']:
                request=state['requests'][0]
                path=self.runtime.pipeline.root/(request['request_id']+'.response.json')
                if not path.is_file() and not path.with_name(request['request_id']+'.failure.json').is_file():
                    from task_proposer.api_driver import execute_request
                    try:
                        execute_request(path.with_name(request['request_id']+'.request.json'),cached_only=True)
                    except (OSError,ValueError):continue
            try:
                # No API callback: reconcile only already-persisted validated
                # responses or a state transition which committed before error.
                state=self.runtime.model_step(batch,execute_model=False)
                if state.get('status') in ('awaiting_provider_reconciliation','awaiting_external','unavailable_inputs','awaiting_calibration','model_corrections_exhausted'):continue
            except Exception:continue
            with self.runtime.store.transaction(write=True) as db:
                db.execute('DELETE FROM rsi_campaign_errors WHERE job=?',(key,))
                self.runtime.store._event(db,'rsi.model_result_reconciled',dict(batch_id=batch))
            del self.errors[key]

    def tick(self):
        for key,future in list(self.running.items()):
            if not future.done():continue
            del self.running[key]
            try:
                result=future.result()
                if key.startswith('model:') and result.get('status') in ('unavailable_inputs','awaiting_calibration','model_corrections_exhausted'):
                    raise ValueError(canonical(result))
                if key.startswith('native:'):
                    self.native_wait[key]=dict(status=result.get('status'),reason=result.get('reason'),task_id=result.get('task_id'))
                    if result.get('task_id') and result.get('reason') and result.get('status') in ('awaiting_compile','awaiting_calibration','awaiting_verification'):
                        with self.runtime.store.transaction(write=True) as db:db.execute('INSERT OR REPLACE INTO rsi_native_pending VALUES(?,?)',(result['task_id'],canonical(result)))
                if key.startswith('training:') and result.get('phase') not in ('accepted','discarded'):
                    raise ValueError('training returned without terminal outcome: '+str(result.get('phase')))
            except Exception as error:
                self.errors[key]=type(error).__name__+': '+str(error)
                with self.runtime.store.transaction(write=True) as db:db.execute('INSERT OR REPLACE INTO rsi_campaign_errors VALUES(?,?)',(key,self.errors[key]))
        self._recover_known_model_results()
        batches=self.batches()
        model_busy=any(k.startswith('model:') for k in self.running)
        model_failed=any(k.startswith('model:') for k in self.errors)
        # One TG API request at a time; CPU/native and Player pools remain live.
        if not model_busy and not model_failed:
            for batch in batches:
                if batch['proposals_finished']:continue
                state=self.runtime.coordinator.status(batch['batch_id'])
                done=not state['requests'] and len(state['resolved_tasks'])==len(state['approved_tasks'])
                if done and state['status']!='preparing_request':
                    with self.runtime.store.transaction(write=True) as db:db.execute('UPDATE rsi_campaign_batches SET proposals_finished=1 WHERE number=?',(batch['number'],))
                    batch['proposals_finished']=1
                    continue
                self._submit('model:'+batch['batch_id'],self.runtime.model_step,batch['batch_id'],execute_model=True)
                break
            else:
                last=batches[-1] if batches else None
                if next_batch_allowed(len(batches),not last or bool(last['proposals_finished']),not last or self.training_terminal(last['batch_id'])):
                    self._start_batch(len(batches)+1)
        for row in self.spec['workers']:self._submit('native:'+row['worker_id'],self._native_worker,row['worker_id'])
        for branch,ref in self._deliveries():
            if sum(k.startswith('training:') for k in self.running)>=7:break
            self._submit('training:'+branch,self._training,ref)
        batches=self.batches()
        complete=len(batches)==12 and all(b['proposals_finished'] and self.training_terminal(b['batch_id']) for b in batches)
        with self.runtime.store.transaction() as db:pending=[json.loads(r[0]) for r in db.execute('SELECT payload FROM rsi_native_pending ORDER BY task_id')]
        status=dict(status='complete' if complete else 'needs_attention' if self.errors or pending else 'running',pending_native_tasks=pending,batches=batches,running=sorted(self.running),errors=self.errors,native_status=self.native_wait)
        path=self.root/'status.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(status,indent=2));tmp.replace(path)
        return status

    def close(self):
        self.cancel.set()
        self.pool.shutdown(wait=True,cancel_futures=True)

    def run(self):
        with campaign_owner(self.root/'dispatcher.lock'):
            try:
                while True:
                    status=self.tick()
                    if status['status']=='complete':return status
                    time.sleep(2)
            finally:self.close()


def shutdown_signal(signum,frame):
    raise KeyboardInterrupt("campaign shutdown requested")


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--spec',type=Path,required=True);p.add_argument('--settings',type=Path,required=True)
    p.add_argument('--execute-models',action='store_true')
    args=p.parse_args(argv)
    settings=validate_settings(json.loads(args.settings.read_text()))
    require(args.execute_models,'model/native dispatch disabled; use preflight before explicit launch approval')
    spec=json.loads(args.spec.read_text())
    proof=json.loads((Path(spec['campaign_root'])/'preflight.json').read_text())
    require(proof.get('status')=='pass','successful preflight required before dispatch')
    require(proof['spec']==file_ref(args.spec) and proof['settings']==file_ref(args.settings),'configuration changed after preflight')
    for ref in proof['launch_input_refs']:read_ref(ref,json_value=False)
    driver=CampaignDriver(spec,settings)
    signal.signal(signal.SIGTERM,shutdown_signal)
    print(json.dumps(driver.run()))


if __name__=='__main__':main()
