import threading
import unittest
from task_generator import acceptance

class AcceptanceSchedulerTests(unittest.TestCase):
    def test_same_family_jobs_overlap_beyond_business_capacity(self):
        barrier = threading.Barrier(4)
        def run(job):
            barrier.wait(timeout=3)
            return {'status': 'pass', 'case_id': job['case_id']}
        jobs = [dict(case_id=str(i), family='F03', dependencies=[]) for i in range(4)]
        result = acceptance.run_job_graph(jobs, run, slots=4)
        self.assertEqual([r['status'] for r in result], ['pass'] * 4)

    def test_failure_blocks_only_dependents(self):
        called = []
        def run(job):
            called.append(job['case_id'])
            if job['case_id'] == 'bad':
                raise RuntimeError('measurement failed')
            return {'status': 'pass'}
        jobs = [dict(case_id='bad', dependencies=[]),
                dict(case_id='dependent', dependencies=['bad']),
                dict(case_id='independent', dependencies=[])]
        result = acceptance.run_job_graph(jobs, run, slots=2)
        self.assertEqual([r['status'] for r in result], ['fail', 'pending', 'pass'])
        self.assertNotIn('dependent', called)

    def test_cycle_rejected_before_any_execution(self):
        calls = []
        with self.assertRaises(ValueError):
            acceptance.run_job_graph([dict(case_id='a', dependencies=['b']),
                                      dict(case_id='b', dependencies=['a'])],
                                     lambda job: calls.append(job), slots=2)
        self.assertEqual(calls, [])

    def test_resume_reuses_only_unchanged_successful_jobs(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'results.json'
            calls=[]
            jobs=[dict(case_id='a',dependencies=[],version='one')]
            def execute(job):
                calls.append(job['version'])
                return {'status':'pass'}
            acceptance.run_job_graph(jobs,execute,slots=1,checkpoint=out)
            acceptance.run_job_graph(jobs,execute,slots=1,checkpoint=out,resume=True)
            self.assertEqual(calls,['one'])
            jobs[0]['version']='two'
            acceptance.run_job_graph(jobs,execute,slots=1,checkpoint=out,resume=True)
            self.assertEqual(calls,['one','two'])

    def test_resume_invalidates_dependents_when_upstream_changes(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'results.json';calls=[]
            jobs=[dict(case_id='a',dependencies=[],version=1),dict(case_id='b',dependencies=['a'])]
            def run(job):
                calls.append(job['case_id']);return {'status':'pass'}
            acceptance.run_job_graph(jobs,run,slots=2,checkpoint=out)
            jobs[0]['version']=2
            acceptance.run_job_graph(jobs,run,slots=2,checkpoint=out,resume=True)
            self.assertEqual(calls,['a','b','a','b'])

    def test_resume_rechecks_artifact_evidence_before_reusing_success(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'results.json';calls=[]
            jobs=[dict(case_id='a',dependencies=[])]
            def run(job):
                calls.append('a');return {'status':'pass'}
            acceptance.run_job_graph(jobs,run,slots=1,checkpoint=out)
            acceptance.run_job_graph(jobs,run,slots=1,checkpoint=out,resume=True,
                                     validate_cached=lambda job,result: False)
            self.assertEqual(calls,['a','a'])

    def test_capture_jobs_cover_fifteen_seeds_twice_then_assemble(self):
        seeds=list(range(1001,1016))
        jobs=acceptance.registration_jobs('task-a',seeds,dependency='selected')
        captures=[j for j in jobs if j['stage']=='capture_entry']
        self.assertEqual(len(captures),30)
        self.assertEqual({(j['seed'],j['capture_role']) for j in captures},
                         {(seed,role) for seed in seeds for role in ('initial','reopen')})
        self.assertEqual(set(jobs[-1]['dependencies']),{j['case_id'] for j in captures})
        with self.assertRaises(ValueError):
            acceptance.registration_jobs('task-a',seeds[:-1],dependency='selected')

    def test_matrix_requires_all_families_without_limiting_repeat_cases(self):
        from task_proposer.contracts import FAMILIES
        cases=[dict(case_id=f, family=f, config_ref={'path':'config-'+f,'sha256':'0'*64}) for f in sorted(FAMILIES)]
        cases.append(dict(cases[0],case_id='another-same-family'))
        self.assertEqual(len(acceptance.validate_matrix({'cases':cases})),14)
        with self.assertRaisesRegex(ValueError,'missing families'):
            acceptance.validate_matrix({'cases':cases[1:-1]})

    def test_finished_job_can_enqueue_its_own_next_seed_block(self):
        called=[]
        def execute(job):
            called.append(job['case_id']);return {'status':'pass'}
        def expand(job,result):
            if job['case_id']=='prepare':
                return [dict(case_id='seed',dependencies=['prepare'])]
            return []
        rows=acceptance.run_job_graph([dict(case_id='prepare',dependencies=[])],execute,slots=2,expand=expand)
        self.assertEqual(called,['prepare','seed'])
        self.assertEqual([r['case_id'] for r in rows],['prepare','seed'])

    def test_cached_dependent_is_invalid_when_upstream_evidence_is_stale(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'results.json';calls=[]
            jobs=[dict(case_id='a',dependencies=[]),dict(case_id='b',dependencies=['a'])]
            def run(job):
                calls.append(job['case_id']);return {'status':'pass'}
            acceptance.run_job_graph(jobs,run,slots=2,checkpoint=out)
            acceptance.run_job_graph(jobs,run,slots=2,checkpoint=out,resume=True,
                                     validate_cached=lambda job,result:job['case_id']!='a')
            self.assertEqual(calls,['a','b','a','b'])

    def test_resource_limits_do_not_block_other_gpu_jobs(self):
        barrier=threading.Barrier(2)
        jobs=[dict(case_id='a',dependencies=[],resource='gpu0'),
              dict(case_id='b',dependencies=[],resource='gpu0'),
              dict(case_id='c',dependencies=[],resource='gpu1')]
        def execute(job):
            if job['case_id'] in ('a','c'):barrier.wait(timeout=3)
            return {'status':'pass'}
        rows=acceptance.run_job_graph(jobs,execute,slots=3,resources={'gpu0':1,'gpu1':1})
        self.assertTrue(all(r['status']=='pass' for r in rows))

    def test_same_checkpoint_cannot_have_two_active_owners(self):
        import tempfile
        from pathlib import Path
        from concurrent.futures import ThreadPoolExecutor
        entered=threading.Event();release=threading.Event()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'checkpoint.json';jobs=[dict(case_id='one',dependencies=[])]
            def run(job):
                entered.set();release.wait(timeout=3);return {'status':'pass'}
            with ThreadPoolExecutor(max_workers=1) as pool:
                first=pool.submit(acceptance.run_job_graph,jobs,run,slots=1,checkpoint=path)
                self.assertTrue(entered.wait(timeout=3))
                try:
                    with self.assertRaisesRegex(ValueError,'already owned'):
                        acceptance.run_job_graph(jobs,lambda j:{'status':'pass'},slots=1,checkpoint=path)
                finally:release.set()
                first.result()

    def test_ready_tasks_share_dispatch_opportunities(self):
        calls=[]
        jobs=[dict(case_id='a1',task_id='a',dependencies=[]),dict(case_id='a2',task_id='a',dependencies=[]),dict(case_id='b1',task_id='b',dependencies=[])]
        def execute(job):calls.append(job['case_id']);return {'status':'pass'}
        acceptance.run_job_graph(jobs,execute,slots=1)
        self.assertEqual(calls,['a1','b1','a2'])

    def test_dynamic_resume_restores_graph_without_reexecuting_completed_parent(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'checkpoint.json';calls=[]
            def expand(job,result):return [dict(case_id='child',dependencies=['root'])] if job['case_id']=='root' else []
            def first(job):
                calls.append(job['case_id'])
                if job['case_id']=='child':raise KeyboardInterrupt('process interrupted')
                return {'status':'pass'}
            with self.assertRaises(KeyboardInterrupt):acceptance.run_job_graph([dict(case_id='root',dependencies=[],input_versions={'config':'a','runtime':'r','policy':'p'})],first,slots=1,checkpoint=out,expand=expand)
            rows=acceptance.run_job_graph([dict(case_id='root',dependencies=[],input_versions={'config':'a','runtime':'r','policy':'p'})],lambda j:(calls.append(j['case_id']) or {'status':'pass'}),slots=1,checkpoint=out,resume=True,expand=expand)
            self.assertEqual(calls,['root','child','child']);self.assertEqual(len(rows),2)

    def test_dynamic_resume_invalidates_changed_version_and_descendants(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'checkpoint.json';calls=[]
            def expand(job,result):return [dict(case_id='child',dependencies=['root'])] if job['case_id']=='root' else []
            def execute(job):calls.append(job['case_id']);return {'status':'pass'}
            jobs=[dict(case_id='root',dependencies=[],input_versions={'config':'a','runtime':'r','policy':'p'})]
            acceptance.run_job_graph(jobs,execute,slots=1,checkpoint=out,expand=expand)
            jobs[0]['input_versions']['policy']='q'
            acceptance.run_job_graph(jobs,execute,slots=1,checkpoint=out,resume=True,expand=expand)
            self.assertEqual(calls,['root','child','root','child'])

    def test_parallel_restore_obeys_dependency_waves_and_worker_bound(self):
        import tempfile
        from pathlib import Path
        jobs=[dict(case_id='join',dependencies=['a','b','c','d']),
              *[dict(case_id=key,dependencies=['root']) for key in ('a','b','c','d')],
              dict(case_id='root',dependencies=[])]
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'checkpoint.json'
            acceptance.run_job_graph(jobs,lambda j:{'status':'pass'},slots=2,checkpoint=out)
            barrier=threading.Barrier(2);guard=threading.Lock();finished=set();peak=0;active=0;executed=[]
            def validate(job,result):
                nonlocal peak,active
                key=job['case_id']
                with guard:
                    self.assertTrue(set(job['dependencies'])<=finished)
                    active+=1;peak=max(peak,active)
                if key in ('a','b','c','d'):barrier.wait(timeout=3)
                with guard:finished.add(key);active-=1
                return True
            rows=acceptance.run_job_graph(jobs,lambda j:(executed.append(j['case_id']) or {'status':'fail'}),slots=2,
                checkpoint=out,resume=True,restore_workers=2,validate_cached=validate)
            self.assertEqual(executed,[]);self.assertEqual(finished,{j['case_id'] for j in jobs})
            self.assertEqual(peak,2);self.assertEqual([r['status'] for r in rows],['pass']*6)

    def test_parallel_restore_never_recovers_descendants_of_rejected_dynamic_parent(self):
        import tempfile
        from pathlib import Path
        jobs=[dict(case_id=key,dependencies=[]) for key in ('root','other')]
        def expand(job,result):
            return [dict(case_id='child',dependencies=['root'])] if job['case_id']=='root' and result['status']=='pass' else []
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'checkpoint.json'
            acceptance.run_job_graph(jobs,lambda j:{'status':'pass'},slots=2,checkpoint=out,expand=expand)
            checked=[];executed=[]
            def validate(job,result):
                checked.append(job['case_id'])
                if job['case_id']=='root':raise ValueError('evidence identity changed')
                return True
            rows=acceptance.run_job_graph(jobs,lambda j:(executed.append(j['case_id']) or {'status':'fail'}),slots=2,
                checkpoint=out,resume=True,restore_workers=2,validate_cached=validate,expand=expand)
            self.assertEqual(set(checked),{'root','other'});self.assertNotIn('child',checked)
            self.assertEqual(executed,['root']);self.assertEqual([r['status'] for r in rows],['fail','pass'])

    def test_default_restore_stays_serial_on_calling_thread(self):
        import tempfile
        from pathlib import Path
        jobs=[dict(case_id=key,dependencies=[]) for key in ('a','b')]
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'checkpoint.json';calls=[];owner=threading.get_ident()
            acceptance.run_job_graph(jobs,lambda j:{'status':'pass'},slots=2,checkpoint=out)
            def validate(job,result):calls.append((job['case_id'],threading.get_ident()));return True
            acceptance.run_job_graph(jobs,lambda j:self.fail('valid cache reran'),slots=2,checkpoint=out,resume=True,validate_cached=validate)
            self.assertEqual(calls,[('a',owner),('b',owner)])


class DynamicGPUQueueTests(unittest.TestCase):
    def test_thirty_two_ready_jobs_share_all_eight_gpus_despite_same_original_binding(self):
        barrier=threading.Barrier(32);guard=threading.Lock();active={};peak={};seen=[]
        devices={f'gpu{i}':dict(gpu=str(i),egl_device_id=str(i)) for i in range(8)}
        jobs=[dict(case_id=str(i),resource='gpu1',dependencies=[]) for i in range(40)]
        def execute(job):
            from task_generator.native_device import current_execution_device
            device=current_execution_device();resource=job['resource']
            with guard:
                active[resource]=active.get(resource,0)+1
                peak[resource]=max(peak.get(resource,0),active[resource]);seen.append(device)
            try:
                if int(job['case_id'])<32:barrier.wait(timeout=5)
                return dict(status='pass')
            finally:
                with guard:active[resource]-=1
        rows=acceptance.run_job_graph(jobs,execute,slots=32,resources={k:4 for k in devices},execution_devices=devices)
        self.assertEqual([row['status'] for row in rows],['pass']*40)
        self.assertEqual(set(peak),set(devices));self.assertTrue(all(n<=4 for n in peak.values()))
        self.assertTrue(all(row['declared_resource']=='gpu1' for row in rows))
        self.assertEqual({device['gpu'] for device in seen},{str(i) for i in range(8)})
        self.assertTrue(all(job['resource']=='gpu1' for job in jobs))

    def test_dynamic_dispatch_reuses_valid_static_checkpoint_without_relabeling_gpu(self):
        import tempfile,json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'checkpoint.json';jobs=[dict(case_id='old',resource='gpu1',dependencies=[])]
            acceptance.run_job_graph(jobs,lambda j:dict(status='pass',native_device='1'),slots=1,resources={'gpu1':1},checkpoint=path)
            before=json.loads(path.read_text())['results']['old']
            rows=acceptance.run_job_graph(jobs,lambda j:self.fail('valid result reran'),slots=1,resources={'gpu1':1,'gpu0':1},execution_devices={'gpu1':dict(gpu='1'),'gpu0':dict(gpu='0')},checkpoint=path,resume=True)
            self.assertEqual(rows[0],before)

    def test_rejects_device_inventory_that_differs_from_resource_capacity(self):
        with self.assertRaisesRegex(ValueError,'device'):
            acceptance.run_job_graph([],lambda j:dict(status='pass'),slots=1,resources={'gpu0':1},execution_devices={'gpu1':dict(gpu='1')})

class DynamicGPUAdmissionTests(unittest.TestCase):
    def test_memory_blocked_gpu_does_not_block_ready_jobs_on_other_gpu(self):
        calls=[]
        rows=acceptance.run_job_graph([dict(case_id='one',resource='gpu0',dependencies=[])],lambda j:calls.append(j['resource']) or dict(status='pass'),slots=2,resources={'gpu0':1,'gpu4':1},execution_devices={'gpu0':dict(gpu='0'),'gpu4':dict(gpu='4')},resource_admission=lambda resource,occupied:resource=='gpu4')
        self.assertEqual(calls,['gpu4']);self.assertEqual(rows[0]['status'],'pass')

    def test_memory_wait_resumes_when_external_allocation_releases(self):
        import time
        ready=time.monotonic()+.03
        rows=acceptance.run_job_graph([dict(case_id='one',resource='gpu0',dependencies=[])],lambda j:dict(status='pass'),slots=1,resources={'gpu0':1},execution_devices={'gpu0':dict(gpu='0')},resource_admission=lambda resource,occupied:time.monotonic()>=ready)
        self.assertEqual(rows[0]['status'],'pass')

    def test_admission_recheck_can_reject_without_losing_job_or_occupying_slot(self):
        observations=[]
        def gate(resource,occupied):
            observations.append(occupied);return len(observations)!=2
        rows=acceptance.run_job_graph([dict(case_id='one',resource='gpu0',dependencies=[])],lambda j:dict(status='pass'),slots=1,resources={'gpu0':1},execution_devices={'gpu0':dict(gpu='0')},resource_admission=gate)
        self.assertEqual(rows[0]['status'],'pass');self.assertTrue(all(n==0 for n in observations))

    def test_waiting_for_device_preserves_cancellation_heartbeat(self):
        calls=[]
        def heartbeat():
            calls.append(True)
            if len(calls)>1:raise ValueError('lease cancelled during resource wait')
        with self.assertRaisesRegex(ValueError,'cancelled'):
            acceptance.run_job_graph([dict(case_id='one',resource='gpu0',dependencies=[])],lambda j:self.fail('memory-blocked job started'),slots=1,resources={'gpu0':1},execution_devices={'gpu0':dict(gpu='0')},resource_admission=lambda r,n:False,heartbeat=heartbeat)
