"""Real base layouts drive soft queue ordering, never geometric admission."""
import copy
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from .test_contracts import fixture
from task_proposer.store import OuterStore


def config(task_id='first', offset=0.):
    value=fixture('05-generator-resolved.json')['config']
    value['definition']['task_id']=task_id
    value['initialization_parameters'][0]['position_m'][0]+=offset
    return value


def reserve(store, batch, tasks):
    entries=[]
    for i, task in enumerate(tasks):
        definition=task['definition']
        entries.append(dict(task_id=definition['task_id'],family=definition['family'],purpose=definition['purpose'],gap_id=definition['gap_id'],semantic_fingerprint='pending'))
    # Unrelated fixture families supply the other binding slots, without layouts.
    for i, family in enumerate(('F01','F02')):
        entries.append(dict(task_id=f'{batch}-other-{i}',family=family,purpose='coverage',gap_id='other',semantic_fingerprint='other'))
    store.reserve_batch(batch,entries)
    with store.transaction(write=True) as db:
        db.execute("UPDATE tasks SET state='skipped' WHERE family IN ('F01','F02')")


class LayoutHistoryTests(unittest.TestCase):
    def test_layout_distance_observes_orientation_relative_positions_and_roles(self):
        from task_proposer.layout import layout_distance
        a=config();b=copy.deepcopy(a)
        self.assertEqual(layout_distance(a,b),0.)
        b['initialization_parameters'][0]['rpy_rad'][2]=.6
        self.assertGreater(layout_distance(a,b),0.)
        b=copy.deepcopy(a);b['initialization_parameters'][0]['position_m'][0]+=.2
        self.assertGreater(layout_distance(a,b),0.)
        # Seed spread is not base-layout diversity.
        b=copy.deepcopy(a);b['initialization_parameters'][0]['position_radius_m']*=2
        self.assertEqual(layout_distance(a,b),0.)
        b=copy.deepcopy(a);b['definition']['entities'][0]['role']='distractor'
        self.assertIsNone(layout_distance(a,b))
        b=copy.deepcopy(a);b['initialization_parameters'].reverse()
        self.assertEqual(layout_distance(a,b),0.)
        b=copy.deepcopy(a);b['initialization_parameters'][0]['rpy_rad'][2]=2*math.pi
        self.assertAlmostEqual(layout_distance(a,b),0.)

    def test_persisted_cross_batch_ranking_keeps_new_gap_and_ignores_question_wording(self):
        with tempfile.TemporaryDirectory() as d:
            store=OuterStore(Path(d)/'outer.sqlite')
            a=config();reserve(store,'a',[a]);store.record_layout(a)
            with store.transaction(write=True) as db:db.execute("UPDATE tasks SET state='delivered' WHERE task_id='first'")
            near=config('near',.001);far=config('far',.2);new=config('new-gap',.002)
            new['definition']['gap_id']='registered-other-gap'
            # Rewording alone cannot escape same-condition redundancy.
            near['definition']['learning_intent']['question']='A totally rephrased question'
            near['definition']['learning_intent']['condition_delta']='A rewritten condition sentence'
            for batch, value in [('b',near),('c',far),('d',new)]:
                reserve(store,batch,[value]);store.record_layout(value)
            reopened=OuterStore(store.path)
            first=reopened.take_worker('one');self.assertEqual(first['task_id'],'new-gap')
            second=reopened.take_worker('two');self.assertEqual(second['task_id'],'far')
            third=reopened.take_worker('three');self.assertEqual(third['task_id'],'near')
            self.assertEqual({r['task_id'] for r in reopened.layout_history()},{'first','near','far','new-gap'})

    def test_exact_layout_duplicate_rejected_but_new_orientation_and_distribution_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            store=OuterStore(Path(d)/'outer.sqlite');a=config();reserve(store,'a',[a]);store.record_layout(a)
            same=config('renamed');reserve(store,'b',[same])
            with self.assertRaisesRegex(ValueError,'exact duplicate resolved task'):store.record_layout(same)
            self.assertEqual([r['task_id'] for r in store.layout_history()],['first'])
            changed=config('rotated');changed['initialization_parameters'][0]['rpy_rad'][2]=.2
            reserve(store,'c',[changed]);store.record_layout(changed)
            spread=config('spread');spread['initialization_parameters'][0]['position_radius_m']*=.5
            reserve(store,'d',[spread]);store.record_layout(spread)
            store.record_layout(changed)  # immutable replay
            changed['initialization_parameters'][0]['position_m'][0]+=.01
            with self.assertRaisesRegex(ValueError,'layout changed'):store.record_layout(changed)

    def test_historical_serializer_cannot_generate_production_results_by_default(self):
        script=Path(__file__).parents[2]/'.test-temp/agent-proposer-six-v1/acceptance-candidates/resolve-agent-simulation.py'
        if not script.exists():self.skipTest('historical local evidence is not distributed')
        result=subprocess.run([sys.executable,str(script)],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('historical regression',result.stderr)
        with tempfile.TemporaryDirectory() as d:
            result=subprocess.run([sys.executable,str(script),'--historical-regression','--out',d],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            import json
            outputs=list(Path(d).glob('*.generator-result.raw.json'))
            self.assertEqual(len(outputs),6)
            for path in outputs:
                value=json.loads(path.read_text())
                self.assertTrue(value['example_only']);self.assertTrue(value['config']['example_only'])
                self.assertTrue(value['config']['definition']['example_only'])
                from task_proposer.contracts import validate_document
                with self.assertRaisesRegex(ValueError,'example'):
                    validate_document('generator_result_v1',value)

    def test_sampler_keeps_resolved_centers_headings_and_relations_authoritative(self):
        # Characterize the existing runtime rather than rewriting poses for diversity.
        import random
        from runtime_plugins.tg_generated_env.native_domain import sample_initialization
        from runtime_plugins.tg_generated_env.initialization import observe_initial_relations
        value=config();parameters=value['initialization_parameters']
        parameters[0].update(position_m=[.17,-.23,.91],rpy_rad=[.1,-.2,.7],position_radius_m=0.,rotation_radius_rad=0.)
        before=copy.deepcopy(parameters)
        for seed in range(15):
            result=sample_initialization(parameters,random.Random(seed))
            self.assertEqual(result[0]['position_m'],[.17,-.23,.91])
            self.assertEqual(result[0]['rpy_rad'],[.1,-.2,.7])
        self.assertEqual(parameters,before)
        relations=value['definition']['scene']['relations'];original=copy.deepcopy(relations)
        observed=observe_initial_relations(relations,lambda kind,subject,target:False)
        self.assertTrue(all(not r['satisfied'] for r in observed));self.assertEqual(relations,original)

    def test_layout_reranking_does_not_preempt_a_running_lease(self):
        with tempfile.TemporaryDirectory() as d:
            store=OuterStore(Path(d)/'outer.sqlite');a=config();reserve(store,'a',[a]);store.record_layout(a)
            lease=store.take_worker('already-running')
            b=config('next',.1);reserve(store,'b',[b]);store.record_layout(b)
            self.assertEqual(store.take_worker('next-worker')['task_id'],'next')
            row=next(t for t in store.snapshot()['tasks'] if t['task_id']=='first')
            self.assertEqual(row['lease_token'],lease['token'])
            store.finish_worker(lease,'generated')

    def test_question_codes_and_condition_structure_retain_transfer_value(self):
        from task_proposer.layout import layout_priorities
        first=config('first');wording=config('wording',.001);question=config('question',.002);condition=config('condition',.003)
        wording['definition']['learning_intent']['question']='Changed wording only'
        question['definition']['learning_intent']['question_code']='L3'
        condition['definition']['initialization']['required_initial_conditions'].append('other_source_condition')
        records={c['definition']['task_id']:c for c in (first,wording,question,condition)}
        tasks={tid:dict(state='reserved',proposal_seq=index) for index,tid in enumerate(records)}
        priorities=layout_priorities(records,tasks)
        self.assertGreater(priorities['wording'],priorities['question'])
        self.assertEqual(priorities['question'],priorities['condition'])
