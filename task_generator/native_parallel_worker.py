"""Fresh-interpreter native worker. Never fork a live simulator/EGL context."""
import argparse
import importlib
import json
from pathlib import Path
import sys
import time
import traceback


def main():
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);a=p.parse_args()
    config=json.loads(Path(a.config).read_text());root=Path(config['code_root']).resolve()
    for name in list(sys.modules):
        if any(name==prefix or name.startswith(prefix+'.') for prefix in ('task_generator','task_proposer','runtime_plugins')):del sys.modules[name]
    sys.path.insert(0,str(root))
    from task_proposer.artifacts import publish,read_ref,file_ref
    from task_proposer.identity import canonical
    from task_proposer.contracts import require
    origins={}
    def load(name):
        module,function=name.split(':',1);ref=config.get('source_refs',{}).get(module)
        if ref is not None:
            read_ref(ref,json_value=False)
            spec=importlib.util.spec_from_file_location(module,ref['path']);actual=importlib.util.module_from_spec(spec);sys.modules[module]=actual;spec.loader.exec_module(actual)
            require(Path(actual.__file__).resolve()==Path(ref['path']).resolve(),'parallel explicit source changed')
        else:
            actual=importlib.import_module(module)
            require(Path(actual.__file__).resolve().is_relative_to(root),'parallel handler escaped frozen source root')
        origins[module]=file_ref(actual.__file__)
        return getattr(actual,function)
    state=None;manager=None
    try:
        opened=time.monotonic();state=load(config['initializer'])(config['payload'])
        if hasattr(state,'__enter__'):manager=state;state=manager.__enter__()
        publish(Path(config['folder'])/'ready.json',canonical(dict(pid=__import__('os').getpid(),code_root=str(root),initialization_s=time.monotonic()-opened,origins=origins,python=file_ref(sys.executable))).encode())
        for line in sys.stdin:
            request=json.loads(line);destination=Path(request['result']);task_id=request['task_id']
            try:
                started=time.monotonic();value=load(request['handler'])(state,request['item'],lambda:None)
                result=dict(task_id=task_id,value=value,execution=dict(pid=__import__('os').getpid(),elapsed_s=time.monotonic()-started,origins=origins))
            except BaseException as error:
                traceback.print_exc();result=dict(task_id=task_id,error=type(error).__name__+': '+str(error))
            publish(destination,canonical(result).encode())
    except BaseException as error:
        traceback.print_exc();publish(Path(config['folder'])/'startup-error.json',canonical(dict(error=type(error).__name__+': '+str(error))).encode());raise
    finally:
        if manager is not None:manager.__exit__(None,None,None)
        elif hasattr(state,'close'):state.close()


if __name__=='__main__':main()
