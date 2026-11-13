import sys
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from runtime_plugins.setup_isolated_runtime import startup_line, copy_workflow_support, setup

class RuntimeSetupTest(unittest.TestCase):
    def test_generated_console_launcher_allows_spawn_worker_without_reentering_cli(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d).resolve() / 'source'
            destination = Path(d).resolve() / 'runtime'
            package = source / 'src/cap_harness'
            package.mkdir(parents=True)
            (package / '__init__.py').write_text('')
            (package / 'cli.py').write_text(
                'import multiprocessing\n'
                'def worker():\n'
                '    print("spawn-worker-ran", flush=True)\n'
                'def main():\n'
                '    child = multiprocessing.get_context("spawn").Process(target=worker)\n'
                '    child.start()\n'
                '    child.join(10)\n'
                '    if child.is_alive():\n'
                '        child.terminate()\n'
                '        child.join()\n'
                '        return 2\n'
                '    return child.exitcode\n'
            )
            for directory in ('configs', '.libero', '.venv-libero/bin'):
                (source / directory).mkdir(parents=True)
            (source / '.venv-libero/bin/python').symlink_to(sys.executable)
            setup(source, destination, Path(__file__).resolve().parents[2])
            env = os.environ.copy()
            env.pop('TG_BUNDLE_REGISTRY', None)
            env.pop('PYTHONPATH', None)
            run = subprocess.run([str(destination / '.venv-libero/bin/cap-harness')],
                                 env=env, text=True, capture_output=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout.strip(), 'spawn-worker-ran')

    def test_pth_exec_with_separate_global_and_local_namespaces(self):
        with tempfile.TemporaryDirectory() as d:
            line = startup_line([d], d, d)
            old = sys.path[:]
            old_cache_flag=sys.dont_write_bytecode
            try:
                exec(line, {}, {})
                self.assertIn(d, sys.path)
                self.assertTrue(sys.dont_write_bytecode)
            finally:
                sys.path[:] = old
                sys.dont_write_bytecode=old_cache_flag

    def test_original_workflow_is_copied_verbatim_without_implicit_historical_skills(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source';dest=Path(d)/'runtime';dest.mkdir()
            workflow=source/'.claude/skills/iterative-debugging';(workflow/'scripts').mkdir(parents=True)
            (workflow/'scripts/dispatch.py').write_text('original script')
            (workflow/'skills').mkdir();(workflow/'skills/old.md').write_text('historical learned guidance')
            (source/'docs').mkdir();(source/'docs/api.md').write_text('original API docs')
            result=copy_workflow_support(source,dest)
            self.assertEqual((dest/'.claude/skills/iterative-debugging/scripts/dispatch.py').read_text(),'original script')
            self.assertFalse((dest/'.claude/skills/iterative-debugging/skills/old.md').exists())
            self.assertEqual((dest/'docs/api.md').read_text(),'original API docs')
            self.assertEqual(result,copy_workflow_support(source,dest))
            (dest/'.claude/skills/iterative-debugging/scripts/dispatch.py').write_text('changed')
            with self.assertRaises(ValueError):copy_workflow_support(source,dest)
