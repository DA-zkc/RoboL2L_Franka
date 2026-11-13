"""One independent original-adapter entry for all generated task families.

This module does not import simulation packages until a context is opened. The
caller owns one scheduler scene lease; this function starts no pool/subprocess.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import inspect
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .oracle_registry import OracleContext


def valid_rgb_frames(images):
    import math
    if not images:return False
    for image in images.values():
        rows=image.tolist() if hasattr(image,'tolist') else image
        if not isinstance(rows,(list,tuple)) or not rows or not isinstance(rows[0],(list,tuple)) or not rows[0]:return False
        width=len(rows[0]);pixels=[]
        for row in rows:
            if not isinstance(row,(list,tuple)) or len(row)!=width:return False
            for pixel in row:
                if not isinstance(pixel,(list,tuple)) or len(pixel)!=3:return False
                if not all(type(v) in (int,float) and math.isfinite(v) for v in pixel):return False
                pixels.extend(pixel)
        if max(pixels)<=min(pixels):return False
    return True


def initial_goal_false(context, goal):
    """Check the complete goal, including leaves without temporal trackers."""
    if goal['success']:return False
    ids=[condition['id'] for condition in context.config['definition']['goal']['conditions']]
    require(ids,'initial goal check requires explicit conditions')
    values=dict(goal.get('condition_values',{}));values.update(getattr(context.entry,'_tg_leaf_candidates',{}))
    return not all(values.get(cid) is True for cid in ids)


def bind_entities(env,rows):
    bindings={}
    for row in rows:
        require({'entity','body','joints','sites','geoms'}<=set(row),'complete native entity binding required')
        require(row['entity'] not in bindings,'duplicate native entity')
        m=env.sim.model
        bindings[row['entity']]=dict(body_id=int(m.body_name2id(row['body'])),body_name=row['body'],
            joint_ids=[int(m.joint_name2id(n)) for n in row['joints']],joint_names=list(row['joints']),
            site_ids={n:int(m.site_name2id(n)) for n in row['sites']},geom_ids={n:int(m.geom_name2id(n)) for n in row['geoms']})
        bound=bindings[row['entity']]
        require(all(index>=0 for index in [bound['body_id'],*bound['joint_ids'],*bound['site_ids'].values(),*bound['geom_ids'].values()]),'native binding lookup returned a missing ID')
    require(bindings,'native scene has no entities')
    return bindings


def bind_semantic_parts(env,assets):
    """Bind source annotations; never infer affordances from a name or AABB."""
    result={}
    for asset in assets:
        entity=asset['entity'];parts={}
        for source in asset.get('semantic_parts',[]):
            kind=source['native_kind'];require(kind in ('body','site','geom','joint'),'unsupported source semantic part binding')
            name=source['native_ref'].format(entity=entity);lookup=getattr(env.sim.model,kind+'_name2id')
            require(source['name'] not in parts,'duplicate semantic part')
            parts[source['name']]=dict(source,native_ref=name,native_id=int(lookup(name)))
        result[entity]=parts
    return result


@dataclass
class NativeContext(OracleContext):
    model: object=None
    data: object=None
    adapter: object=None
    profile: dict=None
    seed: int=0
    build: dict=None
    observations: dict=None

    def snapshot(self):
        from .physics import measure_native
        from .geometry import body_collision_inventory
        observed=dict(time_s=float(self.data.time),qpos=self.data.qpos.tolist(),qvel=self.data.qvel.tolist(),
                      physics=measure_native(self.model,self.data,[b['body_id'] for b in self.bindings.values()]))
        inventories={name:body_collision_inventory(self.model,self.data,b['body_id']) for name,b in self.bindings.items()}
        observed['bounds']={name:row['whole_asset_bounds'] if row['whole_asset_bounds'] is not None else row for name,row in inventories.items()}
        observed['goal']=self.entry._tg_bridge.query()
        return observed


@contextmanager
def open_native_context(build_ref,runtime_lock,seed,profile_ref,*,artifact_root=None,rendering=True):
    """Open/reset/close the unchanged original adapter in the locked child."""
    import numpy as np
    from .native_worker import verify_runtime
    from runtime_plugins.tg_generated_env import register_suites
    from cap_harness.libero.adapter import LiberoAdapter
    import sys
    build=read_ref(build_ref);profile=read_ref(profile_ref)
    root=Path(artifact_root or profile.get('artifact_root',Path(build_ref['path']).parent))
    lock=verify_runtime(runtime_lock,root)
    require(Path(sys.executable).resolve()==Path(lock['python']).resolve(),'native context must run in locked interpreter')
    require(read_ref(build['runtime_lock']).get('proof_native_compile_runtime')==runtime_lock,'native context runtime/build mismatch')
    config=read_ref(build['config'])
    registries=[r for r in build['native_files'] if r['path'].endswith('/registry-native.json')]
    require(len(registries)==1,'one bound native registry required')
    registry=read_ref(registries[0]);require(len(registry['suites'])==1,'one generated suite required')
    options=profile.get('runtime_options');require(isinstance(options,dict) and options.get('init_mode')=='seeded','frozen original seeded adapter options required')
    register_suites(registries[0]['path'])
    if rendering:adapter=LiberoAdapter(**options)
    else:
        from .native_headless import make_cpu_adapter
        adapter=make_cpu_adapter(LiberoAdapter,options)
    try:
        adapter.reset(registry['suites'][0]['name']+':0',seed)
        env=adapter.native_env.env;model=env.sim.model._model;data=env.sim.data._data
        if not rendering:
            from .native_headless import assert_no_renderer
            assert_no_renderer(env)
        require(env._tg['config']==config,'actual native config changed')
        bindings=bind_entities(env,build['binding_map'])
        if 'physics' in profile:
            from task_generator.calibration import bind_contact_allowances
            names={env.sim.model.geom_id2name(g):g for g in range(model.ngeom)}
            from types import SimpleNamespace
            actual=SimpleNamespace(model=model,data=data,entry=env,bindings=bindings);physics=dict(profile['physics'])
            if physics.get('workspace_policy')=='source_scene_and_conservative_robot_reach':
                from task_generator.native_protocol import derive_workspace_bounds
                derived=derive_workspace_bounds(actual,with_evidence=True)
                physics['workspace_bounds_m']=derived['bounds_m']
                physics['workspace_bounds_derivation']=derived['evidence']
            if physics.get('pair_cap_policy')=='actual_source_geometry_v1':
                from task_generator.native_protocol import derive_named_pair_caps
                caps=derive_named_pair_caps(actual,physics,profile.get('named_contact_allowances',[]))
                allowances=bind_contact_allowances(dict(profile,named_contact_allowances=caps),names)
            else:allowances=bind_contact_allowances(profile,names)
            static_entities=[entity for entity,binding in bindings.items() if any(model.jnt_type[j]==0 for j in binding['joint_ids'])] if profile.get('static_entity_policy')=='source_free_bodies' else profile.get('static_entities',list(bindings))
            profile=dict(profile,static_entities=static_entities,physics=dict(physics,allowed_contact_depth_m=allowances),kinematics=dict(profile.get('kinematics',{}),allowed_contact_depth_m=allowances))
        raw=adapter._raw_observation
        images={k:v for k,v in raw.items() if k.endswith('_image')}
        rgb_valid=valid_rgb_frames(images)
        source=file_ref(inspect.getfile(LiberoAdapter))
        context=NativeContext(config=config,profiles=env._tg['profiles'],bindings=bindings,
            semantic_parts=bind_semantic_parts(env,env._tg['assets']),entry=env,model=model,data=data,adapter=adapter,
            profile=profile,seed=seed,build=build,observations={'rgb_valid':rgb_valid},
            provenance={'adapter_source':source,'runtime_lock':runtime_lock,'build_manifest':build_ref,'seed':seed,
                        'profile_ref':profile_ref,'artifact_root':str(root.resolve()),
                        'entry_scope':'original_adapter_seeded_reset_and_original_post_settle'})
        context.observations['initial']=context.snapshot()
        yield context
    finally:
        adapter.close()



@contextmanager
def temporary_native_state(context,candidate_data):
    """Install a reversible candidate in this independently owned native entry.

    Only this independently opened verifier context is used. Temporal/process
    trackers are copied, observed, then restored by identity; a constructed
    candidate never fabricates elapsed stability or an executed process.
    """
    import copy
    import mujoco
    import numpy as np
    env=context.entry;model=context.model;live=env.sim.data._data
    spec=mujoco.mjtState.mjSTATE_INTEGRATION;size=mujoco.mj_stateSize(model,spec)
    original=np.empty(size);candidate=np.empty(size)
    mujoco.mj_getState(model,live,original,spec);mujoco.mj_getState(model,candidate_data,candidate,spec)
    names=('_tg_bridge','_tg_stack','_tg_push','_tg_leaf_candidates')
    saved={name:getattr(env,name) for name in names};previous_data=getattr(context,'data',None)
    try:
        for name,value in saved.items():setattr(env,name,copy.deepcopy(value))
        mujoco.mj_setState(model,live,candidate,spec);mujoco.mj_forward(model,live)
        context.data=live
        yield live
    finally:
        context.data=previous_data
        for name,value in saved.items():setattr(env,name,value)
        mujoco.mj_setState(model,live,original,spec);mujoco.mj_forward(model,live)


def observe_candidate_state(context,candidate_data):
    """Evaluate actual candidates without retaining state or temporal history."""
    with temporary_native_state(context,candidate_data):
        observed=context.entry.observe_generated_goal();values=observed['condition_values']
        candidates={cid:bool(context.entry._tg_leaf_candidates.get(cid,value)) for cid,value in values.items()}
        return dict(candidate_values=candidates,observed_condition_values=values,
                    scope='actual_original_checker_candidate_not_temporal_or_process_success')
