"""Frozen holdout isolation and A/B bookkeeping; never launches experiments."""
import hashlib
import json
from pathlib import Path
import sqlite3
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require,unique
from task_proposer.identity import canonical
from .priors import versions,costs,OUTCOMES


def freeze_split(root,prior_cases,heldout_cases,*,versions:dict,heldout_dimensions,calibration_cases=()):
    from .priors import versions as check_versions
    check_versions(versions);require(prior_cases and heldout_cases and heldout_dimensions,'nonempty predeclared research split required')
    training=list(prior_cases)+list(calibration_cases);all_cases=training+list(heldout_cases)
    unique([c['case_id'] for c in all_cases],'split case ID')
    for case in all_cases:
        require(set(case)=={'case_id','semantic_fingerprint','task_fingerprint','similarity_signature','condition_refs','seed_ids'},'complete frozen case signatures required')
        require(all(isinstance(case[k],str) and case[k] for k in ('semantic_fingerprint','task_fingerprint','similarity_signature')),'case fingerprints required')
        require(case['condition_refs'] and all(isinstance(c,str) and ':' in c for c in case['condition_refs']),'versioned condition identities required')
        require(case['seed_ids'] and all(type(s) is int and s>=0 for s in case['seed_ids']),'case seed identities required');unique(case['seed_ids'],'case seed')
    for key in ('semantic_fingerprint','task_fingerprint'):
        require(not {c[key] for c in training}&{c[key] for c in heldout_cases},'holdout exact duplicate or mere relabeling')
    prior_seeds={s for c in training for s in c['seed_ids']}
    require(not prior_seeds&{s for c in heldout_cases for s in c['seed_ids']},'heldout seed leakage')
    # Hold out actual condition values, never only names, prose or seed IDs.
    for case in heldout_cases:
        changed=False
        for dimension in heldout_dimensions:
            prefix=dimension+':'
            held={c for c in case['condition_refs'] if c.startswith(prefix)}
            observed={c for prior in training for c in prior['condition_refs'] if c.startswith(prefix)}
            require(held and observed,'predeclared heldout condition dimension missing')
            changed=changed or not held<=observed
        require(changed,'holdout must vary a predeclared condition beyond seeds/names')
    manifest=dict(schema_version='generation_evaluation_split_v1',versions=versions,prior_cases=list(prior_cases),calibration_cases=list(calibration_cases),heldout_cases=list(heldout_cases),heldout_dimensions=sorted(set(heldout_dimensions)),immutable=True)
    ref=seal(Path(root)/'splits',manifest)
    return dict(status='frozen',manifest=ref)


class ABLedger:
    def __init__(self,path,split_manifest,artifact_root):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.root=Path(artifact_root).resolve()
        self.split_ref=split_manifest;self.split=read_ref(split_manifest,self.root)
        require(self.split['schema_version']=='generation_evaluation_split_v1' and self.split['immutable'] is True,'frozen split required')
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS eval_binding(id INTEGER PRIMARY KEY CHECK(id=1),split TEXT NOT NULL)')
            old=db.execute('SELECT split FROM eval_binding WHERE id=1').fetchone()
            if old:require(old[0]==canonical(split_manifest),'evaluation split changed')
            else:db.execute('INSERT INTO eval_binding VALUES(1,?)',(canonical(split_manifest),))
            db.execute('CREATE TABLE IF NOT EXISTS ab_plans(case_id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS ab_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT,arm TEXT,payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS ab_latest(case_id TEXT,arm TEXT,payload TEXT NOT NULL,PRIMARY KEY(case_id,arm))')

    def _db(self):
        # Connections are explicitly closed by each caller's finally block below.
        from contextlib import contextmanager
        @contextmanager
        def opened():
            db=sqlite3.connect(self.path,timeout=30,isolation_level=None);db.row_factory=sqlite3.Row
            try:db.execute('BEGIN IMMEDIATE');yield db;db.commit()
            except BaseException:db.rollback();raise
            finally:db.close()
        return opened()

    def plan(self,case_id,common,*,source_prior,generated_prior):
        required={'config_hash','versions','model','effort','seed_ids','selection_rng_seed','prompt_hash'}
        require(set(common)==required,'fixed common A/B settings required')
        versions(common['versions']);require(common['versions']==self.split['versions'],'A/B version drift')
        case=next((c for c in self.split['heldout_cases'] if c['case_id']==case_id),None);require(case,'case outside frozen holdout')
        require(common['seed_ids']==case['seed_ids'],'A/B sampling stream changed')
        require(type(common['selection_rng_seed']) is int and common['selection_rng_seed']>=0,'fixed sampling RNG required')
        snapshots=[read_ref(ref,self.root) for ref in (source_prior,generated_prior)]
        heldout_fingerprints={c[k] for c in self.split['heldout_cases'] for k in ('semantic_fingerprint','task_fingerprint')}
        for prior,origins in zip(snapshots,[{'benchmark'},{'benchmark','generated'}]):
            require(prior.get('schema_version')=='prior_retrieval_snapshot_v1' and set(prior.get('origins',[]))==origins,'frozen source/generated prior snapshot required')
            require(prior['query']['versions']==common['versions'],'prior snapshot version drift')
            require(heldout_fingerprints<=set(prior['excluded_fingerprints']),'holdout exclusion not frozen in retrieval')
            for example in prior['result']['positive']+prior['result']['negative']:
                require(example['origin'] in origins and example['versions']==common['versions'],'prior origin/version leakage')
                require(example['semantic_fingerprint'] not in heldout_fingerprints and example['task_fingerprint'] not in heldout_fingerprints,'holdout leaked into prior')
        require(snapshots[0]['query']==snapshots[1]['query'],'A/B prior retrieval conditions differ')
        payload=dict(common=common,source_prior=source_prior,generated_prior=generated_prior,scope='outer_generation_only_no_player_claim')
        raw=canonical(payload)
        with self._db() as db:
            previous=db.execute('SELECT payload FROM ab_plans WHERE case_id=?',(case_id,)).fetchone()
            if previous:require(previous[0]==raw,'A/B plan/settings changed after freeze');return
            db.execute('INSERT INTO ab_plans VALUES(?,?)',(case_id,raw))
            for arm in ('A','B'):
                pending=dict(status='pending',cost={},resolved=False,deliverable=False,evidence_refs=[],frozen_task=None,independent_review=None)
                db.execute('INSERT INTO ab_latest VALUES(?,?,?)',(case_id,arm,canonical(pending)))
                db.execute('INSERT INTO ab_events(case_id,arm,payload) VALUES(?,?,?)',(case_id,arm,canonical(pending)))

    def record(self,case_id,arm,*,status,cost,evidence_refs=(),frozen_task=None,resolved=False,independent_review=None):
        require(arm in ('A','B') and status in OUTCOMES,'unknown A/B outcome');costs(cost)
        require(type(resolved) is bool,'resolved flag must be boolean')
        require(frozen_task is None or status=='pass','only passed outcomes can be deliverable')
        if status!='pending':require(evidence_refs,'terminal evaluation needs real evidence')
        for ref in evidence_refs:read_ref(ref,self.root,json_value=False)
        with self._db() as db:
            row=db.execute('SELECT payload FROM ab_latest WHERE case_id=? AND arm=?',(case_id,arm)).fetchone();require(row,'A/B case not planned')
            plan=json.loads(db.execute('SELECT payload FROM ab_plans WHERE case_id=?',(case_id,)).fetchone()[0]);old=json.loads(row[0])
            if frozen_task is not None:
                from .freeze import FrozenTask
                require(isinstance(frozen_task,FrozenTask),'actual verified FrozenTask required for deliverable outcome')
                facts=frozen_task.revalidate()
                require(facts['build']['config']['sha256']==plan['common']['config_hash'] and facts['seeds']==plan['common']['seed_ids'],'A/B frozen condition drift')
                frozen_ref=frozen_task.index_ref;resolved=True
            else:frozen_ref=None
            require(status!='pass' or frozen_ref is not None,'pass requires actual qualified frozen bundle')
            if independent_review:
                require(set(independent_review)=={'method','status','evidence'} and independent_review['method']=='independent_geometry_semantics' and independent_review['status'] in ('confirmed','error'),'independent review provenance required')
                read_ref(independent_review['evidence'],self.root,json_value=False)
            value=dict(status=status,cost=cost,resolved=resolved,deliverable=frozen_ref is not None,evidence_refs=list(evidence_refs),frozen_task=frozen_ref,independent_review=independent_review)
            raw=canonical(value)
            if row[0]==raw:return
            require(old['status']=='pending','completed A/B outcome immutable; no tuning/replacement')
            require(all(cost.get(k,-1)>=v for k,v in old['cost'].items()),'measured cumulative cost cannot decrease')
            db.execute('INSERT INTO ab_events(case_id,arm,payload) VALUES(?,?,?)',(case_id,arm,raw))
            db.execute('UPDATE ab_latest SET payload=? WHERE case_id=? AND arm=?',(raw,case_id,arm))

    def review(self,case_id,arm,review):
        """Append independent audit after the terminal outcome, without changing it."""
        require(set(review)=={'method','status','evidence'} and review['method']=='independent_geometry_semantics' and review['status'] in ('confirmed','error'),'independent review provenance required')
        read_ref(review['evidence'],self.root,json_value=False)
        with self._db() as db:
            row=db.execute('SELECT payload FROM ab_latest WHERE case_id=? AND arm=?',(case_id,arm)).fetchone();require(row,'unplanned A/B arm')
            result=json.loads(row[0]);require(result['status']!='pending','independent review requires observed outcome')
            if result['independent_review']:
                require(result['independent_review']==review,'independent review is immutable');return
            result['independent_review']=review;raw=canonical(result)
            db.execute('INSERT INTO ab_events(case_id,arm,payload) VALUES(?,?,?)',(case_id,arm,raw))
            db.execute('UPDATE ab_latest SET payload=? WHERE case_id=? AND arm=?',(raw,case_id,arm))

    def report(self):
        read_ref(self.split_ref,self.root)
        with self._db() as db:
            rows=[dict(case_id=r['case_id'],arm=r['arm'],**json.loads(r['payload'])) for r in db.execute('SELECT * FROM ab_latest ORDER BY case_id,arm')]
        n=len(self.split['heldout_cases']);arms={}
        for arm in ('A','B'):
            actual=[r for r in rows if r['arm']==arm];terminal=[r for r in actual if r['status']!='pending']
            total={}
            for r in actual:
                for key,value in r['cost'].items():total[key]=total.get(key,0)+value
            deliverable=sum(r['deliverable'] for r in terminal);reviews=[r['independent_review'] for r in actual if r['independent_review']]
            arms[arm]=dict(total=n,planned=len(actual),not_run=n-len(actual),completed=len(terminal),pending=n-len(terminal),counts={s:sum(r['status']==s for r in actual) for s in OUTCOMES},resolved=sum(r['resolved'] for r in terminal),deliverable=deliverable,deliverable_rate=deliverable/n if terminal else None,cost=total,cost_per_task={k:v/n for k,v in total.items()},cost_per_delivery={k:v/deliverable if deliverable else None for k,v in total.items()},cost_per_seed={k:v/total['seeds_checked'] if total.get('seeds_checked') else None for k,v in total.items()},deliverable_rate_bounds=[deliverable/n,(deliverable+n-len(terminal))/n],reviewed=len(reviews),review_errors=sum(r['status']=='error' for r in reviews) if reviews else None)
        difference=None if any(arms[a]['pending'] for a in ('A','B')) else arms['B']['deliverable_rate']-arms['A']['deliverable_rate']
        return dict(status='pending' if any(a['pending'] for a in arms.values()) else 'completed',split=self.split_ref,arms=arms,difference_deliverable_rate=difference,missing=[dict(case_id=c['case_id'],arm=a) for c in self.split['heldout_cases'] for a in ('A','B') if not any(r['case_id']==c['case_id'] and r['arm']==a and r['status']!='pending' for r in rows)],uncertainty='descriptive finite sample; pending bounds are not statistical confidence intervals; research benefit not inferred',scope='outer_generation_validity_only_no_research_benefit_or_player_success_claim')
