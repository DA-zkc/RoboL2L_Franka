import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from .test_contracts import fixture
from task_proposer.evidence import read_loop_snapshot, read_noncanonical_failures

def metric(successes):
    return dict(status='budget_exhausted', final_successes=successes,final_trials=15,
                solve_iterations=None,learning_iterations=8,full_version_limit=8)

class EvidenceTest(unittest.TestCase):
    def arrange(self, directory, *, family='F03', admitted=False, phase='discarded'):
        root=Path(directory)
        def seal(name, value):
            path=root/'branches'/'b'/name;path.parent.mkdir(parents=True,exist_ok=True)
            raw=json.dumps(value).encode();path.write_bytes(raw)
            return {'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()}
        first=seal('v1.json',{'baseline':metric(5),'guided':metric(9),'decision':'ACCEPT'})
        last=seal('v2.json',{'baseline':metric(5),'guided':metric(4),'decision':'ADJUST'})
        state={'phase':phase,'rounds':[{'number':1,'verdict':first},{'number':2,'verdict':last}]}
        entry={'branch':'b','round':1,'verdict':first,'guidance':{'strategic':'fixture','tactical':'fixture'}}
        if admitted:state['admission']=seal('admission.json',entry)
        store=SimpleNamespace(root=root,status=lambda branch: state,library=lambda:[entry] if admitted else [])
        context=fixture('01-inputs.json')
        context['branches']={'b':{'task_id':'external-task','family':family}}
        return store,context,state

    def test_no_admission_retains_baseline_and_missing_guided(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d)
            result=read_loop_snapshot(store,context)
            row=result['feedback_summaries']['task_results'][0]
            self.assertEqual(row['baseline_final']['final_successes'],5)
            self.assertIsNone(row['guided_final'])
            self.assertEqual(row['guided_missing_reason'],'canonical_result_unavailable')
            self.assertFalse(next(f for f in result['task_space']['families'] if f['family']=='F03')['covered'])

    def test_admission_selects_winner_not_last_guided(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d,admitted=True,phase='accepted')
            result=read_loop_snapshot(store,context)
            self.assertEqual(result['feedback_summaries']['task_results'][0]['guided_final']['final_successes'],9)
            provenance=next(e for e in result['feedback_summaries']['evidence_registry'] if e['kind']=='admission')
            self.assertEqual(Path(provenance['artifact']['path']).name,'admission.json')

    def test_mix_does_not_cover_components(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d,family='Mix',admitted=True,phase='accepted')
            result=read_loop_snapshot(store,context)
            covered={f['family'] for f in result['task_space']['families'] if f['covered']}
            self.assertEqual(covered,{'Mix'})

    def test_intermediate_accept_does_not_end_learning_or_cover_family(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d,phase='guided')
            result=read_loop_snapshot(store,context)
            self.assertFalse(result['feedback_summaries']['task_results'][0]['ended'])
            self.assertTrue(all(m['n']==0 for m in result['feedback_summaries']['family_metrics']))

    def test_hash_tamper_is_not_treated_as_a_low_score(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,state=self.arrange(d)
            Path(state['rounds'][0]['verdict']['path']).write_text('{}')
            with self.assertRaises(ValueError):read_loop_snapshot(store,context)

    def test_nonadmitted_candidates_remain_visible_without_invented_interpretation(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,state=self.arrange(d)
            path=Path(d)/'candidate.json';raw=json.dumps({'guidance':{'strategic':'S','tactical':'T'},
                'reconstruction':{'trace':'private path'},'diagnosis':'private diagnosis','audit':'audit'}).encode();path.write_bytes(raw)
            state['rounds'][0]['candidate']={'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()}
            result=read_loop_snapshot(store,context)
            experience=result['ac_experiences'][0]
            self.assertEqual(experience['verification_status'],'no_admission')
            self.assertFalse(experience['final_admission']);self.assertEqual(experience['strategic'],'S')
            self.assertNotIn('private path',json.dumps(result));self.assertEqual(experience['counterexamples'],[])

    def test_production_evidence_sequences_persist_across_polls(self):
        from task_proposer.store import OuterStore
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d)
            context['example_only']=False;journal=OuterStore(Path(d)/'outer.sqlite')
            a=read_loop_snapshot(store,context,journal=journal)
            context['task_history']['snapshot_seq']+=100
            b=read_loop_snapshot(store,context,journal=journal)
            self.assertEqual(a['feedback_summaries']['evidence_registry'],b['feedback_summaries']['evidence_registry'])
            with self.assertRaisesRegex(ValueError,'journal'):read_loop_snapshot(store,context)

    def test_round_failures_are_explicit_unscored_evidence_not_a_canonical_result(self):
        with tempfile.TemporaryDirectory() as d:
            store,context,_=self.arrange(d)
            facts=read_noncanonical_failures(store,context['branches'])
            self.assertEqual({f['evidence_ref'] for f in facts},{'round:b:1','round:b:2'})
            self.assertTrue(all(f['perspective']=='guided' and 'final_successes' not in f for f in facts))
