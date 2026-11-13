"""Owned single-child lifecycle, shared by native collectors."""
import subprocess
import time
from pathlib import Path
import os
import signal
from task_proposer.artifacts import file_ref,publish
from task_proposer.identity import canonical
from task_proposer.contracts import require


def terminate_owned(child,*,grouped=False):
    """A grouped child owns a fresh session containing only its native tree."""
    def send(sig):
        try:
            if grouped:os.killpg(child.pid,sig)
            elif sig==signal.SIGTERM:child.terminate()
            else:child.kill()
        except ProcessLookupError:pass
    send(signal.SIGTERM)
    try:child.wait(timeout=5)
    except subprocess.TimeoutExpired:send(signal.SIGKILL);child.wait()
    # The parent may exit promptly while a descendant ignores TERM.
    if grouped:send(signal.SIGKILL)


def run_serial(command,*,cwd,env,folder,heartbeat,poll_seconds=.25,owner_fd=None):
    """One foreground child, short polling, cleanup if lease heartbeat fails."""
    require(0<poll_seconds<=1,'short heartbeat polling required')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False,mode=0o700);child=None
    from .scene_budget import allocate_child_scene,cancellable_heartbeat,BorrowedSceneLease
    heartbeat=cancellable_heartbeat(heartbeat)
    lease,env=allocate_child_scene(env,heartbeat)
    grouped=isinstance(lease,BorrowedSceneLease)
    descriptors=(() if owner_fd is None else (owner_fd,))+(() if lease is None else lease.inherited_fds())
    try:
        with (folder/'stdout.log').open('xb') as out,(folder/'stderr.log').open('xb') as err:
            heartbeat();child=subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,pass_fds=descriptors,start_new_session=grouped)
            while child.poll() is None:heartbeat();time.sleep(poll_seconds)
            code=child.wait();heartbeat()
        result=dict(returncode=code,stdout=file_ref(folder/'stdout.log'),stderr=file_ref(folder/'stderr.log'))
        publish(folder/'exit.json',canonical(result).encode());require(code==0,'private production child failed; partial measurements preserved')
        return result
    finally:
        if child is not None and child.poll() is None:
            terminate_owned(child,grouped=grouped)
        if lease is not None:lease.close()

