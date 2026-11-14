"""Durable seed work blocks and uniform retention, independent of Player results."""
import json
from pathlib import Path
import random
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require, validate_document
from task_proposer.identity import canonical
from .seeds import next_candidates, select_fifteen


class SeedSampler:
    def __init__(self,store,task_id,artifact_root,*,config_hash,profile_ref,required_checks,
                 global_report,selection_rng_seed,excluded=(),chunk_size=20,lease=None,config_ref=None,state_resolution=None):
        self.store=store;self.task_id=task_id;self.artifact_root=Path(artifact_root).resolve()
        self.config_hash=config_hash;self.profile_ref=profile_ref;self.required_checks=required_checks
        require(type(selection_rng_seed) is int and selection_rng_seed>=0,'invalid selection RNG seed')
        require(all(type(s) is int and s>=0 for s in excluded),'invalid heldout seed exclusion')
        require(type(chunk_size) is int and chunk_size>0,'positive seed work block required')
        report=read_ref(global_report,self.artifact_root)
        self._report(report,None)
        require(report['status']=='pass','global environment checks must pass before seed sampling')
        self.settings=dict(config_hash=config_hash,profile_ref=profile_ref,required_checks=required_checks,
                           global_report=global_report,selection_rng_seed=selection_rng_seed,
                           excluded=sorted(set(excluded)),chunk_size=chunk_size)
        if config_ref is not None:
            from .initial_state_diversity import registration_state_resolution,sampling_variation,_resolution
            config=read_ref(config_ref,self.artifact_root)
            require(config_ref['sha256']==config_hash and config['definition']['task_id']==task_id,'sampler configuration identity mismatch')
            sampling_variation(config)
            resolution=registration_state_resolution() if state_resolution is None else _resolution(state_resolution)
            self.settings.update(config_ref=config_ref,state_resolution=resolution)
        else:require(state_resolution is None,'initial state resolution requires actual configuration')
        with store.transaction(write=True) as db:
            self._lease(db,lease)
            db.execute('''CREATE TABLE IF NOT EXISTS seed_samplers(task_id TEXT PRIMARY KEY,settings TEXT NOT NULL,
                          cursor INTEGER NOT NULL,pending TEXT,selected TEXT)''')
            old=db.execute('SELECT settings FROM seed_samplers WHERE task_id=?',(task_id,)).fetchone()
            # New native samplers fill the distinct-state deficit. Historical
            # rows retain their frozen batch policy when resumed.
            if config_ref is not None and (old is None or "sampling_policy" in json.loads(old[0])):
                self.settings["sampling_policy"]="twenty-early-stop-v1"
            if old:require(old[0]==canonical(self.settings),'sampler frozen settings changed')
            else:db.execute('INSERT INTO seed_samplers VALUES(?,?,1001,NULL,NULL)',(task_id,canonical(self.settings)))

    def _lease(self,db,lease):
        if lease is None:return
        require(lease['task_id']==self.task_id,'sampler lease task mismatch')
        task=db.execute('SELECT lease_token,lease_until FROM tasks WHERE task_id=?',(self.task_id,)).fetchone()
        require(task and task['lease_token']==lease['token'] and task['lease_until']>self.store.clock(),'stale sampler worker lease')

    def _report(self,report,seed):
        validate_document('verifier_report_v1',report)
        require(report['task_id']==self.task_id and report['config_hash']==self.config_hash,'verification task/config mismatch')
        require(report['seed']==seed,'verification seed mismatch')
        found={c['check_id']:c for c in report['checks']}
        required=self.required_checks['global_checks' if seed is None else 'seed_checks']
        require(required,'required calibrated checks absent')
        require(all(c in found and found[c]['required'] and found[c]['profile_ref']==self.profile_ref for c in required),
                'verification required profile checks missing')

    def next_block(self,*,lease=None):
        status=self.initialization_status()
        if status['status']=='needs_generator_revision':
            from .seeds import NeedsGeneratorRevision
            raise NeedsGeneratorRevision(status['reason'])
        with self.store.transaction(write=True) as db:
            self._lease(db,lease)
            row=db.execute('SELECT * FROM seed_samplers WHERE task_id=?',(self.task_id,)).fetchone()
            require(row['selected'] is None,'seed selection already frozen')
            if row['pending'] is not None:return json.loads(row['pending'])
            seeds,cursor=next_candidates(row["cursor"],self.settings["chunk_size"],self.settings["excluded"])
            db.execute('UPDATE seed_samplers SET cursor=?,pending=? WHERE task_id=?',(cursor,canonical(seeds),self.task_id))
            self.store._event(db,'seeds.block_started',dict(task_id=self.task_id,seeds=seeds))
            return seeds

    def remaining_seed_demand(self):
        if self.settings.get("sampling_policy")!="twenty-early-stop-v1":return None
        with self.store.transaction(write=True) as db:
            row=db.execute("SELECT pending,selected FROM seed_samplers WHERE task_id=?",(self.task_id,)).fetchone()
            if row["selected"] is not None:return 0
            outcome=self._early_seed_outcome(db)
            demand=15 if outcome["status"]!="ready" else max(0,15-len(outcome["eligible_seed_ids"]))
            if demand==0:
                selected=select_fifteen(outcome["eligible_seed_ids"],random.Random(self.settings["selection_rng_seed"]))
                db.execute("UPDATE seed_samplers SET pending=NULL,selected=? WHERE task_id=?",(canonical(selected),self.task_id))
                self.store._event(db,"seeds.selected",dict(task_id=self.task_id,selected=selected,policy="twenty-early-stop-v1"))
            return demand

    def _early_seed_outcome(self,db):
        from .initial_state_diversity import eligible_seed_ids
        checks=[dict(seed=r["seed"],**json.loads(r["payload"])) for r in db.execute(
            "SELECT seed,payload FROM seed_checks WHERE task_id=?",(self.task_id,))]
        for check in checks:self._report(read_ref(check["report"],self.artifact_root),check["seed"])
        outcome=eligible_seed_ids(read_ref(self.settings["config_ref"],self.artifact_root),checks,
            root=self.artifact_root,resolution=self.settings["state_resolution"],config_hash=self.config_hash)
        return outcome

    def _remaining_seed_demand(self,db):
        outcome=self._early_seed_outcome(db)
        return 15 if outcome["status"]!="ready" else max(0,15-len(outcome["eligible_seed_ids"]))

    def initialization_status(self):
        if 'config_ref' not in self.settings:return dict(status='variable',reason='legacy_offline_sampler_without_entity_configuration',varying_fields=[])
        from .initial_state_diversity import sampling_variation
        return sampling_variation(read_ref(self.settings['config_ref'],self.artifact_root))

    def record(self,report_ref,*,lease=None,initial_state=None):
        report=read_ref(report_ref,self.artifact_root);seed=report['seed'];self._report(report,seed)
        require(seed is not None,'seed report required')
        payload=dict(report=report_ref,status=report['status'])
        if initial_state is not None:
            snapshot=read_ref(initial_state,self.artifact_root)
            require(snapshot['seed']==seed,'initial state seed differs from passing report')
            if 'config_ref' in self.settings:
                from .initial_state_diversity import task_entity_state
                task_entity_state(read_ref(self.settings['config_ref'],self.artifact_root),snapshot)
            payload['initial_state']=initial_state
        with self.store.transaction(write=True) as db:
            self._lease(db,lease)
            row=db.execute('SELECT pending,selected FROM seed_samplers WHERE task_id=?',(self.task_id,)).fetchone()
            if row["selected"] is not None and self.settings.get("sampling_policy")=="twenty-early-stop-v1":
                self.store._event(db,"seed.after_selection",dict(task_id=self.task_id,seed=seed,**payload))
                return
            require(row['selected'] is None,'seed selection already frozen')
            require(row['pending'] is not None and seed in json.loads(row['pending']),'seed not in active work block')
            old=db.execute('SELECT payload FROM seed_checks WHERE task_id=? AND seed=?',(self.task_id,seed)).fetchone()
            if old:
                prior=json.loads(old[0])
                require(prior['report']==report_ref and prior['status']==report['status'],'seed evidence changed')
                if initial_state is not None:
                    require(prior.get('initial_state') in (None,initial_state),'initial state evidence changed')
                    if prior.get('initial_state') is None:
                        prior['initial_state']=initial_state
                        db.execute('UPDATE seed_checks SET payload=? WHERE task_id=? AND seed=?',(canonical(prior),self.task_id,seed))
                        self.store._event(db,'seed.initial_state_attached',dict(task_id=self.task_id,seed=seed,initial_state=initial_state))
                return
            db.execute('INSERT INTO seed_checks VALUES(?,?,?)',(self.task_id,seed,canonical(payload)))
            self.store._event(db,'seed.checked',dict(task_id=self.task_id,seed=seed,status=report['status']))

    def finish_block(self,*,lease=None):
        with self.store.transaction(write=True) as db:
            self._lease(db,lease)
            row=db.execute('SELECT * FROM seed_samplers WHERE task_id=?',(self.task_id,)).fetchone()
            strict='config_ref' in self.settings
            if strict and self.initialization_status()['status']=='needs_generator_revision':
                return dict(self.initialization_status(),passed_count=0,checked_count=0,unique_state_count=0,duplicate_count=0)
            if row['selected'] is not None and not strict:return dict(status='selected',selected=json.loads(row['selected']))
            frozen=json.loads(row['selected']) if row['selected'] is not None else None
            require(frozen is not None or row['pending'] is not None,'no active work block')
            checks={r['seed']:json.loads(r['payload']) for r in db.execute('SELECT seed,payload FROM seed_checks WHERE task_id=?',(self.task_id,))}
            missing=sorted(set(json.loads(row['pending']))-set(checks)) if row['pending'] is not None else []
            early=self.settings.get("sampling_policy")=="twenty-early-stop-v1" and self._remaining_seed_demand(db)==0
            if missing and not early:return dict(status='awaiting_checks',missing_seed_ids=missing)
            # Recheck immutable reports before freezing; a file changed after its
            # original check cannot silently qualify for a selection.
            for seed,check in checks.items():
                report=read_ref(check['report'],self.artifact_root);self._report(report,seed)
                require(report['status']==check['status'],'recorded verification status changed')
            passed=[seed for seed,c in checks.items() if c['status']=='pass']
            diversity={}
            if strict:
                from .initial_state_diversity import eligible_seed_ids
                outcome=eligible_seed_ids(read_ref(self.settings['config_ref'],self.artifact_root),
                    [dict(seed=seed,**check) for seed,check in checks.items()],root=self.artifact_root,resolution=self.settings['state_resolution'],config_hash=self.config_hash)
                diversity={key:value for key,value in outcome.items() if key not in ('status','reason')}
                if outcome['status']!='ready':return dict(outcome,passed_count=len(passed),checked_count=len(checks))
                passed=outcome['eligible_seed_ids']
                if frozen is not None:
                    require(frozen==select_fifteen(passed,random.Random(self.settings['selection_rng_seed'])),'frozen distinct state selection changed')
                    return dict(status='selected',selected=frozen,**diversity)
            if len(passed)<15:
                db.execute('UPDATE seed_samplers SET pending=NULL WHERE task_id=?',(self.task_id,))
                count=len(outcome['passed_seed_ids']) if strict else len(passed)
                self.store._event(db,'seeds.continue',dict(task_id=self.task_id,passed=count,checked=len(checks),**({'unique_state_count':len(passed),'duplicate_count':outcome['duplicate_count']} if strict else {})))
                return dict(status='continue_sampling',passed_count=count,checked_count=len(checks),**diversity)
            selected=select_fifteen(passed,random.Random(self.settings['selection_rng_seed']))
            db.execute('UPDATE seed_samplers SET pending=NULL,selected=? WHERE task_id=?',(canonical(selected),self.task_id))
            self.store._event(db,'seeds.selected',dict(task_id=self.task_id,selected=selected))
            return dict(status='selected',selected=selected,**diversity)
