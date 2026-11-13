import tempfile
import unittest
from threading import Barrier
from task_generator.scene_budget import SceneBudget, runtime_scene_budget, scene_resources

class SplitBudgetTests(unittest.TestCase):
    def spec(self, root):
        return runtime_scene_budget({'native_parallel':dict(cpu_only_workers=True,workers=4,max_scenes=80,max_cpu_tokens=80,max_memory_mib=200000,gpu_limits={'0':32,'1':32},reserve_worker_groups=True)},root)

    def test_cpu_workers_do_not_consume_gpu_slots_and_group_is_atomic(self):
        with tempfile.TemporaryDirectory() as root:
            spec=self.spec(root);budget=SceneBudget(spec['directory'],spec['policy']);leases=[]
            try:
                for _ in range(16):
                    lease=budget.try_acquire(scene_resources(spec,gpu='0',scenes=5,gpu_scenes=1))
                    self.assertIsNotNone(lease);leases.append(lease)
                self.assertEqual(budget.usage()['scenes'],80)
                self.assertEqual(budget.usage()['gpus']['0'],16)
                self.assertIsNone(budget.try_acquire(scene_resources(spec,gpu='0',scenes=5,gpu_scenes=1)))
                parent=leases[0].try_borrow();children=[leases[0].try_borrow(cpu_only=True) for _ in range(4)]
                self.assertEqual(parent.resources['gpu'],'0')
                self.assertTrue(all(c is not None and c.resources['gpu'] is None for c in children))
                self.assertIsNone(leases[0].try_borrow())
                self.assertIsNone(leases[0].try_borrow(cpu_only=True))
                for l in [parent,*children]:l.close()
            finally:
                for l in leases:l.close()
            self.assertEqual(budget.usage()['cpu_tokens'],0)

    def test_gpu_global_32_limit_remains_independent(self):
        with tempfile.TemporaryDirectory() as root:
            spec=self.spec(root);spec['policy']['max_memory_mib']=1000000
            budget=SceneBudget(spec['directory'],spec['policy']);leases=[]
            try:
                for _ in range(32):leases.append(budget.try_acquire(scene_resources(spec,gpu='0')))
                self.assertTrue(all(leases))
                self.assertIsNone(budget.try_acquire(scene_resources(spec,gpu='1')))
                cpu=budget.try_acquire(scene_resources(spec));self.assertIsNotNone(cpu);cpu.close()
            finally:
                for l in leases:
                    if l:l.close()

    def test_scheduler_can_run_eight_seeds_with_four_workers_each(self):
        from task_generator.acceptance import run_job_graph
        with tempfile.TemporaryDirectory() as root:
            spec=self.spec(root);gate=Barrier(8)
            def run(job):gate.wait(timeout=5);return dict(status='pass')
            rows=run_job_graph([dict(case_id=str(i),stage='seed',resource='gpu0') for i in range(8)],run,slots=8,resources={'gpu0':32},execution_devices={'gpu0':{'gpu':'0'}},scene_budget=spec)
            self.assertTrue(all(r['status']=='pass' for r in rows))
