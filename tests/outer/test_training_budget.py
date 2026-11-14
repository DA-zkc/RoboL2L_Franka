"""Offline shared training admission: no model API or native scene creation."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from task_generator.scene_budget import SceneBudget, budget_scope
from tests.outer import test_training_runner as host_fixtures


def spec_at(root):
    return dict(directory=str(Path(root)/'budget'),scene_memory_mib=1536,
        policy=dict(max_scenes=72,max_gpu_scenes=28,max_cpu_tokens=72,
            max_memory_mib=131072,gpu_limits={str(i):4 for i in range(1,8)},
            reserved_scenes=0,reserved_cpu_tokens=0,reserved_memory_mib=0))


class TrainingAdmissionTests(unittest.TestCase):
    def test_player_reserves_frozen_workers_and_host_without_double_admission(self):
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder:
            spec=spec_at(folder);budget=SceneBudget(spec['directory'],spec['policy'])
            with budget_scope(spec),training_admission(None,phase='baseline',gpu='2',seed_workers=4,heartbeat=lambda:None) as (receipt,lease):
                usage=budget.usage()
                self.assertEqual((usage['scenes'],usage['cpu_tokens'],usage['gpus']['2']),(5,5,4))
                self.assertEqual(receipt['resources']['gpu_scenes'],4)
                self.assertIsNotNone(lease)
                self.assertIsNone(budget.try_acquire(dict(scenes=1,cpu_tokens=1,memory_mib=1,gpu='2')))
            self.assertEqual(budget.usage()['scenes'],0)

    def test_review_has_zero_gpu_and_frozen_settings_are_never_changed(self):
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder:
            spec=spec_at(folder);before=copy.deepcopy(spec)
            for phase in ('ac','verifier'):
                with training_admission(spec,phase=phase,gpu='7',seed_workers=4,heartbeat=lambda:None) as (receipt,lease):
                    self.assertEqual(receipt['resources'],dict(scenes=1,cpu_tokens=1,memory_mib=1536,gpu=None,gpu_scenes=0))
            self.assertEqual(spec,before)

    def test_capacity_and_caller_scope_drift_reject_before_waiting(self):
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder:
            spec=spec_at(folder)
            for gpu,workers in [('0',4),('1',5),('1',True)]:
                with self.assertRaisesRegex(ValueError,'GPU|worker|capacity'):
                    with training_admission(spec,phase='guided',gpu=gpu,seed_workers=workers,heartbeat=lambda:None):pass
            other=copy.deepcopy(spec);other['directory'] += '-other'
            with budget_scope(other),self.assertRaisesRegex(ValueError,'scope|budget'):
                with training_admission(spec,phase='ac',gpu='1',seed_workers=4,heartbeat=lambda:None):pass
            with self.assertRaisesRegex(ValueError,'budget'):
                with training_admission(None,phase='ac',gpu='1',seed_workers=4,heartbeat=lambda:None):pass

    def test_shared_training_and_tg_resources_contend_in_same_budget(self):
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder:
            spec=spec_at(folder);budget=SceneBudget(spec['directory'],spec['policy'])
            tg=budget.try_acquire(dict(scenes=1,cpu_tokens=1,memory_mib=1536,gpu='3'))
            attempts=[]
            def cancel():
                attempts.append(1)
                if len(attempts)>1:raise RuntimeError('admission cancelled')
            with tg,self.assertRaisesRegex(RuntimeError,'cancelled'):
                with training_admission(spec,phase='baseline',gpu='3',seed_workers=4,heartbeat=cancel):pass
            self.assertEqual(len(attempts),2)
            self.assertEqual(budget.usage()['scenes'],0)

    def test_live_tg_subprocess_blocks_player_until_its_scene_releases(self):
        import subprocess
        import sys
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder:
            spec=spec_at(folder);budget=SceneBudget(spec['directory'],spec['policy'])
            source="from task_generator.scene_budget import SceneBudget;import json,sys;b=SceneBudget(sys.argv[1],json.loads(sys.argv[2]));lease=b.try_acquire(dict(gpu='3',memory_mib=1536));assert lease is not None;print('ready',flush=True);input();lease.close()"
            tg=subprocess.Popen([sys.executable,'-c',source,spec['directory'],json.dumps(spec['policy'])],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                self.assertEqual(tg.stdout.readline().strip(),'ready')
                attempts=[]
                def heartbeat():
                    attempts.append(1)
                    if len(attempts)==2:
                        self.assertEqual(budget.usage()['gpus']['3'],1)
                        tg.stdin.write('release\n');tg.stdin.flush();tg.wait(timeout=5)
                with training_admission(spec,phase='baseline',gpu='3',seed_workers=4,heartbeat=heartbeat):
                    self.assertGreaterEqual(len(attempts),2)
                    self.assertEqual(budget.usage()['gpus']['3'],4)
                self.assertEqual(budget.usage()['scenes'],0)
            finally:
                if tg.poll() is None:tg.kill();tg.wait()
                tg.stdin.close();tg.stdout.close()

    def test_seven_full_player_groups_use_all_28_gpu_slots(self):
        from contextlib import ExitStack
        from task_generator.training_budget import training_admission
        with tempfile.TemporaryDirectory() as folder,ExitStack() as stack:
            spec=spec_at(folder);budget=SceneBudget(spec['directory'],spec['policy'])
            for gpu in range(1,8):
                stack.enter_context(training_admission(spec,phase='guided',gpu=str(gpu),seed_workers=4,heartbeat=lambda:None))
            usage=budget.usage()
            self.assertEqual(sum(usage['gpus'].values()),28)
            self.assertEqual(usage['cpu_tokens'],35)
            self.assertIsNone(budget.try_acquire(dict(gpu='1',memory_mib=1)))
            review=stack.enter_context(training_admission(spec,phase='verifier',gpu='1',seed_workers=4,heartbeat=lambda:None))
            self.assertEqual(review[0]['resources']['gpu_scenes'],0)


class TrainingHostLeaseTests(unittest.TestCase):
    def setUp(self):
        self.fixture=host_fixtures.ExistingTrainingHostTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_real_host_propagates_admission_and_fd_without_logging_secret(self):
        from task_generator.training_budget import training_admission
        case=self.fixture;spec=spec_at(case.root)
        case.codex.write_text(case.codex.read_text()+"\nrequest=json.loads((out.parent/'process-request.json').read_text());reservation=request['resource_reservation'];actual=os.fstat(reservation['fd']);expected=Path(reservation['path']).stat();assert (actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino);assert json.loads(os.environ['TG_NATIVE_SCENE_BUDGET'])==request['resource_admission']['budget']\n")
        with training_admission(spec,phase='baseline',gpu='3',seed_workers=4,heartbeat=lambda:None) as (receipt,lease):
            result=case.run_host(case.host(),resource_admission=receipt,resource_lease=lease)
            execution=json.loads(Path(result['execution']['path']).read_text())
            self.assertEqual(execution['resource_admission'],receipt)
            self.assertEqual(execution['resource_reservation']['path'],str(lease.path))
            self.assertIn('TG_NATIVE_SCENE_BUDGET',execution['environment'])
            self.assertNotIn('never-log-this-test-secret',json.dumps(execution))
        self.assertEqual(SceneBudget(spec['directory'],spec['policy']).usage()['scenes'],0)

    def test_success_reaps_background_descendant_in_a_separate_session(self):
        from task_generator.training_budget import training_admission
        case=self.fixture;spec=spec_at(case.root);pidfile=case.root/'background.pid'
        original=case.codex.read_text()
        prelude="import subprocess,time,sys\nfrom pathlib import Path\nsubprocess.Popen([sys.executable,'-c',%r],start_new_session=True)\nwhile not Path(%r).exists():time.sleep(.01)\n" % (
            "import os,signal,time;from pathlib import Path;signal.signal(signal.SIGTERM,signal.SIG_IGN);Path(%r).write_text(str(os.getpid()));time.sleep(60)" % str(pidfile),str(pidfile))
        case.codex.write_text(original.replace('import json,sys,os',prelude+'import json,sys,os'))
        with training_admission(spec,phase='baseline',gpu='3',seed_workers=4,heartbeat=lambda:None) as (receipt,lease):
            case.run_host(case.host(),resource_admission=receipt,resource_lease=lease)
            status=Path('/proc')/pidfile.read_text()/'stat'
            if status.exists():self.assertEqual(status.read_text().split()[2],'Z')

    def test_cancellation_kills_term_ignoring_descendant_before_lease_release(self):
        from task_generator.training_budget import training_admission
        case=self.fixture;spec=spec_at(case.root);pidfile=case.root/'descendant.pid'
        case.codex.write_text('''#!/usr/bin/env python3
import os,signal,time
from pathlib import Path
pid=os.fork()
if pid==0:
 os.setsid()
 signal.signal(signal.SIGTERM,signal.SIG_IGN)
 Path(%r).write_text(str(os.getpid()))
 while True:time.sleep(.02)
while True:time.sleep(.02)
''' % str(pidfile))
        budget=SceneBudget(spec['directory'],spec['policy'])
        import threading
        from task_generator.scene_budget import cancellation_scope
        cancelled=threading.Event();attempts=[]
        def heartbeat():
            if pidfile.exists():
                cancelled.set();attempts.append(1)
                if len(attempts)>2:raise RuntimeError('cancellation event ignored')
        with training_admission(spec,phase='baseline',gpu='3',seed_workers=4,heartbeat=lambda:None) as (receipt,lease):
            with cancellation_scope(cancelled),self.assertRaisesRegex(RuntimeError,'cancelled by shared scheduler'):
                case.run_host(case.host(),resource_admission=receipt,resource_lease=lease,heartbeat=heartbeat)
            pid=int(pidfile.read_text());status=Path('/proc')/str(pid)/'stat'
            if status.exists():self.assertEqual(status.read_text().split()[2],'Z')
            self.assertEqual(budget.usage()['gpus']['3'],4)
        self.assertEqual(budget.usage()['gpus']['3'],0)


if __name__=='__main__':unittest.main()
