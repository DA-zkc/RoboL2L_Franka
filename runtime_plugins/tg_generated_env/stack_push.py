"""Native measured stacking and irreversible planar-pushing constraints."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import math
from task_proposer.contracts import require


def _finite(x):return type(x) in (int,float) and math.isfinite(x)


def validate_stack_profile(p):
    require(p.get('source_refs') and p.get('support_geom') and p.get('base_support_geom'),'stack source support geometry binding missing')
    require(p.get('support_criterion') in ('center_of_mass_contact_v1','full_footprint_v1'),'explicit versioned stack support semantics required')
    for key in ('support_tolerance_m','support_margin_m','max_linear_speed_m_s','max_angular_speed_rad_s','max_penetration_m'):
        require(_finite(p.get(key)) and p[key]>=0,'invalid stack '+key)
    require(_finite(p.get('stable_duration_s')) and p['stable_duration_s']>0,'positive stack stability duration required')
    require(_finite(p.get('min_support_up_dot')) and 0<p['min_support_up_dot']<=1,'invalid stack support normal threshold')
    return p


def stack_support_order(conditions,profiles):
    """Resolve only source-goal-backed supports, never arbitrary moving geoms."""
    from task_proposer.contracts import _dag
    rows={c['id']:c for c in conditions if c['predicate']=='stack_stable'}
    entities={c['subject'] for c in rows.values()}|{c['target'].split('.')[0] for c in rows.values()}
    _dag(entities,[(c['subject'],c['target'].split('.')[0]) for c in rows.values()])
    dependencies={}
    for name,c in rows.items():
        p=condition_profile(profiles,c);target=c['target'].split('.')[0]
        lower=[row for row in rows.values() if row['subject']==target]
        explicit=p.get('base_support_condition_id')
        if explicit is not None:
            require(isinstance(explicit,str) and explicit in rows,'unknown stack base support condition')
            require(rows[explicit]['subject']==target,'stack base support subject mismatch')
        matches=[row for row in lower if condition_profile(profiles,row)['support_geom']==p['base_support_geom']]
        require((not lower and explicit is None) or len(matches)==1,'stack base support must match an explicit lower goal collider')
        if explicit is not None:require(matches and matches[0]['id']==explicit,'stack explicit support condition differs from unique physical support edge')
        dependencies[name]=matches[0]['id'] if matches else None
    _dag(list(rows),[(upper,lower) for upper,lower in dependencies.items() if lower is not None])
    order=[]
    def visit(name):
        if name in order:return
        if dependencies[name] is not None:visit(dependencies[name])
        order.append(name)
    for name in rows:visit(name)
    return order,dependencies


def observe_stack_chain(conditions,profiles,trackers,time,sample):
    """Every link is currently grounded and independently stable.

    Timers run concurrently on recursively grounded geometry; final upper truth
    also requires the lower link's current stable result. Lost support resets
    upper timers immediately, without consulting sticky achievement history.
    """
    order,dependencies=stack_support_order(conditions,profiles)
    rows={c['id']:c for c in conditions};values={};candidates={}
    for name in order:
        c=rows[name];lower=dependencies[name]
        candidates[name]=bool(sample(c,condition_profile(profiles,c)) and (lower is None or candidates[lower]))
        stable=trackers[name].observe(candidates[name],time)
        values[name]=bool(stable and (lower is None or values[lower]))
    return values,candidates


def verify_native_stack_supports(env,conditions,profiles):
    from .native_domain import native_physical_geoms
    _,dependencies=stack_support_order(conditions,profiles)
    model=env.sim.model._model
    for c in conditions:
        if c['id'] not in dependencies:continue
        p=condition_profile(profiles,c);target=c['target'].split('.')[0]
        bid=env.sim.model.body_name2id(env.get_object(target).root_body)
        support=env.sim.model.geom_name2id(p['support_geom']);base=env.sim.model.geom_name2id(p['base_support_geom'])
        require(support in native_physical_geoms(model,bid),'stack support geom not in target')
        require(all(int(model.geom_type[g])==6 for g in (support,base)),'stack supports must be actual native box colliders')
        if dependencies[c['id']] is None:
            require(int(model.body_weldid[int(model.geom_bodyid[base])])==0,'stack support chain must reach fixed workspace support')


def validate_push_profile(p):
    lo,hi=p.get('region_xy_lower_m',[]),p.get('region_xy_upper_m',[])
    require(len(lo)==len(hi)==2 and all(_finite(x) for x in lo+hi) and all(a<b for a,b in zip(lo,hi)),'invalid planar push target region')
    require(_finite(p.get('support_height_m')) and _finite(p.get('max_lift_m')) and p['max_lift_m']>=0,'invalid push support/lift profile')
    require(p.get('pusher_geoms') and p.get('observation_cadence')=='physics_step','push requires named physics-step contact monitoring')
    require(type(p.get('require_released')) is bool and p.get('source_refs'),'explicit push release/source profile required')
    if 'min_push_force_n' in p:require(_finite(p['min_push_force_n']) and p['min_push_force_n']>=0,'invalid push force threshold')
    return p


def stack_geometry_valid(p,*,contact,base_supported,subject_released,target_released,footprint_inside,com_inside,bottom_gap_m,support_up_dot,linear_speed_m_s,angular_speed_rad_s,penetration_m):
    inside=com_inside if p.get('support_criterion','full_footprint_v1')=='center_of_mass_contact_v1' else footprint_inside
    return bool(contact and base_supported and subject_released and target_released and inside
        and abs(bottom_gap_m)<=p['support_tolerance_m'] and support_up_dot>=p['min_support_up_dot']
        and linear_speed_m_s<=p['max_linear_speed_m_s'] and angular_speed_rad_s<=p['max_angular_speed_rad_s']
        and penetration_m<=p['max_penetration_m'])


class StableStack:
    def __init__(self,duration):self.duration=duration;self.reset()
    def reset(self):self.since=None;self.last=None
    def observe(self,valid,time):
        require(type(valid) is bool and _finite(time),'stack observation requires boolean and native time')
        if self.last is not None and time<self.last:self.reset()
        self.last=time
        if not valid:self.since=None;return False
        if self.since is None:self.since=time
        return time-self.since>=self.duration


def region_contains(lower,upper,p):
    return bool(all(p['region_xy_lower_m'][i]<=lower[i] and upper[i]<=p['region_xy_upper_m'][i] for i in (0,1)))


def native_box_support(model,data,subject_body,support_geom,p):
    """Actual collider top face, subject bounds in that face frame, and contact.

    Scope is a physical box support collider. No AABB is treated as a cavity or
    a concave/mesh support surface. Other supports require a separate adapter.
    """
    import numpy as np
    from task_generator.geometry import body_collision_bounds,transform_bounds
    require(int(model.geom_type[support_geom])==6,'stack support must be an actual source box collider')
    require(model.geom_contype[support_geom]!=0 or model.geom_conaffinity[support_geom]!=0,'stack support collider disabled')
    bounds=body_collision_bounds(model,data,int(subject_body));rotation=np.asarray(data.geom_xmat[support_geom]).reshape(3,3);origin=np.asarray(data.geom_xpos[support_geom])
    lower=np.full(3,np.inf);upper=np.full(3,-np.inf)
    for g in bounds['geom_ids']:
        aabb=np.asarray(model.geom_aabb[g]);relative=rotation.T@np.asarray(data.geom_xmat[g]).reshape(3,3)
        translation=rotation.T@(np.asarray(data.geom_xpos[g])-origin)
        lo,hi=transform_bounds(aabb[:3].tolist(),aabb[3:].tolist(),relative.tolist(),translation.tolist())
        lower=np.minimum(lower,lo);upper=np.maximum(upper,hi)
    size=np.asarray(model.geom_size[support_geom]);margin=p['support_margin_m']
    # The compatibility contract specifies support/COM projection. Requiring
    # the entire object's AABB inside rejects source equal-size stacks for any
    # tiny overhang. Retain that only as an explicit stricter task profile.
    com=rotation.T@(np.asarray(data.subtree_com[int(subject_body)])-origin)
    gravity=rotation.T@np.asarray(model.opt.gravity)
    require(np.isfinite(com).all() and np.isfinite(gravity).all(),'nonfinite stack support COM/gravity')
    com_inside=False
    if gravity[2]<0:
        projection=com[:2]+((size[2]-com[2])/gravity[2])*gravity[:2]
        com_inside=bool(np.all(projection>=-size[:2]+margin) and np.all(projection<=size[:2]-margin))
    contacts=[c for c in data.contact[:data.ncon] if (int(c.geom1) in bounds['geom_ids'] and int(c.geom2)==support_geom) or (int(c.geom2) in bounds['geom_ids'] and int(c.geom1)==support_geom)]
    return dict(contact=bool(contacts),footprint_inside=bool(np.all(lower[:2]>=-size[:2]+margin) and np.all(upper[:2]<=size[:2]-margin)),com_inside=com_inside,bottom_gap_m=float(lower[2]-size[2]),support_up_dot=float(rotation[2,2]),penetration_m=max([max(0.,-float(c.dist)) for c in contacts]+[0.]))


def native_stack_valid(env,subject,target,p):
    import numpy as np
    model=env.sim.model._model;data=env.sim.data._data
    source=env.get_object(subject);base=env.get_object(target)
    sid=env.sim.model.body_name2id(source.root_body);bid=env.sim.model.body_name2id(base.root_body)
    support=env.sim.model.geom_name2id(p['support_geom']);table=env.sim.model.geom_name2id(p['base_support_geom'])
    from .native_domain import native_physical_geoms
    require(support in native_physical_geoms(model,bid),'stack top support geom does not belong to target')
    sample=native_box_support(model,data,sid,support,p)
    base_sample=native_box_support(model,data,bid,table,p)
    base_inside=base_sample['com_inside'] if p.get('support_criterion','full_footprint_v1')=='center_of_mass_contact_v1' else base_sample['footprint_inside']
    base_supported=base_sample['contact'] and base_inside and abs(base_sample['bottom_gap_m'])<=p['support_tolerance_m'] and base_sample['support_up_dot']>=p['min_support_up_dot'] and base_sample['penetration_m']<=p['max_penetration_m']
    def released(obj):return not env._check_grasp(env.robots[0].gripper,obj.contact_geoms) and not env.check_contact(env.robots[0].gripper,obj)
    return stack_geometry_valid(p,**sample,base_supported=base_supported,subject_released=bool(released(source)),target_released=bool(released(base)),linear_speed_m_s=max(float(np.linalg.norm(data.cvel[b][3:])) for b in (sid,bid)),angular_speed_rad_s=max(float(np.linalg.norm(data.cvel[b][:3])) for b in (sid,bid)))


def native_push_sample(env,subject,p):
    import numpy as np
    import mujoco
    from task_generator.geometry import body_collision_bounds
    obj=env.get_object(subject);model=env.sim.model._model;data=env.sim.data._data
    bid=env.sim.model.body_name2id(obj.root_body);bounds=body_collision_bounds(model,data,int(bid))
    pushers={env.sim.model.geom_name2id(g) for g in p['pusher_geoms']};subject_geoms=set(bounds['geom_ids'])
    contact=False;force=np.zeros(6)
    for i,c in enumerate(data.contact[:data.ncon]):
        if (int(c.geom1) in pushers and int(c.geom2) in subject_geoms) or (int(c.geom2) in pushers and int(c.geom1) in subject_geoms):
            mujoco.mj_contactForce(model,data,i,force)
            if float(force[0])>p.get('min_push_force_n',0.):contact=True
    return dict(bottom_height_m=float(bounds['lower_m'][2]),grasped=bool(env._check_grasp(env.robots[0].gripper,obj.contact_geoms)),contact_push=bool(contact)),bounds
