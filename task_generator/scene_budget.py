"""Cross-process admission for resident native scenes, CPU and memory.

File locks own capacity, so process death releases a lease without trusting a
PID or rewriting another process's record. Allocations are scheduling evidence,
never physical acceptance criteria or claims about actual device execution.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
import json
import os
from pathlib import Path
import time
import uuid
from task_proposer.contracts import require
from task_proposer.identity import canonical

_scope=ContextVar('native_scene_budget',default=None)
_group=ContextVar('native_scene_group',default=None)
_cancel=ContextVar('native_scene_cancel',default=None)
ENV='TG_NATIVE_SCENE_BUDGET'
GROUP_ENV='TG_NATIVE_SCENE_GROUP'


@contextmanager
def cancellation_scope(event):
    token=_cancel.set(event)
    try:yield
    finally:_cancel.reset(token)


def cancellable_heartbeat(heartbeat):
    event=_cancel.get()
    if event is None:return heartbeat
    def check():
        if event.is_set():raise RuntimeError('native job cancelled by shared scheduler')
        heartbeat()
    return check


@contextmanager
def group_scope(group):
    token=_group.set(group)
    try:yield
    finally:_group.reset(token)


def current_scene_group():
    group=_group.get()
    if group is not None:return group
    if not os.environ.get(GROUP_ENV):return None
    value=json.loads(os.environ[GROUP_ENV]);spec=current_budget_spec()
    path=Path(value['path']).resolve();fd=value['fd']
    require(spec is not None and path.parent==Path(spec['directory']).resolve(),'scene group escaped shared budget')
    actual=os.fstat(fd);expected=path.stat()
    require((actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino),'inherited scene group descriptor changed')
    return SceneGroupView(path,fd,json.loads(path.read_text())['resources'])


def group_environment(group):
    return {} if group is None else {GROUP_ENV:canonical(dict(path=str(group.path),fd=group.fileno()))}


@contextmanager
def budget_scope(spec):
    token=_scope.set(spec)
    try:yield
    finally:_scope.reset(token)


def current_budget_spec():
    value=_scope.get()
    if value is None and os.environ.get(ENV):value=json.loads(os.environ[ENV])
    return None if value is None else json.loads(canonical(value))


def budget_environment():
    spec=current_budget_spec()
    return {} if spec is None else dict(group_environment(current_scene_group()),**{ENV:canonical(spec)})


def allocate_child_scene(env,heartbeat):
    """Reserve before spawn; caller passes and holds the returned live fd."""
    actual=dict(env);spec=json.loads(actual[ENV]) if actual.get(ENV) else current_budget_spec()
    if spec is None:return None,actual
    gpu=actual.get('MUJOCO_EGL_DEVICE_ID')
    if gpu not in spec['policy']['gpu_limits']:gpu=None
    group=current_scene_group()
    if group is not None:
        require(group.resources['gpu']==gpu,'native child GPU differs from reserved scene group')
        while True:
            heartbeat();lease=group.try_borrow()
            if lease is not None:break
            time.sleep(.1)
        actual.update(group_environment(group))
    else:lease=budget_from_spec(spec).acquire(scene_resources(spec,gpu=gpu),heartbeat=heartbeat)
    actual[ENV]=canonical(spec);actual['TG_NATIVE_SCENE_LEASE_FD']=str(lease.fileno())
    # One BLAS/OpenMP team per scene would multiply the CPU reservation.
    actual.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
    return lease,actual


def validate_policy(policy):
    fields={'max_scenes','max_cpu_tokens','max_memory_mib','gpu_limits',
            'reserved_scenes','reserved_cpu_tokens','reserved_memory_mib'}
    require(isinstance(policy,dict) and fields<=set(policy)<=fields|{'max_gpu_scenes'},'exact scene budget policy required')
    require(type(policy['max_scenes']) is int and 0<policy['max_scenes'] and ('max_gpu_scenes' in policy or policy['max_scenes']<=32),'scene budget exceeds 32 total scenes')
    if 'max_gpu_scenes' in policy:require(type(policy['max_gpu_scenes']) is int and 0<policy['max_gpu_scenes']<=32,'GPU budget exceeds 32 scenes')
    for name in ('max_cpu_tokens','max_memory_mib'):
        require(type(policy[name]) is int and policy[name]>0,'positive '+name+' budget required')
    for name,limit in (('reserved_scenes','max_scenes'),('reserved_cpu_tokens','max_cpu_tokens'),('reserved_memory_mib','max_memory_mib')):
        require(type(policy[name]) is int and 0<=policy[name]<=policy[limit],'invalid retained resource budget')
    require(isinstance(policy['gpu_limits'],dict) and all(type(k) is str and k.isdecimal() and type(v) is int and v>0 for k,v in policy['gpu_limits'].items()),'explicit GPU capacity budget required')
    return policy


class SceneLease:
    def __init__(self,stream,path,resources):self.stream=stream;self.path=path;self.resources=resources
    def fileno(self):return self.stream.fileno()
    def inherited_fds(self):return (self.fileno(),)
    def try_borrow(self,*,cpu_only=False):return SceneGroupView(self.path,self.fileno(),self.resources).try_borrow(cpu_only=cpu_only)
    def close(self):
        if not self.stream.closed:
            # Do not explicitly LOCK_UN: an inherited child fd must keep owning
            # the same flock if its parent dies or closes its descriptor first.
            self.stream.close()
    def __enter__(self):return self
    def __exit__(self,*unused):self.close()


class BorrowedSceneLease(SceneLease):
    def __init__(self,stream,path,resources,group):
        super().__init__(stream,path,resources);self.group=group
    def inherited_fds(self):return (self.fileno(),self.group.fileno())


class SceneGroupView:
    """Borrow local slots while the one global reservation stays fully charged."""
    def __init__(self,path,fd,resources):self.path=Path(path);self.fd=fd;self.resources=resources
    def fileno(self):return self.fd
    def try_borrow(self,*,cpu_only=False):
        gpu_count=self.resources.get('gpu_scenes',self.resources['scenes'] if self.resources['gpu'] is not None else 0)
        directory=self.path.parent/'groups'/self.path.stem;directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        for index in range(self.resources['scenes']):
            if 'gpu_scenes' in self.resources and (index<gpu_count)==cpu_only:continue
            path=directory/(str(index)+'.lease');stream=path.open('a+')
            try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:stream.close();continue
            row=dict(scenes=1,cpu_tokens=1,memory_mib=self.resources['memory_mib']//self.resources['scenes'],gpu=None if cpu_only else self.resources['gpu'])
            if 'gpu_scenes' in self.resources:row['gpu_scenes']=0 if cpu_only else int(row['gpu'] is not None)
            stream.seek(0);stream.truncate();stream.write(canonical(dict(resources=row,owner_pid=os.getpid())));stream.flush()
            return BorrowedSceneLease(stream,path,row,self)
        return None


class SceneBudget:
    def __init__(self,directory,policy):
        self.directory=Path(directory).resolve();self.policy=validate_policy(json.loads(canonical(policy)))
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        with self._guard():
            path=self.directory/'policy.json'
            if path.exists():require(json.loads(path.read_text())==self.policy,'shared scene budget policy differs from active policy')
            else:
                with path.open('x') as stream:stream.write(canonical(self.policy))

    @contextmanager
    def _guard(self):
        with (self.directory/'admission.lock').open('a') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(guard,fcntl.LOCK_UN)

    def _resources(self,resources):
        require(isinstance(resources,dict) and set(resources)<={'scenes','cpu_tokens','memory_mib','gpu','gpu_scenes'},'typed native resource request required')
        row=dict(scenes=resources.get('scenes',1),cpu_tokens=resources.get('cpu_tokens',1),memory_mib=resources.get('memory_mib',0),gpu=resources.get('gpu'))
        require(type(row['scenes']) is int and row['scenes']>0,'positive atomic scene reservation required')
        require(type(row['cpu_tokens']) is int and row['cpu_tokens']>0 and type(row['memory_mib']) is int and row['memory_mib']>=0,'positive CPU and nonnegative memory request required')
        require(row['gpu'] is None or type(row['gpu']) is str and row['gpu'] in self.policy['gpu_limits'],'undeclared native GPU resource')
        if 'max_gpu_scenes' in self.policy:
            row['gpu_scenes']=resources.get('gpu_scenes',row['scenes'] if row['gpu'] is not None else 0)
            require(type(row['gpu_scenes']) is int and 0<=row['gpu_scenes']<=row['scenes'] and (row['gpu'] is not None or row['gpu_scenes']==0),'invalid GPU scene allocation')
        else:require('gpu_scenes' not in resources,'split GPU resources require split policy')
        return row

    def _usage(self):
        p=self.policy;usage=dict(scenes=p['reserved_scenes'],cpu_tokens=p['reserved_cpu_tokens'],memory_mib=p['reserved_memory_mib'],gpus={k:0 for k in p['gpu_limits']})
        for path in self.directory.glob('*.lease'):
            with path.open('r+') as stream:
                try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    row=json.load(stream)['resources']
                    for key in ('scenes','cpu_tokens','memory_mib'):usage[key]+=row[key]
                    if row['gpu'] is not None:usage['gpus'][row['gpu']]+=row.get('gpu_scenes',row['scenes'])
                else:
                    # Only stale, unlocked records are removed, under admission.
                    path.unlink()
        return usage

    def usage(self):
        with self._guard():return self._usage()

    def try_acquire(self,resources):
        row=self._resources(resources);p=self.policy
        with self._guard():
            usage=self._usage()
            if any(usage[k]+row[k]>p[limit] for k,limit in (('scenes','max_scenes'),('cpu_tokens','max_cpu_tokens'),('memory_mib','max_memory_mib'))):return None
            if 'max_gpu_scenes' in p and sum(usage['gpus'].values())+row['gpu_scenes']>p['max_gpu_scenes']:return None
            if row['gpu'] is not None and usage['gpus'][row['gpu']]+row.get('gpu_scenes',row['scenes'])>p['gpu_limits'][row['gpu']]:return None
            path=self.directory/(uuid.uuid4().hex+'.lease');stream=path.open('x+')
            try:
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                stream.write(canonical(dict(resources=row,owner_pid=os.getpid(),allocated_at=time.time())));stream.flush()
                return SceneLease(stream,path,row)
            except BaseException:stream.close();path.unlink(missing_ok=True);raise

    def acquire(self,resources,*,heartbeat,poll_seconds=.1):
        require(type(poll_seconds) in (int,float) and 0<poll_seconds<=1,'short cancellable admission polling required')
        while True:
            heartbeat();lease=self.try_acquire(resources)
            if lease is not None:return lease
            time.sleep(poll_seconds)


def budget_from_spec(spec):
    return SceneBudget(spec['directory'],spec['policy'])


def scene_resources(spec,*,gpu=None,scenes=1,gpu_scenes=None):
    row=dict(scenes=scenes,cpu_tokens=scenes,memory_mib=spec['scene_memory_mib']*scenes,gpu=gpu)
    if gpu_scenes is not None:row['gpu_scenes']=gpu_scenes
    return row


def native_job_scene_slots(job,spec):
    if spec is None or not spec.get('reserve_worker_groups'):return 1
    return spec['worker_count']+1 if job.get('stage')=='seed' or job.get('stage')=='collect' and job.get('collection_stage')=='seed' else 1


def runtime_scene_budget(config,root):
    """Operational defaults only; these never enter task/profile semantics."""
    options=config.get('native_parallel',{})
    require(isinstance(options,dict),'typed native parallel runtime policy required')
    allowed={'cpu_only_workers','max_gpu_scenes','workers','scene_memory_mib','max_scenes','max_cpu_tokens','max_memory_mib','gpu_limits','reserved_scenes','reserved_cpu_tokens','reserved_memory_mib','budget_directory','reserve_worker_groups'}
    require(set(options)<=allowed,'unknown native parallel runtime policy field')
    try:cpus=len(os.sched_getaffinity(0))
    except AttributeError:cpus=os.cpu_count() or 1
    try:memory=int(os.sysconf('SC_PHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')/1024**2*.8)
    except (ValueError,OSError):
        # macOS does not expose SC_PHYS_PAGES. This read-only inventory is not
        # environment capture and is never passed into checker parameters.
        import subprocess
        memory=int(int(subprocess.check_output(['/usr/sbin/sysctl','-n','hw.memsize'],text=True))/1024**2*.8)
    cpu_only=options.get('cpu_only_workers',False);require(type(cpu_only) is bool,'explicit CPU-only worker mode required')
    policy=dict(max_scenes=options.get('max_scenes',options.get('max_cpu_tokens',cpus) if cpu_only else 32),max_cpu_tokens=options.get('max_cpu_tokens',cpus),max_memory_mib=options.get('max_memory_mib',memory),gpu_limits=options.get('gpu_limits',{}),reserved_scenes=options.get('reserved_scenes',0),reserved_cpu_tokens=options.get('reserved_cpu_tokens',0),reserved_memory_mib=options.get('reserved_memory_mib',0))
    if cpu_only:policy['max_gpu_scenes']=options.get('max_gpu_scenes',32)
    else:require('max_gpu_scenes' not in options,'GPU split budget requires CPU-only workers')
    validate_policy(policy)
    workers=options.get('workers',4);estimate=options.get('scene_memory_mib',1536)
    require(type(workers) is int and workers>0 and type(estimate) is int and estimate>0,'positive native worker/memory admission estimates required')
    require(estimate<=policy['max_memory_mib']-policy['reserved_memory_mib'],'one native scene exceeds configured available memory budget')
    reserve=options.get('reserve_worker_groups',False);require(type(reserve) is bool,'explicit joint reservation policy required')
    if reserve:
        count=workers+1
        require(policy['gpu_limits'] and all(v>=(1 if cpu_only else count) for v in policy['gpu_limits'].values()),'each joint GPU must fit a complete parent and worker group')
        require(count<=policy['max_scenes']-policy['reserved_scenes'] and count<=policy['max_cpu_tokens']-policy['reserved_cpu_tokens'] and count*estimate<=policy['max_memory_mib']-policy['reserved_memory_mib'],'one complete worker group exceeds shared resource budget')
    directory=Path(options.get('budget_directory',Path(root)/'native-scene-budget')).resolve()
    require(directory.is_relative_to(Path(root).resolve()),'shared scene budget escapes artifact root')
    return dict(directory=str(directory),policy=policy,scene_memory_mib=estimate,worker_count=workers,reserve_worker_groups=reserve,cpu_only_workers=cpu_only)
