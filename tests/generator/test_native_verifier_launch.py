import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from task_proposer.artifacts import file_ref,read_ref,seal


class NativeVerifierLaunchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();source=self.root/'source';source.mkdir()
        repo=Path(__file__).resolve().parents[2]
        for package in ('task_generator','task_proposer','runtime_plugins'):
            shutil.copytree(repo/package,source/package,ignore=shutil.ignore_patterns('__pycache__'))
        (source/'task_generator/native_verifier_launch.py').unlink(missing_ok=True)
        # Exercise the real locked runtime/origin validators in a fresh process,
        # with tiny SDK packages and a non-simulating frozen child fixture.
        (source/'task_generator/native_verifier_child.py').write_text('''
import json,sys
from pathlib import Path
from task_proposer.artifacts import file_ref,read_ref,publish
from task_proposer.identity import canonical
from task_generator.native_worker import verify_runtime
from task_generator.native_verifier import validate_execution_origins
args=sys.argv;request=read_ref(file_ref(args[args.index('--request')+1]));request.pop('parent_pid')
lock=verify_runtime(request['runtime_lock'],request['artifact_root'])
sdk=read_ref(lock['sdk_lock']);prefixes=('task_generator','task_proposer','runtime_plugins',*sdk['module_roots'])
origins={name:file_ref(module.__file__) for name,module in list(sys.modules.items()) if getattr(module,'__file__',None) and any(name==p or name.startswith(p+'.') for p in prefixes)}
origins['task_generator.native_verifier_child']=file_ref(__file__)
validate_execution_origins(origins,lock)
publish(args[args.index('--output')+1],canonical(dict(script=file_ref(__file__),name=__name__,request=request,origins=origins)).encode())
''')
        from runtime_plugins.freeze_code import freeze_code
        frozen=freeze_code(source,self.root/'code-cache');code=Path(frozen['root'])
        self.script=file_ref(code/'task_generator/native_verifier_child.py')
        self.manifest=file_ref(code/'runtime-code-manifest.json')
        sdk=self.root/'sdk';sdk.mkdir();roots={}
        for name in ('cap_harness','libero','mujoco','robosuite'):
            package=sdk/name;package.mkdir();(package/'__init__.py').write_text('# locked SDK fixture\n');roots[name]=str(package)
        self.sdk=sdk
        runtime=self.root/'runtime';runtime.mkdir();self.python=runtime/'python';self.python.symlink_to(sys.executable)
        (runtime/'.venv-libero').mkdir();(runtime/'.libero').mkdir()
        isolation=dict(execution_mode='frozen_code',outer_code_sha256=frozen['code_sha256'],isolated_root=str(runtime),python=str(self.python),source_root=str(runtime),source_hashes={})
        from task_generator.native_worker import sdk_inventory,startup_inventory,digest
        self.lock=seal(self.root,dict(schema_version='native_compile_runtime_v1',runtime_root=str(runtime),python=str(self.python),python_sha256=digest(self.python),
            code_manifest=self.manifest,child_script=file_ref(code/'task_generator/native_compile_child.py'),isolation_manifest=seal(self.root,isolation),
            sdk_lock=seal(self.root,dict(schema_version='native_sdk_lock_v1',module_roots=roots,files=sdk_inventory(roots))),helper_script=seal(self.root,{}),
            startup_files=startup_inventory(runtime,isolation),catalog=seal(self.root,{}),bootstrap_registry=seal(self.root,{}),source_roots=[str(sdk)],gpu='1',egl_device_id='1'))
        self.request=seal(self.root,dict(runtime_lock=self.lock,artifact_root=str(self.root),parent_pid=os.getpid(),operation='assemble_registration'))
        self.launcher=repo/'task_generator/native_verifier_launch.py'

    def run_launch(self,*,shadow=False):
        env=os.environ.copy();env['PYTHONDONTWRITEBYTECODE']='1';env.pop('PYTHONHOME',None)
        search=[str(self.sdk)]
        if shadow:
            package=self.root/'shadow/libero';package.mkdir(parents=True);(package/'__init__.py').write_text('# wrong origin\n')
            search.insert(0,str(package.parent))
        env['PYTHONPATH']=os.pathsep.join(search)
        command=[str(self.python),'-B',str(self.launcher),'--child-script',self.script['path'],'--request',self.request['path'],
                 '--output',str(self.root/'result.json'),'--preflight-output',str(self.root/'preflight.json')]
        return subprocess.run(command,cwd=self.root,env=env,capture_output=True,text=True,timeout=20)

    def test_fresh_process_imports_locked_roots_and_runs_unchanged_child(self):
        before=self.script.copy();result=self.run_launch()
        self.assertEqual(result.returncode,0,result.stderr)
        value=read_ref(file_ref(self.root/'result.json'));preflight=read_ref(file_ref(self.root/'preflight.json'))
        self.assertEqual(value['script'],before);self.assertEqual(value['name'],'__main__')
        self.assertEqual(preflight['launcher'],file_ref(self.launcher));self.assertEqual(preflight['child_script'],before)
        self.assertEqual(preflight['request'],self.request);self.assertEqual(preflight['runtime_lock'],self.lock)
        self.assertTrue({'cap_harness','libero','mujoco','robosuite'}<=set(value['origins']))
        self.assertNotIn('task_generator.native_verifier_launch',value['origins'])
        self.assertNotIn('task_generator/native_verifier_launch.py',read_ref(self.manifest)['files'])
        self.assertEqual(file_ref(before['path']),before)
        from runtime_plugins.freeze_code import verify_code
        verify_code(Path(self.manifest['path']).parent)

    def test_fresh_process_rejects_shadow_sdk_before_running_child(self):
        result=self.run_launch(shadow=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('native SDK import escaped locked root',result.stderr)
        self.assertFalse((self.root/'result.json').exists());self.assertFalse((self.root/'preflight.json').exists())
