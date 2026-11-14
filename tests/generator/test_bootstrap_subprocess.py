"""Bounded .pth recursion regression; SDK stubs only, no model or simulator."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class BootstrapSubprocessTests(unittest.TestCase):
    def test_v2_startup_probe_does_not_recurse_and_later_worker_registers(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);sdk=root/'sdk';sdk.mkdir();log=root/'imports.jsonl'
            def write(relative,source):
                path=sdk/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(source)
            for name in ('libero/__init__.py','libero/envs/__init__.py',
                         'libero/envs/problems/__init__.py','libero/envs/problems/libero_tabletop_manipulation.py'):
                write(name,'# synthetic SDK import seam\n')
            write('libero/benchmark/__init__.py', '''MAPPING={}
def get_benchmark_dict(**kwargs):return MAPPING
def register_benchmark(cls):MAPPING[cls.__name__]=cls
''')
            write('libero/envs/bddl_base_domain.py', '''import json,os,subprocess,sys
from pathlib import Path
log=Path(os.environ['BOOTSTRAP_TEST_LOG'])
def record(value):
 with log.open('a') as output:output.write(json.dumps(value)+'\\n')
depth=int(os.environ.get('BOOTSTRAP_TEST_DEPTH','0'))
record(dict(kind='native_import',generation=os.environ.get('BOOTSTRAP_TEST_GENERATION','initial'),depth=depth))
# Bound the broken behavior to two probe generations: never a process storm.
if depth<2:
 env=dict(os.environ,BOOTSTRAP_TEST_DEPTH=str(depth+1))
 source="import json,os;from pathlib import Path;log=Path(os.environ['BOOTSTRAP_TEST_LOG']);log.open('a').write(json.dumps(dict(kind='probe',generation=os.environ.get('BOOTSTRAP_TEST_GENERATION','initial'),registry_present='TG_BUNDLE_REGISTRY' in os.environ))+'\\\\n')"
 result=subprocess.run([sys.executable,'-c',source],env=env,capture_output=True,text=True,timeout=10)
 if result.returncode:raise RuntimeError(result.stderr)
class Parent:pass
TASK_MAPPING={'libero_tabletop_manipulation':Parent}
def register_problem(cls):TASK_MAPPING[cls.__name__.lower()]=cls
''')
            bundle=root/'bundle';bundle.mkdir()
            for name,raw in [('task.bddl','synthetic BDDL'),('states.json','[[0]]'),
                             ('native-task.json','{"schema_version":"native_task_v2"}')]:
                (bundle/name).write_text(raw)
            def digest(name):return hashlib.sha256((bundle/name).read_bytes()).hexdigest()
            record=dict(name='tg_bootstrap_fixture',task_name='fixture',bddl_path='task.bddl',
                bddl_sha256=digest('task.bddl'),init_states_path='states.json',init_states_sha256=digest('states.json'),
                native_task_path='native-task.json',native_task_sha256=digest('native-task.json'))
            registry=bundle/'registry.json';registry.write_text(json.dumps(dict(schema_version='generated_suite_registry_v2',suites=[record])))
            clean=dict(os.environ);clean.pop('TG_BUNDLE_REGISTRY',None)
            subprocess.run([sys.executable,'-m','venv','--without-pip',str(root/'venv')],env=clean,check=True,capture_output=True,timeout=30)
            python=root/'venv/bin/python'
            sites=json.loads(subprocess.check_output([str(python),'-c','import site,json;print(json.dumps(site.getsitepackages()))'],env=clean,text=True))
            implementation=Path(__file__).resolve().parents[2]
            Path(sites[0],'01_tg_bootstrap.pth').write_text(
                f'import sys;sys.path.insert(0,{str(implementation)!r});sys.path.insert(0,{str(sdk)!r});import runtime_plugins.tg_generated_env;runtime_plugins.tg_generated_env.bootstrap()\n')
            environment=dict(clean,TG_BUNDLE_REGISTRY=str(registry),BOOTSTRAP_TEST_LOG=str(log))
            check=("import json,os;from pathlib import Path;from libero import benchmark;"
                   "from libero.envs import bddl_base_domain as base;"
                   "assert 'tg_bootstrap_fixture' in benchmark.get_benchmark_dict();"
                   "assert 'tg_generated_tabletop' in base.TASK_MAPPING;"
                   f"assert os.environ['TG_BUNDLE_REGISTRY']=={str(registry)!r};"
                   f"assert Path(base.__file__).resolve().is_relative_to(Path({str(sdk)!r}));"
                   "print('V2_REGISTERED')")
            parent=check+";import subprocess,sys;env=dict(os.environ,BOOTSTRAP_TEST_GENERATION='later');r=subprocess.run([sys.executable,'-c',"+repr(check)+"],env=env,capture_output=True,text=True,timeout=10);assert r.returncode==0,r.stderr;assert 'V2_REGISTERED' in r.stdout"
            result=subprocess.run([str(python),'-c',parent],env=environment,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            rows=[json.loads(line) for line in log.read_text().splitlines()]
            for generation in ('initial','later'):
                native=[row for row in rows if row['kind']=='native_import' and row['generation']==generation]
                probes=[row for row in rows if row['kind']=='probe' and row['generation']==generation]
                self.assertEqual(len(native),1,rows)
                self.assertEqual(len(probes),1,rows)
                self.assertFalse(probes[0]['registry_present'])

    def test_failed_bootstrap_restores_original_registry(self):
        from runtime_plugins.tg_generated_env import bootstrap
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,TG_BUNDLE_REGISTRY=str(Path(folder)/'missing.json')):
            original=os.environ['TG_BUNDLE_REGISTRY']
            with self.assertRaises(FileNotFoundError):bootstrap()
            self.assertEqual(os.environ['TG_BUNDLE_REGISTRY'],original)

    def test_empty_registry_stays_empty(self):
        from runtime_plugins.tg_generated_env import bootstrap
        with patch.dict(os.environ,TG_BUNDLE_REGISTRY=''):
            bootstrap()
            self.assertIn('TG_BUNDLE_REGISTRY',os.environ)
            self.assertEqual(os.environ['TG_BUNDLE_REGISTRY'],'')


if __name__=='__main__':unittest.main()
