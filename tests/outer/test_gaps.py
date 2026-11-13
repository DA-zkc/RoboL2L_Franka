import copy
import unittest
from .test_contracts import fixture
from task_proposer.gaps import reduce_gaps, gap_key


class GapsTest(unittest.TestCase):
    def snapshot(self):
        s=fixture('01-inputs.json')
        s['feedback_summaries']['gap_candidates']=[]
        s['feedback_summaries']['task_results']=[]
        s['feedback_summaries']['evidence_registry']=[]
        s['task_history']['tasks']=[]
        for f in s['task_space']['families']:f['covered']=False
        return s

    def result(self,s,task,score,seq,perspective='guided',conditions=('shape:cup','layout:clear'),responding=None):
        eid=f'metric:{task}:{perspective}'
        s['feedback_summaries']['evidence_registry'].append(dict(id=eid,kind='metric',seq=seq,summary='fact',artifact=None))
        s['feedback_summaries']['task_results'].append(dict(task_id=task,family='F03',ended=True,
            baseline_final=None,guided_final=None,guided_missing_reason=None,admitted=False,round_evidence_refs=[]))
        s['feedback_summaries']['task_results'][-1][perspective+'_final']=dict(status='budget_exhausted',
            final_successes=score,final_trials=15,solve_iterations=None,learning_iterations=8,full_version_limit=8,evidence_ref=eid)
        s['task_history']['tasks'].append(dict(task_id=task,family='F03',purpose='success' if responding else 'coverage',
            gap_id=responding or 'old-coverage',proposal_seq=seq-1,updated_seq=seq))
        return {task:list(conditions)}

    def test_cold_start_has_thirteen_stable_coverage_keys(self):
        s=self.snapshot();g=reduce_gaps(s,{})
        self.assertEqual(len(g),13)
        self.assertEqual({x['purpose'] for x in g},{'coverage'})
        s['task_history']['snapshot_seq']+=5
        self.assertEqual(g,reduce_gaps(s,{},g))
        self.assertEqual(gap_key('F03','success','guided',['b','a']),gap_key('F03','success','guided',['a','b','a']))

    def test_only_final_admission_covers_and_mix_is_independent(self):
        s=self.snapshot();old=reduce_gaps(s,{})
        mix=next(f for f in s['task_space']['families'] if f['family']=='Mix')
        mix.update(covered=True,coverage_evidence_refs=['admission:mix'])
        s['feedback_summaries']['evidence_registry'].append(dict(id='admission:mix',kind='admission',seq=101,summary='final',artifact=None))
        g=reduce_gaps(s,{},old)
        self.assertEqual([x['family'] for x in g if x['state']=='resolved'],['Mix'])

    def test_same_condition_response_closes_and_later_failure_reopens(self):
        s=self.snapshot();conditions=self.result(s,'bad',5,10)
        g=reduce_gaps(s,conditions);bad=next(x for x in g if x['purpose']=='success')
        key=bad['gap_id'];bad['last_response_seq']=12;bad['state']='responded'
        conditions.update(self.result(s,'good',14,20,responding=key))
        g=reduce_gaps(s,conditions,g);resolved=next(x for x in g if x['gap_id']==key)
        self.assertEqual(resolved['state'],'resolved')
        self.assertEqual(resolved['resolution_evidence_refs'],['metric:good:guided'])
        self.assertEqual(len(s['feedback_summaries']['task_results']),2)
        conditions.update(self.result(s,'bad-again',9,30))
        g=reduce_gaps(s,conditions,g);opened=next(x for x in g if x['gap_id']==key)
        self.assertEqual(opened['state'],'open')
        self.assertEqual(opened['first_seen_seq'],10)
        self.assertEqual(opened['last_evidence_seq'],30)
        self.assertEqual(opened['resolution_evidence_refs'],[])

    def test_different_condition_perspective_missing_and_nonresponse_cannot_close(self):
        for variant in ('condition','perspective','missing','nonresponse'):
            with self.subTest(variant=variant):
                s=self.snapshot();conditions=self.result(s,'bad',5,10)
                g=reduce_gaps(s,conditions);key=next(x['gap_id'] for x in g if x['purpose']=='success')
                conditions.update(self.result(s,'other',15,20,
                    perspective='baseline' if variant=='perspective' else 'guided',
                    conditions=('shape:other',) if variant=='condition' else ('shape:cup','layout:clear'),
                    responding=None if variant=='nonresponse' else key))
                if variant=='missing':s['feedback_summaries']['task_results'][-1]['guided_final']=None
                result=next(x for x in reduce_gaps(s,conditions,g) if x['gap_id']==key)
                self.assertNotEqual(result['state'],'resolved')

    def test_missing_condition_is_not_invented_from_prose(self):
        s=self.snapshot();self.result(s,'bad',5,10)
        with self.assertRaisesRegex(ValueError,'condition'):reduce_gaps(s,{})

    def test_replay_is_idempotent_and_does_not_mutate_input(self):
        s=self.snapshot();c=self.result(s,'bad',5,10);before=copy.deepcopy(s)
        first=reduce_gaps(s,c);second=reduce_gaps(s,c,first)
        self.assertEqual(first,second);self.assertEqual(s,before)

    def test_noncanonical_failure_opens_unscored_gap_and_same_bucket_terminal_response_closes(self):
        s=self.snapshot();s['feedback_summaries']['evidence_registry'].append(dict(id='round:b:1',kind='round',seq=10,summary='noncanonical failure',artifact=None))
        c={'unfinished':['shape:cup','layout:clear']}
        facts=[dict(task_id='unfinished',family='F03',perspective='guided',evidence_ref='round:b:1')]
        gaps=reduce_gaps(s,c,noncanonical_failures=facts)
        g=next(x for x in gaps if x['purpose']=='success')
        self.assertEqual(g['evidence_refs'],['round:b:1']);self.assertEqual(g['perspective'],'guided')
        self.assertEqual(s['feedback_summaries']['task_results'],[])
        c.update(self.result(s,'response',14,20,responding=g['gap_id']))
        self.assertEqual(next(x for x in reduce_gaps(s,c,noncanonical_failures=facts) if x['gap_id']==g['gap_id'])['state'],'resolved')
