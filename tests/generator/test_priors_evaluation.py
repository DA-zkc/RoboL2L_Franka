"""Bookkeeping-only tests; no research outcome is asserted."""
import tempfile
import unittest
from pathlib import Path
from task_proposer.artifacts import seal


class PriorEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.versions={k:'a'*64 for k in ('runtime','profile','checker','compiler','assets','schema')}
        self.evidence=seal(self.root,dict(scope='offline_metadata_only'))

    def attempt(self,identifier='one',**changes):
        value=dict(attempt_id=identifier,task_id='task-'+identifier,origin='generated',partition='prior',family='F03',structure_ref='containment-v1',geometry_tags=['open-container'],affordances=['containment'],condition_refs=['opening:wide'],semantic_fingerprint='b'*64,task_fingerprint='c'*64,versions=self.versions,status='pending',cost=dict(wall_time_s=2,seeds_checked=1),summary=dict(condition_summary='open container fixture',reason_codes=[],parameters=[]),evidence_refs=[])
        return dict(value,**changes)

    def test_append_revisions_keep_pending_then_terminal_once(self):
        from task_generator.priors import PriorStore
        store=PriorStore(self.root/'priors.sqlite',self.root)
        first=self.attempt();store.record_attempt(first)
        terminal=dict(first,status='pass',evidence_refs=[self.evidence],cost=dict(wall_time_s=5,seeds_checked=20))
        store.record_attempt(terminal);store.record_attempt(terminal)
        self.assertEqual(len(store.events()),2)
        self.assertEqual(store.statistics()['counts'],{'pass':1,'fail':0,'unknown':0,'skip':0,'pending':0})
        with self.assertRaises(ValueError):store.record_attempt(dict(terminal,status='fail'))

    def test_retrieval_excludes_holdout_old_versions_and_private_witnesses(self):
        from task_generator.priors import PriorStore
        store=PriorStore(self.root/'priors.sqlite',self.root)
        for identifier,extra in [('good',{}),('heldout',dict(partition='holdout')),('old',dict(versions=dict(self.versions,runtime='f'*64)))]:
            store.record_attempt(self.attempt(identifier,status='pass',evidence_refs=[self.evidence],**extra))
        query=dict(versions=self.versions,family='F03',structure_ref='containment-v1',geometry_tags=['open-container'],affordances=['containment'])
        result=store.retrieve(query)
        self.assertEqual([r['attempt_id'] for r in result['positive']],['good'])
        self.assertNotIn('evidence_refs',result['positive'][0])
        with self.assertRaises(ValueError):store.record_attempt(self.attempt('leak',summary=dict(oracle_poses=[1,2,3])))

    def test_frozen_split_rejects_seed_or_name_only_holdout(self):
        from task_generator.evaluation import freeze_split
        prior=dict(case_id='prior',semantic_fingerprint='b'*64,task_fingerprint='c'*64,similarity_signature='same-structure',condition_refs=['opening:wide'],seed_ids=[1])
        heldout=dict(prior,case_id='renamed',seed_ids=[9])
        with self.assertRaises(ValueError):freeze_split(self.root,[prior],[heldout],versions=self.versions,heldout_dimensions=['opening'])
        heldout=dict(heldout,semantic_fingerprint='d'*64,task_fingerprint='e'*64,condition_refs=['opening:narrow'])
        split=freeze_split(self.root,[prior],[heldout],versions=self.versions,heldout_dimensions=['opening'])
        self.assertEqual(split['status'],'frozen')

    def test_ab_requires_same_conditions_and_preserves_pending_denominator(self):
        from task_generator.evaluation import freeze_split,ABLedger
        p=dict(case_id='prior',semantic_fingerprint='b'*64,task_fingerprint='c'*64,similarity_signature='same',condition_refs=['opening:wide'],seed_ids=[1])
        h=dict(p,case_id='heldout',semantic_fingerprint='d'*64,task_fingerprint='e'*64,condition_refs=['opening:narrow'],seed_ids=[9])
        split=freeze_split(self.root,[p],[h],versions=self.versions,heldout_dimensions=['opening'])
        ledger=ABLedger(self.root/'evaluation.sqlite',split['manifest'],self.root)
        common=dict(config_hash='f'*64,versions=self.versions,model='offline',effort='high',seed_ids=[9],selection_rng_seed=42,prompt_hash='e'*64)
        from task_generator.priors import PriorStore
        priors=PriorStore(self.root/'priors.sqlite',self.root)
        query=dict(versions=self.versions,family='F03',structure_ref='containment-v1')
        exclusions=['d'*64,'e'*64]
        source=priors.retrieve(query,origins=('benchmark',),excluded_fingerprints=exclusions)['snapshot']
        augmented=priors.retrieve(query,excluded_fingerprints=exclusions)['snapshot']
        ledger.plan('heldout',common,source_prior=source,generated_prior=augmented)
        report=ledger.report();self.assertEqual(report['arms']['A']['pending'],1);self.assertIsNone(report['difference_deliverable_rate'])
        with self.assertRaises(ValueError):ledger.plan('heldout',dict(common,model='changed'),source_prior=source,generated_prior=augmented)

    def test_evaluation_rejects_unverified_prior_snapshot_metadata(self):
        from task_generator.evaluation import freeze_split,ABLedger
        p=dict(case_id='prior',semantic_fingerprint='b'*64,task_fingerprint='c'*64,similarity_signature='same',condition_refs=['opening:wide'],seed_ids=[1])
        h=dict(p,case_id='heldout',semantic_fingerprint='d'*64,task_fingerprint='e'*64,condition_refs=['opening:narrow'],seed_ids=[9])
        split=freeze_split(self.root,[p],[h],versions=self.versions,heldout_dimensions=['opening'])
        ledger=ABLedger(self.root/'evaluation.sqlite',split['manifest'],self.root)
        common=dict(config_hash='f'*64,versions=self.versions,model='offline',effort='high',seed_ids=[9],selection_rng_seed=42,prompt_hash='e'*64)
        with self.assertRaises(ValueError):ledger.plan('heldout',common,source_prior=self.evidence,generated_prior=self.evidence)

    def test_all_outcomes_and_complete_costs_retained(self):
        from task_generator.priors import PriorStore
        store=PriorStore(self.root/'priors.sqlite',self.root)
        for status in ('pass','fail','unknown','skip','pending'):
            store.record_attempt(self.attempt(status,status=status,evidence_refs=[] if status=='pending' else [self.evidence]))
        stats=store.statistics()
        self.assertEqual(stats['attempts'],5)
        self.assertEqual(set(stats['counts'].values()),{1})
        self.assertEqual(stats['cost']['wall_time_s'],10)
        result=store.retrieve(dict(versions=self.versions,family='F03',structure_ref='containment-v1'))
        self.assertEqual(len(result['negative']),3)
        self.assertEqual(len(result['positive']),1)

    def test_evaluation_terminal_unknown_keeps_other_arm_pending_and_accepts_later_review(self):
        from task_generator.evaluation import freeze_split,ABLedger
        from task_generator.priors import PriorStore
        p=dict(case_id='prior',semantic_fingerprint='b'*64,task_fingerprint='c'*64,similarity_signature='same',condition_refs=['opening:wide'],seed_ids=[1])
        h=dict(p,case_id='heldout',semantic_fingerprint='d'*64,task_fingerprint='e'*64,condition_refs=['opening:narrow'],seed_ids=[9])
        split=freeze_split(self.root,[p],[h],versions=self.versions,heldout_dimensions=['opening'])
        ledger=ABLedger(self.root/'evaluation.sqlite',split['manifest'],self.root)
        prior=PriorStore(self.root/'priors.sqlite',self.root);query=dict(versions=self.versions,family='F03',structure_ref='containment-v1')
        source=prior.retrieve(query,origins=('benchmark',),excluded_fingerprints=['d'*64,'e'*64])['snapshot']
        augmented=prior.retrieve(query,excluded_fingerprints=['d'*64,'e'*64])['snapshot']
        common=dict(config_hash='f'*64,versions=self.versions,model='offline',effort='high',seed_ids=[9],selection_rng_seed=42,prompt_hash='e'*64)
        ledger.plan('heldout',common,source_prior=source,generated_prior=augmented)
        with self.assertRaises(ValueError):ledger.record('heldout','A',status='pass',cost=dict(wall_time_s=4),evidence_refs=[self.evidence])
        ledger.record('heldout','A',status='unknown',cost=dict(wall_time_s=4,seeds_checked=20),evidence_refs=[self.evidence])
        self.assertEqual(ledger.report()['arms']['A']['completed'],1)
        self.assertEqual(ledger.report()['arms']['B']['pending'],1)
        ledger.review('heldout','A',dict(method='independent_geometry_semantics',status='confirmed',evidence=self.evidence))
        self.assertEqual(ledger.report()['arms']['A']['reviewed'],1)
