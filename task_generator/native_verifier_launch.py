"""Outer launch adapter for an unchanged, independently locked native child.

Pure registration assembly need not otherwise import simulation SDK packages.
Load their real locked roots before the child's complete origin inventory; do
not manufacture origins, change the child's source, or relax its validation.
"""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import runpy
import sys


def _bound_json(ref):
    raw=Path(ref['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ref['sha256']:
        raise ValueError('native launcher input hash changed')
    return json.loads(raw)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--child-script',required=True,type=Path)
    parser.add_argument('--request',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--preflight-output',required=True,type=Path)
    args=parser.parse_args();command_argv=list(sys.argv)
    request=json.loads(args.request.read_bytes())
    if sys.platform=='linux':
        import ctypes,signal
        if ctypes.CDLL(None).prctl(1,signal.SIGTERM)!=0:
            raise RuntimeError('cannot arm native launcher parent-death signal')
    if os.getppid()!=request['parent_pid']:
        raise RuntimeError('native launcher parent exited')
    # Only stdlib executes until the code root is located through hash-bound
    # inputs. The existing native verifier then checks the complete runtime.
    initial_lock=_bound_json(request['runtime_lock'])
    _bound_json(initial_lock['code_manifest'])
    code=Path(initial_lock['code_manifest']['path']).parent.resolve(strict=True)
    sys.path.insert(0,str(code))
    from task_generator.native_worker import verify_runtime
    from task_generator.native_verifier import validate_execution_origins
    from task_proposer.artifacts import file_ref,read_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    lock=verify_runtime(request['runtime_lock'],request['artifact_root'])
    require(file_ref(sys.executable)==file_ref(lock['python']),'native launcher interpreter changed')
    script=file_ref(args.child_script)
    require(Path(script['path'])==code/'task_generator/native_verifier_child.py'
            and read_ref(lock['code_manifest'])['files'].get('task_generator/native_verifier_child.py')==script['sha256'],
            'native launcher child differs from frozen verifier')
    sdk=read_ref(lock['sdk_lock'])
    names=('task_generator','task_proposer','runtime_plugins',*sdk['module_roots'])
    origins={name:file_ref(importlib.import_module(name).__file__) for name in names}
    validate_execution_origins(origins,lock)
    publish(args.preflight_output,canonical(dict(schema_version='native_verifier_launch_preflight_v1',
        launcher=file_ref(__file__),child_script=script,request=file_ref(args.request),runtime_lock=request['runtime_lock'],
        python=file_ref(sys.executable),origins=origins,argv=command_argv)).encode())
    sys.argv=[script['path'],'--request',str(args.request),'--output',str(args.output)]
    runpy.run_path(script['path'],run_name='__main__')


if __name__=='__main__':main()
