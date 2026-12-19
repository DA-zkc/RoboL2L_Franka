"""Offline package boundary and platform isolation checks."""
import ast
import os
import tempfile
from unittest.mock import patch
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLATFORM = 'franka'
OTHER = 'arx'


class ArchitectureTests(unittest.TestCase):
    def test_one_installed_platform(self):
        root = ROOT / 'robol2l_deploy/platforms'
        self.assertEqual({p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith('__')}, {PLATFORM})
        self.assertFalse((ROOT / 'franka_cap').exists())
        self.assertFalse((ROOT / 'franka_player').exists())
        self.assertFalse((ROOT / 'catalogs').exists())
        self.assertFalse((ROOT / 'configs').exists())

    def test_common_has_no_platform_imports(self):
        for path in (ROOT / 'robol2l_deploy/common').rglob('*.py'):
            with self.subTest(path=path):
                tree = ast.parse(path.read_bytes())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        modules = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        modules = [node.module or '']
                    else:
                        continue
                    for module in modules:
                        self.assertFalse(module.startswith('robol2l_deploy.platforms'))

    @unittest.skipUnless(os.name == 'posix', 'real POSIX file locks required')
    def test_legacy_and_current_lock_exclude_each_other_and_release_after_failure(self):
        import fcntl
        from robol2l_deploy.common import files
        with tempfile.TemporaryDirectory() as directory, patch.object(files, 'ROOT', Path(directory)):
            old = Path(directory)/'.franka-player/hardware.lock'
            new = Path(directory)/'.robol2l/hardware.lock'
            for path in (old, new):
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a') as held:
                    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    with self.assertRaisesRegex(RuntimeError, 'Station busy'):
                        with files.hardware_lock():
                            self.fail('concurrent hardware access')
            with files.hardware_lock():
                for path in (old, new):
                    with path.open('a') as contender:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Failed acquisition did not leave either path locked.
            with files.hardware_lock():
                pass

    def test_reference_files_and_locks_are_separate(self):
        config = ROOT / 'config'
        self.assertTrue((config / 'reference').is_dir())
        self.assertTrue((config / 'dependencies/perception-lock.json').is_file())

    def test_franka_calibration_sources_are_packaged_with_platform(self):
        path = ROOT / 'robol2l_deploy/platforms/franka/calibration'
        self.assertTrue((path/'native/CMakeLists.txt').is_file())
        self.assertTrue((path/'config/board.json').is_file())
        self.assertFalse((ROOT/'calibration').exists())
        self.assertFalse((ROOT/'tools/register_libero_family.py').exists())
