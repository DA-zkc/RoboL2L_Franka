"""Transactional outer reservations and resumable simulation worker leases.

No operation here starts or cancels an inner learning loop. In particular there
is no arbitrary metadata transition to ready: that requires the frozen-delivery
validator and handoff layer, outside this worker queue.
"""
from contextlib import contextmanager, closing
import json
import math
from pathlib import Path
import sqlite3
import time
import uuid
from .contracts import FAMILIES, require
from .identity import canonical

class ExactDuplicateResolvedTask(ValueError):
    """A different task already owns this exact resolved configuration."""


ACTIVE="state NOT IN ('skipped','delivered')"


class OuterStore:
    def __init__(self,path,*,clock=time.time,unhanded_limit=None):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.clock=clock
        with closing(self._connect()) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,payload TEXT NOT NULL,result TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks(
                    task_id TEXT PRIMARY KEY,batch_id TEXT NOT NULL,family TEXT NOT NULL,purpose TEXT NOT NULL,gap_id TEXT NOT NULL,
                    semantic_fingerprint TEXT NOT NULL,resolved_fingerprint TEXT UNIQUE,
                    state TEXT NOT NULL,proposal_seq INTEGER NOT NULL,updated_seq INTEGER NOT NULL,priority INTEGER NOT NULL DEFAULT 0,
                    lease_token TEXT,lease_worker TEXT,lease_until REAL,reason TEXT);
                CREATE INDEX IF NOT EXISTS proposal_identity ON tasks(semantic_fingerprint);
                CREATE TABLE IF NOT EXISTS gaps(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback_snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL,seq INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS seed_checks(task_id TEXT,seed INTEGER,payload TEXT NOT NULL,PRIMARY KEY(task_id,seed));
                CREATE TABLE IF NOT EXISTS artifacts(sha256 TEXT PRIMARY KEY,payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS admission_links(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
            ''')
            if 'layout_priority' not in {row[1] for row in db.execute('PRAGMA table_info(tasks)')}:
                db.execute('ALTER TABLE tasks ADD COLUMN layout_priority INTEGER NOT NULL DEFAULT 0')
            db.execute('CREATE TABLE IF NOT EXISTS resolved_layouts(task_id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, config TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS outer_settings(name TEXT PRIMARY KEY,value TEXT NOT NULL)')
            saved=db.execute("SELECT value FROM outer_settings WHERE name='unhanded_limit'").fetchone()
            limit=int(saved[0]) if saved else (6 if unhanded_limit is None else unhanded_limit)
            require(type(limit) is int and limit in (6,12),'supported unhanded capacity must be 6 or 12')
            require(unhanded_limit is None or type(unhanded_limit) is int and unhanded_limit==limit,'persisted outer capacity changed')
            if not saved:
                require(limit==6 or db.execute('SELECT count(*) FROM tasks').fetchone()[0]==0,'cannot change legacy active queue capacity')
                db.execute("INSERT OR IGNORE INTO outer_settings VALUES('unhanded_limit',?)",(str(limit),))
            self.unhanded_limit=int(db.execute("SELECT value FROM outer_settings WHERE name='unhanded_limit'").fetchone()[0])
            require(self.unhanded_limit==limit,'concurrent outer capacity configuration changed')

    def _connect(self):
        db=sqlite3.connect(self.path,timeout=30,isolation_level=None)
        db.row_factory=sqlite3.Row
        return db

    @contextmanager
    def transaction(self,*,write=False):
        db=self._connect()
        try:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()

    @staticmethod
    def _event(db,kind,payload):
        return db.execute('INSERT INTO events(kind,payload) VALUES(?,?)',(kind,canonical(payload))).lastrowid

    def reserve_batch(self,batch_id,entries):
        require(len(entries)==3 and len({e['family'] for e in entries})==3,'three different families required')
        require(len({e['task_id'] for e in entries})==3 and all(e['family'] in FAMILIES for e in entries),'invalid task identities')
        raw=canonical(entries)
        with self.transaction(write=True) as db:
            old=db.execute('SELECT payload,result FROM batches WHERE id=?',(batch_id,)).fetchone()
            if old:
                require(old['payload']==raw,'batch already has different payload');return json.loads(old['result'])
            count=db.execute(f'SELECT count(*) FROM tasks WHERE {ACTIVE}').fetchone()[0]
            if count+3>self.unhanded_limit:return dict(status='waiting_for_capacity',task_ids=[])
            seq=self._event(db,'batch.reserved',dict(batch_id=batch_id,task_ids=[e['task_id'] for e in entries]))
            for e in entries:
                require(e['purpose'] in ('coverage','success','efficiency_transfer'),'unknown purpose')
                db.execute('''INSERT INTO tasks(task_id,batch_id,family,purpose,gap_id,semantic_fingerprint,state,proposal_seq,updated_seq)
                              VALUES(?,?,?,?,?,?,'reserved',?,?)''',
                           (e['task_id'],batch_id,e['family'],e['purpose'],e['gap_id'],e['semantic_fingerprint'],seq,seq))
                row=db.execute('SELECT payload FROM gaps WHERE id=?',(e['gap_id'],)).fetchone()
                if row:
                    gap=json.loads(row['payload']);gap['last_response_seq']=seq
                    if gap['state']!='resolved':gap['state']='responded'
                    db.execute('UPDATE gaps SET payload=? WHERE id=?',(canonical(gap),e['gap_id']))
            result=dict(status='reserved',task_ids=[e['task_id'] for e in entries])
            db.execute('INSERT INTO batches VALUES(?,?,?)',(batch_id,raw,canonical(result)))
            return result

    def take_worker(self,worker,*,lease_seconds=120,eligible_task_ids=None):
        require(type(lease_seconds) in (int,float) and math.isfinite(lease_seconds) and lease_seconds>0
                and isinstance(worker,str) and worker,'positive finite lease and worker identity required')
        eligible=None if eligible_task_ids is None else tuple(eligible_task_ids)
        require(eligible is None or all(isinstance(t,str) and t for t in eligible),'invalid eligible task IDs')
        if eligible==():return None
        eligibility='' if eligible is None else ' AND task_id IN ('+','.join('?' for _ in eligible)+')'
        now=self.clock()
        with self.transaction(write=True) as db:
            active=db.execute('SELECT count(*) FROM tasks WHERE lease_token IS NOT NULL AND lease_until>?',(now,)).fetchone()[0]
            require(not db.execute('SELECT 1 FROM tasks WHERE lease_worker=? AND lease_until>?',(worker,now)).fetchone(),'worker already holds an active lease')
            if active>=3:return None
            row=db.execute(f'''SELECT * FROM tasks WHERE state IN ('reserved','generating','verifying','interrupted')
                              AND (lease_token IS NULL OR lease_until<=?) {eligibility}
                              ORDER BY CASE WHEN lease_token IS NOT NULL THEN 0 ELSE 1 END,priority,layout_priority,updated_seq,task_id LIMIT 1''',(now,*(eligible or ()))).fetchone()
            if row is None:return None
            token=uuid.uuid4().hex;state='generating' if row['state'] in ('reserved','generating') else 'verifying'
            seq=self._event(db,'worker.leased',dict(task_id=row['task_id'],worker=worker,token=token))
            db.execute('UPDATE tasks SET state=?,updated_seq=?,lease_token=?,lease_worker=?,lease_until=? WHERE task_id=?',
                       (state,seq,token,worker,now+lease_seconds,row['task_id']))
            return dict(task_id=row['task_id'],state=state,token=token,worker=worker,expires_at=now+lease_seconds)

    def renew_worker(self,lease,*,lease_seconds=120):
        require(type(lease_seconds) in (int,float) and math.isfinite(lease_seconds) and lease_seconds>0,'positive finite lease required')
        now=self.clock()
        with self.transaction(write=True) as db:
            row=db.execute('SELECT * FROM tasks WHERE task_id=?',(lease['task_id'],)).fetchone()
            require(row and row['lease_token']==lease['token'] and row['lease_until']>now,'stale worker lease')
            db.execute('UPDATE tasks SET lease_until=? WHERE task_id=?',(now+lease_seconds,lease['task_id']))
            self._event(db,'worker.renewed',dict(task_id=lease['task_id'],token=lease['token']))
            return dict(lease,expires_at=now+lease_seconds)

    def finish_worker(self,lease,result,*,reason=None):
        require(result in ('generated','continue','skip'),'unknown worker result')
        require(result!='skip' or reason,'skip requires reason')
        with self.transaction(write=True) as db:
            row=db.execute('SELECT * FROM tasks WHERE task_id=?',(lease['task_id'],)).fetchone()
            require(row and row['lease_token']==lease['token'] and row['lease_until']>self.clock(),'stale worker lease')
            require(result!='generated' or row['state']=='generating','generated from wrong worker stage')
            require(result!='continue' or row['state']=='verifying','seed continuation requires verification stage')
            state='skipped' if result=='skip' else 'verifying'
            seq=self._event(db,'worker.'+result,dict(task_id=row['task_id'],reason=reason))
            db.execute('UPDATE tasks SET state=?,updated_seq=?,reason=?,lease_token=NULL,lease_worker=NULL,lease_until=NULL WHERE task_id=?',
                       (state,seq,reason,row['task_id']))

    def record_resolved(self,task_id,fingerprint):
        require(len(fingerprint)==64 and all(c in '0123456789abcdef' for c in fingerprint),'invalid resolved fingerprint')
        with self.transaction(write=True) as db:
            row=db.execute('SELECT resolved_fingerprint FROM tasks WHERE task_id=?',(task_id,)).fetchone()
            require(row,'unknown task');require(row[0] is None or row[0]==fingerprint,'resolved identity changed')
            try:db.execute('UPDATE tasks SET resolved_fingerprint=? WHERE task_id=?',(fingerprint,task_id))
            except sqlite3.IntegrityError:raise ValueError('exact duplicate resolved task') from None

    def record_layout(self,config):
        """Journal a validated resolution atomically, before unlocking native work."""
        from .identity import task_identity
        from .layout import layout_priorities
        task_id=config['definition']['task_id'];raw=canonical(config)
        fingerprint=task_identity(config['definition'],config)['resolved_fingerprint']
        with self.transaction(write=True) as db:
            task=db.execute('SELECT * FROM tasks WHERE task_id=?',(task_id,)).fetchone()
            require(task,'unknown layout task')
            require(all(task[k]==config['definition'][k] for k in ('family','purpose','gap_id')),'layout changed binding slot')
            old=db.execute('SELECT config FROM resolved_layouts WHERE task_id=?',(task_id,)).fetchone()
            require(old is None or old[0]==raw,'resolved layout changed')
            if old is None:
                try:db.execute('INSERT INTO resolved_layouts VALUES(?,?,?)',(task_id,fingerprint,raw))
                except sqlite3.IntegrityError:
                    if db.execute('SELECT 1 FROM resolved_layouts WHERE fingerprint=? AND task_id<>?',(fingerprint,task_id)).fetchone():
                        raise ExactDuplicateResolvedTask('exact duplicate resolved task') from None
                    raise
                self._event(db,'layout.recorded',dict(task_id=task_id,resolved_fingerprint=fingerprint))
            records={r['task_id']:json.loads(r['config']) for r in db.execute('SELECT * FROM resolved_layouts')}
            tasks={r['task_id']:dict(r) for r in db.execute('SELECT * FROM tasks')}
            for tid,rank in layout_priorities(records,tasks).items():
                db.execute('UPDATE tasks SET layout_priority=? WHERE task_id=?',(rank,tid))

    def layout_history(self):
        with self.transaction() as db:
            return [dict(task_id=r['task_id'],config=json.loads(r['config'])) for r in db.execute('SELECT * FROM resolved_layouts ORDER BY task_id')]

    def record_evidence(self,fact):
        """Caller supplies a verified summary; stable IDs bind immutable contents."""
        require('seq' not in fact,'ingestion owns the evidence sequence')
        raw=canonical(fact)
        with self.transaction(write=True) as db:
            old=db.execute('SELECT payload,seq FROM feedback_snapshots WHERE id=?',(fact['id'],)).fetchone()
            if old:
                require(old['payload']==raw,'evidence ID contents changed');return dict(fact,seq=old['seq'])
            seq=self._event(db,'evidence.observed',fact)
            db.execute('INSERT INTO feedback_snapshots VALUES(?,?,?)',(fact['id'],raw,seq))
            return dict(fact,seq=seq)

    def save_gaps(self,gaps,*,expected_seq=None):
        with self.transaction(write=True) as db:
            if expected_seq is not None:
                require(db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0]==expected_seq,'stale outer snapshot; retry reduction')
            for value in gaps:
                gap=dict(value)
                old=db.execute('SELECT payload FROM gaps WHERE id=?',(gap['gap_id'],)).fetchone()
                if old:
                    previous=json.loads(old[0])
                    responses=[x for x in (previous['last_response_seq'],gap['last_response_seq']) if x is not None]
                    gap['last_response_seq']=max(responses) if responses else None
                    if previous.get('last_evidence_seq',0)>gap.get('last_evidence_seq',0):
                        gap=dict(previous,last_response_seq=gap['last_response_seq'])
                    elif previous['state']=='resolved' and previous.get('last_evidence_seq',0)==gap.get('last_evidence_seq',0):
                        gap=dict(previous,last_response_seq=gap['last_response_seq'])
                    if gap['state']=='open' and gap['last_response_seq'] is not None and gap.get('last_evidence_seq',0)<=gap['last_response_seq']:
                        gap['state']='responded'
                if old and canonical(gap)==old[0]:continue
                self._event(db,'gap.updated',gap)
                db.execute('INSERT INTO gaps VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(gap['gap_id'],canonical(gap)))

    def reprioritize(self,priorities):
        with self.transaction(write=True) as db:
            for task_id,priority in priorities.items():
                require(type(priority) is int and priority>=0,'nonnegative priority required')
                db.execute(f'UPDATE tasks SET priority=? WHERE task_id=? AND {ACTIVE}',(priority,task_id))

    def snapshot(self):
        with self.transaction() as db:
            return dict(snapshot_seq=db.execute('SELECT coalesce(max(seq),0) FROM events').fetchone()[0],
                tasks=[dict(r) for r in db.execute('SELECT * FROM tasks ORDER BY proposal_seq,task_id')],
                gaps=[json.loads(r[0]) for r in db.execute('SELECT payload FROM gaps ORDER BY id')],
                evidence=[dict(json.loads(r['payload']),seq=r['seq']) for r in db.execute('SELECT * FROM feedback_snapshots ORDER BY seq')],
                unhanded_count=db.execute(f'SELECT count(*) FROM tasks WHERE {ACTIVE}').fetchone()[0],
                active_worker_count=db.execute('SELECT count(*) FROM tasks WHERE lease_token IS NOT NULL AND lease_until>?',(self.clock(),)).fetchone()[0])
