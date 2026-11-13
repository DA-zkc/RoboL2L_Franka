import os
import tempfile
import time
import unittest
from pathlib import Path


class NativeParallelTests(unittest.TestCase):
    def spec(self,d):
        return dict(directory=str(Path(d)/'budget'),policy=dict(max_scenes=3,max_cpu_tokens=3,max_memory_mib=100,gpu_limits={},reserved_scenes=0,reserved_cpu_tokens=0,reserved_memory_mib=0),scene_memory_mib=10,worker_count=2)

    def pool(self,d,**kwargs):
        from task_generator.native_parallel import NativePool
        return NativePool(initializer='tests.generator.native_parallel_fixture:initialize',payload={'base':7},heartbeat=kwargs.pop('heartbeat',lambda:None),budget=self.spec(d),folder=Path(d)/'process',**kwargs)

    def test_later_fast_success_cannot_override_earlier_success_and_states_are_private(self):
        with tempfile.TemporaryDirectory() as d:
            with self.pool(d) as pool:
                r=pool.evaluate([dict(index=0,delay=.15,passed=True),dict(index=1,passed=True)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda _:self.fail('unexpected serial'),accept=lambda row:row['passed'])
                self.assertEqual(r['selected_index'],0);self.assertEqual(r['selected']['index'],0)
                self.assertNotEqual(r['selected']['pid'],os.getpid())
                self.assertEqual(r['selected']['counter'],1)
                r=pool.evaluate([dict(index=0,delay=.05),dict(index=1,delay=.05)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda _:self.fail('unexpected serial'))
                self.assertEqual([row['index'] for row in r['results']],[0,1])
                self.assertEqual(len({row['pid'] for row in r['results']}),2)
                self.assertTrue(all(row['base']==7 for row in r['results']))
            self.assertEqual(pool.budget.usage()['scenes'],0)

    def test_full_budget_uses_serial_and_does_not_deadlock_or_drop_candidates(self):
        from task_generator.scene_budget import budget_from_spec
        with tempfile.TemporaryDirectory() as d:
            budget=budget_from_spec(self.spec(d));retained=[budget.try_acquire(dict(cpu_tokens=1,memory_mib=10)) for _ in range(2)]
            with self.pool(d) as pool:
                rows=[]
                r=pool.evaluate([dict(index=i) for i in range(5)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda job:rows.append(job['index']) or job)
                self.assertEqual(rows,list(range(5)));self.assertEqual(r['results'],[dict(index=i) for i in range(5)])
            for lease in retained:lease.close()

    def test_nested_worker_runs_in_same_process_without_a_second_pool(self):
        with tempfile.TemporaryDirectory() as d:
            with self.pool(d) as pool:
                r=pool.evaluate([dict(index=0)],handler='tests.generator.native_parallel_fixture:nested',serial=lambda _:self.fail('unexpected serial'))
                self.assertEqual(r['results'][0]['pid'],r['results'][0]['nested_pid'])

    def test_heartbeat_cancellation_and_worker_exception_cleanup(self):
        for failure in ('heartbeat','worker'):
            with self.subTest(failure=failure),tempfile.TemporaryDirectory() as d:
                started=time.monotonic()
                def beat():
                    if failure=='heartbeat' and time.monotonic()-started>.2:raise RuntimeError('cancelled')
                with self.assertRaisesRegex(RuntimeError,'cancelled|fixture worker error'):
                    with self.pool(d,heartbeat=beat) as pool:
                        pool.evaluate([dict(index=0,delay=2 if failure=='heartbeat' else 0,error=failure=='worker')],handler='tests.generator.native_parallel_fixture:handle',serial=lambda _:self.fail('unexpected serial'))
                self.assertEqual(pool.budget.usage()['scenes'],0)
                self.assertTrue(list((Path(d)/'process').glob('worker-*/stdout.log')))

    def test_early_success_reuses_initialized_workers_without_waiting_for_unneeded_work(self):
        with tempfile.TemporaryDirectory() as d:
            with self.pool(d) as pool:
                pool.payload['initializations']=d+'/initialized.txt'
                r=pool.evaluate([dict(index=0,delay=.01,passed=True),dict(index=1,delay=.5)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda job:job,accept=lambda row:row['passed'])
                self.assertEqual(r['selected_index'],0)
                r=pool.evaluate([dict(index=0),dict(index=1)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda job:job)
                self.assertEqual(len(Path(d+'/initialized.txt').read_text().splitlines()),2)

    def test_slow_group_does_not_barrier_other_groups_or_idle_workers(self):
        with tempfile.TemporaryDirectory() as d:
            with self.pool(d) as pool:
                groups={'slow':[dict(index=0,delay=.4,passed=True)],'fast':[dict(index=i,delay=.02,passed=i==3) for i in range(4)]}
                r=pool.evaluate_groups(groups,handler='tests.generator.native_parallel_fixture:handle',serial=lambda _:self.fail('unexpected serial'),accept=lambda group,row:row['passed'])
                self.assertEqual(r['fast']['selected_index'],3)
                self.assertLess(r['fast']['selected']['ended'],r['slow']['selected']['ended'])
