"""Independent candidate jobs preserve finite-search ordering and evidence."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch


class GraspJobDecompositionTests(unittest.TestCase):
    def test_serial_iterator_keeps_failed_ik_records_and_original_success_order(self):
        from task_generator.native_candidates import iter_native_grasp_candidates
        candidates=[{'candidate_id':str(i)} for i in range(4)]
        prepared={'candidates':candidates}
        seen=[]
        def evaluate(context,search,candidate,**kwargs):
            seen.append(candidate['candidate_id'])
            record=dict(candidate_id=candidate['candidate_id'],ik={'status':'unknown' if len(seen)==1 else 'pass'},closure_samples=[] if len(seen)==1 else [{'bilateral':[True,True]}])
            grasp=None if len(seen)==1 else dict(status='pass',candidate=candidate)
            return dict(record=record,grasp=grasp)
        attempts=[]
        with patch('task_generator.native_candidates.prepare_native_grasp_search',return_value=prepared),patch('task_generator.native_candidates.evaluate_native_grasp_candidate',side_effect=evaluate):
            results=list(iter_native_grasp_candidates(SimpleNamespace(), 'payload',joint_values={},parameters={},closure_samples=8,heartbeat=lambda:None,attempts=attempts))
        self.assertEqual(seen,['0','1','2','3'])
        self.assertEqual([r['candidate']['candidate_id'] for r in results],['1','2','3'])
        self.assertEqual([r['candidate_id'] for r in attempts],seen)
        self.assertEqual([r['samples_checked'] for r in results],[1,2,3])

    def test_iterator_remains_lazy_and_stops_at_the_original_first_contact(self):
        from task_generator.native_candidates import iter_native_grasp_candidates
        prepared={'candidates':[{'candidate_id':str(i)} for i in range(5)]}
        def evaluate(context,search,candidate,**kwargs):
            return {'record':{'candidate_id':candidate['candidate_id'],'closure_samples':[{}]},'grasp':{'status':'pass','candidate':candidate}}
        with patch('task_generator.native_candidates.prepare_native_grasp_search',return_value=prepared),patch('task_generator.native_candidates.evaluate_native_grasp_candidate',side_effect=evaluate) as check:
            first=next(iter_native_grasp_candidates(SimpleNamespace(),'payload',joint_values={},parameters={},closure_samples=8,heartbeat=lambda:None))
        self.assertEqual(first['candidate']['candidate_id'],'0')
        self.assertEqual(check.call_count,1)


class OrderedLocalEvidenceTests(unittest.TestCase):
    def test_first_success_uses_original_order_and_keeps_all_prior_failures(self):
        from task_generator.local_parallel import reduce_local_results
        def row(index,path='unknown',key='pass',sweep='unknown'):
            return dict(record={'candidate_id':str(index),'closure_samples':[{}]},row=dict(grasp={'candidate':{'candidate_id':str(index)}},key_poses={'status':key},local_path={'status':path},object_sweep={'status':sweep}))
        results=[{'record':{'candidate_id':'0','ik':{'status':'unknown'}},'row':None},row(1),row(2,'pass',sweep='pass')]
        reduced=reduce_local_results(results,kind='target')
        self.assertEqual(reduced['selected']['grasp']['candidate']['candidate_id'],'2')
        self.assertEqual([r['candidate_id'] for r in reduced['attempts']],['0','1','2'])
        self.assertEqual(reduced['selected']['grasp']['samples_checked'],2)
        self.assertEqual(len(reduced['local_attempts']),2)

    def test_miss_keeps_first_contact_fallback_and_later_independent_ik(self):
        from task_generator.local_parallel import reduce_local_results
        results=[]
        for index,key in enumerate(('unknown','pass')):
            results.append(dict(record={'candidate_id':str(index),'closure_samples':[{}]},row=dict(grasp={'candidate':{'candidate_id':str(index)}},key_poses={'status':key,'qpos':[index]},local_path={'status':'unknown'},object_sweep={'status':'unknown'})))
        reduced=reduce_local_results(results,kind='target')
        self.assertIsNone(reduced['selected'])
        self.assertEqual(reduced['fallback']['grasp']['candidate']['candidate_id'],'0')
        self.assertEqual(reduced['best_key']['qpos'],[1])
        self.assertEqual(len(reduced['attempts']),2)

    def test_target_direction_reset_keeps_per_direction_grasp_sampling_scope(self):
        from task_generator.local_parallel import reduce_local_results
        results=[]
        for interval in (0,1):
            for index in range(2):
                results.append(dict(interval_index=interval,record={'candidate_id':str(index),'closure_samples':[{}]},row=dict(grasp={'candidate':{'candidate_id':str(index)}},key_poses={'status':'pass'},local_path={'status':'unknown'},object_sweep={'status':'unknown'})))
        result=reduce_local_results(results,kind='target')
        self.assertEqual(len(result['fallback']['grasp']['attempts']),2)
        self.assertEqual(len(result['local_attempts']),4)
        self.assertEqual(len(result['attempts']),4)


class IndependentStageJobTests(unittest.TestCase):
    def test_every_condition_geometry_is_kept_and_stage_hold_is_not_duplicated(self):
        from task_generator.local_parallel import stage_check_jobs
        group=[dict(id='a',predicate='stack_stable'),dict(id='b',predicate='joint_in_state'),dict(id='c',predicate='pushed_to_region')]
        jobs=stage_check_jobs(group,before_state=[1.],target_state=[2.],target={'status':'pass'},morphology={},physics={},search={'push_probe':{'duration_s':1.}},kinematics={},precision={},needs_hold=True)
        self.assertEqual([(j['kind'],j.get('condition',{}).get('id')) for j in jobs],[('geometry','a'),('geometry','b'),('geometry','c'),('hold',None)])
        self.assertEqual(jobs[-1]['conditions'],group)
        self.assertEqual(jobs[-1]['integration_state'],[1.])
        self.assertTrue(all(j['integration_state']==[2.] for j in jobs[:-1]))

    def test_non_grasp_process_jobs_are_independent_but_keep_original_protocol(self):
        from task_generator.local_parallel import stage_process_jobs
        group=[dict(id='a',predicate='stack_stable'),dict(id='b',predicate='joint_in_state'),dict(id='c',predicate='pushed_to_region')]
        precision={c['id']:{'parameters':{'tolerance':.1}} for c in group}
        protocol={'duration_s':1.,'translation_per_control_m':.005}
        jobs=stage_process_jobs(group,before_state=[1.],target={'status':'pass'},morphology={},precision=precision,protocol=protocol)
        self.assertEqual([(j['kind'],j['condition']['id']) for j in jobs],[('mechanism','b'),('push','c')])
        self.assertIs(jobs[1]['protocol'],protocol)
        self.assertEqual(jobs[1]['parameters'],precision['c']['parameters'])

    def test_group_coordinator_keeps_all_candidate_domains_and_original_first_success(self):
        from task_generator.local_parallel import evaluate_local_groups
        class Pool:
            def evaluate_groups(self,groups,*,handler,serial,accept):
                self.groups=groups;result={}
                for name,jobs in groups.items():
                    rows=[];selected=None;index=None
                    for job in jobs:
                        path='pass' if name=='fast' and job['index']==1 else 'unknown'
                        row=dict(record={'candidate_id':str(job['index']),'closure_samples':[{}]},row=dict(grasp={'candidate':{'candidate_id':str(job['index'])}},key_poses={'status':'pass'},local_path={'status':path}))
                        rows.append(row)
                        if accept(name,row):selected=row;index=job['index'];break
                    result[name]=dict(results=rows,selected=selected,selected_index=index)
                return result
        groups={name:{'kind':'source','jobs':[{'branch':name,'index':i} for i in range(7)]} for name in ('fast','miss')}
        pool=Pool();rows=evaluate_local_groups(None,pool,groups,heartbeat=lambda:None)
        self.assertEqual(list(pool.groups),['fast','miss'])
        self.assertTrue(all([job['index'] for job in jobs]==list(range(7)) for jobs in pool.groups.values()))
        self.assertEqual(rows['fast']['selected']['grasp']['candidate']['candidate_id'],'1')
        self.assertIsNone(rows['miss']['selected'])
        self.assertEqual(len(rows['miss']['attempts']),7)
