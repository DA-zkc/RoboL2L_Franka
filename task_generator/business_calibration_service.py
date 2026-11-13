"""Durable on-demand calibration using the same three outer scene leases.

This service changes no native thresholds or original AC/Player/V behavior.
Waiting tasks retain their approved configuration and only wake after measured
promotion; calibration-only builds never become production deliveries.
"""
import json
import threading
from pathlib import Path
from task_proposer.artifacts import read_ref, seal
from task_proposer.contracts import require
from .calibration_ledger import CalibrationRequestLedger


class BusinessCalibrationService:
    def __init__(self, runtime):
        self.runtime=runtime;self.root=runtime.root;self.store=runtime.store
        self.ledger=CalibrationRequestLedger(self.store,self.root)

    def promoted_catalog(self,catalog_ref,annotations_ref):
        """Reassemble completed evidence into a new immutable retrieval version."""
        from .promotion import promote_calibrated_catalog
        policies=[]
        for request in self.ledger.list_requests(statuses=('complete',)):
            binding=request['promoted_refs'];receipt=read_ref(binding['promotion_receipt_ref'],self.root)
            result=promote_calibrated_catalog(catalog_ref,annotations_ref,receipt['profile'],receipt['calibration'],receipt['runtime'],self.root,self.root/'business-catalog-versions'/request['request_id'])
            catalog_ref=result['catalog_ref'];annotations_ref=result['annotations_ref']
            policies.extend(binding['policy_refs'])
        return catalog_ref,annotations_ref,policies

    def enqueue(self,config,prepared_ref=None):
        config_ref=seal(self.root/'business-calibration-inputs',config)
        spec=self.runtime.spec
        catalog_ref=seal(self.root/'business-calibration-inputs',self.runtime.catalog)
        annotations_ref=seal(self.root/'business-calibration-inputs',self.runtime.annotations)
        rows=spec['workers'];require(rows,'native workers required for calibration')
        lock=read_ref(rows[0]['compile_runtime_ref'],self.root)
        identity={key:lock[key] for key in ('python_sha256','code_manifest','sdk_lock','helper_script','child_script')}
        scope=dict(config_ref=config_ref,catalog_ref=catalog_ref,native_identity=identity,protocol_ref=spec['protocol_ref'])
        if prepared_ref:
            prepared=read_ref(prepared_ref,self.root)
            scope['actual_profile']=read_ref(prepared['profile'],self.root)
            scope['actual_source_scope']=read_ref(prepared['source_derivation'],self.root)['source_scope']
        inputs=dict(config_ref=config_ref,catalog_ref=catalog_ref,annotations_ref=annotations_ref,prepared_ref=prepared_ref)
        dependency=dict(task_id=config['definition']['task_id'],config_ref=config_ref)
        return self.ledger.enqueue(scope_identity=scope,input_refs=inputs,dependencies=[dependency])

    def task_binding(self,task_id):
        with self.store.transaction() as db:
            row=db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(task_id,)).fetchone()
        if row is None:return None
        ref=json.loads(row[0]).get('calibration_binding')
        return read_ref(ref,self.root) if ref else None

    def _reconcile_failed(self):
        """Close a crash between measured ledger failure and task skip."""
        with self.store.transaction(write=True) as db:
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_jobs'").fetchone()
            if not exists:return
            rows=db.execute("SELECT r.request_id,d.payload AS dependency FROM calibration_requests r JOIN calibration_dependencies d USING(request_id) WHERE r.status='failed'").fetchall()
            for row in rows:
                tid=json.loads(row['dependency'])['task_id']
                task=db.execute('SELECT t.state,t.lease_token,t.lease_until,j.payload FROM tasks t JOIN worker_jobs j USING(task_id) WHERE t.task_id=?',(tid,)).fetchone()
                if not task or task['state'] not in ('reserved','generating','verifying','interrupted'):continue
                if task['lease_token'] is not None and (task['lease_until'] is None or task['lease_until']>self.store.clock()):continue
                job=json.loads(task['payload'])
                if job['status']!='awaiting_calibration':continue
                event=db.execute("SELECT payload FROM events WHERE kind='calibration.failed' AND json_extract(payload,'$.request_id')=? ORDER BY seq DESC LIMIT 1",(row['request_id'],)).fetchone()
                if not event:continue
                failure=json.loads(event['payload']);evidence=failure.get('evidence_ref')
                if not evidence:continue
                read_ref(evidence,self.root)
                reason='scope_calibration_unresolved'
                job.update(status='skipped',reason=reason,failure_evidence=evidence)
                seq=self.store._event(db,'business.calibration_failure_reconciled',dict(task_id=tid,request_id=row['request_id'],evidence_ref=evidence,product_unsupported=False))
                db.execute('UPDATE worker_jobs SET payload=? WHERE task_id=?',(json.dumps(job,sort_keys=True),tid))
                db.execute("UPDATE tasks SET state='skipped',reason=?,updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?",(reason,seq,tid))

    def _wake(self,worker):
        self._reconcile_failed()
        for wake in self.ledger.pending_wakes():
            dependency=wake['dependency'];tid=dependency['task_id']
            with self.store.transaction() as db:
                owner=db.execute('SELECT lease_token,lease_until FROM tasks WHERE task_id=?',(tid,)).fetchone()
            if owner and owner['lease_token'] is not None and owner['lease_until']>self.store.clock():continue
            binding=wake['promoted_refs']
            # Promotion validates the actual calibration again. No ledger state
            # or enabled flag is sufficient to authorize a production build.
            from .promotion import promote_calibrated_catalog
            receipt=read_ref(binding['promotion_receipt_ref'],self.root)
            verified=promote_calibrated_catalog(receipt['source_catalog'],receipt['source_annotations'],receipt['profile'],receipt['calibration'],receipt['runtime'],self.root,self.root/'business-promotion-rechecks'/wake['request_id'],config_refs=receipt['covered_configurations'])
            catalog=read_ref(binding['catalog_ref'],self.root)
            from .config import resolve_bindings
            resolve_bindings(read_ref(dependency['config_ref'],self.root),catalog,mode='production')
            require(read_ref(verified['catalog_ref'],self.root)==catalog,'business promotion catalog changed')
            ref=seal(self.root/'business-calibrated-bindings',binding)
            worker.resume_after_calibration(tid,ref)
            self.ledger.ack_wake(wake['request_id'],dependency)

    def consume_once(self,worker_id,worker,row):
        """One calibration graph occupies one shared lease and one native scene."""
        self._wake(worker)
        requests=self.ledger.list_requests()
        now=self.store.clock()
        eligible={}
        for request in requests:
            if request['status'] not in ('pending','running'):continue
            if request.get('lease_until') and request['lease_until']>now:continue
            if request.get('not_before',0)>now:continue
            for dep in request['dependencies']:
                with self.store.transaction() as db:
                    found=db.execute('SELECT payload FROM worker_jobs WHERE task_id=?',(dep['task_id'],)).fetchone()
                if found and json.loads(found[0])['status']=='awaiting_calibration':
                    eligible.setdefault(dep['task_id'],[]).append(request['request_id'])
        lease=self.store.take_worker(worker_id,eligible_task_ids=sorted(eligible))
        if lease is None:return dict(status='idle')
        request=None;stop=threading.Event();errors=[]
        try:
            request=self.ledger.claim(worker_id,request_ids=eligible[lease['task_id']])
            if request is None:return dict(status='idle')
            token=request['lease_token'];rid=request['request_id']
            def renew():
                nonlocal lease
                lease=self.store.renew_worker(lease)
                self.ledger.heartbeat(rid,token)
            def heartbeat():
                if errors:raise errors[0]
            def maintain():
                while not stop.wait(20):
                    try:renew()
                    except BaseException as error:errors.append(error);return
            renew();thread=threading.Thread(target=maintain,daemon=True);thread.start()
            try:
                from .business_calibration import run_business_calibration
                spec=self.runtime.spec;options=spec['on_demand_calibration'];inputs=request['input_refs']
                base=read_ref(row['compile_runtime_ref'],self.root)
                lock=seal(self.root/'business-calibration-runtimes',dict(base,mode='calibration',catalog=inputs['catalog_ref']))
                from .calibration_handoff import calibration_used_seeds
                excluded=set(options.get('excluded_seeds',[]));seen=set()
                for policy_ref in getattr(self.runtime,'calibrated_policy_refs',[]):
                    policy=read_ref(policy_ref,self.root);excluded.update(policy.get('excluded_seeds',[]))
                    if policy['calibration']['sha256'] not in seen:
                        excluded.update(calibration_used_seeds(read_ref(policy['calibration'],self.root),self.root));seen.add(policy['calibration']['sha256'])
                result=run_business_calibration(config_ref=inputs['config_ref'],catalog_ref=inputs['catalog_ref'],annotations_ref=inputs['annotations_ref'],compile_runtime_ref=lock,protocol_ref=spec['protocol_ref'],registration_closure=options['registration_closure'],evaluation_campaign=options['evaluation_campaign'],selection_rng_seed=options['selection_rng_seed'],excluded_seeds=sorted(excluded),artifact_root=self.root,output=self.root/'business-calibration-runs'/rid,store=self.store,heartbeat=heartbeat)
                heartbeat();evidence=seal(self.root/'business-calibration-results',result)
                terminal=result['status'] in ('fail','unavailable')
                if result['status']=='pending' and result.get('report_ref'):
                    actual=read_ref(result['report_ref'],self.root)
                    # A completed global measurement that did not pass is a
                    # generation failure. A missing/interrupted producer can
                    # resume its exact persisted graph after a short cooldown.
                    terminal=any(':calibration_global' in item.get('case_id','') and item.get('environment_status') in ('fail','unknown') for item in actual['results'])
                if result['status']=='pass':self.ledger.complete(rid,token,result['promoted_refs'])
                elif terminal:
                    from .worker import NativeSkip
                    self.ledger.fail(rid,token,reason=result.get('reason','actual_calibration_'+result['status']),evidence_ref=evidence,retryable=True)
                    worker._defer(NativeSkip('scope_calibration_unresolved',evidence),lease,'verifying')
                else:self.ledger.defer(rid,token,reason=result.get('reason','calibration_producer_pending'),evidence_ref=evidence)
                return dict(status='calibration_'+result['status'],request_id=rid,evidence_ref=evidence,product_unsupported=False)
            finally:stop.set();thread.join()
        except BaseException as error:
            if request:
                evidence=seal(self.root/'business-calibration-errors',dict(error_type=type(error).__name__,reason=str(error),qualified=False))
                try:
                    if isinstance(error,(ValueError,KeyError,TypeError)):
                        from .worker import NativeSkip
                        self.ledger.fail(request['request_id'],request['lease_token'],reason='calibration_input_or_evidence_invalid',evidence_ref=evidence,retryable=True)
                        worker._defer(NativeSkip('scope_calibration_invalid',evidence),lease,'verifying')
                    else:self.ledger.defer(request['request_id'],request['lease_token'],reason='calibration_execution_interrupted',evidence_ref=evidence)
                except ValueError:pass # A successor owns an expired lease.
            raise
        finally:
            # Calibration completion does not mark the task generated/qualified.
            stop.set()
            with self.store.transaction(write=True) as db:
                current=db.execute('SELECT lease_token FROM tasks WHERE task_id=?',(lease['task_id'],)).fetchone()
                if current and current[0]==lease['token']:
                    seq=self.store._event(db,'business.calibration_worker_yielded',dict(task_id=lease['task_id']))
                    db.execute('UPDATE tasks SET updated_seq=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?',(seq,lease['task_id']))
            self._wake(worker)
