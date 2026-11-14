"""The compute boundary rejects unbound requests before launching any simulator."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from player.journal import Ledger
try:
    from task_generator.player_compute import PlayerComputeBroker
    from runtime_plugins import player_compute_client
except ImportError:
    PlayerComputeBroker = None
    player_compute_client = None


class PlayerComputeTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(PlayerComputeBroker, 'Player compute transport is not implemented')
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.work = self.root/'work'; self.work.mkdir()
        self.task = self.work/'libero-pro'/'suite'/'task_3'; (self.task/'code').mkdir(parents=True)
        self.runtime = self.root/'runtime'; self.runtime.mkdir()
        self.audit = self.root/'audit'; self.audit.mkdir()
        self.registry = self.runtime/'registry.json'; self.registry.write_text('{}')
        self.owner = (self.root/'owner').open('w+'); self.addCleanup(self.owner.close)
        self.reservation = (self.root/'lease').open('w+')
        self.addCleanup(self.reservation.close)
        resources = dict(scenes=5,cpu_tokens=5,memory_mib=500,gpu='2',gpu_scenes=4)
        self.reservation.write(json.dumps({'resources':resources})); self.reservation.flush()
        self.request = dict(work=str(self.work),runtime_root=str(self.runtime),gpu='2',owner_fd=self.owner.fileno(),
            registry=dict(path=str(self.registry),sha256=hashlib.sha256(b'{}').hexdigest()),
            import_binding={'python':str(self.runtime/'.venv-libero/bin/python'),'code_root':str(self.root),
                            'main':{'root':str(self.root),'files':{}},'imports':{}},
            resource_admission=dict(phase='baseline',seed_workers=4,resources=resources,budget={'directory':str(self.root)}),
            resource_reservation=dict(path=str(self.root/'lease'),fd=self.reservation.fileno()),
            compute_contract=dict(benchmark='libero-pro',suite='suite',task_id=3,dev_seeds=[51,52],unseen_seeds=[66,67],seed_workers=4))
        self.env = dict(PATH=os.environ.get('PATH',''),RATS_ISAAC_API_KEY='not-for-backend',
                        OPENAI_API_KEY='not-for-backend',TG_PLAYER_HARNESS_TRANSPORT='no recursion',
                        TG_TRAINING_PROCESS_OWNER='phase-owner')
        self.program = self.task/'code'/'v00_program.py'; self.program.write_text('result = 1\n')
        self.argv = ['run-batch','--benchmark','libero-pro','--suite','suite','--task-id','3',
                     '--seeds','51-52','--program',str(self.program),'--output-root',str(self.task/'output'/'v00'),
                     '--flat-run-dir','--init-mode','seeded','--workers','2','--log-dir',str(self.task/'logs'/'v00'),
                     '--results-jsonl',str(self.task/'results'/'v00.jsonl')]
        self.ledger = Ledger(self.task,{})
        self.record(self.argv)
        self.calls = []

    def record(self, argv):
        return self.ledger.append('run','v00',dict(command=[str(self.runtime/'.venv-libero/bin/cap-harness'),*argv],
            program=dict(path='code/v00_program.py',sha256=hashlib.sha256(self.program.read_bytes()).hexdigest()),
            phase='sweep',seeds=[51,52],seeds_arg='51-52',lint_rules='aspire-runtime',selected_version=None,worker_contract={'configured':4,'effective':2,'receipt':'debug/worker-receipts/test.json'},
            output_root='output/v00',log_dir='logs/v00',results_jsonl='results/v00.jsonl'))

    def runner(self, command, **options):
        # A real subprocess exposes the backend's received environment and fd lifetime.
        self.calls.append((command,options))
        source = "import os,json; print(json.dumps({'gpu':os.environ['CUDA_VISIBLE_DEVICES'],'secret':os.environ.get('OPENAI_API_KEY'),'transport':os.environ.get('TG_PLAYER_HARNESS_TRANSPORT'),'owner':os.environ.get('TG_TRAINING_PROCESS_OWNER')}))"
        return subprocess.Popen([sys.executable,'-c',source], **options)

    def broker(self, **kwargs):
        broker=PlayerComputeBroker(self.request,self.env,self.audit,
            program_check=kwargs.pop('program_check',lambda path,benchmark: None),
            runner=kwargs.pop('runner',self.runner),
            backend_command=kwargs.pop('backend_command',self.backend_command),**kwargs)
        broker._read_player_events=lambda task:Ledger(task,{}).read()
        return broker

    def backend_command(self, request, native, original_program, work_fd, snapshot_fd, inherited_fds):
        self.assertEqual(original_program,str(self.program) if native[3]=='run-batch' else native[native.index('--program')+1])
        self.assertEqual(os.read(snapshot_fd,65536),Path(original_program).read_bytes())
        os.lseek(snapshot_fd,0,os.SEEK_SET)
        return native,(*inherited_fds,work_fd,snapshot_fd)

    def wait(self, broker, key):
        for _ in range(300):
            result=broker.status(key)
            if result['state'] not in ('running','pending'):return result
            time.sleep(.01)
        self.fail('backend did not finish')

    def test_fixed_backend_and_environment_have_no_client_command_or_secrets(self):
        with self.broker() as broker:
            result=self.wait(broker,broker.submit('a'*32,self.argv)['id'])
            self.assertEqual(result['returncode'],0)
            observed=json.loads(result['stdout'])
            self.assertEqual(observed,{'gpu':'2','secret':None,'transport':None,'owner':'phase-owner'})
            command,options=self.calls[0]
            self.assertEqual(command[:3],[str(self.runtime/'.venv-libero/bin/python'),'-c','from cap_harness.cli import main; raise SystemExit(main())'])
            self.assertTrue({self.owner.fileno(),self.reservation.fileno()}.issubset(options['pass_fds']))
            self.assertEqual(len(options['pass_fds']),4)
            self.assertEqual(command[3:],self.argv)
            self.assertNotIn('token',json.dumps(broker.receipt))

    def test_ledger_reader_works_without_player_in_host_import_path(self):
        broker=self.broker()
        broker._bindings()
        broker.python=sys.executable
        broker.request['import_binding']['main']['root']=str(Path(__file__).resolve().parents[2])
        reader=getattr(PlayerComputeBroker,'_read_player_events',None)
        self.assertIsNotNone(reader,'read the official ledger using its bound interpreter environment')
        original_run=subprocess.run
        def isolated_run(argv,**options):
            # The child starts outside the checkout; only the explicit verified
            # main binding can make the original Player package importable.
            options['cwd']=self.runtime
            result=original_run(argv,**options)
            result.stdout='native startup notice\n'+result.stdout
            return result
        with patch('task_generator.player_compute.subprocess.run',side_effect=isolated_run):
            self.assertEqual(reader(broker,self.task),self.ledger.read())
        with patch('task_generator.player_compute.subprocess.run',side_effect=subprocess.TimeoutExpired('reader',60)):
            with self.assertRaisesRegex(ValueError,'ledger reader timed out'):
                reader(broker,self.task)

    def test_task_workers_seeds_gpu_and_unknown_flags_are_rejected(self):
        with self.broker() as broker:
            for flag,value in [('--task-id','4'),('--workers','4'),('--seeds','66-67'),('--gpu','3'),('--config','bad'),('--output-root','/tmp/escape')]:
                argv=self.argv[:]
                if flag in argv:argv[argv.index(flag)+1]=value
                else:argv += [flag,value]
                with self.subTest(flag=flag),self.assertRaises(ValueError):broker.submit('b'*32,argv)
            self.assertEqual(self.calls,[])

    def test_equals_flags_supported_but_duplicates_rejected(self):
        argv=self.argv[:]; index=argv.index('--task-id'); argv[index:index+2]=['--task-id=3']
        self.record(argv)
        with self.broker() as broker:
            self.assertEqual(self.wait(broker,broker.submit('a'*32,argv)['id'])['returncode'],0)
            for extra in [['--workers=2'],['--program='+str(self.program)],['--gpu=2']]:
                with self.assertRaises(ValueError):broker.submit('b'*32,argv+extra)

    def test_unrecorded_command_changed_program_and_bad_ast_never_launch(self):
        with self.broker() as broker:
            argv=self.argv+['--no-videos']
            with self.assertRaisesRegex(ValueError,'ledger'):broker.submit('a'*32,argv)
            self.program.write_text('result = 2\n')
            with self.assertRaisesRegex(ValueError,'program'):broker.submit('a'*32,self.argv)
        self.program.write_text('result = 1\n')
        def bad_ast(path,benchmark):raise ValueError('official validator refused AST')
        with self.broker(program_check=bad_ast) as broker:
            with self.assertRaisesRegex(ValueError,'AST'):broker.submit('a'*32,self.argv)
        self.assertEqual(self.calls,[])

    def test_symlink_program_output_and_ledger_escape_are_rejected(self):
        outside=self.root/'outside'; outside.mkdir()
        (self.task/'output').symlink_to(outside,target_is_directory=True)
        with self.broker() as broker:
            with self.assertRaisesRegex(ValueError,'symlink'):broker.submit('a'*32,self.argv)
        (self.task/'output').unlink()
        original=self.program.read_bytes(); self.program.unlink(); (outside/'program.py').write_bytes(original)
        self.program.symlink_to(outside/'program.py')
        with self.broker() as broker:
            with self.assertRaisesRegex(ValueError,'symlink'):broker.submit('a'*32,self.argv)

    def test_repeated_submission_executes_once_and_id_cannot_change(self):
        with self.broker() as broker:
            first=broker.submit('a'*32,self.argv)
            second=broker.submit('a'*32,self.argv)
            self.assertEqual(first['id'],second['id'])
            result=self.wait(broker,'a'*32)
            self.assertEqual(broker.submit('a'*32,self.argv)['returncode'],result['returncode'])
            with self.assertRaises(ValueError):broker.submit('a'*32,self.argv+['--no-videos'])
        self.assertEqual(len(self.calls),1)
        with self.broker() as broker:
            self.assertEqual(broker.submit('a'*32,self.argv)['state'],'completed')
        self.assertEqual(len(self.calls),1)

    def test_phase_busy_rejects_second_job_and_close_reaps_backend(self):
        def sleeping(command,**options):
            child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)'],**options)
            self.calls.append(child); return child
        broker=self.broker(runner=sleeping);broker.start()
        broker.submit('a'*32,self.argv)
        for _ in range(100):
            if self.calls:break
            time.sleep(.01)
        with self.assertRaisesRegex(ValueError,'busy'):broker.submit('b'*32,self.argv)
        broker.close(); self.assertIsNotNone(self.calls[0].poll())
        self.assertEqual(broker.status('a'*32)['state'],'cancelled')

    def test_unknown_persisted_running_job_requires_reconciliation(self):
        with self.broker() as broker:
            self.wait(broker,broker.submit('a'*32,self.argv)['id'])
        path=self.audit/'player-compute'/'jobs'/('a'*32+'.json')
        record=json.loads(path.read_text());record['state']='running';path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,'unresolved'):self.broker().start()
        self.assertEqual(len(self.calls),1)

    def test_probe_requires_dev_seed_snapshot_and_official_validation(self):
        probe=self.task/'code'/'probe_state.py'; probe.write_text('result = 3\n')
        argv=['run','--benchmark','libero-pro','--suite','suite','--task-id','3','--seed','51',
              '--program',str(probe),'--output-root',str(self.task/'debug/explore'),'--flat-run-dir',
              '--no-videos','--init-mode','seeded']
        with self.broker() as broker:
            with self.assertRaisesRegex(ValueError,'snapshot'):broker.submit('a'*32,argv)
            snapshot=self.task/'debug/explore/programs'/(hashlib.sha256(probe.read_bytes()).hexdigest()[:12]+'_'+probe.name)
            snapshot.parent.mkdir(parents=True);snapshot.write_bytes(probe.read_bytes())
            result=self.wait(broker,broker.submit('a'*32,argv)['id']);self.assertEqual(result['returncode'],0)
            argv[argv.index('--seed')+1]='66'
            with self.assertRaises(ValueError):broker.submit('b'*32,argv)

    def test_official_max_steps_is_supported_with_a_bounded_limit(self):
        self.argv += ['--max-steps','1000'];self.record(self.argv)
        with self.broker() as broker:
            result=self.wait(broker,broker.submit('a'*32,self.argv)['id'])
            self.assertEqual(result['returncode'],0)
            for value in ('0','-1','1001','not-an-integer'):
                argv=[*self.argv[:-1],value];self.record(argv)
                with self.subTest(value=value),self.assertRaisesRegex(ValueError,'step limit'):
                    broker.submit('b'*32,argv)

    def test_device_scoped_egl_backend_removes_inherited_cuda_filter(self):
        uuid='GPU-911c8766-af3a-a2bd-1c0a-cfb078e61661'
        self.request['compute_sandbox']=dict(cuda_visible_devices=None,egl_device_id=0,
            gpu_uuid=uuid,physical_gpu='2',device_scope='single_assigned_gpu',visible_gpu_uuids=[uuid])
        self.env['CUDA_VISIBLE_DEVICES']='wrong-inherited-filter'
        broker=self.broker()
        broker._bindings()
        env=broker._backend_environment('test')
        self.assertNotIn('CUDA_VISIBLE_DEVICES',env)
        self.assertEqual(env['MUJOCO_EGL_DEVICE_ID'],'0')
        self.request['compute_sandbox']['visible_gpu_uuids'].append('another-gpu')
        with self.assertRaisesRegex(ValueError,'single assigned'):self.broker()._bindings()

    def test_admission_registry_and_live_reservation_are_mandatory(self):
        for key,value in [('gpu','0'),('resource_admission',None),('compute_contract',None)]:
            prior=self.request[key];self.request[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):self.broker().start()
            self.request[key]=prior
        self.registry.write_text('{"changed":true}')
        with self.assertRaisesRegex(ValueError,'hash'):self.broker().start()

    def test_client_http_roundtrip_and_bad_token_are_rejected(self):
        with self.broker() as broker:
            environment=broker.start()
            output=io.StringIO()
            with patch.dict(os.environ,environment),contextlib.redirect_stdout(output):
                self.assertEqual(player_compute_client.main(self.argv),0)
            self.assertEqual(json.loads(output.getvalue())['gpu'],'2')
            bad=json.loads(environment['TG_PLAYER_HARNESS_TRANSPORT']);bad['token']='incorrect'
            with patch.dict(os.environ,{'TG_PLAYER_HARNESS_TRANSPORT':json.dumps(bad)}),contextlib.redirect_stderr(io.StringIO()):
                self.assertNotEqual(player_compute_client.main(self.argv),0)


    def test_batch_ledger_event_cannot_execute_twice_under_new_submission_id(self):
        with self.broker() as broker:
            self.wait(broker,broker.submit('a'*32,self.argv)['id'])
            with self.assertRaisesRegex(ValueError,'already'):broker.submit('b'*32,self.argv)
        self.assertEqual(len(self.calls),1)

    def test_backend_preserves_original_argv_and_exact_artifact_bytes(self):
        raw=b'{"nested_hash":"ab12", "run_dir":"original/episode"}\n'
        def artifact_runner(command,**options):
            self.assertEqual(command[3:],self.argv)
            out=command[command.index('--output-root')+1]
            source="from pathlib import Path; out=Path("+repr(out)+"); out.mkdir(parents=True); (out/'episode.json').write_bytes("+repr(raw)+")"
            return subprocess.Popen([sys.executable,'-c',source],**options)
        with self.broker(runner=artifact_runner) as broker:
            result=self.wait(broker,broker.submit('a'*32,self.argv)['id'])
            self.assertEqual(result['returncode'],0)
            self.assertEqual((self.task/'output/v00/episode.json').read_bytes(),raw)

    def test_production_requires_a_verified_gpu_sandbox_binding(self):
        with self.assertRaisesRegex(ValueError,'sandbox'):
            PlayerComputeBroker(self.request,self.env,self.audit).start()

    def native_fixture(self):
        binary=self.runtime/'.venv-libero/bin/python';binary.parent.mkdir(parents=True)
        binary.symlink_to(sys.executable)
        source=self.runtime/'src/cap_harness';source.mkdir(parents=True)
        (source/'__init__.py').write_text('')
        repo=str(Path(__file__).resolve().parents[2])
        self.request['import_binding']['code_root']=repo
        self.request['import_binding']['main']['root']=repo
        return source

    def test_default_validator_requires_official_runtime_and_rejects_unsafe_source(self):
        source=self.native_fixture()
        with PlayerComputeBroker(self.request,self.env,self.audit,runner=self.runner,backend_command=self.backend_command) as broker:
            with self.assertRaisesRegex(ValueError,'official runtime AST'):broker.submit('a'*32,self.argv)
        (source/'runtime.py').write_text("import ast\nALLOWED_IMPORTS={'math'}\n_SAFE_BUILTINS={'print','str','__import__'}\n_SAFE_CONSTRUCTORS={}\nclass _ProgramValidator(ast.NodeVisitor):\n _forbidden_nodes=(ast.With,ast.ImportFrom)\n def visit_Import(self,node):\n  raise ValueError('imports forbidden by official test validator')\n")
        with PlayerComputeBroker(self.request,self.env,self.audit,runner=self.runner,backend_command=self.backend_command) as broker:
            self.assertEqual(self.wait(broker,broker.submit('b'*32,self.argv)['id'])['returncode'],0)
        probe=self.task/'code/probe_unsafe.py';probe.write_text('import math\nresult = 1\n')
        sha=hashlib.sha256(probe.read_bytes()).hexdigest()
        snapshot=self.task/'debug/explore/programs'/(sha[:12]+'_'+probe.name)
        snapshot.parent.mkdir(parents=True);snapshot.write_bytes(probe.read_bytes())
        argv=['run','--benchmark','libero-pro','--suite','suite','--task-id','3','--seed','51',
              '--program',str(probe),'--output-root',str(self.task/'debug/explore'),'--flat-run-dir','--no-videos','--init-mode','seeded']
        with PlayerComputeBroker(self.request,self.env,self.audit,runner=self.runner,backend_command=self.backend_command) as broker:
            with self.assertRaisesRegex(ValueError,'official runtime AST'):broker.submit('c'*32,argv)
        self.assertEqual(len(self.calls),1)

    @unittest.skipUnless(Path('/proc').is_dir(),'Linux process ownership inventory')
    def test_close_reaps_backend_descendant_that_starts_a_new_session(self):
        pid_file=self.audit/'descendant.pid'
        def detached(command,**options):
            source="import os,subprocess,sys,time; from pathlib import Path; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)'],start_new_session=True); Path("+repr(str(pid_file))+").write_text(str(p.pid)); time.sleep(90)"
            return subprocess.Popen([sys.executable,'-c',source],**options)
        broker=self.broker(runner=detached);broker.start();broker.submit('a'*32,self.argv)
        for _ in range(300):
            if pid_file.exists():break
            time.sleep(.01)
        self.assertTrue(pid_file.exists());pid=int(pid_file.read_text())
        broker.close()
        try:
            state=(Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[0]
        except FileNotFoundError:
            state=None
        self.assertIn(state,(None,'Z'))


    def test_client_retries_dropped_submit_response_without_duplicate_execution(self):
        from urllib.error import URLError
        from urllib.request import ProxyHandler, build_opener
        real=build_opener(ProxyHandler({}))
        payloads=[]
        class DropFirstResponse:
            def open(inner,request,**kwargs):
                payloads.append(json.loads(request.data))
                response=real.open(request,**kwargs)
                if len(payloads)==1:
                    response.read();response.close()
                    raise URLError('response lost after submission')
                return response
        with self.broker() as broker:
            with patch.dict(os.environ,broker.start()),patch.object(player_compute_client,'build_opener',lambda *args:DropFirstResponse()),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(player_compute_client.main(self.argv),0)
        self.assertEqual(payloads[0],payloads[1])
        self.assertEqual(len(self.calls),1)


    def test_cancel_stops_owned_backend_before_acknowledging(self):
        def sleeping(command,**options):
            child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)'],**options)
            self.calls.append(child);return child
        with self.broker(runner=sleeping) as broker:
            broker.submit('a'*32,self.argv)
            for _ in range(100):
                if self.calls:break
                time.sleep(.01)
            result=broker.cancel('a'*32)
            self.assertEqual(result['state'],'cancelled')
            self.assertIsNotNone(self.calls[0].poll())
            self.assertEqual(broker.status('a'*32)['state'],'cancelled')

    def test_client_signal_cancels_backend_before_exiting(self):
        import signal
        def sleeping(command,**options):
            child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)'],**options)
            self.calls.append(child);return child
        with self.broker(runner=sleeping) as broker:
            environment=dict(os.environ,**broker.start())
            client=subprocess.Popen([sys.executable,'-m','runtime_plugins.player_compute_client',*self.argv],
                env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                for _ in range(300):
                    if self.calls:break
                    time.sleep(.01)
                self.assertTrue(self.calls)
                client.send_signal(signal.SIGTERM)
                client.communicate(timeout=10)
                self.assertNotEqual(client.returncode,0)
                self.assertIsNotNone(self.calls[0].poll())
            finally:
                if client.poll() is None:client.kill();client.communicate()


    def test_poll_failure_cancels_unknown_running_job_before_client_returns(self):
        from urllib.error import URLError
        from urllib.request import ProxyHandler, build_opener
        real=build_opener(ProxyHandler({}))
        def sleeping(command,**options):
            child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(90)'],**options)
            self.calls.append(child);return child
        class LosePolls:
            def open(inner,request,**kwargs):
                payload=json.loads(request.data)
                if set(payload)=={'id'}:raise URLError('poll unavailable')
                return real.open(request,**kwargs)
        with self.broker(runner=sleeping) as broker:
            with patch.dict(os.environ,broker.start()),patch.object(player_compute_client,'build_opener',lambda *args:LosePolls()),contextlib.redirect_stderr(io.StringIO()):
                self.assertNotEqual(player_compute_client.main(self.argv),0)
            self.assertIsNotNone(self.calls[0].poll())


    def test_verified_gpu_uuid_and_egl_mapping_override_physical_index(self):
        uuid='GPU-11111111-2222-3333-4444-555555555555'
        self.request['compute_sandbox']={'cuda_visible_devices':uuid,'egl_device_id':0,
                                         'assigned_gpu':{'physical_index':'2','uuid':uuid,'pci_bus_id':'0000:02:00.0'}}
        with self.broker() as broker:
            result=self.wait(broker,broker.submit('a'*32,self.argv)['id'])
            self.assertEqual(json.loads(result['stdout'])['gpu'],uuid)
            self.assertEqual(self.calls[0][1]['env']['MUJOCO_EGL_DEVICE_ID'],'0')
            self.assertEqual(broker.receipt['gpu'],'2')
            self.assertEqual(broker.receipt['compute_sandbox']['assigned_gpu']['uuid'],uuid)

    def test_metadata_client_uses_native_cli(self):
        import types
        seen=[]
        cli=types.ModuleType('cap_harness.cli'); cli.main=lambda: seen.append(sys.argv[1:]) or 7
        package=types.ModuleType('cap_harness');package.cli=cli
        with patch.dict(sys.modules,{'cap_harness':package,'cap_harness.cli':cli}),patch.dict(os.environ,{'TG_PLAYER_HARNESS_TRANSPORT':'invalid'}):
            self.assertEqual(player_compute_client.main(['tasks']),7)
        self.assertEqual(seen,[['tasks']])


if __name__=='__main__':unittest.main()
