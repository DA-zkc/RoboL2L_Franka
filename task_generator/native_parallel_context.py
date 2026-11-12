"""Explicit original-adapter reconstruction for a private worker process.

No native pointer, model, renderer or controller is pickled/forked. A worker
reopens the exact seed/build/runtime and uses the parent's measured profile;
individual tasks restore their complete MuJoCo integration state themselves.
"""
from contextlib import contextmanager
import json
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .scene_budget import current_budget_spec,runtime_scene_budget


def context_payload(context):
    origin=context.provenance
    required={'build_manifest','runtime_lock','profile_ref','artifact_root'}
    require(required<=set(origin),'explicit original native worker reconstruction references required')
    return json.loads(canonical(dict(build_manifest=origin['build_manifest'],runtime_lock=origin['runtime_lock'],profile_ref=origin['profile_ref'],artifact_root=origin['artifact_root'],seed=context.seed,active_profile=context.profile,task_id=context.config['definition']['task_id'],config_hash=context.build['config']['sha256'],budget_spec=current_budget_spec() or runtime_scene_budget({},origin['artifact_root']))))


@contextmanager
def open_worker_context(payload):
    from .native_context import open_native_context
    cpu_only=bool(payload.get('budget_spec',{}).get('cpu_only_workers',False))
    options={'rendering':False} if cpu_only else {}
    with open_native_context(payload['build_manifest'],payload['runtime_lock'],payload['seed'],payload['profile_ref'],artifact_root=payload['artifact_root'],**options) as context:
        require(context.config['definition']['task_id']==payload['task_id'] and context.build['config']['sha256']==payload['config_hash'],'parallel context config/build identity changed')
        context.profile=json.loads(canonical(payload['active_profile']))
        yield context
