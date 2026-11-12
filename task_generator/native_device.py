"""Per-dispatch hardware allocation, separate from immutable build identity.

The scheduler supplies an explicit authorized device inventory. Context is local
to a worker thread; no environment or frozen runtime lock is mutated in-process.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from task_proposer.contracts import require

_device=ContextVar('native_execution_device',default=None)


def normalize_execution_device(device):
    require(isinstance(device,dict) and 'gpu' in device,'explicit execution device GPU required')
    gpu=str(device['gpu']);egl=str(device.get('egl_device_id',gpu))
    require(gpu.isdecimal() and egl.isdecimal(),'numeric execution device GPU/EGL IDs required')
    value=dict(gpu=gpu,egl_device_id=egl)
    if 'resource' in device:value['resource']=device['resource']
    return value


def current_execution_device():
    value=_device.get()
    return None if value is None else dict(value)


@contextmanager
def execution_device_scope(device):
    token=_device.set(None if device is None else normalize_execution_device(device))
    try:yield
    finally:_device.reset(token)


def runtime_execution_device(lock):
    return current_execution_device() or normalize_execution_device(lock)


def execution_environment(lock):
    device=runtime_execution_device(lock)
    from .scene_budget import budget_environment
    return dict(budget_environment(),CUDA_VISIBLE_DEVICES=device['gpu'],MUJOCO_EGL_DEVICE_ID=device['egl_device_id'])


def semantic_native_request(request):
    """Only hardware allocation is excluded; code/config/policy stay immutable."""
    return {key:value for key,value in request.items() if key!='execution_device'}


def request_execution_device(request,lock):
    return normalize_execution_device(request.get('execution_device',lock))


def validate_child_device(request,lock):
    import os
    device=request_execution_device(request,lock)
    require(os.environ.get('CUDA_VISIBLE_DEVICES')==device['gpu'] and os.environ.get('MUJOCO_EGL_DEVICE_ID')==device['egl_device_id'],'actual native device environment differs from allocation')
    return device


def validate_execution_device_record(request,execution,lock):
    actual=execution.get('execution_device')
    if 'execution_device' in request:
        require(actual is not None and normalize_execution_device(actual)==request_execution_device(request,lock),'native execution device receipt differs from request')
    elif actual is not None:
        require(normalize_execution_device(actual)==normalize_execution_device(lock),'legacy native execution device differs from frozen runtime')
    return True


def runtime_execution_devices(config):
    """Independent matrix entrypoints default to one dynamic hardware pool."""
    policy=config.get('resource_policy','dynamic')
    require(policy in ('dynamic','fixed'),'unknown native resource policy')
    if policy=='fixed':return None
    devices={key:normalize_execution_device(dict(row,resource=key)) for key,row in config['resources'].items()}
    require(len({row['gpu'] for row in devices.values()})==len(devices),'duplicate physical GPU resources would bypass capacity')
    return devices


class GPUMemoryAdmission:
    """Conservative live admission; explicit scene budgets are never guessed.

    Live free memory includes running scenes and other users. Reserve another
    declared scene budget for each dispatch since that measurement. A fresh
    measurement replaces these reservations rather than charging active usage
    twice. This is a best-effort admission guard, not a GPU memory guarantee.
    """
    def __init__(self,devices,*,reserve_mib,per_scene_mib,poll_seconds=.5,run=None,clock=None):
        import subprocess,time
        require(type(reserve_mib) is int and reserve_mib>=0 and type(per_scene_mib) is int and per_scene_mib>0,'explicit nonnegative reserve and positive scene memory budgets required')
        require(type(poll_seconds) in (int,float) and 0<poll_seconds<=5,'short GPU memory poll interval required')
        self.devices=devices;self.reserve_mib=reserve_mib;self.per_scene=per_scene_mib;self.poll=poll_seconds
        self.run=run or subprocess.run;self.clock=clock or time.monotonic;self.sampled=None;self.free={};self.reservations={key:{} for key in devices}

    def __call__(self,resource,occupied):
        return self.admit_weight(resource,occupied,1)

    def admit_weight(self,resource,occupied,requested):
        require(type(requested) is int and requested>0,'positive scene admission weight required')
        now=self.clock()
        if self.sampled is None or now-self.sampled>=self.poll:
            result=self.run(['nvidia-smi','--query-gpu=index,memory.free','--format=csv,noheader,nounits'],check=True,capture_output=True,text=True,timeout=5)
            free={}
            for line in result.stdout.splitlines():
                index,memory=[field.strip() for field in line.split(',')]
                require(index.isdecimal() and memory.isdecimal(),'invalid measured GPU memory inventory')
                free[index]=int(memory)
            require({str(row['gpu']) for row in self.devices.values()}<=set(free),'GPU memory inventory omits declared device')
            self.free=free;self.sampled=now
            self.reservations={key:{} for key in self.devices}
        return self.free[str(self.devices[resource]['gpu'])]>=self.reserve_mib+(sum(self.reservations[resource].values())+requested)*self.per_scene

    def reserve(self,resource,job_id):self.reserve_weight(resource,job_id,1)

    def reserve_weight(self,resource,job_id,weight):self.reservations[resource][job_id]=weight

    def release(self,resource,job_id):self.reservations[resource].pop(job_id,None)


def runtime_resource_admission(config):
    policy=config.get('gpu_memory_policy')
    if policy is None:return None
    require(isinstance(policy,dict),'explicit GPU memory policy required')
    return GPUMemoryAdmission(config['resources'],reserve_mib=policy['reserve_mib'],per_scene_mib=policy['per_scene_mib'],poll_seconds=policy.get('poll_seconds',.5))


def matrix_parallel_slots(capacities,requested):
    capacity=min(32,sum(capacities.values()))
    slots=capacity if requested is None else requested
    require(type(slots) is int and 0<slots<=capacity,'parallel slots exceed declared resource capacity or 32-scene matrix capacity')
    return slots
