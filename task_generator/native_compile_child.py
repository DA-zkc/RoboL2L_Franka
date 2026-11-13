"""Fresh locked-runtime child; called by absolute filename, never -m from a repo."""
import argparse
import ctypes
import importlib
import json
import os
from pathlib import Path
import runpy
import signal
import sys


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request',type=Path,required=True);args=parser.parse_args()
    request=json.loads(args.request.read_bytes())
    # Linux native deployment: an orphan must not keep a scene/GPU alive after
    # its owning worker process dies. This never signals any unrelated process.
    if sys.platform=='linux':
        result=ctypes.CDLL(None).prctl(1,signal.SIGTERM)
        if result!=0:raise RuntimeError('cannot arm native child parent-death signal')
    if os.getppid()!=request['parent_pid']:raise RuntimeError('native compile parent already exited')
    from task_generator.native_worker import verify_runtime
    from task_proposer.artifacts import read_ref,file_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    lock=verify_runtime(request['runtime_lock'],request['artifact_root'])
    from task_generator.native_device import validate_child_device
    device=validate_child_device(request,lock)
    code=Path(lock['code_manifest']['path']).parent
    origins={}
    for name in ('task_generator','task_generator.native_worker','task_generator.compiler','task_proposer','runtime_plugins','runtime_plugins.tg_generated_env.native_domain'):
        module=importlib.import_module(name);path=Path(module.__file__).resolve()
        require(path.is_relative_to(code),'mutable outer package shadowed frozen runtime: '+name);origins[name]=dict(source_path=str(path),sha256=file_ref(path)['sha256'])
    sdk=read_ref(lock['sdk_lock'],request['artifact_root'])
    for name,root in sdk['module_roots'].items():
        module=importlib.import_module(name);path=Path(module.__file__).resolve()
        require(path.is_relative_to(Path(root).resolve()),'native SDK import origin changed: '+name);origins[name]=dict(source_path=str(path),sha256=file_ref(path)['sha256'])
    helper=read_ref(lock['helper_script'],request['artifact_root'],json_value=False)
    require(lock['helper_script']['sha256']==request['helper_sha256'],'native helper identity changed')
    argv=[lock['helper_script']['path'],'--config',request['config']['path'],'--catalog',request['catalog']['path'],'--output',request['output'],'--mode',request['mode'],'--seed',str(request['seed']),'--suite',request['suite']]
    for root in request['source_roots']:argv+=['--source-root',root]
    sys.argv=argv
    runpy.run_path(lock['helper_script']['path'],run_name='__main__')
    verify_runtime(request['runtime_lock'],request['artifact_root'])
    require(read_ref(lock['helper_script'],request['artifact_root'],json_value=False)==helper,'native helper changed during execution')
    output=Path(request['output'])
    receipt=dict(schema_version='native_compile_child_receipt_v1',runtime_lock=request['runtime_lock'],config=request['config'],helper_sha256=request['helper_sha256'],imports_verified=True,imports=origins,build_manifest=file_ref(output/'build-manifest.json'))
    if 'execution_device' in request:receipt['execution_device']=device
    publish(output/'child-receipt.json',canonical(receipt).encode())


if __name__=='__main__':main()
