"""Source-compatible native domain, explicit sampling and pure goal queries.

Importing this module needs no simulator. register_native_problem imports the
installed LIBERO extension APIs only when a v2 registry is activated.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import copy
import hashlib
import importlib
import itertools
import json
import math
from pathlib import Path
from task_generator.goals import GoalTracker,PushMonitor
from task_proposer.contracts import require


def benchmark_joint_values(env,model,data,profile):
    """Read each source benchmark coordinate from its actual named joint."""
    benchmark=profile.get('benchmark_goal')
    if benchmark is None:return None
    refs=benchmark['joint_refs']
    require(refs and len(refs)==len(set(refs)),'unique benchmark joint references required')
    return {name:float(data.qpos[int(model.jnt_qposadr[env.sim.model.joint_name2id(name)])]) for name in refs}


def sample_initialization(parameters,rng):
    result=copy.deepcopy(parameters)
    for p in result:
        require(p['position_distribution']=='uniform_disk_xy' and p['rotation_distribution']=='uniform_yaw','unsupported native distribution')
        radius=p['position_radius_m']*math.sqrt(float(rng.random()))
        angle=float(rng.uniform(0,2*math.pi))
        p['position_m'][0]+=radius*math.cos(angle);p['position_m'][1]+=radius*math.sin(angle)
        p['rpy_rad'][2]+=float(rng.uniform(-p['rotation_radius_rad'],p['rotation_radius_rad']))
        for joint in p['joints']:
            require(joint['distribution'] in ('uniform','constant'),'unsupported joint distribution')
            lo,hi=joint['range_rad_or_m']
            require(lo<=hi and (joint['distribution']!='constant' or lo==hi),'invalid joint range')
            joint['value']=float(rng.uniform(lo,hi))
    return result


class NativeGoalBridge:
    def __init__(self,goal):self.tracker=GoalTracker(goal)
    def reset(self):self.tracker.reset()
    def observe(self,values,*,process_valid=None):self.tracker.observe(values,process_valid=process_valid)
    def query(self):return self.tracker.query()


def evaluate_leaf(predicate,*,grasped,gripper_contact,source_on=False,source_in=False,
                  bottom_height_m=None,profile=None,contained=False,penetration_m=0):
    """Boolean semantics separated from native measurement for adversarial tests."""
    profile=profile or {}
    if predicate=='lifted_held':return bool(grasped and bottom_height_m-profile['support_height_m']>=profile['lift_clearance_m'])
    released=not grasped and not gripper_contact
    if predicate=='on_released':return bool(source_on and released)
    if predicate=='inside_released':return bool(source_in and contained and penetration_m<=profile['max_penetration_m'] and released)
    raise ValueError('unsupported native goal predicate: '+predicate)


def _quat(rpy):
    r,p,y=[v/2 for v in rpy];cr,sr=math.cos(r),math.sin(r);cp,sp=math.cos(p),math.sin(p);cy,sy=math.cos(y),math.sin(y)
    return [cr*cp*cy+sr*sp*sy,sr*cp*cy-cr*sp*sy,cr*sp*cy+sr*cp*sy,cr*cp*sy-sr*sp*cy]


def native_physical_geoms(model,body_id):
    """Collision participation comes from compiled masks, never display group."""
    descendants={int(body_id)}
    while True:
        expanded=descendants|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in descendants}
        if expanded==descendants:break
        descendants=expanded
    return [g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants and (model.geom_contype[g]!=0 or model.geom_conaffinity[g]!=0)]


def verify_native_asset(obj,manifest):
    """Verify installed asset XML plus each mesh/texture consumed by the factory."""
    require(getattr(obj,'file',None),'native asset has no stable XML file')
    paths={Path(obj.file).resolve(strict=True)}
    asset=getattr(obj,'asset',None)
    if asset is not None:
        from .native_export import FILE_ATTRIBUTES
        for element in asset.iter():
            for attribute in FILE_ATTRIBUTES:
                name=element.get(attribute)
                if not name:continue
                path=Path(name)
                if not path.is_absolute():
                    require(getattr(obj,'folder',None),'native asset dependency unresolved')
                    path=Path(obj.folder)/path
                paths.add(path.resolve(strict=True))
    expected=set(manifest['source_hashes'].values())
    require(all(hashlib.sha256(path.read_bytes()).hexdigest() in expected for path in paths),'installed native asset hash differs from catalog')


def register_native_problem():
    try:base=importlib.import_module('libero.envs.bddl_base_domain')
    except ModuleNotFoundError:base=importlib.import_module('libero.libero.envs.bddl_base_domain')
    prefix=base.__name__.rsplit('.',1)[0]
    importlib.import_module(prefix+'.problems.libero_tabletop_manipulation')
    parent=base.TASK_MAPPING['libero_tabletop_manipulation']
    implementation_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    existing=base.TASK_MAPPING.get('tg_generated_tabletop')
    if existing is not None:
        require(getattr(existing,'_tg_native_version',None)=='native_task_v2' and getattr(existing,'_tg_implementation_sha256',None)==implementation_sha256,'native problem namespace or frozen implementation collision')
        return existing

    class TG_Generated_Tabletop(parent):
        _tg_native_version='native_task_v2'
        _tg_implementation_sha256=implementation_sha256
        def __init__(self,bddl_file_name,*args,**kwargs):
            descriptor=Path(bddl_file_name).with_name('native-task.json')
            self._tg=json.loads(descriptor.read_text())
            require(self._tg['schema_version']=='native_task_v2','unsupported native descriptor')
            from .native_workspace import validate_workspace_profile
            workspace_ref=self._tg['config']['definition']['scene']['workspace_profile']
            self._tg_workspace=validate_workspace_profile(self._tg['profiles'][workspace_ref],self._tg['config'].get('workspace_parameters'))
            require(self._tg.get('workspace')==self._tg_workspace,'compiled and runtime workspace configuration differ')
            for asset in self._tg['assets']:
                if asset.get('factory')=='serialized_mjcf':
                    from .procedural_asset import register_procedural_asset
                    xml=Path(asset['procedural_xml']['path'])
                    require(hashlib.sha256(xml.read_bytes()).hexdigest()==asset['procedural_xml']['sha256'],'procedural XML hash changed')
                    register_procedural_asset(asset['category'],xml,physical_geoms=asset['native_binding']['geoms'])
            goal=self._tg['config']['definition']['goal']
            self._tg_bridge=NativeGoalBridge(goal)
            self._tg_push={};self._tg_stack={};self._tg_leaf_candidates={}
            from .stack_push import StableStack
            for c in goal['conditions']:
                p=condition_profile(self._tg['profiles'],c)
                if c['predicate']=='pushed_to_region':
                    process=condition_profile(self._tg['profiles'],c,ref=p['process_profile'])
                    self._tg_push[c['id']]=PushMonitor(support_height_m=process['support_height_m'],max_lift_m=process['max_lift_m'])
                if c['predicate'] in ('stack_stable','inserted','hung'):self._tg_stack[c['id']]=StableStack(p['stable_duration_s'])
            from .native_workspace import workspace_robot_options
            for name,value in workspace_robot_options(self._tg_workspace).items():
                require(name not in kwargs or kwargs[name]==value,'runtime robot mount differs from compiled workspace')
                kwargs.pop(name,None)
            super().__init__(bddl_file_name,*args,**kwargs)

        def _load_model(self):
            from .native_workspace import configure_workspace_arena,load_source_workspace_model
            from .native_workspace import configure_robot_mount
            configure_robot_mount(self,self._tg_workspace)
            configure_workspace_arena(self,self._tg_workspace)
            if self._tg_workspace is not None and self._tg_workspace['arena']['type']=='floor':
                load_source_workspace_model(self,base.BDDLBaseDomain)
            else:super()._load_model()
            from .source_constraints import install_source_equalities
            self._tg_source_equalities=install_source_equalities(self.model,[(a['entity'],self.get_object(a['entity'])) for a in self._tg['assets']])
            from .goal_regions import install_public_goal_regions
            install_public_goal_regions(self.model.worldbody,self._tg.get('public_goal_regions',[]))

        def _load_fixtures_in_arena(self,mujoco_arena):
            from .native_workspace import apply_robot_mount
            for robot in self.robots:apply_robot_mount(robot.robot_model,self._tg_workspace)
            super()._load_fixtures_in_arena(mujoco_arena)
            for manifest in self._tg['assets']:
                if manifest.get('native_kind')=='fixture':
                    obj=self.get_object(manifest['entity']);verify_native_asset(obj,manifest)
                    from .procedural_asset import bind_physical_geom_metadata
                    bind_physical_geom_metadata(obj,manifest['native_binding']['geoms'])

        def _load_objects_in_arena(self,mujoco_arena):
            super()._load_objects_in_arena(mujoco_arena)
            for manifest in self._tg['assets']:
                if manifest.get('native_kind')!='fixture':
                    obj=self.get_object(manifest['entity']);verify_native_asset(obj,manifest)
                    from .procedural_asset import bind_physical_geom_metadata
                    bind_physical_geom_metadata(obj,manifest['native_binding']['geoms'])

        def _reset_internal(self):
            super()._reset_internal()
            self._tg_bridge.reset()
            for monitor in list(self._tg_push.values())+list(self._tg_stack.values()):monitor.reset()
            if not self.deterministic_reset:
                import numpy as np
                for p in sample_initialization(self._tg['config']['initialization_parameters'],np.random):
                    obj=self.get_object(p['entity'])
                    asset=next(a for a in self._tg['assets'] if a['entity']==p['entity'])
                    model=self.sim.model._model
                    if asset.get('native_kind')=='fixture':
                        bid=self.sim.model.body_name2id(obj.root_body)
                        require(int(model.body_parentid[bid])==0,'fixed fixture must be rooted in world coordinates')
                        self.sim.model.body_pos[bid]=p['position_m'];self.sim.model.body_quat[bid]=_quat(p['rpy_rad'])
                    else:
                        free=[j for j in obj.joints if int(model.jnt_type[self.sim.model.joint_name2id(j)])==0]
                        require(len(free)==1,'native free object joint binding missing/ambiguous')
                        self.sim.data.set_joint_qpos(free[0],p['position_m']+_quat(p['rpy_rad']))
                    for joint in p['joints']:self.sim.data.set_joint_qpos(joint['joint_ref'],joint['value'])
                self.sim.forward()
            self._tg_initial_relations=self.observe_generated_initial_relations()
            self._verify_workspace_installation()
            self.observe_generated_goal()

        def _verify_workspace_installation(self):
            if self._tg_workspace is None:
                self._tg_workspace_receipt=None
                return
            from .native_workspace import verify_robot_mount
            self.sim.forward()
            self._tg_workspace_receipt=verify_robot_mount(self.sim.model._model,self.sim.data._data,self.robots[0].robot_model.root_body,self._tg_workspace)

        def observe_generated_initial_relations(self):
            from .initialization import observe_initial_relations
            from .parts import target_state_name
            def query(kind,subject,target):
                if kind=='fixed_to':
                    obj=self.get_object(subject);bid=self.sim.model.body_name2id(obj.root_body)
                    return int(self.sim.model._model.body_parentid[bid])==0 and not any(int(self.sim.model._model.jnt_type[self.sim.model.joint_name2id(j)])==0 for j in obj.joints)
                if target=='workspace.table':
                    from .initialization import observe_workspace_support
                    model=self.sim.model._model;data=self.sim.data._data
                    body=self.sim.model.body_name2id(self.get_object(subject).root_body)
                    geoms=native_physical_geoms(model,body)
                    table=self.sim.model.geom_name2id('table_collision')
                    return observe_workspace_support(model,data,geoms,table)
                native_target=target_state_name(target,self._tg['assets'])
                source=self.object_states_dict[native_target];obj=self.object_states_dict[subject]
                return source.check_ontop(obj) if kind=='on' else source.check_contact(obj) and source.check_contain(obj)
            return observe_initial_relations(self._tg.get('initial_relations',[]),query)

        def _setup_references(self):
            super()._setup_references()
            self._verify_workspace_installation()
            from .source_constraints import verify_source_equalities
            verify_source_equalities(self.sim.model._model,getattr(self,'_tg_source_equalities',None))
            for binding in self._tg['binding_map']:
                obj=self.get_object(binding['entity'])
                require(obj.root_body==binding['body'] and list(obj.joints)==binding['joints'],'native body/joint binding mismatch')
                physical=native_physical_geoms(self.sim.model._model,self.sim.model.body_name2id(obj.root_body))
                require({self.sim.model.geom_id2name(g) for g in physical}==set(binding['geoms']),'native physical collision geometry binding incomplete')
                asset=next(a for a in self._tg['assets'] if a['entity']==binding['entity'])
                if asset.get('native_kind')=='fixture':
                    from .articulated import verify_native_joint
                    require(all(int(self.sim.model._model.jnt_type[self.sim.model.joint_name2id(j)]) in (2,3) for j in obj.joints),'fixture may not contain free/ball joints')
                    for joint in asset.get('scalar_joints',[]):
                        name=joint['joint_ref'].format(entity=binding['entity'])
                        verify_native_joint(self.sim.model._model,self.sim.model.joint_name2id(name),joint)
                for kind in ('body','joints','sites','geoms'):
                    names=[binding[kind]] if kind=='body' else binding[kind]
                    lookup={'body':'body_name2id','joints':'joint_name2id','sites':'site_name2id','geoms':'geom_name2id'}[kind]
                    for name in names:getattr(self.sim.model,lookup)(name)

            from .stack_push import verify_native_stack_supports
            verify_native_stack_supports(self,self._tg['config']['definition']['goal']['conditions'],self._tg['profiles'])
            for c in self._tg['config']['definition']['goal']['conditions']:
                profile=condition_profile(self._tg['profiles'],c)
                if c['predicate'] in ('inserted','threaded','hung'):
                    from .apertures import verify_native_aperture
                    verify_native_aperture(self,c['subject'],c['target'].split('.')[0],profile)
                if c['predicate']=='stack_stable':
                    continue
                if c['predicate']=='pushed_to_region':
                    process=condition_profile(self._tg['profiles'],c,ref=profile['process_profile'])
                    require(set(process['pusher_geoms'])<=set(self.robots[0].gripper.contact_geoms),'push contact geoms must belong to source gripper')
                    for name in process['pusher_geoms']:self.sim.model.geom_name2id(name)

        def _pre_action(self,action,policy_step=False):
            super()._pre_action(action,policy_step=policy_step)
            self._observe_push_monitors()

        def _observe_push_monitors(self):
            from .stack_push import native_push_sample
            for c in self._tg['config']['definition']['goal']['conditions']:
                if c['id'] not in self._tg_push:continue
                p=condition_profile(self._tg['profiles'],c)
                profile=dict(condition_profile(self._tg['profiles'],c,ref=p['process_profile']),**p)
                sample,_=native_push_sample(self,c['subject'],profile)
                self._tg_push[c['id']].observe(**sample)

        def _check_success(self):return self._tg_bridge.query()['success']

        def _post_process(self):
            # Native control updates and wrapper state replay both call this
            # explicit observation hook. Queries never advance the tracker.
            super()._post_process()
            self.observe_generated_goal()

        def observe_generated_goal(self):
            """Call once after a control update or an explicitly installed native state."""
            from task_generator.geometry import body_collision_bounds
            import numpy as np
            model=self.sim.model._model;data=self.sim.data._data
            from .stack_push import observe_stack_chain,native_stack_valid
            conditions=self._tg['config']['definition']['goal']['conditions']
            values,candidates=observe_stack_chain(conditions,self._tg['profiles'],self._tg_stack,float(data.time),lambda c,p:native_stack_valid(self,c['subject'],c['target'].split('.')[0],p))
            self._tg_leaf_candidates.update(candidates)
            for c in self._tg['config']['definition']['goal']['conditions']:
                name=c['subject'].split('.')[0];obj=self.get_object(name)
                profile=condition_profile(self._tg['profiles'],c)
                if c['predicate'] in ('inserted','threaded','hung'):
                    from .apertures import native_aperture_candidate
                    family={'inserted':'F06','threaded':'F07','hung':'F08'}[c['predicate']]
                    candidate=native_aperture_candidate(self,name,c['target'].split('.')[0],profile,family)
                    self._tg_leaf_candidates[c['id']]=candidate
                    values[c['id']]=self._tg_stack[c['id']].observe(candidate,float(data.time)) if c['id'] in self._tg_stack else candidate
                    continue
                if c['predicate']=='stack_stable':
                    continue
                if c['predicate']=='pushed_to_region':
                    from .stack_push import native_push_sample,region_contains
                    p=dict(condition_profile(self._tg['profiles'],c,ref=profile['process_profile']),**profile)
                    sample,bounds=native_push_sample(self,name,p);self._tg_push[c['id']].observe(**sample)
                    released=not sample['grasped'] and not self.check_contact(self.robots[0].gripper,obj)
                    candidate=region_contains(bounds['lower_m'],bounds['upper_m'],p)
                    self._tg_leaf_candidates[c['id']]=candidate
                    values[c['id']]=bool(candidate and (not p['require_released'] or released))
                    continue
                if c['predicate']=='joint_in_state':
                    from .articulated import evaluate_joint_state
                    jid=self.sim.model.joint_name2id(profile['joint_ref'])
                    value=float(data.qpos[int(model.jnt_qposadr[jid])])
                    grasped=bool(self._check_grasp(self.robots[0].gripper,obj.contact_geoms)) if profile['require_released'] else False
                    contact=bool(self.check_contact(self.robots[0].gripper,obj)) if profile['require_released'] else False
                    joint_values=benchmark_joint_values(self,model,data,profile)
                    arguments={} if joint_values is None else dict(joint_values=joint_values)
                    values[c['id']]=evaluate_joint_state(value,profile,grasped=grasped,gripper_contact=contact,**arguments)
                    continue
                grasped=bool(self._check_grasp(self.robots[0].gripper,obj.contact_geoms))
                contact=bool(self.check_contact(self.robots[0].gripper,obj))
                bid=self.sim.model.body_name2id(obj.root_body)
                bounds=body_collision_bounds(model,data,int(bid));profile=condition_profile(self._tg['profiles'],c)
                arguments=dict(grasped=grasped,gripper_contact=contact,bottom_height_m=bounds['lower_m'][2],profile=profile)
                if c['target']:
                    target=c['target'].split('.')[0];other=self.get_object(target)
                    from .parts import target_state_name
                    native_target=target_state_name(c['target'],self._tg['assets'])
                    source=self.object_states_dict[native_target];subject=self.object_states_dict[name]
                    if c['predicate']=='on_released':arguments['source_on']=bool(source.check_ontop(subject))
                    else:
                        arguments['source_in']=bool(source.check_contact(subject) and source.check_contain(subject))
                        tid=self.sim.model.body_name2id(other.root_body)
                        rotation=np.asarray(data.xmat[tid]).reshape(3,3);origin=np.asarray(data.xpos[tid])
                        from .parts import collision_bounds_in_frame
                        local=collision_bounds_in_frame(model,data,int(bid),origin=origin,rotation=rotation)
                        arguments['contained']=bool(np.all(np.asarray(local['lower_m'])>=profile['cavity_lower_m']) and np.all(np.asarray(local['upper_m'])<=profile['cavity_upper_m']))
                        subject_geoms=set(bounds['geom_ids']);target_geoms=set(body_collision_bounds(model,data,int(tid))['geom_ids'])
                        arguments['penetration_m']=max([max(0.,-float(x.dist)) for x in data.contact[:data.ncon] if (int(x.geom1) in subject_geoms and int(x.geom2) in target_geoms) or (int(x.geom2) in subject_geoms and int(x.geom1) in target_geoms)]+[0.])
                values[c['id']]=evaluate_leaf(c['predicate'],**arguments)
            process_valid=all(m.valid for m in self._tg_push.values()) if self._tg_push else None
            self._tg_bridge.observe(values,process_valid=process_valid)
            return self._tg_bridge.query()

    base.register_problem(TG_Generated_Tabletop)
    return TG_Generated_Tabletop
