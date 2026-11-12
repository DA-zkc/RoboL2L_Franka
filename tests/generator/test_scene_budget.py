import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest


class SceneBudgetTests(unittest.TestCase):
    def policy(self, **changes):
        return dict(max_scenes=2, max_cpu_tokens=2, max_memory_mib=100,
                    gpu_limits={'0': 1, '1': 1}, reserved_scenes=0,
                    reserved_cpu_tokens=0, reserved_memory_mib=0, **changes)

    def test_combined_limits_and_release_are_real_cross_process_locks(self):
        from task_generator.scene_budget import SceneBudget
        with tempfile.TemporaryDirectory() as d:
            budget = SceneBudget(d, self.policy())
            one = budget.try_acquire(dict(cpu_tokens=1, memory_mib=60, gpu='0'))
            self.assertIsNotNone(one)
            self.assertIsNone(budget.try_acquire(dict(cpu_tokens=1, memory_mib=50, gpu='1')))
            self.assertIsNone(budget.try_acquire(dict(cpu_tokens=1, memory_mib=20, gpu='0')))
            script = """import json,sys
from task_generator.scene_budget import SceneBudget
b=SceneBudget(sys.argv[1],json.loads(sys.argv[2]))
l=b.try_acquire(dict(cpu_tokens=1,memory_mib=20,gpu='1'))
print(l is not None,flush=True)
sys.stdin.readline()
"""
            child = subprocess.Popen([sys.executable, '-c', script, d, json.dumps(self.policy())],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), 'True')
                self.assertIsNone(budget.try_acquire(dict(cpu_tokens=1, memory_mib=1)))
                child.kill();child.wait(timeout=5)
                two = budget.try_acquire(dict(cpu_tokens=1, memory_mib=40, gpu='1'))
                self.assertIsNotNone(two)
                two.close();one.close()
                self.assertEqual(budget.usage()['scenes'], 0)
            finally:
                if child.poll() is None:child.kill();child.wait()
                child.stdin.close();child.stdout.close();one.close()

    def test_same_directory_rejects_different_capacity_and_over32(self):
        from task_generator.scene_budget import SceneBudget
        with tempfile.TemporaryDirectory() as d:
            SceneBudget(d, self.policy())
            other=self.policy();other['max_scenes']=3
            with self.assertRaisesRegex(ValueError, 'policy'):
                SceneBudget(d, other)
        with tempfile.TemporaryDirectory() as d:
            p=self.policy();p['max_scenes']=33
            with self.assertRaisesRegex(ValueError, '32'):
                SceneBudget(d,p)

    def test_full_budget_wait_remains_cancellable_and_never_drops_owner(self):
        from task_generator.scene_budget import SceneBudget
        with tempfile.TemporaryDirectory() as d:
            p=self.policy();p['reserved_scenes']=1
            b=SceneBudget(d,p);one=b.try_acquire(dict(cpu_tokens=1,memory_mib=1))
            self.assertIsNotNone(one)
            def cancelled():raise RuntimeError('cancelled')
            try:
                with self.assertRaisesRegex(RuntimeError,'cancelled'):
                    b.acquire(dict(cpu_tokens=1,memory_mib=1),heartbeat=cancelled)
                self.assertEqual(b.usage()['scenes'],2)
            finally:one.close()

    def test_budget_context_is_isolated_between_simultaneous_threads(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from task_generator.scene_budget import budget_scope,current_budget_spec
        gate=Barrier(2)
        def run(value):
            with budget_scope(value):gate.wait();return current_budget_spec()
        with ThreadPoolExecutor(2) as pool:
            a=pool.submit(run,{'worker_count':2});b=pool.submit(run,{'worker_count':3})
            self.assertEqual(a.result(),{'worker_count':2});self.assertEqual(b.result(),{'worker_count':3})
        self.assertIsNone(current_budget_spec())

    def test_actual_native_spawn_routes_share_budget_and_inherit_live_lease(self):
        from concurrent.futures import ThreadPoolExecutor
        from task_generator.native_process import run_serial
        from task_generator.scene_budget import ENV,SceneBudget
        with tempfile.TemporaryDirectory() as d:
            p=self.policy();p['max_scenes']=1;p['max_cpu_tokens']=1
            spec=dict(directory=d+'/budget',policy=p,scene_memory_mib=10,worker_count=4)
            program="import os,time,json; fd=int(os.environ['TG_NATIVE_SCENE_LEASE_FD']); os.fstat(fd); a=time.monotonic(); time.sleep(.1); print(json.dumps([a,time.monotonic()]))"
            env=dict(os.environ,**{ENV:json.dumps(spec)})
            def run(index):
                folder=pathlib.Path(d)/str(index)
                run_serial([sys.executable,'-c',program],cwd=d,env=env,folder=folder,heartbeat=lambda:None,poll_seconds=.01)
                return json.loads((folder/'stdout.log').read_text())
            with ThreadPoolExecutor(2) as pool:
                a=pool.submit(run,0);b=pool.submit(run,1);a,b=sorted([a.result(),b.result()])
            self.assertLessEqual(a[1],b[0])
            self.assertEqual(SceneBudget(spec['directory'],p).usage()['scenes'],0)
            self.assertNotIn('TG_NATIVE_SCENE_LEASE_FD',env)

    def test_parent_death_keeps_both_request_owner_and_scene_lease_in_live_child(self):
        import fcntl
        import signal
        import time
        from task_generator.scene_budget import SceneBudget
        with tempfile.TemporaryDirectory() as d:
            script="""import fcntl,json,pathlib,subprocess,sys
from task_generator.scene_budget import SceneBudget
root=pathlib.Path(sys.argv[1]);owner=(root/'owner.lock').open('a');fcntl.flock(owner,fcntl.LOCK_EX)
b=SceneBudget(root/'budget',json.loads(sys.argv[2]));lease=b.try_acquire(dict(cpu_tokens=1,memory_mib=1))
child=subprocess.Popen([sys.executable,'-c','import os,time; time.sleep(30)'],pass_fds=(owner.fileno(),lease.fileno()),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
print(json.dumps(dict(pid=child.pid,lease=str(lease.path))),flush=True)
sys.stdin.readline()
"""
            parent=subprocess.Popen([sys.executable,'-c',script,d,json.dumps(self.policy())],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            child=None
            try:
                receipt=json.loads(parent.stdout.readline());child=receipt['pid']
                parent.kill();parent.wait(timeout=5)
                for path in (pathlib.Path(d)/'owner.lock',pathlib.Path(receipt['lease'])):
                    with path.open('a') as contender:
                        with self.assertRaises(BlockingIOError):fcntl.flock(contender,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertEqual(SceneBudget(d+'/budget',self.policy()).usage()['scenes'],1)
                os.kill(child,signal.SIGTERM);child=None
                until=time.monotonic()+3
                while SceneBudget(d+'/budget',self.policy()).usage()['scenes'] and time.monotonic()<until:time.sleep(.01)
                self.assertEqual(SceneBudget(d+'/budget',self.policy()).usage()['scenes'],0)
            finally:
                if parent.poll() is None:parent.kill();parent.wait()
                if child is not None:os.kill(child,signal.SIGTERM)
                parent.stdin.close();parent.stdout.close()

    def test_shared_graph_supplies_budget_in_worker_thread_context(self):
        from task_generator.acceptance import run_job_graph
        from task_generator.scene_budget import current_budget_spec
        spec={'worker_count':4,'directory':'/test-budget'}
        def execute(job):return dict(status='pass',budget=current_budget_spec())
        rows=run_job_graph([dict(case_id=str(i),dependencies=[]) for i in range(2)],execute,slots=2,scene_budget=spec)
        self.assertTrue(all(row['budget']==spec for row in rows))
        self.assertIsNone(current_budget_spec())
