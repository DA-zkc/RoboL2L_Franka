import json
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from runtime_plugins.tg_generated_env import register_suites, native_benchmark

class RegistryPluginTest(unittest.TestCase):
    def test_flat_and_nested_native_package_layouts(self):
        expected=object()
        with patch('runtime_plugins.tg_generated_env.importlib.import_module',return_value=expected) as load:
            self.assertIs(native_benchmark(),expected)
            load.assert_called_once_with('libero.benchmark')
        missing=ModuleNotFoundError("No module named libero.benchmark",name='libero.benchmark')
        with patch('runtime_plugins.tg_generated_env.importlib.import_module',side_effect=[missing,expected]):
            self.assertIs(native_benchmark(),expected)

    def test_native_registry_interface_and_idempotence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/'task.bddl').write_text('(define (problem LIBERO_Tabletop_Manipulation))')
            states=b'[[0.0,1.0,2.0]]'
            (root/'states.json').write_bytes(states)
            manifest = root/'registry.json'
            data = {'schema_version':'generated_suite_registry_v1','suites':[
                {'name':'tg_test','task_name':'tg_test_task','bddl_path':'task.bddl',
                 'bddl_sha256':hashlib.sha256((root/'task.bddl').read_bytes()).hexdigest(),
                 'init_states_path':'states.json','init_states_sha256':hashlib.sha256(states).hexdigest()}]}
            manifest.write_text(json.dumps(data))
            mapping = {}
            def register(cls):
                mapping[cls.__name__.lower()] = cls
            module = SimpleNamespace(get_benchmark_dict=lambda **kw: mapping, register_benchmark=register)
            register_suites(manifest, module)
            register_suites(manifest, module)
            suite = mapping['tg_test']()
            self.assertEqual(suite.n_tasks, 1)
            self.assertEqual(suite.get_task(0).bddl_path, (root/'task.bddl').resolve())
            self.assertEqual(suite.get_task_init_states(0), [[0.0,1.0,2.0]])
            (root/'task.bddl').write_text('changed task')
            with self.assertRaises(ValueError):register_suites(manifest,module)
            (root/'task.bddl').write_text('(define (problem LIBERO_Tabletop_Manipulation))')
            with self.assertRaises(ValueError):
                suite.get_task(1)
            mapping['tg_test'] = object
            with self.assertRaises(ValueError):
                register_suites(manifest, module)

    def test_manifest_cannot_escape_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root/'sub').mkdir()
            (root/'outside.bddl').write_text('x')
            p=root/'sub'/'registry.json'
            p.write_text(json.dumps({'schema_version':'generated_suite_registry_v1','suites':[
                {'name':'tg_test','task_name':'task','bddl_path':'../outside.bddl','bddl_sha256':hashlib.sha256(b'x').hexdigest(),
                 'init_states_path':'states.json','init_states_sha256':hashlib.sha256(b'[[0]]').hexdigest()}]}))
            with self.assertRaises(ValueError):
                register_suites(p, None)

    def test_identical_manifest_different_bundle_does_not_silently_keep_old_path(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mapping={}
            module=SimpleNamespace(get_benchmark_dict=lambda **kw:mapping,
                                   register_benchmark=lambda cls:mapping.update({cls.__name__.lower():cls}))
            value={'schema_version':'generated_suite_registry_v1','suites':[{'name':'tg_same','task_name':'task',
                   'bddl_path':'task.bddl','bddl_sha256':hashlib.sha256(b'task').hexdigest(),
                   'init_states_path':'states.json','init_states_sha256':hashlib.sha256(b'[[0]]').hexdigest()}]}
            for label in ['a','b']:
                p=root/label;p.mkdir();(p/'task.bddl').write_bytes(b'task');(p/'states.json').write_bytes(b'[[0]]')
                (p/'registry.json').write_text(json.dumps(value))
            register_suites(root/'a/registry.json',module)
            with self.assertRaises(ValueError):register_suites(root/'b/registry.json',module)
