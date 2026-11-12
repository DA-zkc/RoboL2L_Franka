"""Mock child protocol + real file hashes only; never creates a native scene."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from task_proposer.artifacts import seal,file_ref


class NativeCompileProtocolTests(unittest.TestCase):
    def setUp(self):
        from tests.generator.test_frozen_delivery import bundle
        from task_proposer.artifacts import read_ref
        from runtime_plugins.freeze_code import freeze_code
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.store,self.k=bundle(self.root/'evidence');self.build=read_ref(self.k['build_manifest']);self.config=read_ref(self.build['config'])
        source=self.root/'code-source'
        for package in ('task_generator','task_proposer','runtime_plugins'):
            (source/package).mkdir(parents=True);(source/package/'__init__.py').write_text('# protocol fixture')
        (source/'task_generator/native_compile_child.py').write_text('# mocked child only')
        exporter=source/'runtime_plugins/tg_generated_env/native_export.py';exporter.parent.mkdir()
        exporter.write_text('# mocked frozen exporter source identity only; no native measurement')
        self.code=Path(freeze_code(source,self.root/'code-cache')['root'])
        self.runtime=self.root/'runtime';(self.runtime/'.venv-libero/bin').mkdir(parents=True);(self.runtime/'.libero').mkdir()
        self.python=self.runtime/'.venv-libero/bin/python';self.python.write_text('# mocked interpreter')
        (self.runtime/'.venv-libero/pyvenv.cfg').write_text('include-system-site-packages = true')
        self.sdk_roots={}
        for name in ('cap_harness','libero','robosuite','mujoco'):
            p=self.root/'sdk'/name;p.mkdir(parents=True);(p/'__init__.py').write_text('# '+name);self.sdk_roots[name]=str(p)
        source_sdk=self.root/'source-sdk';(source_sdk/'.venv-libero').mkdir(parents=True)
        isolation=dict(source_root=str(source_sdk),isolated_root=str(self.runtime),python=str(self.python),execution_mode='frozen_code',outer_code_sha256=json.loads((self.code/'runtime-code-manifest.json').read_text())['code_sha256'],source_hashes={})
        (self.runtime/'isolation-manifest.json').write_text(json.dumps(isolation))
        self.helper=self.root/'audit-native.py';self.helper.write_text('# locked mock helper')
        self.catalog=seal(self.root,dict(runtime_lock=dict(robot='MountedPanda'),assets=[]))
        self.calls=[];self.children=[]

    def launcher(self,*,failed=False,partial=False,lease_loss=False):
        from task_generator.native_worker import NativeCompileCallback,freeze_native_compile_runtime
        runtime=freeze_native_compile_runtime(self.root,runtime_root=self.runtime,frozen_code_root=self.code,helper_script=self.helper,catalog=self.catalog,module_roots=self.sdk_roots,source_roots=[self.root/'sdk'],gpu='2',mode='production')
        outer=self
        class Child:
            pid=999999
            def __init__(self):self.code=None;self.terminated=False;self.killed=False
            def poll(self):return self.code
            def terminate(self):self.terminated=True;self.code=-15
            def kill(self):self.killed=True;self.code=-9
            def wait(self,timeout=None):return self.code
        def popen(argv,**kwargs):
            outer.calls.append((argv,kwargs));child=Child();outer.children.append(child)
            request=json.loads(Path(argv[-1]).read_text())
            if not lease_loss:
                if not failed:outer.emit(request,partial=partial)
                child.code=1 if failed else 0
            return child
        return NativeCompileCallback(runtime,self.root,popen=popen,sleep=lambda _:None)

    def emit(self,request,*,partial=False):
        from task_generator.importers.native_check import FIELDS
        from task_proposer.artifacts import read_ref
        output=Path(request['output']);output.mkdir(parents=True)
        build=copy.deepcopy(self.build);build['runtime_lock']=seal(self.root,read_ref(request['catalog'])['runtime_lock'])
        if not partial:
            model=output/'native-model/model.xml';model.parent.mkdir();model.write_text('<mujoco/>')
            compare=output/'native-model-fidelity.json';compare.write_text(json.dumps(dict(status='pass',scope='actual_live_native_model_vs_exported_recompiled_model',checks=[dict(field=f,**{'pass':True}) for f in getattr(self,'fidelity_fields',FIELDS)])))
            refs=[file_ref(model),file_ref(compare)];build['native_files']=refs
            (output/'native-build-status.json').write_text(json.dumps(dict(status='native_exported_verification_pending',calibration_only=False,native_files=refs,model_fidelity='pass',model_fidelity_evidence=file_ref(compare))))
        else:build['native_files']=[build['native_files'][1]]
        (output/'build-manifest.json').write_text(json.dumps(build))
        (output/'native-compiler-report.json').write_text(json.dumps(dict(status='native_compiler_smoke_pass',calibration_only=False,qualified=False)))
        (output/'registry-native.json').write_text(json.dumps(dict(schema_version='generated_suite_registry_v2',suites=[])))
        lock=read_ref(request['runtime_lock']);code=Path(lock['code_manifest']['path']).parent;sdk=read_ref(lock['sdk_lock'])
        imports={name:dict(source_path=str(code/name.split('.')[0]/'__init__.py'),sha256=file_ref(code/name.split('.')[0]/'__init__.py')['sha256']) for name in ('task_generator','task_generator.compiler','task_proposer','runtime_plugins')}
        imports.update({name:dict(source_path=str(Path(path)/'__init__.py'),sha256=file_ref(Path(path)/'__init__.py')['sha256']) for name,path in sdk['module_roots'].items()})
        imports.pop(getattr(self,'omit_import',''),None)
        receipt=dict(imports=imports,schema_version='native_compile_child_receipt_v1',runtime_lock=request['runtime_lock'],config=request['config'],helper_sha256=request['helper_sha256'],imports_verified=True,build_manifest=file_ref(output/'build-manifest.json'))
        (output/'child-receipt.json').write_text(json.dumps(receipt))

    def test_fresh_process_receives_all_environment_before_launch_and_resumes_finalized(self):
        from task_proposer.artifacts import read_ref
        launcher=self.launcher();heartbeats=[]
        first=launcher(self.config,self.root/'work',lambda:heartbeats.append(True))
        self.assertEqual(read_ref(first)['task_id'],self.config['definition']['task_id'])
        argv,options=self.calls[0];env=options['env']
        for name in ('LIBERO_CONFIG_PATH','TG_BUNDLE_REGISTRY','MUJOCO_GL','PYOPENGL_PLATFORM','EGL_PLATFORM','CUDA_VISIBLE_DEVICES','MUJOCO_EGL_DEVICE_ID'):self.assertIn(name,env)
        self.assertEqual(options['cwd'],str(self.runtime));self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'2')
        self.assertTrue(Path(argv[2]).is_absolute());self.assertNotIn('-m',argv)
        self.assertEqual(launcher(self.config,self.root/'work',lambda:None),first);self.assertEqual(len(self.calls),1)
        self.assertTrue(heartbeats)

    def test_dynamic_allocation_uses_selected_environment_and_retains_original_runtime(self):
        from task_generator.native_device import execution_device_scope
        from task_proposer.artifacts import read_ref
        launcher=self.launcher();original_runtime=launcher.runtime_lock;emit=self.emit
        def with_device(request,**kwargs):
            emit(request,**kwargs)
            if 'execution_device' in request:
                p=Path(request['output'])/'child-receipt.json';value=json.loads(p.read_text())
                value['execution_device']=request['execution_device'];p.write_text(json.dumps(value))
        self.emit=with_device
        with execution_device_scope(dict(resource='gpu4',gpu='4',egl_device_id='1')):
            result=launcher(self.config,self.root/'work',lambda:None)
        env=self.calls[0][1]['env'];request=json.loads(Path(self.calls[0][0][-1]).read_text())
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'4');self.assertEqual(env['MUJOCO_EGL_DEVICE_ID'],'1')
        self.assertEqual(request['execution_device'],dict(resource='gpu4',gpu='4',egl_device_id='1'))
        self.assertEqual(launcher.runtime_lock,original_runtime);self.assertEqual(read_ref(original_runtime)['gpu'],'2')
        with execution_device_scope(dict(resource='gpu0',gpu='0')):
            self.assertEqual(launcher(self.config,self.root/'work',lambda:None),result)
        self.assertEqual(len(self.calls),1,'hardware allocation alone must not repeat valid compiled evidence')
        receipt=next(read_ref(r) for r in read_ref(result)['native_files'] if r['path'].endswith('child-receipt.json'))
        self.assertEqual(receipt['execution_device']['gpu'],'4')

    def test_partial_or_failed_attempt_preserved_and_next_attempt_is_new(self):
        from task_generator.worker import NativeSkip
        launcher=self.launcher(partial=True)
        self.assertIsInstance(launcher(self.config,self.root/'work',lambda:None),NativeSkip)
        self.assertIsInstance(launcher(self.config,self.root/'work',lambda:None),NativeSkip)
        self.assertEqual(len(list((self.root/'work').glob('attempt-*'))),2)

    def test_lost_lease_terminates_only_owned_child(self):
        launcher=self.launcher(lease_loss=True)
        def heartbeat():
            if self.children:raise ValueError('stale native worker lease')
        with self.assertRaisesRegex(ValueError,'stale'):launcher(self.config,self.root/'work',heartbeat)
        self.assertTrue(self.children[0].terminated)

    def test_helper_or_sdk_drift_rejects_before_native_process(self):
        launcher=self.launcher();self.helper.write_text('# drifted helper')
        # The original helper is snapshotted privately; mutating it cannot change the locked runtime.
        (Path(self.sdk_roots['robosuite'])/'__init__.py').write_text('# SDK drift')
        with self.assertRaisesRegex(ValueError,'SDK'):launcher(self.config,self.root/'work',lambda:None)
        self.assertEqual(self.calls,[])

    def test_finished_export_before_checkpoint_recovers_without_new_scene(self):
        from unittest.mock import patch
        from task_generator.native_worker import publish
        launcher=self.launcher()
        def crash_before_checkpoint(path,raw):
            if Path(path).name=='completed.json':raise SystemExit('worker process exited')
            return publish(path,raw)
        with patch('task_generator.native_worker.publish',side_effect=crash_before_checkpoint):
            with self.assertRaisesRegex(SystemExit,'worker process exited'):
                launcher(self.config,self.root/'work',lambda:None)
        result=launcher(self.config,self.root/'work',lambda:None)
        self.assertIsInstance(result,dict)
        self.assertEqual(len(self.calls),1,'finalized native scene must not run twice after checkpoint crash')
        self.assertTrue((self.root/'work/attempt-000001/completed.json').is_file())

    def test_generated_dependencies_include_only_own_attempt_output(self):
        launcher=self.launcher();launcher(self.config,self.root/'work',lambda:None)
        request=json.loads(Path(self.calls[0][0][-1]).read_text())
        self.assertIn(request['output'],request['source_roots'])
        self.assertNotIn(str(self.root/'work'),request['source_roots'])

    def test_owned_child_retains_lock_if_parent_dies(self):
        import fcntl
        import os
        launcher=self.launcher()
        original=launcher.popen
        def inspect_launch(argv,**kwargs):
            inherited=kwargs.get('pass_fds',())
            self.assertEqual(len(inherited),2,'native child must retain request ownership and the shared scene lease')
            self.assertEqual(len(set(inherited)),2)
            owner=self.root/'work/child-owner.lock'
            self.assertEqual(os.fstat(inherited[0]).st_ino,owner.stat().st_ino)
            budget_fd=int(kwargs['env']['TG_NATIVE_SCENE_LEASE_FD'])
            self.assertEqual(inherited[1],budget_fd)
            spec=json.loads(kwargs['env']['TG_NATIVE_SCENE_BUDGET'])
            leases=list(Path(spec['directory']).glob('*.lease'))
            self.assertEqual(len(leases),1)
            self.assertEqual(os.fstat(budget_fd).st_ino,leases[0].stat().st_ino)
            for path in (owner,leases[0]):
                with path.open('a') as contender:
                    with self.assertRaises(BlockingIOError):fcntl.flock(contender,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return original(argv,**kwargs)
        launcher.popen=inspect_launch
        launcher(self.config,self.root/'work',lambda:None)

    def test_incomplete_live_model_comparison_never_returns_build(self):
        from task_generator.importers.native_check import FIELDS
        from task_generator.worker import NativeSkip
        from task_proposer.artifacts import read_ref
        self.fidelity_fields=FIELDS[1:]
        result=self.launcher()(self.config,self.root/'work',lambda:None)
        self.assertIsInstance(result,NativeSkip)
        self.assertIn('comparison incomplete',read_ref(result.evidence)['error'])

    def test_missing_import_provenance_never_returns_build(self):
        from task_generator.worker import NativeSkip
        from task_proposer.artifacts import read_ref
        self.omit_import='task_generator.compiler'
        result=self.launcher()(self.config,self.root/'work',lambda:None)
        self.assertIsInstance(result,NativeSkip)
        self.assertIn('provenance incomplete',read_ref(result.evidence)['error'])

    def test_enabled_catalog_evidence_can_name_only_exact_locked_external_sdk_files(self):
        from task_proposer.artifacts import read_ref
        from task_generator.worker import NativeSkip
        external=tempfile.TemporaryDirectory();self.addCleanup(external.cleanup)
        base=Path(external.name).resolve();sdk=base/'robosuite';sdk.mkdir()
        source=sdk/'__init__.py';source.write_text('# robosuite')
        unlisted=base/'unlisted.py';unlisted.write_bytes(source.read_bytes())
        self.sdk_roots['robosuite']=str(sdk)
        original_emit=self.emit
        reference=[file_ref(source)]
        def with_calibration_reference(request,**kwargs):
            original_emit(request,**kwargs);output=Path(request['output'])
            ref=seal(output/'calibration',dict(source=reference[0]))
            path=output/'build-manifest.json';build=json.loads(path.read_text());build['native_files'].append(ref);path.write_text(json.dumps(build))
            status=output/'native-build-status.json';data=json.loads(status.read_text());data['native_files'].append(ref);status.write_text(json.dumps(data))
            path=output/'child-receipt.json';receipt=json.loads(path.read_text());receipt['build_manifest']=file_ref(output/'build-manifest.json');path.write_text(json.dumps(receipt))
        self.emit=with_calibration_reference;launcher=self.launcher()
        result=launcher(self.config,self.root/'authorized-work',lambda:None)
        self.assertIsInstance(result,dict,'verified SDK provenance in calibrated catalog must not look like a root escape')
        self.assertEqual(read_ref(result)['config'],self.build['config'])
        reference[0]=file_ref(unlisted)
        rejected=launcher(self.config,self.root/'foreign-work',lambda:None)
        self.assertIsInstance(rejected,NativeSkip)
        self.assertIn('escapes root',read_ref(rejected.evidence)['error'])

    def test_legacy_comparison_binding_preserves_numeric_report_and_requires_execution(self):
        from task_generator.native_comparison import bind_native_comparison,validate_bound_comparison
        from task_proposer.artifacts import read_ref
        launcher=self.launcher();build_ref=launcher(self.config,self.root/'work',lambda:None)
        raw=self.root/'work/attempt-000001/build/native-model-fidelity.json';original_ref=file_ref(raw);original=read_ref(original_ref)
        bound=bind_native_comparison(build_ref,self.root);value=read_ref(bound)
        self.assertEqual(value['source_comparison'],original_ref)
        self.assertEqual(value['source_native_request'],file_ref(self.root/'work/attempt-000001/request.json'))
        self.assertEqual(value['checks'],original['checks']);self.assertEqual(value['status'],original['status'])
        self.assertEqual(file_ref(raw),original_ref,'binding must not rewrite native evidence')
        self.assertEqual(validate_bound_comparison(bound,build_ref,self.root),original_ref)
        for mutation in ('xml','checks','receipt'):
            changed=copy.deepcopy(value)
            if mutation=='xml':changed['exported_mjcf']=seal(self.root,dict(unrelated=True))
            if mutation=='checks':changed['checks'][0]['pass']=False
            if mutation=='receipt':changed.pop('source_child_receipt')
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):validate_bound_comparison(seal(self.root,changed),build_ref,self.root)
        request_path=self.root/'work/attempt-000001/request.json';request=json.loads(request_path.read_text())
        request['new_unrecorded_note']='a byte change must invalidate the archived request reference'
        request_path.write_text(json.dumps(request))
        with self.assertRaisesRegex(ValueError,'binding|pairing'):validate_bound_comparison(bound,build_ref,self.root)

    def test_legacy_status_only_fixture_cannot_manufacture_xml_binding(self):
        from task_generator.native_comparison import bind_native_comparison
        with self.assertRaisesRegex(ValueError,'unique actual native XML|actual compiler execution'):
            bind_native_comparison(self.k['build_manifest'],self.root)

    def test_real_offline_child_executes_frozen_helper_from_isolated_runtime(self):
        # This is a real CPU-only subprocess with stub SDK packages; it does not
        # assert model/physics success. The helper deliberately refuses compile.
        import subprocess
        import sys
        from runtime_plugins.freeze_code import freeze_code
        from task_generator.native_worker import NativeCompileCallback,freeze_native_compile_runtime
        from task_generator.worker import NativeSkip
        from task_proposer.artifacts import read_ref
        self.code=Path(freeze_code(Path(__file__).resolve().parents[2],self.root/'real-code-cache')['root'])
        self.runtime=self.root/'real-runtime';self.runtime.mkdir();(self.runtime/'.libero').mkdir()
        subprocess.run([sys.executable,'-m','venv','--without-pip','--system-site-packages',str(self.runtime/'.venv-libero')],check=True,stdout=subprocess.DEVNULL)
        python=self.runtime/'.venv-libero/bin/python'
        site=next((self.runtime/'.venv-libero/lib').glob('python*/site-packages'))
        (site/'00_offline_paths.pth').write_text(str(self.code)+'\n'+str(self.root/'sdk')+'\n')
        isolation=dict(source_root=str(self.root/'source-sdk'),isolated_root=str(self.runtime),python=str(python),execution_mode='frozen_code',outer_code_sha256=json.loads((self.code/'runtime-code-manifest.json').read_text())['code_sha256'],source_hashes={})
        (self.runtime/'isolation-manifest.json').write_text(json.dumps(isolation))
        self.helper.write_text("raise RuntimeError('offline frozen helper reached; no native work')\n")
        runtime=freeze_native_compile_runtime(self.root,runtime_root=self.runtime,frozen_code_root=self.code,helper_script=self.helper,catalog=self.catalog,module_roots=self.sdk_roots,source_roots=[self.root/'sdk'],gpu='2')
        launcher=NativeCompileCallback(runtime,self.root,poll_seconds=.01)
        result=launcher(self.config,self.root/'real-work',lambda:None)
        self.assertIsInstance(result,NativeSkip)
        evidence=read_ref(result.evidence)
        self.assertEqual(evidence['reason'],'native_compile_process_failed')
        self.assertIn('offline frozen helper reached; no native work',read_ref(evidence['stderr'],json_value=False).decode())

    def test_incomplete_attempt_keeps_old_device_request_and_retries_on_new_allocation(self):
        from task_generator.native_device import execution_device_scope
        from task_generator.worker import NativeSkip
        from task_proposer.artifacts import read_ref
        launcher=self.launcher(partial=True)
        with execution_device_scope(dict(resource='gpu0',gpu='0')):
            self.assertIsInstance(launcher(self.config,self.root/'work',lambda:None),NativeSkip)
        old=(self.root/'work/attempt-000001/request.json').read_bytes()
        with execution_device_scope(dict(resource='gpu4',gpu='4',egl_device_id='1')):
            self.assertIsInstance(launcher(self.config,self.root/'work',lambda:None),NativeSkip)
        self.assertEqual((self.root/'work/attempt-000001/request.json').read_bytes(),old)
        self.assertEqual(len(self.calls),2)
        for index,(argv,options) in enumerate(self.calls):
            request=json.loads(Path(argv[-1]).read_text());gpu='0' if index==0 else '4'
            self.assertEqual(request['execution_device']['gpu'],gpu)
            self.assertEqual(options['env']['CUDA_VISIBLE_DEVICES'],gpu)
            self.assertEqual(options['env']['MUJOCO_EGL_DEVICE_ID'],request['execution_device']['egl_device_id'])
        self.assertEqual(read_ref(launcher.runtime_lock)['gpu'],'2')

    def test_two_real_compile_children_use_distinct_allocations_with_same_frozen_runtime(self):
        # Real frozen child/interpreter/helper path, CPU-only stub SDK. The
        # helper deliberately fails after reporting hardware, never qualifying.
        import subprocess,sys
        from task_generator.acceptance import run_job_graph
        from task_generator.native_worker import NativeCompileCallback,freeze_native_compile_runtime
        from task_proposer.artifacts import read_ref
        from runtime_plugins.freeze_code import freeze_code
        self.code=Path(freeze_code(Path(__file__).resolve().parents[2],self.root/'real-code-cache')['root'])
        self.runtime=self.root/'real-runtime';self.runtime.mkdir();(self.runtime/'.libero').mkdir()
        subprocess.run([sys.executable,'-m','venv','--without-pip','--system-site-packages',str(self.runtime/'.venv-libero')],check=True,stdout=subprocess.DEVNULL)
        python=self.runtime/'.venv-libero/bin/python';site=next((self.runtime/'.venv-libero/lib').glob('python*/site-packages'))
        (site/'00_offline_paths.pth').write_text(str(self.code)+'\n'+str(self.root/'sdk')+'\n')
        isolation=dict(source_root=str(self.root/'source-sdk'),isolated_root=str(self.runtime),python=str(python),execution_mode='frozen_code',outer_code_sha256=json.loads((self.code/'runtime-code-manifest.json').read_text())['code_sha256'],source_hashes={})
        (self.runtime/'isolation-manifest.json').write_text(json.dumps(isolation))
        self.helper.write_text("import os,time\ntime.sleep(.05)\nraise RuntimeError('actual_device='+os.environ['CUDA_VISIBLE_DEVICES']+'/'+os.environ['MUJOCO_EGL_DEVICE_ID'])\n")
        runtime=freeze_native_compile_runtime(self.root,runtime_root=self.runtime,frozen_code_root=self.code,helper_script=self.helper,catalog=self.catalog,module_roots=self.sdk_roots,source_roots=[self.root/'sdk'],gpu='2')
        launcher=NativeCompileCallback(runtime,self.root,poll_seconds=.01);results={}
        def execute(job):
            result=launcher(self.config,self.root/job['case_id'],lambda:None);results[job['resource']]=result
            return dict(status='pass')
        jobs=[dict(case_id='first',resource='gpu0',dependencies=[]),dict(case_id='second',resource='gpu0',dependencies=[])]
        rows=run_job_graph(jobs,execute,slots=2,resources={'gpu0':1,'gpu4':1},execution_devices={'gpu0':dict(gpu='0'),'gpu4':dict(gpu='4',egl_device_id='1')})
        self.assertTrue(all(row['status']=='pass' for row in rows));self.assertEqual(set(results),{'gpu0','gpu4'})
        for resource,expected in [('gpu0','actual_device=0/0'),('gpu4','actual_device=4/1')]:
            failure=read_ref(results[resource].evidence)
            self.assertIn(expected,read_ref(failure['stderr'],json_value=False).decode())
        self.assertEqual(read_ref(runtime)['gpu'],'2')

    def test_active_child_prevents_second_scene_on_same_task(self):
        from task_generator.worker import AwaitingNative
        launcher=self.launcher();original=launcher.popen;results=[]
        def nested_call(argv,**kwargs):
            results.append(launcher(self.config,self.root/'work',lambda:None))
            return original(argv,**kwargs)
        launcher.popen=nested_call
        launcher(self.config,self.root/'work',lambda:None)
        self.assertEqual(len(self.calls),1)
        self.assertIsInstance(results[0],AwaitingNative)

    def test_heartbeat_keeps_polling_and_lost_lease_stops_only_own_process(self):
        launcher=self.launcher(lease_loss=True);beats=[]
        def heartbeat():
            beats.append(True)
            if len(beats)==8:raise ValueError('lease expired during native poll')
        with self.assertRaisesRegex(ValueError,'during native poll'):
            launcher(self.config,self.root/'work',heartbeat)
        self.assertEqual(len(beats),8)
        self.assertEqual(len(self.children),1)
        self.assertTrue(self.children[0].terminated)

    def test_changed_finalized_export_is_rejected_without_recompile(self):
        from task_generator.worker import NativeSkip
        launcher=self.launcher();launcher(self.config,self.root/'work',lambda:None)
        (self.root/'work/attempt-000001/build/native-model/model.xml').write_text('<mujoco tampered="true"/>')
        result=launcher(self.config,self.root/'work',lambda:None)
        self.assertIsInstance(result,NativeSkip)
        self.assertEqual(result.reason,'finalized_native_artifact_changed')
        self.assertEqual(len(self.calls),1)

    def test_sdk_symlink_closure_is_rejected_with_exact_path(self):
        from task_generator.native_worker import sdk_inventory
        alias=Path(self.sdk_roots['robosuite'])/'shared-assets'
        alias.symlink_to(Path(self.sdk_roots['libero']),target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'shared-assets'):
            sdk_inventory(self.sdk_roots)

    def test_historical_35_field_comparison_cannot_return_new_native_build(self):
        from task_generator.importers.native_check import FIELDS
        from task_generator.worker import NativeSkip
        extra={'geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp'}
        self.fidelity_fields=tuple(field for field in FIELDS if field not in extra)
        result=self.launcher()(self.config,self.root/'work',lambda:None)
        self.assertIsInstance(result,NativeSkip,'historical comparison does not cover current physical contract')
