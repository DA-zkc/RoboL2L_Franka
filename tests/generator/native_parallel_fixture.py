import os
import time


def initialize(payload):
    if payload.get('initializations'):
        with open(payload['initializations'],'a') as stream:stream.write(str(os.getpid())+'\n')
    return dict(counter=0,base=payload.get('base',0))


def handle(state,job,heartbeat):
    started=time.monotonic()
    until=time.monotonic()+job.get('delay',0)
    while time.monotonic()<until:heartbeat();time.sleep(.01)
    if job.get('error'):raise ValueError('fixture worker error')
    state['counter']+=1
    return dict(index=job['index'],pid=os.getpid(),counter=state['counter'],passed=job.get('passed',False),base=state['base'],started=started,ended=time.monotonic())


def nested(state,job,heartbeat):
    from task_generator.native_parallel import NativePool
    with NativePool(initializer='tests.generator.native_parallel_fixture:initialize',payload={},heartbeat=heartbeat,workers=4) as pool:
        result=pool.evaluate([dict(index=0)],handler='tests.generator.native_parallel_fixture:handle',serial=lambda item:dict(pid=os.getpid()),accept=None)
    return dict(pid=os.getpid(),nested_pid=result['results'][0]['pid'])
