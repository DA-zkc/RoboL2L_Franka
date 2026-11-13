from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import threading
import subprocess
import sys
import time
import unittest


class JointSceneBudgetTests(unittest.TestCase):
    def spec(self,d):
        return dict(directory=d,policy=dict(max_scenes=32,max_cpu_tokens=32,max_memory_mib=64000,gpu_limits={str(i):5 for i in range(8)},reserved_scenes=0,reserved_cpu_tokens=0,reserved_memory_mib=0),scene_memory_mib=100,worker_count=4,reserve_worker_groups=True)

    def test_six_complete_groups_plus_two_light_jobs_fill_32_atomically(self):
        from task_generator.scene_budget import SceneBudget
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d);b=SceneBudget(d,spec['policy']);leases=[]
            try:
                for i in range(6):leases.append(b.try_acquire(dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu=str(i))))
                self.assertTrue(all(leases));self.assertEqual(b.usage()['scenes'],30)
                self.assertIsNone(b.try_acquire(dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu='6')))
                leases.extend(b.try_acquire(dict(cpu_tokens=1,memory_mib=100,gpu='6')) for _ in range(2))
                self.assertTrue(all(leases));self.assertEqual(b.usage()['scenes'],32)
                self.assertIsNone(b.try_acquire(dict(cpu_tokens=1,memory_mib=100,gpu='7')))
            finally:
                for lease in leases:
                    if lease:lease.close()

    def test_group_borrows_only_its_five_preallocated_slots_without_double_charge(self):
        from task_generator.scene_budget import SceneBudget,group_scope,allocate_child_scene
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d);b=SceneBudget(d,spec['policy']);reservation=b.try_acquire(dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu='0'));borrowed=[]
            try:
                with group_scope(reservation):
                    for _ in range(5):
                        lease,env=allocate_child_scene({'TG_NATIVE_SCENE_BUDGET':json.dumps(spec),'MUJOCO_EGL_DEVICE_ID':'0'},lambda:None);borrowed.append(lease)
                        self.assertEqual(env['MUJOCO_EGL_DEVICE_ID'],'0')
                    self.assertEqual(b.usage()['scenes'],5)
                    self.assertIsNone(reservation.try_borrow())
                self.assertEqual(len({lease.fileno() for lease in borrowed}),5)
                self.assertTrue(all(reservation.fileno() in lease.inherited_fds() for lease in borrowed))
            finally:
                for lease in borrowed:lease.close()
                reservation.close()

    def test_scheduler_reserves_heavy_groups_before_any_parent_starts_and_picks_free_gpu(self):
        from task_generator.acceptance import run_job_graph
        from task_generator.scene_budget import current_scene_group,budget_from_spec
        from task_generator.native_device import current_execution_device
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d);gate=threading.Barrier(6);seen=[];guard=threading.Lock()
            jobs=[dict(case_id=str(i),dependencies=[],stage='seed',resource='gpu0') for i in range(7)]
            def execute(job):
                group=current_scene_group();device=current_execution_device()
                self.assertEqual(group.resources['scenes'],5)
                with guard:
                    seen.append((job['case_id'],device['gpu'],budget_from_spec(spec).usage()['scenes']))
                    first=len(seen)<=6
                if first:gate.wait(timeout=5)
                return dict(status='pass')
            rows=run_job_graph(jobs,execute,slots=32,resources={'gpu'+str(i):5 for i in range(8)},execution_devices={'gpu'+str(i):{'gpu':str(i)} for i in range(8)},scene_budget=spec)
            self.assertEqual(len(rows),7)
            self.assertEqual(len({gpu for _,gpu,_ in seen[:6]}),6)
            self.assertTrue(all(count<=32 for _,_,count in seen))
            self.assertEqual(budget_from_spec(spec).usage()['scenes'],0)

    def test_calibration_collect_seed_has_same_weight_and_cross_gpu_borrow_rejected(self):
        from task_generator.scene_budget import native_job_scene_slots,SceneBudget,group_scope,allocate_child_scene
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d)
            self.assertEqual(native_job_scene_slots({'stage':'collect','collection_stage':'seed'},spec),5)
            self.assertEqual(native_job_scene_slots({'stage':'collect','collection_stage':'global'},spec),1)
            group=SceneBudget(d,spec['policy']).try_acquire(dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu='0'))
            try:
                with group_scope(group),self.assertRaisesRegex(ValueError,'GPU'):
                    allocate_child_scene({'TG_NATIVE_SCENE_BUDGET':json.dumps(spec),'MUJOCO_EGL_DEVICE_ID':'1'},lambda:None)
            finally:group.close()

    def test_two_schedulers_share_global_budget_and_wait_cancellably_for_release(self):
        from task_generator.acceptance import run_job_graph
        from task_generator.scene_budget import budget_from_spec
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d);spec['policy']['max_scenes']=5;spec['policy']['max_cpu_tokens']=5
            occupied=threading.Event();release=threading.Event();beats=[];ran=[]
            devices={'gpu0':{'gpu':'0'},'gpu1':{'gpu':'1'}}
            def first(job):occupied.set();release.wait(timeout=3);return dict(status='pass')
            def second(job):ran.append(True);return dict(status='pass')
            kwargs=dict(slots=32,resources={'gpu0':5,'gpu1':5},execution_devices=devices,scene_budget=spec)
            with ThreadPoolExecutor(2) as pool:
                a=pool.submit(run_job_graph,[dict(case_id='a',stage='seed',resource='gpu0')],first,**kwargs)
                self.assertTrue(occupied.wait(timeout=3))
                b=pool.submit(run_job_graph,[dict(case_id='b',stage='seed',resource='gpu0')],second,heartbeat=lambda:beats.append(time.monotonic()),**kwargs)
                time.sleep(.3);self.assertFalse(ran);release.set()
                self.assertEqual(a.result(timeout=3)[0]['status'],'pass');self.assertEqual(b.result(timeout=3)[0]['status'],'pass')
            self.assertGreaterEqual(len(beats),2);self.assertEqual(budget_from_spec(spec).usage()['scenes'],0)

    def test_child_holds_entire_group_after_owner_death_and_cancellation_releases(self):
        import signal
        from task_generator.scene_budget import budget_from_spec
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d)
            script="""import json,os,subprocess,sys
from task_generator.scene_budget import budget_from_spec,group_scope,allocate_child_scene
s=json.loads(sys.argv[1]);g=budget_from_spec(s).try_acquire(dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu='0'))
with group_scope(g):l,e=allocate_child_scene({'TG_NATIVE_SCENE_BUDGET':json.dumps(s),'MUJOCO_EGL_DEVICE_ID':'0'},lambda:None)
p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'],env=dict(os.environ,**e),pass_fds=l.inherited_fds(),stdout=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
print(p.pid,flush=True);sys.stdin.readline()
"""
            parent=subprocess.Popen([sys.executable,'-c',script,json.dumps(spec)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True);child=None
            try:
                child=int(parent.stdout.readline());parent.kill();parent.wait(timeout=3)
                self.assertEqual(budget_from_spec(spec).usage()['scenes'],5)
                os.kill(child,signal.SIGTERM);child=None
                until=time.monotonic()+3
                while budget_from_spec(spec).usage()['scenes'] and time.monotonic()<until:time.sleep(.01)
                self.assertEqual(budget_from_spec(spec).usage()['scenes'],0)
            finally:
                if parent.poll() is None:parent.kill();parent.wait()
                if child:os.kill(child,signal.SIGTERM)
                parent.stdin.close();parent.stdout.close()

    def test_scheduler_heartbeat_cancels_owned_native_tree_and_releases_group(self):
        from task_generator.acceptance import run_job_graph
        from task_generator.native_device import execution_environment
        from task_generator.native_process import run_serial
        from task_generator.scene_budget import budget_from_spec
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d);started=Path(d)/'started.json'
            program="import json,os,pathlib,subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); pathlib.Path(sys.argv[1]).write_text(json.dumps([os.getpid(),p.pid])); time.sleep(30)"
            def execute(job):
                env=dict(os.environ,**execution_environment({'gpu':'7','egl_device_id':'7'}))
                run_serial([sys.executable,'-c',program,str(started)],cwd=d,env=env,folder=Path(d)/'process',heartbeat=lambda:None,poll_seconds=.01)
                return dict(status='pass')
            def beat():
                if started.exists():raise RuntimeError('joint scheduler cancelled')
            with self.assertRaisesRegex(RuntimeError,'joint scheduler cancelled'):
                run_job_graph([dict(case_id='one',stage='seed',resource='gpu0')],execute,slots=32,resources={'gpu0':5},execution_devices={'gpu0':{'gpu':'0'}},scene_budget=spec,heartbeat=beat)
            until=time.monotonic()+3
            while budget_from_spec(spec).usage()['scenes'] and time.monotonic()<until:time.sleep(.01)
            self.assertEqual(budget_from_spec(spec).usage()['scenes'],0)
            for pid in json.loads(started.read_text()):
                try:os.kill(pid,0)
                except ProcessLookupError:continue
                stat=Path('/proc')/str(pid)/'stat'
                self.assertTrue(stat.exists() and stat.read_text().split(') ',1)[1].startswith('Z'),'cancelled owned process remains live')

    def test_submit_failure_releases_group_before_returning(self):
        from unittest.mock import patch
        from task_generator.acceptance import run_job_graph
        from task_generator.scene_budget import budget_from_spec
        with tempfile.TemporaryDirectory() as d:
            spec=self.spec(d)
            with patch('task_generator.acceptance.ThreadPoolExecutor.submit',side_effect=RuntimeError('submit failed')):
                with self.assertRaisesRegex(RuntimeError,'submit failed'):
                    run_job_graph([dict(case_id='one',stage='seed',resource='gpu0')],lambda job:dict(status='pass'),slots=32,resources={'gpu0':5},execution_devices={'gpu0':{'gpu':'0'}},scene_budget=spec)
            self.assertEqual(budget_from_spec(spec).usage()['scenes'],0)

    def test_gpu_memory_gate_reserves_five_scene_estimates_for_one_group(self):
        from types import SimpleNamespace
        from task_generator.native_device import GPUMemoryAdmission
        gate=GPUMemoryAdmission({'gpu0':{'gpu':'0'}},reserve_mib=1000,per_scene_mib=1000,run=lambda *a,**k:SimpleNamespace(stdout='0, 9000\n'))
        self.assertTrue(hasattr(gate,'admit_weight'),'joint memory admission must charge the complete group')
        self.assertTrue(gate.admit_weight('gpu0',0,5));gate.reserve_weight('gpu0','first',5)
        self.assertFalse(gate.admit_weight('gpu0',5,5))
        self.assertTrue(gate.admit_weight('gpu0',5,1))
        gate.release('gpu0','first');self.assertTrue(gate.admit_weight('gpu0',0,5))
