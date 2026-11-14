"""Durable outer orchestration. Model/native execution remains explicit callbacks."""
import copy
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import uuid
from pathlib import Path
from .artifacts import read_ref,seal
from .contracts import require,validate_document,parse_json
from .evidence import read_loop_snapshot,read_noncanonical_failures
from .gaps import reduce_gaps
from .identity import canonical,task_identity
from .scheduler import allocate_slots
from .store import ExactDuplicateResolvedTask
from .queue import DeliveryQueue
from task_generator.freeze import FrozenTask


class OuterCoordinator:
    def __init__(self,store,pipeline,artifact_root):
        self.store=store;self.pipeline=pipeline;self.root=Path(artifact_root).resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.queue=DeliveryQueue(store)
        with store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS coordinator_batches(id TEXT PRIMARY KEY,snapshot TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS coordinator_operations(batch_id TEXT PRIMARY KEY,token TEXT NOT NULL,expires_at REAL NOT NULL,outcome TEXT NOT NULL,context_key TEXT)')
            if 'context_key' not in {r[1] for r in db.execute('PRAGMA table_info(coordinator_operations)')}:db.execute('ALTER TABLE coordinator_operations ADD COLUMN context_key TEXT')
            db.execute('CREATE TABLE IF NOT EXISTS coordinator_slots(batch_id TEXT,slot_id TEXT,provisional_id TEXT UNIQUE,task_id TEXT,PRIMARY KEY(batch_id,slot_id))')

    @contextmanager
    def _lock(self):
        with (self.root/'outer-coordinator.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(lock,fcntl.LOCK_UN)

    def snapshot(self,original,template,branches,task_conditions):
        """Journal original immutable evidence, then atomically project five blocks.

        The original reader retains canonical-result-unavailable; this function
        never chooses a later/better guided round on its own.
        """
        mapping=copy.deepcopy(template);mapping['branches']=branches
        observed=read_loop_snapshot(original,mapping,journal=self.store)
        noncanonical=read_noncanonical_failures(original,branches)
        with self.store.transaction(write=True) as db:
            tasks=[dict(r) for r in db.execute('SELECT * FROM tasks ORDER BY proposal_seq,task_id')]
            previous=[json.loads(r[0]) for r in db.execute('SELECT payload FROM gaps ORDER BY id')]
            evidence=[dict(json.loads(r['payload']),seq=r['seq']) for r in db.execute('SELECT * FROM feedback_snapshots ORDER BY seq')]
            seq=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]
            result=copy.deepcopy(observed);history=result['task_history']
            fields=('task_id','family','state','purpose','gap_id','proposal_seq','updated_seq','semantic_fingerprint','resolved_fingerprint')
            layouts={r['task_id']:json.loads(r['config']) for r in db.execute('SELECT task_id,config FROM resolved_layouts')}
            def condition_summary(task_id):
                if task_id not in layouts:return 'Outer reservation; no resolved layout or privileged native state supplied'
                config=layouts[task_id];definition=config['definition']
                return canonical(dict({k:definition[k] for k in ('family','entities','references','scene','initialization','goal','learning_intent')},
                    layout=dict(initialization_parameters=config['initialization_parameters'],workspace_parameters=config.get('workspace_parameters',{})),
                    scope='Public resolved configuration choices; not physics, reachability or admission evidence'))
            history['tasks']=[dict({k:t[k] for k in fields},condition_summary=condition_summary(t['task_id']),evidence_refs=[]) for t in tasks]
            history.update(snapshot_seq=seq,queued_task_ids=[t['task_id'] for t in tasks if t['state'] not in ('skipped','delivered')],unhanded_count=sum(t['state'] not in ('skipped','delivered') for t in tasks),external_worker_limit=3,unhanded_limit=self.store.unhanded_limit)
            result['feedback_summaries']['evidence_registry']=evidence
            active=set(result['task_history']['active_branch_ids'])
            for family in result['task_space']['families']:
                rows=[t for t in tasks if t['family']==family['family']]
                pending={t['task_id'] for t in rows if t['state'] not in ('skipped','delivered')}
                pending.update(m['task_id'] for branch,m in branches.items() if branch in active and m['family']==family['family'])
                family['pending_count']=len(pending)
                family['coverage_proposal_count']=sum(t['purpose']=='coverage' for t in rows)
                family['last_selected_seq']=max((t['proposal_seq'] for t in rows),default=None)
            gaps=reduce_gaps(result,task_conditions,previous,noncanonical_failures=noncanonical)
            for gap in gaps:
                raw=canonical(gap);old=db.execute('SELECT payload FROM gaps WHERE id=?',(gap['gap_id'],)).fetchone()
                if old and old[0]==raw:continue
                self.store._event(db,'gap.updated',gap)
                db.execute('INSERT INTO gaps VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(gap['gap_id'],raw))
            history['snapshot_seq']=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]
            result['feedback_summaries']['gap_candidates']=gaps
            result['snapshot_id']='outer-'+hashlib.sha256(canonical(result).encode()).hexdigest()
            validate_document('proposer_inputs_v1',result,allow_examples=self.pipeline.allow_examples)
        seal(self.root,result)
        return result

    def begin(self,snapshot,batch_id):
        validate_document('proposer_inputs_v1',snapshot,allow_examples=self.pipeline.allow_examples)
        with self._lock():
            with self.store.transaction(write=True) as db:
                old=db.execute('SELECT snapshot,payload FROM coordinator_batches WHERE id=?',(batch_id,)).fetchone()
                if old:
                    require(old['snapshot']==canonical(snapshot),'batch snapshot changed');return json.loads(old['payload'])
                require(db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]==snapshot['task_history']['snapshot_seq'],'stale outer snapshot')
                allocation=allocate_slots(snapshot,[],mode=getattr(self.pipeline,'binding_mode','production'))
                if allocation['status']!='allocated':return dict(status=allocation['status'],requests=[])
                count=db.execute("SELECT count(*) FROM tasks WHERE state NOT IN ('skipped','delivered')").fetchone()[0]
                if count+3>self.store.unhanded_limit:return dict(status='waiting_for_capacity',requests=[])
                seq=self.store._event(db,'coordinator.slots_reserved',dict(batch_id=batch_id,slots=allocation['slots']))
                for slot in allocation['slots']:
                    provisional='slot_'+hashlib.sha256(canonical([batch_id,slot['slot_id']]).encode()).hexdigest()
                    db.execute("INSERT INTO tasks(task_id,batch_id,family,purpose,gap_id,semantic_fingerprint,state,proposal_seq,updated_seq) VALUES(?,?,?,?,?,?,'awaiting_model',?,?)",(provisional,batch_id,slot['family'],slot['purpose'],slot['gap_id'],'provisional:'+provisional,seq,seq))
                    db.execute('INSERT INTO coordinator_slots VALUES(?,?,?,NULL)',(batch_id,slot['slot_id'],provisional))
                    row=db.execute('SELECT payload FROM gaps WHERE id=?',(slot['gap_id'],)).fetchone();require(row,'reserved gap missing')
                    gap=json.loads(row[0]);gap['last_response_seq']=seq
                    if gap['state']!='resolved':gap['state']='responded'
                    db.execute('UPDATE gaps SET payload=? WHERE id=?',(canonical(gap),slot['gap_id']))
                pending=dict(status='preparing_request',requests=[],approved_tasks=[],resolved_tasks=[])
                db.execute('INSERT INTO coordinator_batches VALUES(?,?,?)',(batch_id,canonical(snapshot),canonical(pending)))
            request=self.pipeline.start(snapshot,batch_id)
            pending.update(status='awaiting_model',requests=[request])
            self._save(batch_id,pending)
            return pending

    def _save(self,batch_id,payload):
        with self.store.transaction(write=True) as db:
            db.execute('UPDATE coordinator_batches SET payload=? WHERE id=?',(canonical(payload),batch_id))

    def status(self,batch_id):
        with self.store.transaction() as db:
            row=db.execute('SELECT payload FROM coordinator_batches WHERE id=?',(batch_id,)).fetchone()
            require(row,'unknown coordinator batch');return json.loads(row[0])

    def _bind_review(self,batch_id,request,result):
        _,source=self.pipeline._request(request['request_id'])
        accepted={t['task_id']:t for t in result.get('approved_tasks',[])}
        with self.store.transaction(write=True) as db:
            for row in source['batch']['proposals']:
                slot=db.execute('SELECT * FROM coordinator_slots WHERE batch_id=? AND slot_id=?',(batch_id,row['slot_id'])).fetchone();require(slot,'unknown reserved slot')
                task=row['task'];keep=task is not None and task['task_id'] in accepted
                if slot['task_id'] is not None:
                    require(keep and slot['task_id']==task['task_id'],'slot binding changed');continue
                original=db.execute('SELECT * FROM tasks WHERE task_id=?',(slot['provisional_id'],)).fetchone()
                require(original and original['state'] in ('awaiting_model','skipped') and original['lease_token'] is None,'provisional slot already used')
                seq=self.store._event(db,'coordinator.slot_bound' if keep else 'coordinator.slot_skipped',dict(batch_id=batch_id,slot_id=row['slot_id'],task_id=task['task_id'] if keep else None))
                if keep:
                    require(all(task[k]==original[k] for k in ('family','purpose','gap_id')),'task changed reserved slot identity')
                    require(not db.execute('SELECT 1 FROM tasks WHERE task_id=?',(task['task_id'],)).fetchone(),'model task ID already exists')
                    fingerprint=task_identity(task)['proposal_fingerprint']
                    db.execute("UPDATE tasks SET task_id=?,semantic_fingerprint=?,state='awaiting_model',updated_seq=? WHERE task_id=?",(task['task_id'],fingerprint,seq,slot['provisional_id']))
                    db.execute('UPDATE coordinator_slots SET task_id=? WHERE batch_id=? AND slot_id=?',(task['task_id'],batch_id,row['slot_id']))
                else:db.execute("UPDATE tasks SET state='skipped',reason='review_rejected_or_unsupported',updated_seq=? WHERE task_id=?",(seq,slot['provisional_id']))

    def _request_completed(self,request_id):
        return any((self.pipeline.root/(request_id+suffix)).exists() for suffix in ('.response.json','.failure.json'))

    def _consume_model_failure(self,batch_id,state,request):
        path=self.pipeline.root/(request['request_id']+'.failure.json')
        failed=parse_json(path.read_bytes())
        require(failed['request_id']==request['request_id'] and failed['status']=='model_corrections_exhausted','invalid model failure')
        for ref in failed['attempts']:read_ref(ref,self.pipeline.root)
        _,payload=self.pipeline._request(request['request_id'])
        target=payload['generator_inputs']['approved_task']['task_id'] if request['stage']=='resolve' else None
        with self.store.transaction(write=True) as db:
            rows=list(db.execute("SELECT task_id,state,lease_token FROM tasks WHERE batch_id=? AND state='awaiting_model'",(batch_id,)))
            for row in rows:
                if target is not None and row['task_id']!=target:continue
                require(row['lease_token'] is None,'model failure cannot release a leased task')
                seq=self.store._event(db,'coordinator.model_corrections_exhausted',dict(task_id=row['task_id'],request_id=request['request_id']))
                db.execute("UPDATE tasks SET state='skipped',reason='model_corrections_exhausted',updated_seq=? WHERE task_id=?",(seq,row['task_id']))
        if target is not None and target not in {r['task_id'] for r in state['resolved_tasks']}:
            state['resolved_tasks'].append(dict(task_id=target,status='skipped',reason_codes=['model_corrections_exhausted']))
        remaining=[t for t in state['approved_tasks'] if t['task_id'] not in {r['task_id'] for r in state['resolved_tasks']}]
        state.update(status='awaiting_generator_inputs' if target is not None and remaining else 'skipped',requests=[])
        state.setdefault('model_failures',[])
        if request['request_id'] not in state['model_failures']:state['model_failures'].append(request['request_id'])
        self._save(batch_id,state)
        return state

    def advance(self,batch_id,*,execute_request=None,generator_inputs=None,operation_lease_seconds=300):
        """Claim briefly; execute external API/input callbacks without any flock.

        Timeout never authorizes resending an unknown provider request. A durable
        pipeline response can reconcile an expired/unknown operation directly.
        """
        require(type(operation_lease_seconds) in (int,float) and math.isfinite(operation_lease_seconds) and operation_lease_seconds>0,'positive operation lease required')
        with self._lock():
            state=self._advance_locked(batch_id)
            request=state['requests'][0] if state['requests'] else None
            remaining=[t for t in state['approved_tasks'] if t['task_id'] not in {r['task_id'] for r in state['resolved_tasks']}]
            response_path=self.pipeline.root/(request['request_id']+'.response.json') if request else None
            needs_api=request is not None and not self._request_completed(request['request_id'])
            needs_inputs=request is None and bool(remaining) and generator_inputs is not None
            if request is None and not remaining:return state
            context_key='request:'+request['request_id'] if request else 'inputs:'+state['review_request_id']+':'+remaining[0]['task_id']
            with self.store.transaction(write=True) as db:
                old=db.execute('SELECT * FROM coordinator_operations WHERE batch_id=?',(batch_id,)).fetchone()
                if old and old['context_key']!=context_key:
                    prior=old['context_key'] or ''
                    completed=prior.startswith('inputs:') or prior.startswith('request:') and self._request_completed(prior.removeprefix('request:'))
                    if not completed:return dict(state,status='awaiting_provider_reconciliation')
                    db.execute('DELETE FROM coordinator_operations WHERE batch_id=?',(batch_id,));old=None
                if old:
                    if old['outcome']=='running' and old['expires_at']>self.store.clock():
                        return dict(state,status='awaiting_external')
                    if request is not None and not self._request_completed(request['request_id']):
                        cached=self.pipeline.root/'provider-audit'/hashlib.sha256(request['request_id'].encode()).hexdigest()/'result.json'
                        # Only an explicit execution callback may resume known replies.
                        # The driver's audit guard still blocks unknown corrections.
                        if execute_request is None or not cached.is_file():
                            return dict(state,status='awaiting_provider_reconciliation')
                if needs_api and execute_request is None:return state
                if request is None and not needs_inputs:return state
                token=uuid.uuid4().hex
                db.execute("INSERT INTO coordinator_operations VALUES(?,?,?,'running',?) ON CONFLICT(batch_id) DO UPDATE SET token=excluded.token,expires_at=excluded.expires_at,outcome=excluded.outcome,context_key=excluded.context_key",(batch_id,token,self.store.clock()+operation_lease_seconds,context_key))
        try:
            inputs=None
            if needs_api:execute_request(request)
            if needs_inputs:inputs=generator_inputs(remaining[0])
            with self._lock():
                with self.store.transaction() as db:claim=db.execute('SELECT token FROM coordinator_operations WHERE batch_id=?',(batch_id,)).fetchone()
                require(claim and claim['token']==token,'stale coordinator operation')
                result=self._advance_locked(batch_id,execute_request=(lambda req:None) if request else None,generator_inputs=(lambda task:inputs) if needs_inputs else None)
                with self.store.transaction(write=True) as db:db.execute('DELETE FROM coordinator_operations WHERE batch_id=? AND token=?',(batch_id,token))
                return result
        except BaseException:
            with self.store.transaction(write=True) as db:
                if request is not None and not self._request_completed(request['request_id']):
                    db.execute("UPDATE coordinator_operations SET outcome='unknown' WHERE batch_id=? AND token=?",(batch_id,token))
                else:db.execute('DELETE FROM coordinator_operations WHERE batch_id=? AND token=?',(batch_id,token))
            raise

    def _advance_locked(self,batch_id,*,execute_request=None,generator_inputs=None):
        """execute_request invokes existing API driver and persists pipeline response.

        A crash replays the same request ID; provider outcome-unknown is handled
        by the existing driver's audit guard, never a synthetic model response.
        """
        state=self.status(batch_id)
        if state['status']=='preparing_request':
            with self.store.transaction() as db:snapshot=json.loads(db.execute('SELECT snapshot FROM coordinator_batches WHERE id=?',(batch_id,)).fetchone()[0])
            state.update(status='awaiting_model',requests=[self.pipeline.start(snapshot,batch_id)]);self._save(batch_id,state)
        if state['requests']:
            request=state['requests'][0]
            if (self.pipeline.root/(request['request_id']+'.failure.json')).exists():
                return self._consume_model_failure(batch_id,state,request)
        if state['requests'] and execute_request is None:return state
        if state['requests']:
            request=state['requests'][0];execute_request(request)
            if (self.pipeline.root/(request['request_id']+'.failure.json')).exists():
                return self._consume_model_failure(batch_id,state,request)
            # Trust only a response accepted/persisted by the existing pipeline.
            response=parse_json((self.pipeline.root/(request['request_id']+'.response.json')).read_bytes())
            raw=read_ref(response['raw_response_ref'],self.pipeline.root,json_value=False)
            result=self.pipeline.accept(request['request_id'],raw.decode('utf-8'),response['provider_receipt_ref'])
            if request['stage']=='review':
                self._bind_review(batch_id,request,result)
                state['review_request_id']=request['request_id'];state['approved_tasks']=result.get('approved_tasks',[])
            if request['stage']=='resolve':
                resolved=read_ref(result['result'],self.pipeline.root);tid=resolved['task_id']
                if resolved['status']=='resolved':
                    config=resolved['config']
                    try:self.store.record_layout(config)
                    except ExactDuplicateResolvedTask:
                        # Another batch may commit after this request snapshot.
                        # Preserve its accepted response; do not resend/compile.
                        reason='exact_duplicate_resolved_task'
                        with self.store.transaction(write=True) as db:
                            task=db.execute('SELECT state,reason,lease_token FROM tasks WHERE task_id=?',(tid,)).fetchone()
                            require(task and task['lease_token'] is None and (task['state']=='awaiting_model' or task['state']=='skipped' and task['reason']==reason),'duplicate resolution task state changed')
                            if task['state']!='skipped':
                                seq=self.store._event(db,'coordinator.resolution_skipped',dict(task_id=tid,reason=reason,result=result['result']))
                                db.execute("UPDATE tasks SET state='skipped',reason=?,updated_seq=? WHERE task_id=?",(reason,seq,tid))
                        state['resolved_tasks'].append(dict(task_id=tid,result=result['result'],status='skipped',reason_codes=[reason]))
                        result=dict(result,status='skipped')
                    else:
                        state['resolved_tasks'].append(dict(task_id=tid,result=result['result'],status='awaiting_compile'))
                        with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='reserved' WHERE task_id=? AND state='awaiting_model'",(tid,))
                else:
                    state['resolved_tasks'].append(dict(task_id=tid,result=result['result'],status='skipped'))
                    with self.store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='skipped',reason='generator_skipped' WHERE task_id=? AND state='awaiting_model'",(tid,))
            state['status']=result['status'];state['requests']=result['requests'];self._save(batch_id,state)
            return state
        done={t['task_id'] for t in state['resolved_tasks']}
        remaining=[t for t in state['approved_tasks'] if t['task_id'] not in done]
        if remaining and generator_inputs is not None:
            inputs=generator_inputs(remaining[0]);request=self.pipeline.resolve(state['review_request_id'],inputs,layout_history=self.store.layout_history())
            state.update(status='awaiting_model',requests=[request]);self._save(batch_id,state)
        elif remaining:
            state['status']='awaiting_generator_inputs';self._save(batch_id,state)
        return state

    def qualify(self,task_id,build_and_verify,runner_config):
        """Hook returns actual FrozenTask or explicit pending native/calibration status."""
        result=build_and_verify(task_id)
        if isinstance(result,FrozenTask):
            require(result.task_id==task_id,'native task mismatch')
            self.store.record_resolved(task_id,result.revalidate()['build']['task_fingerprint'])
            return dict(status='ready',delivery=self.queue.mark_ready(result,runner_config))
        require(isinstance(result,dict) and result.get('status') in ('awaiting_compile','awaiting_calibration','awaiting_verification','continue_sampling','skipped'),'native hook must return verified FrozenTask or explicit waiting result')
        if result['status']=='skipped':
            require(result.get('reason'),'native skip requires explicit reason')
            with self.store.transaction(write=True) as db:
                task=db.execute('SELECT * FROM tasks WHERE task_id=?',(task_id,)).fetchone()
                require(task and task['state'] in ('reserved','generating','verifying','interrupted','skipped') and task['lease_token'] is None,'release native worker lease before skip')
                if task['state']!='skipped':
                    seq=self.store._event(db,'coordinator.native_skipped',dict(task_id=task_id,reason=result['reason']))
                    db.execute("UPDATE tasks SET state='skipped',reason=?,updated_seq=? WHERE task_id=?",(result['reason'],seq,task_id))
        return result

    def tick(self,capacity_snapshot,*,snapshot=None,batch_id=None):
        deliveries=self.queue.take_ready(capacity_snapshot)
        if deliveries:return dict(status='awaiting_runner',deliveries=deliveries,requests=[])
        pending=self.queue.pending()
        if pending and (snapshot is None or batch_id is None):return dict(status='awaiting_runner',deliveries=pending,requests=[])
        if snapshot is None or batch_id is None:return dict(status='awaiting_snapshot',deliveries=[],requests=[])
        result=self.begin(snapshot,batch_id)
        return dict(result,deliveries=pending)
