import copy
import unittest
from .test_contracts import fixture
from task_proposer.scheduler import allocate_slots

class SchedulerTest(unittest.TestCase):
    def test_one_uncovered_then_success_then_efficiency(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps']
        result=allocate_slots(s,g)
        self.assertEqual(result['status'],'allocated')
        self.assertEqual([x['family'] for x in result['slots']],['F01','F03','F09'])

    def test_invented_gap_rejected(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps']
        g[0]['gap_id']='new-made-up-id'
        with self.assertRaises(ValueError):allocate_slots(s,g)

    def test_model_omission_cannot_override_machine_coverage_priority(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps'][1:]
        result=allocate_slots(s,g)
        self.assertEqual(result['status'],'allocated')
        self.assertEqual(result['slots'][0]['family'],'F01')

    def test_unavailable_families_do_not_make_up_third_slot(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps']
        next(x for x in s['task_space']['families'] if x['family']=='F09')['capability_status']='candidate_only'
        result=allocate_slots(s,g)
        self.assertEqual(result['status'],'waiting_for_task_space')
        self.assertEqual(result['slots'],[])

    def test_old_five_precedes_new_ten_and_efficiency(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps']
        for f in s['task_space']['families']:f['covered']=True
        candidates={x['family']:x for x in s['feedback_summaries']['gap_candidates']}
        analysis={x['family']:x for x in g}
        for family,purpose in [('F01','efficiency_transfer'),('F03','success'),('F09','success')]:
            candidates[family]['purpose']=analysis[family]['purpose']=purpose
            candidates[family]['perspective']='guided'
        candidates['F03']['last_response_seq']=10
        candidates['F09']['last_evidence_seq']=99
        for r in s['feedback_summaries']['task_results']:
            if r['guided_final']:
                m=r['guided_final'];m.update(status='budget_exhausted',solve_iterations=None,final_successes=5 if r['family']=='F03' else 10)
        result=allocate_slots(s,g)
        self.assertEqual([x['family'] for x in result['slots']],['F03','F09','F01'])

    def test_repeated_questions_do_not_duplicate_family(self):
        s=fixture('01-inputs.json');g=fixture('02-coverage.json')['gaps']
        g.append(copy.deepcopy(g[1]))
        result=allocate_slots(s,g)
        self.assertEqual(len({x['family'] for x in result['slots']}),3)

    def test_efficiency_uses_slowest_supported_solved_task_independent_of_order(self):
        s=fixture('01-inputs.json');analysis=fixture('02-coverage.json')['gaps']
        for f in s['task_space']['families']:f['covered']=True
        rows=[]
        base=copy.deepcopy(s['feedback_summaries']['task_results'][1])
        for f,times in [('F03',[1,8]),('F09',[5]),('F01',[2])]:
            candidate=next(g for g in s['feedback_summaries']['gap_candidates'] if g['family']==f)
            candidate.update(purpose='efficiency_transfer',perspective='guided',evidence_refs=[])
            next(g for g in analysis if g['family']==f)['purpose']='efficiency_transfer'
            for count in times:
                row=copy.deepcopy(base);row.update(task_id=f'{f}-{count}',family=f)
                row['guided_final'].update(solve_iterations=count,evidence_ref=f'metric:{f}:{count}')
                candidate['evidence_refs'].append(row['guided_final']['evidence_ref']);rows.append(row)
        for order in (rows,list(reversed(rows))):
            s['feedback_summaries']['task_results']=order
            self.assertEqual([x['family'] for x in allocate_slots(s,analysis)['slots']],['F03','F09','F01'])
