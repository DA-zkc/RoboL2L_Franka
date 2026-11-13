"""One budgeted, deterministic coordinator for independent native work.

The supplied serial callable has identical semantics and runs when the shared
budget is full. Workers never recursively create pools. Results are consumed
in input order, so scheduling speed cannot select a different witness.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
from task_proposer.artifacts import publish
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .scene_budget import current_budget_spec,budget_from_spec,scene_resources,ENV,current_scene_group,group_environment

LEASE_FD='TG_NATIVE_SCENE_LEASE_FD'
DEPTH='TG_NATIVE_PARALLEL_DEPTH'


def inherited_lease(spec):
    value=os.environ.get(LEASE_FD)
    if value is None:return False
    try:
        descriptor=int(value);stat=os.fstat(descriptor)
        group=current_scene_group()
        directory=Path(spec['directory']) if group is None else group.path.parent/'groups'/group.path.stem
        return any(path.stat().st_ino==stat.st_ino and path.stat().st_dev==stat.st_dev for path in directory.glob('*.lease'))
    except (ValueError,OSError):return False


class NativePool:
    def __init__(self,*,initializer,payload,heartbeat,workers=None,budget=None,folder=None,source_refs=None):
        self.spec=budget if budget is not None else payload.get('budget_spec',current_budget_spec())
        self.workers=workers if workers is not None else (self.spec or {}).get('worker_count',4)
        require(type(self.workers) is int and self.workers>0,'positive configurable native worker count required')
        self.initializer=initializer;self.payload=payload;self.heartbeat=heartbeat
        self.cpu_workers=bool((self.spec or {}).get('cpu_only_workers'))
        require(not self.cpu_workers or initializer=='task_generator.native_parallel_context:open_worker_context','CPU-only reservation requires the verified non-rendering worker initializer')
        self.source_refs=source_refs or {}
        output_root=os.environ.get('TG_NATIVE_PARALLEL_OUTPUT') or (str(Path(payload['artifact_root'])/'native-parallel-executions') if payload.get('artifact_root') else None)
        self.folder=Path(folder) if folder is not None else (Path(output_root)/uuid.uuid4().hex if output_root else Path(tempfile.mkdtemp(prefix='native-parallel-')))
        self.budget=None if self.spec is None else budget_from_spec(self.spec)
        self.group=current_scene_group()
        self.children=[];self.parent_lease=None;self.counter=0;self.stale=[]
        self.enabled=self.budget is not None and self.workers>1 and int(os.environ.get(DEPTH,'0'))==0

    def __enter__(self):
        if self.enabled and not inherited_lease(self.spec):
            if self.group is None:self.parent_lease=self.budget.acquire(self._resources(),heartbeat=self.heartbeat)
            else:
                while self.parent_lease is None:
                    self.heartbeat();self.parent_lease=self.group.try_borrow()
                    if self.parent_lease is None:time.sleep(.1)
        return self

    def _resources(self,*,cpu_only=False):
        gpu=os.environ.get('MUJOCO_EGL_DEVICE_ID')
        if gpu not in self.spec['policy']['gpu_limits']:gpu=None
        return scene_resources(self.spec,gpu=None if cpu_only else gpu)

    def _spawn(self):
        lease=self.budget.try_acquire(self._resources(cpu_only=self.cpu_workers)) if self.group is None else self.group.try_borrow(cpu_only=self.cpu_workers)
        if lease is None:return None
        self.counter+=1;folder=self.folder/('worker-'+str(self.counter));folder.mkdir(parents=True,exist_ok=False)
        config=dict(code_root=str(Path(__file__).resolve().parent.parent),initializer=self.initializer,payload=self.payload,folder=str(folder.resolve()),source_refs=self.source_refs)
        publish(folder/'config.json',canonical(config).encode());stdout=(folder/'stdout.log').open('xb');stderr=(folder/'stderr.log').open('xb')
        env=os.environ.copy();env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
        if self.cpu_workers:
            from .native_headless import cpu_worker_environment
            env=cpu_worker_environment(env)
        env.update(group_environment(self.group))
        env.update({ENV:canonical(self.spec),LEASE_FD:str(lease.fileno()),DEPTH:'1', 'PYTHONUNBUFFERED':'1','PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1',
                    'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'})
        try:
            child=subprocess.Popen([sys.executable,'-B',str(Path(__file__).with_name('native_parallel_worker.py')),'--config',str((folder/'config.json').resolve())],env=env,cwd=config['code_root'],stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,text=True,pass_fds=lease.inherited_fds())
        except BaseException:stdout.close();stderr.close();lease.close();raise
        row=dict(process=child,lease=lease,folder=folder,stdout=stdout,stderr=stderr,busy=None)
        self.children.append(row);return row

    def _stop(self,row):
        child=row['process']
        if child.poll() is None:
            # No descendant pools are permitted in the worker protocol.
            child.terminate()
            try:child.wait(timeout=5)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        if child.stdin is not None:child.stdin.close()
        row['stdout'].close();row['stderr'].close();row['lease'].close()
        if row in self.children:self.children.remove(row)

    def _wait_ready(self):
        while True:
            self.heartbeat();ready=True
            for row in self.children:
                error=row['folder']/'startup-error.json'
                if error.exists():raise RuntimeError(json.loads(error.read_text())['error'])
                if row['process'].poll() is not None:raise RuntimeError('native parallel worker exited; logs preserved in '+str(row['folder']))
                ready=ready and (row['folder']/'ready.json').exists()
            if ready:return
            time.sleep(.05)

    def evaluate(self,items,*,handler,serial,accept=None):
        adapted=None if accept is None else lambda group,value:accept(value)
        return self.evaluate_groups({'one':items},handler=handler,serial=serial,accept=adapted)['one']

    def _retire_stale(self):
        for row,path,task_id in list(self.stale):
            if path.exists():
                actual=json.loads(path.read_text());require(actual['task_id']==task_id,'parallel speculative task identity changed')
                row['busy']=None;self.stale.remove((row,path,task_id))
            elif row['process'].poll() is not None:
                self._stop(row);self.stale.remove((row,path,task_id))

    def evaluate_groups(self,groups,*,handler,serial,accept=None):
        groups={key:list(items) for key,items in groups.items()}
        output={key:dict(selected=None,selected_index=None,results=[]) for key in groups}
        states={key:dict(sent=0,next=0,complete={},done=not items) for key,items in groups.items()}
        order=list(groups);turn=0
        def ready_group():
            nonlocal turn
            for _ in order:
                key=order[turn%len(order)];turn+=1
                if not states[key]['done'] and states[key]['sent']<len(groups[key]):return key
            return None
        def consume(key,index,value):
            output[key]['results'].append(value)
            if accept is not None and accept(key,value):
                output[key].update(selected=value,selected_index=index);states[key]['done']=True
            elif index+1==len(groups[key]):states[key]['done']=True
        try:
            if self.enabled:
                while len(self.children)<min(self.workers,sum(map(len,groups.values()))):
                    if self._spawn() is None:break
            self._retire_stale()
            if not self.children or all(row['busy'] is not None for row in self.children):
                # A prior branch's unneeded speculative work may still occupy
                # workers. The parent's existing scene/CPU lease can progress
                # this branch without resetting SDK contexts or overcommit.
                while not all(state['done'] for state in states.values()):
                    key=ready_group();index=states[key]['sent'];states[key]['sent']+=1
                    self.heartbeat();consume(key,index,serial(groups[key][index]));self._retire_stale()
                return output
            self._wait_ready();pending={};batch=uuid.uuid4().hex
            while not all(state['done'] for state in states.values()):
                self.heartbeat()
                self._retire_stale()
                for row in self.children:
                    if row['busy'] is not None:continue
                    key=ready_group()
                    if key is None:break
                    index=states[key]['sent'];states[key]['sent']+=1;identity=(key,index);task_id=batch+'-'+uuid.uuid4().hex;destination=(row['folder']/(task_id+'.json')).resolve()
                    request=dict(task_id=task_id,item=groups[key][index],handler=handler,result=str(destination))
                    row['process'].stdin.write(canonical(request)+'\n');row['process'].stdin.flush();row['busy']=identity;pending[identity]=(row,destination,task_id)
                for (key,index),(row,path,task_id) in list(pending.items()):
                    if path.exists():
                        actual=json.loads(path.read_text());require(actual['task_id']==task_id,'parallel task identity changed')
                        states[key]['complete'][index]=actual;row['busy']=None;del pending[(key,index)]
                    elif row['process'].poll() is not None:raise RuntimeError('native parallel worker exited; logs preserved in '+str(row['folder']))
                for key,state in states.items():
                    while not state['done'] and state['next'] in state['complete']:
                        index=state['next'];actual=state['complete'].pop(index)
                        if 'error' in actual:raise RuntimeError(actual['error'])
                        consume(key,index,actual['value']);state['next']+=1
                    if state['done']:
                        for identity,(row,path,task_id) in list(pending.items()):
                            if identity[0]==key:self.stale.append((row,path,task_id));del pending[identity]
                if not all(state['done'] for state in states.values()):time.sleep(.01)
            return output
        except BaseException:
            for row in list(self.children):self._stop(row)
            raise

    def close(self):
        for row in list(self.children):self._stop(row)
        self.stale=[]
        if self.parent_lease is not None:self.parent_lease.close();self.parent_lease=None

    def __exit__(self,*unused):self.close()
