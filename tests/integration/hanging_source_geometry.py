"""Extract exact empty-bore inner faces from measured native source boxes.

Pure offline geometry; native verify_native_aperture still must independently
check every actual collider, the closed wall loop and all declared dimensions.
No outer AABB or center-distance relation certifies an aperture here.
"""
import math
from task_proposer.contracts import require


def source_bore_halfplanes(bore,geoms,*,tolerance=1e-8):
    basis=bore['aperture_rotation'];origin=bore['aperture_center_m'];planes=[]
    require(len(bore['wall_geoms'])>=4,'source bore needs closed wall faces')
    def dot(a,b):return sum(x*y for x,y in zip(a,b))
    columns=list(zip(*basis))
    for name in bore['wall_geoms']:
        g=geoms[name];require(g['type']==6,'source bore wall is not actual native box')
        center=[dot(column,[x-y for x,y in zip(g['position_m'],origin)]) for column in columns]
        rotation=[[dot(column,axis) for axis in zip(*g['rotation'])] for column in columns]
        normal=max(range(3),key=lambda axis:abs(rotation[2][axis]))
        require(abs(abs(rotation[2][normal])-1)<tolerance,'source bore wall normal unsupported')
        require(abs(center[2])<=tolerance and abs(g['size'][normal]-bore['aperture_half_thickness_m'])<=tolerance,'source bore thickness/frame mismatch')
        radial=[axis for axis in range(3) if axis!=normal]
        local=[rotation[0][axis]*center[0]+rotation[1][axis]*center[1] for axis in radial]
        selected=max(range(2),key=lambda axis:abs(local[axis])/g['size'][radial[axis]])
        axis=radial[selected];sign=1. if local[selected]>=0 else -1.
        face=[sign*rotation[row][axis] for row in (0,1)];length=math.hypot(*face)
        require(abs(length-1)<tolerance,'source wall face normal not radial unit vector')
        face=[v/length for v in face];offset=dot(face,center[:2])-g['size'][axis]
        require(offset>0 and math.isfinite(offset),'source wall fills declared aperture center')
        planes.append(face+[offset])
    return planes


def native_hanging_metrics(env,subject,target,p):
    """Read-only real native load/contact/void diagnostics, never a PASS gate."""
    import numpy as np
    import mujoco
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    from runtime_plugins.tg_generated_env.apertures import through_bore,native_observed_inner_faces
    model=env.sim.model._model;data=env.sim.data._data
    sb=int(model.body(env.get_object(subject).root_body).id);tb=int(model.body(env.get_object(target).root_body).id)
    physical=set(native_physical_geoms(model,sb));target_geoms=set(native_physical_geoms(model,tb))
    walls={int(model.geom(name).id):name for name in p['wall_geoms']};shaft=int(model.geom(p['shaft_geom']).id)
    rbody=np.asarray(data.xmat[sb]).reshape(3,3);basis=rbody@np.asarray(p['aperture_rotation']);origin=np.asarray(data.xpos[sb])+rbody@np.asarray(p['aperture_center_m'])
    rotation=np.asarray(data.geom_xmat[shaft]).reshape(3,3);center=np.asarray(data.geom_xpos[shaft]);axis=p['shaft_axis'];size=np.asarray(model.geom_size[shaft])
    require(int(model.geom_type[shaft])==6,'hanging source diagnostics require original box shaft')
    direction=rotation[:,axis];a=basis.T@(center-size[axis]*direction-origin);b=basis.T@(center+size[axis]*direction-origin)
    relative=basis.T@rotation;radial=[i for i in range(3) if i!=axis]
    section=dict(kind='box',axes=[relative[:2,k].tolist() for k in radial],sizes=[float(size[k]) for k in radial])
    extents=[sum(abs(float(relative[row,k]))*float(size[k]) for k in radial) for row in (0,1)]
    through=through_bore(a,b,extents,p,cross_section=section)
    dz=float(b[2]-a[2]);length=float(np.linalg.norm(b-a));alignment=abs(dz)/length if length else 0.
    planes=[]
    if abs(dz)>0:
        for z in (-p['aperture_half_thickness_m'],p['aperture_half_thickness_m']):
            uv=a[:2]+((z-a[2])/dz)*(b[:2]-a[:2])
            for index,(nx,ny,offset) in enumerate(p.get('aperture_halfplanes',[])):
                normal=np.asarray([nx,ny]);half=sum(abs(float(np.dot(normal,relative[:2,k])))*float(size[k]) for k in radial)/alignment
                planes.append(dict(face_z_m=float(z),wall=p['wall_geoms'][index],centerline_signed_excess_m=float(np.dot(normal,uv)-offset),cross_section_signed_excess_m=float(np.dot(normal,uv)+half+p['clearance_margin_m']-offset)))
    force=np.zeros(6);contacts=[];external=[];upward=0.;penetration=0.
    allowed={int(model.geom(name).id) for name in p['allowed_support_geoms']}
    for index,c in enumerate(data.contact[:data.ncon]):
        first,second=int(c.geom1),int(c.geom2)
        if (first in physical)==(second in physical):continue
        other=second if first in physical else first
        if other not in allowed:external.append(model.geom(other).name or '#'+str(other))
        if other in target_geoms:penetration=max(penetration,max(0.,-float(c.dist)))
        wall=first if first in walls and second==shaft else (second if second in walls and first==shaft else None)
        if wall is None:continue
        mujoco.mj_contactForce(model,data,index,force);world=np.asarray(c.frame).reshape(3,3).T@force[:3]
        load=float(world[2])*(1 if second in physical else -1);upward+=load
        wall_to_shaft=np.asarray(c.frame).reshape(3,3)[0]*(1 if first==wall else -1)
        contacts.append(dict(wall=walls[wall],shaft=p['shaft_geom'],signed_dist_m=float(c.dist),upward_force_on_subject_n=load,position_world_m=np.asarray(c.pos).tolist(),normal_world_wall_to_shaft=wall_to_shaft.tolist()))
    bodies={int(model.geom_bodyid[g]) for g in physical};mass=sum(float(model.body_mass[bid]) for bid in bodies);gravity=-float(model.opt.gravity[2])
    require(mass>0 and gravity>0,'actual native mass/downward gravity required')
    obj=env.get_object(subject);released=not env._check_grasp(env.robots[0].gripper,obj.contact_geoms) and not env.check_contact(env.robots[0].gripper,obj)
    face_evidence=[];observed_through=native_observed_inner_faces(env,subject,p,evidence=face_evidence)
    return dict(through=through,observed_inner_face_through=observed_through,observed_inner_face_evidence=face_evidence,shaft_axis_alignment=alignment,shaft_endpoints_bore_m=[a.tolist(),b.tolist()],inner_plane_diagnostics=planes,hook_contacts=contacts,upward_force_n=upward,subject_mass_kg=mass,gravity_m_s2=gravity,load_fraction=upward/(mass*gravity),pair_penetration_m=penetration,external_contact_geoms=sorted(set(external)),released=bool(released),linear_speed_m_s=float(np.linalg.norm(data.cvel[sb][3:])),angular_speed_rad_s=float(np.linalg.norm(data.cvel[sb][:3])),native_time_s=float(data.time))
