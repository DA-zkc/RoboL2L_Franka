"""Register frozen BDDL tasks using native LIBERO benchmark extension APIs."""
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
from types import SimpleNamespace


def native_benchmark():
    for module in ('libero.benchmark', 'libero.libero.benchmark'):
        try:
            return importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name not in {'libero', 'libero.benchmark', 'libero.libero', 'libero.libero.benchmark'}:
                raise
    raise ModuleNotFoundError('LIBERO benchmark package is not installed')


def register_suites(manifest, benchmark_module=None):
    manifest = Path(manifest).resolve(strict=True)
    raw = manifest.read_bytes()
    data = json.loads(raw)
    if set(data) != {'schema_version', 'suites'} or data['schema_version'] not in ('generated_suite_registry_v1','generated_suite_registry_v2'):
        raise ValueError('unsupported generated suite registry')
    version2=data['schema_version']=='generated_suite_registry_v2'
    entries = []
    names = set()
    for record in data['suites']:
        expected={'name','task_name','bddl_path','bddl_sha256','init_states_path','init_states_sha256'}
        if version2:expected|={'native_task_path','native_task_sha256'}
        if set(record) != expected:
            raise ValueError('invalid suite record')
        name = record['name']
        if not re.fullmatch(r'tg_[a-z0-9_]+', name) or name in names:
            raise ValueError('invalid or duplicate generated suite name')
        names.add(name)
        relative = Path(record['bddl_path'])
        path = (manifest.parent / relative).resolve(strict=True)
        if relative.is_absolute() or not path.is_relative_to(manifest.parent) or not path.is_file():
            raise ValueError('BDDL path escapes the immutable registry directory')
        if hashlib.sha256(path.read_bytes()).hexdigest() != record['bddl_sha256']:
            raise ValueError('frozen BDDL hash changed')
        states_path = (manifest.parent / record['init_states_path']).resolve(strict=True)
        if Path(record['init_states_path']).is_absolute() or not states_path.is_relative_to(manifest.parent):
            raise ValueError('init states escape registry directory')
        states_raw = states_path.read_bytes()
        if hashlib.sha256(states_raw).hexdigest() != record['init_states_sha256']:
            raise ValueError('native init state hash changed')
        states = json.loads(states_raw)
        if not isinstance(states, list) or not states or not all(
                isinstance(s, list) and s and all(type(x) in (int,float) and math.isfinite(x) for x in s)
                for s in states):
            raise ValueError('nonempty finite native state vectors required')
        if version2:
            native=(manifest.parent/record['native_task_path']).resolve(strict=True)
            if Path(record['native_task_path']).is_absolute() or not native.is_relative_to(manifest.parent) or native != path.with_name('native-task.json'):
                raise ValueError('native descriptor must be adjacent to BDDL inside bundle')
            if hashlib.sha256(native.read_bytes()).hexdigest()!=record['native_task_sha256']:
                raise ValueError('native task descriptor hash changed')
            descriptor=json.loads(native.read_bytes())
            if descriptor.get('schema_version')!='native_task_v2':
                raise ValueError('unsupported native task descriptor')
        entries.append((name, record['task_name'], path, states))
    if benchmark_module is None:
        benchmark_module = native_benchmark()
    mapping = benchmark_module.get_benchmark_dict(help=False)
    signature = hashlib.sha256(raw+b'\x00'+str(manifest.parent).encode()).hexdigest()
    # Validate all names before mutation, so collisions do not partially register a manifest.
    for name, _, _, _ in entries:
        if name in mapping and getattr(mapping[name], '_tg_signature', None) != signature:
            raise ValueError(f'native suite namespace collision: {name}')
    if version2:
        from .native_domain import register_native_problem
        register_native_problem()
    for name, task_name, path, states in entries:
        if name in mapping:
            continue
        def make_suite(task_name, path, signature, states):
            class GeneratedSuite:
                n_tasks = 1
                _tg_signature = signature
                def get_task(self, task_id):
                    if type(task_id) is not int or task_id != 0:
                        raise ValueError('generated suite contains only task 0')
                    return SimpleNamespace(name=task_name, bddl_path=path)
                def get_task_init_states(self, task_id):
                    self.get_task(task_id)
                    return [list(state) for state in states]
            return GeneratedSuite
        cls = make_suite(task_name, path, signature, states)
        cls.__name__ = name
        benchmark_module.register_benchmark(cls)
    return tuple(name for name, _, _, _ in entries)


def bootstrap():
    """Called by an isolated runtime's .pth; disabled in every ordinary process."""
    path = os.environ.get('TG_BUNDLE_REGISTRY')
    if path:
        # SDK imports probe native libraries in Python subprocesses. Suppress
        # generated registration only while those import-time probes inherit
        # our environment; later real workers must receive the original path.
        os.environ.pop('TG_BUNDLE_REGISTRY', None)
        try:
            register_suites(path)
        finally:
            os.environ['TG_BUNDLE_REGISTRY'] = path
