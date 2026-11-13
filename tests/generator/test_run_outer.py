import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from runtime_plugins.freeze_code import freeze_code

ROOT=Path(__file__).resolve().parents[2]
class OuterLauncherTests(unittest.TestCase):
    def run_launcher(self,tmp,*,preload=False,no_site=False):
        root=Path(tmp);frozen=Path(freeze_code(ROOT,root/'frozen')['root'])
        startup=root/'startup';startup.mkdir();old=root/'old';old.mkdir()
        for name in ('task_generator','task_proposer','runtime_plugins'):
            (old/name).mkdir();(old/name/'__init__.py').write_text('OLD=True\n')
        (startup/'sitecustomize.py').write_text('import sys\nsys.path.insert(0,'+repr(str(old))+')\n'+('import task_generator\n' if preload else ''))
        deps=root/'deps';deps.mkdir();(deps/'forbidden.pth').write_text('import pathlib; pathlib.Path('+repr(str(root/'pth-ran'))+').touch()\n');(deps/'outer_dependency.py').write_text('VALUE=42\n')
        tests=root/'checks';tests.mkdir();(tests/'origin_probe.py').write_text(('import outer_dependency; assert outer_dependency.VALUE==42\nimport jsonschema\n' if no_site else '')+'import json,os,task_generator\nprint(json.dumps(dict(origin=task_generator.__file__,env=os.environ["PYTHONPATH"])))\n')
        env=dict(os.environ,PYTHONPATH=str(startup),PYTHONDONTWRITEBYTECODE='1')
        result=subprocess.run([sys.executable]+(['-S'] if no_site else [])+[str(frozen/'runtime_plugins/run_outer.py'),'--code',str(frozen),'--main-root',str(ROOT),'--test-root',str(tests),'--module','origin_probe']+(['--site-packages',str(deps)] if no_site else []),cwd=root,env=env,text=True,capture_output=True)
        return result,frozen,startup
    def test_post_startup_selection_overrides_old_path_without_changing_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            result,frozen,startup=self.run_launcher(tmp)
            self.assertEqual(result.returncode,0,result.stderr)
            value=json.loads(result.stdout);self.assertEqual(Path(value['origin']).parents[1],frozen);self.assertEqual(value['env'],str(startup))
            from task_generator.training_runner import original_main_binding
            self.assertIn('"original_files_verified": '+str(len(original_main_binding()['files'])),result.stderr)
    def test_preloaded_wrong_version_is_rejected_instead_of_mixing_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            result,_,_=self.run_launcher(tmp,preload=True)
            self.assertNotEqual(result.returncode,0);self.assertIn('preloaded outer module',result.stderr);self.assertEqual(result.stdout,'')

    def test_no_site_loads_dependencies_without_executing_pth_or_sitecustomize(self):
        with tempfile.TemporaryDirectory() as tmp:
            result,_,_=self.run_launcher(tmp,preload=True,no_site=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertFalse((Path(tmp)/'pth-ran').exists())
