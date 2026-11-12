"""Append-only generation observations and privacy-limited prior retrieval.

An observed generation outcome is not Player success, V acceptance, admission,
or proof of research benefit. Raw evidence is retained privately, never queried.
"""
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sqlite3
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require,FAMILIES
from task_proposer.identity import canonical

VERSION_KEYS={'runtime','profile','checker','compiler','assets','schema'}
OUTCOMES=('pass','fail','unknown','skip','pending')


def versions(value):
    require(set(value)==VERSION_KEYS,'complete frozen version lock required')
    require(all(isinstance(v,str) and len(v)==64 and set(v)<=set('0123456789abcdef') for v in value.values()),'invalid frozen version hash')


def costs(value):
    require(isinstance(value,dict) and value and all(isinstance(k,str) and type(v) in (int,float) and math.isfinite(v) and v>=0 for k,v in value.items()),'nonnegative measured costs required')


class PriorStore:
    def __init__(self,path,artifact_root):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.root=Path(artifact_root).resolve()
        with self.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS prior_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,attempt_id TEXT NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL,UNIQUE(attempt_id,revision))')
            db.execute('CREATE TABLE IF NOT EXISTS prior_latest(attempt_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,payload TEXT NOT NULL)')

    @contextmanager
    def transaction(self):
        db=sqlite3.connect(self.path,timeout=30,isolation_level=None);db.row_factory=sqlite3.Row
        try:
            db.execute('BEGIN IMMEDIATE');yield db;db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()

    def record_attempt(self,attempt,*,expected_revision=None):
        required={'attempt_id','task_id','origin','partition','family','structure_ref','geometry_tags','affordances','condition_refs','semantic_fingerprint','task_fingerprint','versions','status','cost','summary','evidence_refs'}
        require(set(attempt)==required,'unexpected/private attempt fields')
        require(all(isinstance(attempt[k],str) and attempt[k] for k in ('attempt_id','task_id','structure_ref','semantic_fingerprint','task_fingerprint')),'attempt identity required')
        require(attempt['status'] in OUTCOMES and attempt['family'] in FAMILIES,'unknown outcome/family')
        require(attempt['origin'] in ('benchmark','generated') and attempt['partition'] in ('calibration','prior','holdout'),'invalid prior provenance/split')
        versions(attempt['versions']);costs(attempt['cost'])
        for key in ('geometry_tags','affordances','condition_refs'):
            require(isinstance(attempt[key],list) and all(isinstance(s,str) and s for s in attempt[key]),'invalid retrieval condition metadata')
        summary=attempt['summary']
        require(set(summary)=={'condition_summary','reason_codes','parameters'},'private/raw witness fields are not prior summaries')
        require(isinstance(summary['condition_summary'],str) and summary['condition_summary'],'condition summary required')
        require(isinstance(summary['reason_codes'],list) and all(isinstance(s,str) for s in summary['reason_codes']),'reason code list required')
        require(isinstance(summary['parameters'],list),'parameter summaries required')
        for parameter in summary['parameters']:
            require(set(parameter)=={'name','value','unit','kind'} and parameter['kind'] in ('hard_domain','soft_empirical'),'separate hard domains and soft experience')
            require(isinstance(parameter['name'],str) and isinstance(parameter['unit'],str),'parameter identity required')
            value=parameter['value']
            require(type(value) in (int,float) and math.isfinite(value) or isinstance(value,list) and all(type(x) in (int,float) and math.isfinite(x) for x in value),'finite config parameter values required')
        require(isinstance(attempt['evidence_refs'],list),'private evidence list required')
        if attempt['status']!='pending':require(attempt['evidence_refs'],'terminal observation needs actual evidence reference')
        for ref in attempt['evidence_refs']:read_ref(ref,self.root,json_value=False)
        raw=canonical(attempt)
        with self.transaction() as db:
            old=db.execute('SELECT revision,payload FROM prior_latest WHERE attempt_id=?',(attempt['attempt_id'],)).fetchone()
            if old and old['payload']==raw:return old['revision']
            revision=old['revision']+1 if old else 1
            require(expected_revision is None or expected_revision==revision-1,'stale prior revision')
            if old:
                previous=json.loads(old['payload']);require(previous['status']=='pending','terminal attempt is immutable; new attempt needs new identity')
                mutable={'status','cost','summary','evidence_refs'}
                require(all(previous[k]==attempt[k] for k in required-mutable),'attempt frozen identity/version changed')
                require(set(previous['cost'])<=set(attempt['cost']) and all(attempt['cost'][k]>=v for k,v in previous['cost'].items()),'cumulative measured cost cannot decrease')
            db.execute('INSERT INTO prior_events(attempt_id,revision,payload) VALUES(?,?,?)',(attempt['attempt_id'],revision,raw))
            db.execute('INSERT INTO prior_latest VALUES(?,?,?) ON CONFLICT(attempt_id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',(attempt['attempt_id'],revision,raw))
        return revision

    def events(self):
        with self.transaction() as db:return [dict(seq=r['seq'],revision=r['revision'],attempt=json.loads(r['payload'])) for r in db.execute('SELECT * FROM prior_events ORDER BY seq')]

    def _latest(self):
        with self.transaction() as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM prior_latest ORDER BY attempt_id')]

    def retrieve(self,query,*,limit=5,origins=('benchmark','generated'),excluded_fingerprints=()):
        require({'versions','family','structure_ref'}<=set(query)<= {'versions','family','structure_ref','geometry_tags','affordances','condition_refs'},'public retrieval conditions only')
        versions(query['versions']);require(type(limit) is int and 1<=limit<=5,'at most five examples per sign')
        candidates=[]
        for attempt in self._latest():
            if attempt['partition']!='prior' or attempt['origin'] not in origins or attempt['status']=='pending':continue
            if attempt['versions']!=query['versions'] or attempt['family']!=query['family'] or attempt['structure_ref']!=query['structure_ref']:continue
            if attempt['semantic_fingerprint'] in excluded_fingerprints or attempt['task_fingerprint'] in excluded_fingerprints:continue
            if not set(query.get('affordances',()))<=set(attempt['affordances']):continue
            if not set(query.get('geometry_tags',()))<=set(attempt['geometry_tags']):continue
            overlap=len(set(query.get('condition_refs',()))&set(attempt['condition_refs']))
            # Only this allowlist is projected; private evidence is never opened.
            public={k:attempt[k] for k in ('attempt_id','task_id','origin','family','structure_ref','geometry_tags','affordances','condition_refs','status','summary','versions','semantic_fingerprint','task_fingerprint')}
            candidates.append((-overlap,attempt['attempt_id'],public))
        ordered=[c[2] for c in sorted(candidates)]
        result=dict(positive=[c for c in ordered if c['status']=='pass'][:limit],negative=[c for c in ordered if c['status'] in ('fail','unknown','skip')][:limit],scope='generation_conditions_only_not_player_success')
        result['snapshot']=seal(self.root/'retrieval-snapshots',dict(schema_version='prior_retrieval_snapshot_v1',query=query,result=result,origins=list(origins),excluded_fingerprints=sorted(excluded_fingerprints)))
        return result

    def statistics(self):
        rows=self._latest();counts={s:sum(a['status']==s for a in rows) for s in OUTCOMES}
        total={}
        for a in rows:
            for k,v in a['cost'].items():total[k]=total.get(k,0)+v
        return dict(attempts=len(rows),counts=counts,cost=total,pending_in_denominator=True,scope='outer_generation_only')
