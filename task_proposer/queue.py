"""Verified ready queue around the outer store, without an inner-loop driver."""
import json
import math
import sqlite3
from pathlib import Path
from .artifacts import read_ref,seal
from .contracts import require
from .identity import canonical
from task_generator.freeze import FrozenTask
from task_generator.delivery import DeliveryEnvelope,prepare_delivery


class DeliveryQueue:
    def __init__(self,store):self.store=store

    def mark_ready(self,frozen,runner_config):
        require(isinstance(frozen,FrozenTask),'verified FrozenTask required')
        delivery=prepare_delivery(frozen,runner_config);facts=frozen.revalidate()
        record=dict(artifact_root=str(frozen.artifact_root),frozen_task=frozen.index_ref,document=delivery.document,runner_ref=delivery.runner_ref)
        with self.store.transaction(write=True) as db:
            task=db.execute('SELECT * FROM tasks WHERE task_id=?',(facts['task_id'],)).fetchone()
            require(task and task['family']==facts['config']['definition']['family'],'queue task/family mismatch')
            require(task['lease_token'] is None,'release verification worker before marking ready')
            require(task['resolved_fingerprint'] in (None,facts['build']['task_fingerprint']),'queue resolved identity mismatch')
            old=db.execute('SELECT payload FROM deliveries WHERE id=?',(delivery.document['delivery_id'],)).fetchone()
            if old:
                require(json.loads(old[0])['bundle']==record,'delivery identity changed');return delivery
            require(task['state']=='verifying','only verified tasks can become ready')
            require(db.execute("SELECT count(*) FROM tasks WHERE state NOT IN ('skipped','delivered')").fetchone()[0]<=self.store.unhanded_limit,'outer queue capacity exceeded')
            try:db.execute('UPDATE tasks SET resolved_fingerprint=? WHERE task_id=?',(facts['build']['task_fingerprint'],facts['task_id']))
            except sqlite3.IntegrityError:raise ValueError('exact duplicate resolved task') from None
            payload=dict(bundle=record,handoff=None,runner_ack=None)
            db.execute('INSERT INTO deliveries VALUES(?,?)',(delivery.document['delivery_id'],canonical(payload)))
            seq=self.store._event(db,'task.ready',dict(task_id=facts['task_id'],frozen_task=frozen.index_ref))
            db.execute("UPDATE tasks SET state='ready',updated_seq=? WHERE task_id=?",(seq,facts['task_id']))
        return delivery

    @staticmethod
    def _envelope(record):
        envelope=DeliveryEnvelope(FrozenTask(Path(record['artifact_root']),record['frozen_task']),record['document'],record['runner_ref'])
        envelope.revalidate();return envelope

    def take_ready(self,capacity_snapshot):
        require(type(capacity_snapshot.get('available_slots')) is int and capacity_snapshot['available_slots']>=0,'runner slots must be nonnegative integer')
        expiry=capacity_snapshot.get('expires_at')
        require(type(expiry) in (int,float) and math.isfinite(expiry),'capacity expiry required')
        require(isinstance(capacity_snapshot.get('snapshot_id'),str) and capacity_snapshot['snapshot_id'],'capacity snapshot identity required')
        if expiry<=self.store.clock():return []
        raw=canonical(capacity_snapshot)
        with self.store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS runner_capacity_snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL,used INTEGER NOT NULL)')
            previous=db.execute('SELECT payload,used FROM runner_capacity_snapshots WHERE id=?',(capacity_snapshot['snapshot_id'],)).fetchone()
            if previous:require(previous['payload']==raw,'capacity snapshot contents changed')
            else:db.execute('INSERT INTO runner_capacity_snapshots VALUES(?,?,0)',(capacity_snapshot['snapshot_id'],raw))
            used=previous['used'] if previous else 0
            outstanding=db.execute("SELECT count(*) FROM tasks WHERE state='delivering'").fetchone()[0]
            slots=max(0,capacity_snapshot['available_slots']-max(outstanding,used))
            rows=db.execute("SELECT d.id,d.payload,t.task_id FROM deliveries d JOIN tasks t ON json_extract(d.payload,'$.bundle.document.task_id')=t.task_id WHERE t.state='ready' ORDER BY t.priority,t.layout_priority,t.updated_seq,t.task_id LIMIT ?",(slots,)).fetchall()
        # Hash walks and native provenance checks must never hold the global writer.
        envelopes=[]
        for row in rows:
            envelope=self._envelope(json.loads(row['payload'])['bundle'])
            with self.store.transaction(write=True) as db:
                current=db.execute('SELECT payload,used FROM runner_capacity_snapshots WHERE id=?',(capacity_snapshot['snapshot_id'],)).fetchone()
                require(current and current['payload']==raw,'capacity snapshot contents changed')
                outstanding=db.execute("SELECT count(*) FROM tasks WHERE state='delivering'").fetchone()[0]
                slots=max(0,capacity_snapshot['available_slots']-max(outstanding,current['used']))
                if not slots or capacity_snapshot['expires_at']<=self.store.clock():break
                latest=db.execute('SELECT payload FROM deliveries WHERE id=?',(row['id'],)).fetchone()
                require(latest and json.loads(latest['payload'])['bundle']==json.loads(row['payload'])['bundle'],'delivery identity changed during verification')
                task=db.execute('SELECT state FROM tasks WHERE task_id=?',(row['task_id'],)).fetchone()
                if not task or task['state']!='ready':continue
                seq=self.store._event(db,'delivery.taken',dict(delivery_id=row['id'],capacity_snapshot=capacity_snapshot))
                db.execute("UPDATE tasks SET state='delivering',updated_seq=? WHERE task_id=?",(seq,row['task_id']))
                envelopes.append(envelope)
                db.execute('UPDATE runner_capacity_snapshots SET used=used+1 WHERE id=?',(capacity_snapshot['snapshot_id'],))
        return envelopes

    def pending(self):
        with self.store.transaction() as db:
            records=[json.loads(r[0]) for r in db.execute("SELECT d.payload FROM deliveries d JOIN tasks t ON json_extract(d.payload,'$.bundle.document.task_id')=t.task_id WHERE t.state='delivering' ORDER BY t.priority,t.layout_priority,t.updated_seq,t.task_id")]
        return [self._envelope(r['bundle']) for r in records]

    def _verified_delivery(self,delivery_id):
        with self.store.transaction() as db:
            row=db.execute('SELECT payload FROM deliveries WHERE id=?',(delivery_id,)).fetchone()
            require(row,'unknown delivery');payload=json.loads(row[0])
        return payload,self._envelope(payload['bundle'])

    def record_handoff(self,delivery_id,result):
        require(result.get('status')=='awaiting_runner' and result.get('delivery_id')==delivery_id,'original handoff required')
        verified,envelope=self._verified_delivery(delivery_id)
        receipt=read_ref(result['receipt'],envelope.frozen.artifact_root)
        require(receipt['delivery_id']==delivery_id and receipt['branch_id']==envelope.document['branch_id'] and receipt['frozen_task']==envelope.frozen.index_ref,'handoff receipt identity mismatch')
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT payload FROM deliveries WHERE id=?',(delivery_id,)).fetchone();require(row,'unknown delivery')
            payload=json.loads(row[0]);require(payload['bundle']==verified['bundle'],'delivery identity changed during verification')
            require(payload['handoff'] in (None,result),'handoff receipt changed')
            payload['handoff']=result;db.execute('UPDATE deliveries SET payload=? WHERE id=?',(canonical(payload),delivery_id))
            self.store._event(db,'delivery.awaiting_runner',result)

    def ack_started(self,delivery_id,branch_id,receipt):
        verified,envelope=self._verified_delivery(delivery_id)
        ack=read_ref(receipt,envelope.frozen.artifact_root)
        with self.store.transaction(write=True) as db:
            row=db.execute('SELECT payload FROM deliveries WHERE id=?',(delivery_id,)).fetchone();require(row,'unknown delivery')
            payload=json.loads(row[0]);require(payload['bundle']==verified['bundle'],'delivery identity changed during verification')
            require(branch_id==envelope.document['branch_id'] and payload['handoff'],'original handoff not recorded')
            require(ack.get('schema_version')=='runner_started_v1' and ack.get('status')=='started' and ack.get('delivery_id')==delivery_id and ack.get('branch_id')==branch_id and ack.get('runner_id') and ack.get('started_at') and ack.get('handoff_receipt')==payload['handoff']['receipt'],'actual runner acknowledgement required')
            if payload['runner_ack']:
                require(payload['runner_ack']==receipt,'runner acknowledgement changed');return
            task=db.execute('SELECT state FROM tasks WHERE task_id=?',(envelope.document['task_id'],)).fetchone()
            require(task and task['state']=='delivering','task not delivering')
            payload['runner_ack']=receipt;db.execute('UPDATE deliveries SET payload=? WHERE id=?',(canonical(payload),delivery_id))
            seq=self.store._event(db,'delivery.started',dict(delivery_id=delivery_id,branch_id=branch_id,receipt=receipt))
            db.execute("UPDATE tasks SET state='delivered',updated_seq=? WHERE task_id=?",(seq,envelope.document['task_id']))
