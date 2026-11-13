"""Durable scope-calibration dependencies, never an admission authority.

Consumers must assemble genuine native calibration before publishing promotion
receipts. This ledger fences leases and wakes dependencies; it does not enable
assets, qualify tasks, create controls, or allocate simulation resources.
"""
import hashlib
import json
import math
import uuid
from pathlib import Path
from task_proposer.identity import canonical
from task_proposer.contracts import require
from task_proposer.artifacts import read_ref


class CalibrationRequestLedger:
    def __init__(self,store,artifact_root):
        self.store=store;self.root=Path(artifact_root).resolve()
        with store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS calibration_requests(request_id TEXT PRIMARY KEY,identity TEXT NOT NULL,input_refs TEXT NOT NULL,status TEXT NOT NULL,lease_token TEXT,lease_worker TEXT,lease_until REAL,attempt INTEGER NOT NULL,reason TEXT,promoted_refs TEXT,retryable INTEGER NOT NULL,created_seq INTEGER NOT NULL)')
            if 'not_before' not in {row['name'] for row in db.execute('PRAGMA table_info(calibration_requests)')}:
                db.execute('ALTER TABLE calibration_requests ADD COLUMN not_before REAL NOT NULL DEFAULT 0')
            db.execute('CREATE TABLE IF NOT EXISTS calibration_dependencies(request_id TEXT NOT NULL,dependency_key TEXT NOT NULL,payload TEXT NOT NULL,input_refs TEXT NOT NULL,acknowledged INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(request_id,dependency_key))')

    def _refs(self,value):
        if isinstance(value,dict):
            if set(value)=={'path','sha256'}:read_ref(value,self.root,json_value=False)
            else:
                for v in value.values():self._refs(v)
        elif isinstance(value,list):
            for v in value:self._refs(v)

    def _row(self,db,row):
        value=dict(row)
        for key in ('identity','input_refs','promoted_refs'):
            if value[key] is not None:value[key]=json.loads(value[key])
        value['scope_identity']=value.pop('identity')
        dependencies=db.execute('SELECT payload,input_refs FROM calibration_dependencies WHERE request_id=? ORDER BY dependency_key',(value['request_id'],)).fetchall()
        value['dependencies']=[json.loads(d['payload']) for d in dependencies]
        value['input_sets']=[json.loads(d['input_refs']) for d in dependencies]
        return value

    def enqueue(self,scope_identity,input_refs,dependencies):
        require(isinstance(scope_identity,dict) and scope_identity and isinstance(input_refs,dict) and input_refs,'explicit scope and versioned inputs required')
        require(dependencies and all(isinstance(d,dict) and d.get('task_id') for d in dependencies),'explicit task dependencies required')
        self._refs(scope_identity);self._refs(input_refs);self._refs(dependencies)
        identity=canonical(scope_identity);key=hashlib.sha256(identity.encode()).hexdigest()
        with self.store.transaction(write=True) as db:
            old=db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(key,)).fetchone()
            if old is None:
                seq=self.store._event(db,'calibration.enqueued',dict(request_id=key,scope_identity=scope_identity))
                db.execute('INSERT INTO calibration_requests(request_id,identity,input_refs,status,lease_token,lease_worker,lease_until,attempt,reason,promoted_refs,retryable,created_seq) VALUES(?,?,?,\'pending\',NULL,NULL,NULL,0,NULL,NULL,0,?)',(key,identity,canonical(input_refs),seq))
            else:require(old['identity']==identity,'calibration identity hash collision')
            for dependency in dependencies:
                encoded=canonical(dependency);depkey=hashlib.sha256(encoded.encode()).hexdigest()
                existing=db.execute('SELECT input_refs FROM calibration_dependencies WHERE request_id=? AND dependency_key=?',(key,depkey)).fetchone()
                if existing:require(existing['input_refs']==canonical(input_refs),'dependency inputs changed; use a new versioned dependency')
                else:db.execute('INSERT INTO calibration_dependencies VALUES(?,?,?,?,0)',(key,depkey,encoded,canonical(input_refs)))
            return self._row(db,db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(key,)).fetchone())

    def list_requests(self,*,statuses=None):
        if statuses is not None and not statuses:return []
        where='' if statuses is None else ' WHERE status IN ('+','.join('?' for _ in statuses)+')'
        with self.store.transaction() as db:return [self._row(db,row) for row in db.execute('SELECT * FROM calibration_requests'+where+' ORDER BY created_seq,request_id',tuple(statuses or ())).fetchall()]

    def requests(self):return self.list_requests()

    def claim(self,worker_id,*,lease_seconds=120,request_ids=None):
        require(worker_id and math.isfinite(lease_seconds) and lease_seconds>0,'valid calibration lease required')
        if request_ids is not None and not request_ids:return None
        now=self.store.clock();where="((status='pending' AND not_before<=?) OR (status='running' AND lease_until<=?))";args=[now,now]
        if request_ids is not None:where+=' AND request_id IN ('+','.join('?' for _ in request_ids)+')';args.extend(request_ids)
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT * FROM calibration_requests WHERE '+where+' ORDER BY created_seq,request_id LIMIT 1',args).fetchone()
            if row is None:return None
            token=uuid.uuid4().hex;key=row['request_id']
            db.execute("UPDATE calibration_requests SET status='running',lease_token=?,lease_worker=?,lease_until=?,attempt=attempt+1,not_before=0 WHERE request_id=?",(token,worker_id,now+lease_seconds,key))
            self.store._event(db,'calibration.claimed',dict(request_id=key,worker_id=worker_id,attempt=row['attempt']+1))
            return self._row(db,db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(key,)).fetchone())

    def _owned(self,db,key,token):
        row=db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(key,)).fetchone()
        require(row and row['status']=='running' and row['lease_token']==token and row['lease_until']>self.store.clock(),'stale calibration lease')
        return row

    def renew(self,request_id,lease_token,*,lease_seconds=120):
        require(math.isfinite(lease_seconds) and lease_seconds>0,'positive lease required')
        with self.store.transaction(write=True) as db:
            self._owned(db,request_id,lease_token);until=self.store.clock()+lease_seconds
            db.execute('UPDATE calibration_requests SET lease_until=? WHERE request_id=?',(until,request_id));return until

    heartbeat=renew

    def complete(self,request_id,lease_token,promoted_refs):
        require(set(('catalog_ref','annotations_ref','promotion_receipt_ref'))<=set(promoted_refs),'immutable promotion references required')
        self._refs(promoted_refs);receipt=read_ref(promoted_refs['promotion_receipt_ref'],self.root)
        require(receipt.get('schema_version')=='source_scoped_catalog_promotion_v1' and receipt.get('catalog')==promoted_refs['catalog_ref'] and receipt.get('annotations')==promoted_refs['annotations_ref'],'promotion receipt/version mismatch')
        encoded=canonical(promoted_refs)
        with self.store.transaction(write=True) as db:
            old=db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(request_id,)).fetchone()
            if old and old['status']=='complete':require(old['lease_token']==lease_token and old['promoted_refs']==encoded,'completed promotion is immutable')
            else:
                self._owned(db,request_id,lease_token)
                db.execute("UPDATE calibration_requests SET status='complete',promoted_refs=?,lease_until=NULL,reason=NULL WHERE request_id=?",(encoded,request_id))
                self.store._event(db,'calibration.completed',dict(request_id=request_id,promoted_refs=promoted_refs,qualified=False))
            return [json.loads(row['payload']) for row in db.execute('SELECT payload FROM calibration_dependencies WHERE request_id=? AND acknowledged=0 ORDER BY dependency_key',(request_id,))]

    def fail(self,request_id,lease_token,reason,*,evidence_ref=None,retryable=False):
        require(reason,'calibration failure reason required');self._refs(evidence_ref)
        with self.store.transaction(write=True) as db:
            self._owned(db,request_id,lease_token)
            db.execute("UPDATE calibration_requests SET status='failed',reason=?,retryable=?,lease_until=NULL WHERE request_id=?",(reason,int(retryable),request_id))
            self.store._event(db,'calibration.failed',dict(request_id=request_id,reason=reason,evidence_ref=evidence_ref,retryable=bool(retryable)))

    def defer(self,request_id,lease_token,reason,*,evidence_ref=None,retry_after_seconds=20):
        """Release a recoverable request without changing its inputs/checkpoint."""
        require(reason and math.isfinite(retry_after_seconds) and retry_after_seconds>0,'positive deferred retry delay and reason required')
        self._refs(evidence_ref)
        with self.store.transaction(write=True) as db:
            self._owned(db,request_id,lease_token)
            not_before=self.store.clock()+retry_after_seconds
            db.execute("UPDATE calibration_requests SET status='pending',reason=?,not_before=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE request_id=?",(reason,not_before,request_id))
            self.store._event(db,'calibration.deferred',dict(request_id=request_id,reason=reason,evidence_ref=evidence_ref,not_before=not_before))
            return self._row(db,db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(request_id,)).fetchone())

    def retry(self,request_id,input_refs):
        self._refs(input_refs)
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT * FROM calibration_requests WHERE request_id=?',(request_id,)).fetchone()
            require(row and row['status']=='failed' and row['retryable'] and canonical(input_refs)!=row['input_refs'],'retry requires changed inputs and explicitly retryable failure')
            db.execute("UPDATE calibration_requests SET status='pending',input_refs=?,lease_token=NULL,lease_worker=NULL,reason=NULL WHERE request_id=?",(canonical(input_refs),request_id))
            self.store._event(db,'calibration.retry',dict(request_id=request_id,input_refs=input_refs))

    def pending_wakes(self):
        with self.store.transaction() as db:return [dict(request_id=row['request_id'],dependency=json.loads(row['payload']),promoted_refs=json.loads(row['promoted_refs'])) for row in db.execute("SELECT r.request_id,d.payload,r.promoted_refs FROM calibration_requests r JOIN calibration_dependencies d USING(request_id) WHERE r.status='complete' AND d.acknowledged=0 ORDER BY r.created_seq,d.dependency_key")]

    def ack_wake(self,request_id,dependency):
        key=hashlib.sha256(canonical(dependency).encode()).hexdigest()
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT status FROM calibration_requests WHERE request_id=?',(request_id,)).fetchone();require(row and row['status']=='complete','only completed calibration wakes dependencies')
            updated=db.execute('UPDATE calibration_dependencies SET acknowledged=1 WHERE request_id=? AND dependency_key=?',(request_id,key));require(updated.rowcount==1,'unknown calibration dependency')
