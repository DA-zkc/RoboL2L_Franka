"""Source-certified primitive bores: insertion, rigid threading and hanging.

A source profile defines a real aperture, never a whole-object bounding box.
Native setup checks its empty volume and named physical walls/shaft bindings.
"""
import math
from task_proposer.contracts import require

FAMILIES={'F06':'inserted','F07':'threaded','F08':'hung'}


def observed_inner_face_overlap(*,wall_face_point,shaft_face_point,contact_point,inner_normal,wall_to_shaft_normal,signed_dist_m,normal_force_n,upward_force_n,max_depth_m,tolerance_m):
    """Certify actual parallel box faces, without inferring overlap from dist.

    MuJoCo 3.3.0 mjc_BoxBox face contacts store the midpoint and half-depth
    (engine_collision_box.c lines 950-976). Both REAL surface-to-midpoint
    distances must independently agree. The measured full overlap itself is
    bounded by the existing pair cap, never by twice that cap.
    """
    vectors=(wall_face_point,shaft_face_point,contact_point,inner_normal,wall_to_shaft_normal)
    scalars=(signed_dist_m,normal_force_n,upward_force_n,max_depth_m,tolerance_m)
    if any(len(v)!=3 or any(not math.isfinite(x) for x in v) for v in vectors) or any(not math.isfinite(x) for x in scalars):return None
    dot=lambda a,b:sum(x*y for x,y in zip(a,b))
    if tolerance_m<0 or max_depth_m<0 or signed_dist_m>0 or -signed_dist_m>max_depth_m or normal_force_n<=0 or upward_force_n<=0:return None
    if abs(dot(inner_normal,inner_normal)-1)>1e-8 or abs(dot(wall_to_shaft_normal,wall_to_shaft_normal)-1)>1e-8 or dot(inner_normal,wall_to_shaft_normal)<1-1e-8:return None
    wall_depth=-dot([x-y for x,y in zip(contact_point,wall_face_point)],inner_normal)
    shaft_depth=dot([x-y for x,y in zip(contact_point,shaft_face_point)],inner_normal)
    if min(wall_depth,shaft_depth)<-tolerance_m or any(abs(value+signed_dist_m)>tolerance_m for value in (wall_depth,shaft_depth)):return None
    overlap=wall_depth+shaft_depth
    return max(0.,overlap) if overlap<=max_depth_m else None


def validate_aperture_profile(family,p):
    require(family in FAMILIES,'unsupported aperture family')
    require(p.get('aperture_role')==('target' if family=='F07' else 'subject'),'wrong source aperture role')
    require(p.get('source_refs') and p.get('geometry_refs'),'source aperture geometry evidence missing')
    def finite(x):return type(x) in (int,float) and math.isfinite(x)
    center=p.get('aperture_center_m',[]);r=p.get('aperture_rotation',[])
    require(len(center)==3 and all(finite(x) for x in center) and len(r)==3 and all(len(row)==3 for row in r) and all(finite(x) for row in r for x in row),'explicit aperture source frame required')
    require(all(abs(sum(r[k][i]*r[k][j] for k in range(3))-(1 if i==j else 0))<1e-9 for i in range(3) for j in range(3)),'invalid aperture rotation')
    determinant=r[0][0]*(r[1][1]*r[2][2]-r[1][2]*r[2][1])-r[0][1]*(r[1][0]*r[2][2]-r[1][2]*r[2][0])+r[0][2]*(r[1][0]*r[2][1]-r[1][1]*r[2][0])
    require(abs(determinant-1)<1e-9,'aperture frame must be right handed')
    shape=p.get('aperture_shape')
    require(shape in ('rectangular','circular','source_polygon'),'unsupported aperture shape')
    if 'hanging_contact_semantics' in p:
        require(family=='F08' and p['hanging_contact_semantics']=='observed_parallel_inner_face_v1','unsupported hanging contact semantics')
        require(shape=='source_polygon','observed contact requires source polygon')
        require(p.get('clearance_margin_m')==0,'observed contact requires zero clearance margin')
    if shape=='source_polygon':
        planes=p.get('aperture_halfplanes',[])
        require(len(planes)>=4 and all(len(row)==3 and all(finite(x) for x in row) and abs(row[0]**2+row[1]**2-1)<1e-9 and row[2]>0 for row in planes),'source polygon inner-face planes required')
    else:
        sizes=p.get('aperture_half_extents_m',[]) if shape=='rectangular' else [p.get('aperture_radius_m')]
        require(len(sizes)==(2 if shape=='rectangular' else 1) and all(finite(x) and x>0 for x in sizes),'explicit positive source aperture dimensions required')
    require(p.get('wall_geoms') and len(p['wall_geoms'])>=4 and len(set(p['wall_geoms']))==len(p['wall_geoms']) and p.get('shaft_geom') and type(p.get('shaft_axis')) is int and p['shaft_axis'] in (0,1,2),'named aperture wall/shaft bindings required')
    for key in ('aperture_half_thickness_m','min_axis_alignment'):
        require(finite(p.get(key)) and p[key]>0,'invalid aperture '+key)
    require(p['min_axis_alignment']<=1,'invalid shaft axis threshold')
    for key in ('min_through_m','clearance_margin_m','geometry_tolerance_m','max_pair_penetration_m'):
        require(finite(p.get(key)) and p[key]>=0,'invalid aperture '+key)
    require(family=='F06' or p['min_through_m']>0,'threading/hanging require through-face crossing margin')
    relation=p.get('aperture_relation','through')
    require(relation in ('through','inserted_overlap') and (relation=='through' or family=='F06'),'invalid aperture relation')
    if relation=='inserted_overlap':
        require(finite(p.get('min_insertion_depth_m')) and 0<p['min_insertion_depth_m']<=2*p['aperture_half_thickness_m'],'invalid insertion overlap depth')
        require(type(p.get('require_seat_support')) is bool,'insertion seat condition must be explicit')
    require(type(p.get('require_released')) is bool,'aperture release criterion must be explicit')
    if family in ('F06','F08'):
        if family=='F08':require(p['require_released'],'hanging requires release')
        for key in ('stable_duration_s','max_linear_speed_m_s','max_angular_speed_rad_s'):
            require(finite(p.get(key)) and p[key]>0,'invalid stable aperture '+key)
    if family=='F06' and p.get('require_seat_support',True):
        require(p.get('seat_support_geom'),'insertion seating support geometry required')
        for key in ('seat_tolerance_m','seat_support_margin_m'):require(finite(p.get(key)) and p[key]>=0,'invalid seating tolerance')
        require(finite(p.get('seat_min_up_dot')) and 0<p['seat_min_up_dot']<=1,'invalid seat support normal')
    if family=='F08':
        require(p.get('preassembled_evidence'),'hanging requires source-grounded preassembled support evidence')
        require(finite(p.get('min_load_fraction')) and 0<p['min_load_fraction']<=1 and p.get('allowed_support_geoms') and p['shaft_geom'] in p['allowed_support_geoms'],'hanging needs actual hook load-support profile')
    return p


def through_bore(a,b,radial_half_extents,p,*,cross_section=None):
    """Shaft centerline endpoints and conservative cross-section in bore frame."""
    if any(not math.isfinite(x) for values in (a,b,radial_half_extents) for x in values):return False
    if cross_section:
        values=([cross_section['radius']] if cross_section['kind']=='circular' else cross_section['sizes']+[v for axis in cross_section['axes'] for v in axis])
        if any(not math.isfinite(x) for x in values):return False
    dz=b[2]-a[2];length=math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))
    if length==0 or abs(dz)/length<p['min_axis_alignment']:return False
    h=p['aperture_half_thickness_m'];margin=p['min_through_m']
    lower=max(-h,min(a[2],b[2]));upper=min(h,max(a[2],b[2]))
    if p.get('aperture_relation','through')=='inserted_overlap':
        if upper-lower<p['min_insertion_depth_m']:return False
        faces=(lower,upper)
    else:
        if min(a[2],b[2])>-h-margin or max(a[2],b[2])<h+margin:return False
        faces=(-h,h)
    for z in faces:
        t=(z-a[2])/dz;uv=[a[i]+t*(b[i]-a[i]) for i in (0,1)]
        extent=[float(x)/(abs(dz)/length) for x in radial_half_extents]
        def support(normal):
            if cross_section and cross_section['kind']=='box':return sum(abs(sum(normal[i]*axis[i] for i in (0,1)))*size for axis,size in zip(cross_section['axes'],cross_section['sizes']))/(abs(dz)/length)
            if cross_section and cross_section['kind']=='circular':return cross_section['radius']/(abs(dz)/length)
            return sum(abs(normal[i])*extent[i] for i in (0,1))
        if p['aperture_shape']=='source_polygon':
            if any(nx*uv[0]+ny*uv[1]+support([nx,ny])+p['clearance_margin_m']>offset for nx,ny,offset in p['aperture_halfplanes']):return False
        elif p['aperture_shape']=='rectangular':
            if any(abs(uv[i])+support([1 if j==i else 0 for j in (0,1)])+p['clearance_margin_m']>p['aperture_half_extents_m'][i] for i in (0,1)):return False
        else:
            if cross_section and cross_section['kind']=='circular':radial=math.hypot(*uv)+support([1,0])
            elif cross_section and cross_section['kind']=='box':
                import itertools
                radial=max(math.hypot(*(uv[i]+sum(sign*axis[i]*size/(abs(dz)/length) for sign,axis,size in zip(signs,cross_section['axes'],cross_section['sizes'])) for i in (0,1))) for signs in itertools.product((-1,1),repeat=2))
            else:radial=math.hypot(abs(uv[0])+extent[0],abs(uv[1])+extent[1])
            if radial+p['clearance_margin_m']>p['aperture_radius_m']:return False
    return True


def aperture_goal_valid(family,p,*,through,released,seat_supported,hook_contact,load_fraction,external_contact,penetration_m,linear_speed_m_s,angular_speed_rad_s):
    if not through or penetration_m>p['max_pair_penetration_m'] or (p['require_released'] and not released):return False
    if family=='F07':return True
    stable=linear_speed_m_s<=p['max_linear_speed_m_s'] and angular_speed_rad_s<=p['max_angular_speed_rad_s']
    if family=='F06':return bool((not p.get('require_seat_support',True) or seat_supported) and stable)
    return bool(hook_contact and load_fraction>=p['min_load_fraction'] and not external_contact and stable)


def _frame(env,aperture,p):
    import numpy as np
    body=env.sim.model.body_name2id(env.get_object(aperture).root_body);data=env.sim.data._data
    rotation=np.asarray(data.xmat[body]).reshape(3,3)
    return rotation@np.asarray(p['aperture_rotation']),np.asarray(data.xpos[body])+rotation@np.asarray(p['aperture_center_m'])


def _box_projection(model,data,g,rotation,origin):
    import numpy as np
    center=rotation.T@(np.asarray(data.geom_xpos[g])-origin);r=rotation.T@np.asarray(data.geom_xmat[g]).reshape(3,3);size=np.asarray(model.geom_size[g])
    normal=int(np.argmax(abs(r[2])))
    require(abs(abs(r[2,normal])-1)<1e-8,'unsupported tilted bore wall collider')
    axes=[i for i in range(3) if i!=normal]
    return center,r[:2,axes],size[axes],float(size[normal])


def _polygons_overlap(c1,r1,s1,c2,r2,s2,tolerance):
    import numpy as np
    for axis in [r1[:,0],r1[:,1],r2[:,0],r2[:,1]]:
        if abs(float(np.dot(c2-c1,axis)))>float(np.sum(abs(r1.T@axis)*s1)+np.sum(abs(r2.T@axis)*s2))+tolerance:return False
    return True


def _source_polygon_vertices(planes,tolerance):
    import numpy as np
    vertices=[]
    for i,first in enumerate(planes):
        for second in planes[i+1:]:
            matrix=np.asarray([first[:2],second[:2]],dtype=float)
            if abs(float(np.linalg.det(matrix)))<1e-12:continue
            vertex=np.linalg.solve(matrix,np.asarray([first[2],second[2]]))
            if all(np.dot(vertex,row[:2])<=row[2]+tolerance for row in planes):vertices.append(vertex)
    require(len(vertices)>=3,'source polygon bore is not a bounded convex opening')
    center=np.mean(vertices,axis=0)
    vertices.sort(key=lambda point:math.atan2(*(point-center)[::-1]))
    return np.asarray(vertices)


def _polygon_box_overlap(vertices,center,r,size,tolerance):
    import numpy as np
    axes=[r[:,0],r[:,1]]
    for i,vertex in enumerate(vertices):
        edge=vertices[(i+1)%len(vertices)]-vertex
        if np.linalg.norm(edge)>1e-12:axes.append(np.asarray([-edge[1],edge[0]])/np.linalg.norm(edge))
    for axis in axes:
        projected=vertices@axis;middle=float(np.dot(center,axis));extent=float(np.sum(abs(r.T@axis)*size))
        if projected.max()<=middle-extent+tolerance or projected.min()>=middle+extent-tolerance:return False
    return True


def verify_native_aperture(env,subject,target,p):
    """Certify empty bore against ACTUAL primitive collision walls.

    This intentionally rejects unsupported mesh walls and uncertifiable nearby
    shapes; it never accepts a radius simply because an outer AABB is large.
    """
    import numpy as np
    from .native_domain import native_physical_geoms
    model=env.sim.model._model;data=env.sim.data._data
    aperture=target if p.get('aperture_role')=='target' else subject
    shaft_entity=subject if aperture==target else target
    aid=env.sim.model.body_name2id(env.get_object(aperture).root_body);sid=env.sim.model.body_name2id(env.get_object(shaft_entity).root_body)
    walls=[env.sim.model.geom_name2id(name) for name in p['wall_geoms']];physical=set(native_physical_geoms(model,aid))
    require(set(walls)<=physical,'aperture walls are not subject/source physical geometry')
    shaft=env.sim.model.geom_name2id(p['shaft_geom']);require(shaft in native_physical_geoms(model,sid),'shaft geometry belongs to wrong entity')
    require(int(model.geom_type[shaft]) in (3,5,6),'unsupported source shaft primitive')
    if int(model.geom_type[shaft])!=6:require(p['shaft_axis']==2,'cylinder/capsule shaft uses native z axis')
    rotation,origin=_frame(env,aperture,p);tol=p['geometry_tolerance_m'];boxes=[]
    polygon=_source_polygon_vertices(p['aperture_halfplanes'],tol) if p['aperture_shape']=='source_polygon' else None
    for g in physical:
        # Bounds only reject/skip geometries known to be far outside the bore;
        # they never certify a hole in an intersecting mesh or curved solid.
        if int(model.geom_type[g])!=6:
            aabb=np.asarray(model.geom_aabb[g]);r=rotation.T@np.asarray(data.geom_xmat[g]).reshape(3,3);center=rotation.T@(np.asarray(data.geom_xpos[g])-origin)+r@aabb[:3];half=abs(r)@aabb[3:]
            radius=p.get('aperture_radius_m',0);extent=np.max(abs(polygon),axis=0) if polygon is not None else np.asarray(p.get('aperture_half_extents_m',[radius,radius]))
            distant=abs(center[2])-half[2]>=p['aperture_half_thickness_m']+tol or np.any(abs(center[:2])-half[:2]>=extent+tol)
            require(distant and g not in walls,'unsupported non-box geometry intersects declared bore')
            continue
        center,r,size,axial=_box_projection(model,data,g,rotation,origin)
        if g in walls:
            require(abs(center[2])<=tol and abs(axial-p['aperture_half_thickness_m'])<=tol,'source aperture thickness/frame does not match actual walls')
            boxes.append((center[:2],r,size))
            if polygon is not None:
                local=r.T@center[:2];axis=int(np.argmax(abs(local)/size));normal=r[:,axis]*(1 if local[axis]>=0 else -1);offset=float(np.dot(normal,center[:2])-size[axis])
                require(any(np.linalg.norm(normal-np.asarray(row[:2]))<1e-8 and abs(offset-row[2])<=tol for row in p['aperture_halfplanes']),'source polygon face does not match physical inner wall')
        if abs(center[2])-axial>=p['aperture_half_thickness_m']+tol:continue
        if polygon is not None:clear=not _polygon_box_overlap(polygon,center[:2],r,size,tol)
        elif p['aperture_shape']=='circular':
            local=r.T@(-center[:2]);nearest=center[:2]+r@np.clip(local,-size,size)
            clear=float(np.linalg.norm(nearest))>=p['aperture_radius_m']-tol
        else:
            # Strict interior overlap: touching the declared inner face is safe.
            clear=not _polygons_overlap(np.zeros(2),np.eye(2),np.asarray(p['aperture_half_extents_m'])-tol,center[:2],r,size,-tol)
        require(clear,'declared source bore is filled by physical collision geometry')
    require(len(boxes)==len(walls),'source bore wall primitive missing')
    boxes.sort(key=lambda item:math.atan2(item[0][1],item[0][0]))
    angles=[math.atan2(c[1],c[0]) for c,_,_ in boxes]
    require(max([angles[i+1]-angles[i] for i in range(len(angles)-1)]+[angles[0]+2*math.pi-angles[-1]])<math.pi,'source walls do not surround aperture')
    require(all(_polygons_overlap(*boxes[i],*boxes[(i+1)%len(boxes)],tol) for i in range(len(boxes))),'source wall collider loop is open')


def native_observed_inner_faces(env,subject,p,*,evidence=None):
    """Bound only observed load-bearing inner planes of parallel box faces.

    This adapter is conservative: tilted/edge/vertex contacts remain unknown.
    Actual geometric faces, normals, finite extents and midpoint depths must
    agree, and neither centerline nor any unobserved plane is expanded.
    """
    import numpy as np
    import mujoco
    model=env.sim.model._model;data=env.sim.data._data
    if p.get('hanging_contact_semantics')!='observed_parallel_inner_face_v1' or p['aperture_shape']!='source_polygon' or p['clearance_margin_m']!=0:return False
    rotation,origin=_frame(env,subject,p);tol=p['geometry_tolerance_m'];cap=p['max_pair_penetration_m']
    shaft=env.sim.model.geom_name2id(p['shaft_geom']);size=np.asarray(model.geom_size[shaft]);r=np.asarray(data.geom_xmat[shaft]).reshape(3,3);center=np.asarray(data.geom_xpos[shaft]);axis=p['shaft_axis']
    if int(model.geom_type[shaft])!=6:return False
    a=rotation.T@(center-size[axis]*r[:,axis]-origin);b=rotation.T@(center+size[axis]*r[:,axis]-origin)
    if not through_bore(a,b,[0.,0.],p):return False
    alignment=abs(float(b[2]-a[2]))/float(np.linalg.norm(b-a));relative=rotation.T@r;radial=[k for k in range(3) if k!=axis]
    support=lambda normal:sum(abs(float(np.dot(normal,relative[:2,k])))*float(size[k]) for k in radial)/alignment
    planes=np.asarray(p['aperture_halfplanes']);allowances={};walls={env.sim.model.geom_name2id(name) for name in p['wall_geoms']}
    if any(support(row[:2])>row[2] for row in planes):return False
    force=np.zeros(6)
    for index,c in enumerate(data.contact[:data.ncon]):
        first,second=int(c.geom1),int(c.geom2);wall=first if first in walls and second==shaft else (second if second in walls and first==shaft else None)
        if wall is None:continue
        wc,wr,ws,_=_box_projection(model,data,wall,rotation,origin);local=wr.T@wc[:2];wa=int(np.argmax(abs(local)/ws));outward=wr[:,wa]*(1 if local[wa]>=0 else -1);offset=float(np.dot(outward,wc[:2])-ws[wa]);inner=rotation@np.r_[-outward,0.]
        matches=[i for i,row in enumerate(planes) if np.linalg.norm(row[:2]-outward)<1e-8 and abs(row[2]-offset)<=tol]
        if not matches:continue
        # Wall-to-shaft normal points INTO the pole; its contacting face is
        # the opposite pole surface, facing the actual wall.
        pole_axis=int(np.argmax(abs(r.T@inner)));sign=-1 if np.dot(r[:,pole_axis],inner)>=0 else 1
        if pole_axis==axis or abs(abs(float(np.dot(r[:,pole_axis],inner)))-1)>1e-8:continue
        contact=np.asarray(c.pos);wall_plane=origin+rotation@np.r_[outward*offset,0.];pole_plane=center+r[:,pole_axis]*size[pole_axis]*sign
        wall_face=contact-inner*float(np.dot(contact-wall_plane,inner));shaft_face=contact-inner*float(np.dot(contact-pole_plane,inner))
        wall_r=np.asarray(data.geom_xmat[wall]).reshape(3,3);wall_local=wall_r.T@(wall_face-np.asarray(data.geom_xpos[wall]));pole_local=r.T@(shaft_face-center)
        if np.any(abs(wall_local)>np.asarray(model.geom_size[wall])+tol) or np.any(abs(pole_local)>size+tol):continue
        mujoco.mj_contactForce(model,data,index,force);world=np.asarray(c.frame).reshape(3,3).T@force[:3]
        normal=np.asarray(c.frame).reshape(3,3)[0]*(1 if first==wall else -1);upward=float(world[2])*(1 if second==wall else -1)
        proof=dict(wall_face_point=wall_face.tolist(),shaft_face_point=shaft_face.tolist(),contact_point=contact.tolist(),inner_normal=inner.tolist(),wall_to_shaft_normal=normal.tolist(),signed_dist_m=float(c.dist),normal_force_n=float(force[0]),upward_force_n=upward,max_depth_m=cap,tolerance_m=tol)
        overlap=observed_inner_face_overlap(**proof)
        if evidence is not None:evidence.append(dict(wall=env.sim.model.geom_id2name(wall),shaft=p['shaft_geom'],wall_plane_world_m=wall_plane.tolist(),shaft_plane_world_m=pole_plane.tolist(),plane_indices=matches,observed_overlap_m=overlap,**proof))
        if overlap is not None:
            for i in matches:allowances[i]=max(allowances.get(i,0.),overlap)
    accepted=True
    for z in (-p['aperture_half_thickness_m'],p['aperture_half_thickness_m']):
        uv=a[:2]+(z-a[2])/(b[2]-a[2])*(b[:2]-a[:2])
        for i,row in enumerate(planes):
            if float(np.dot(row[:2],uv))>=row[2]:accepted=False
            excess=float(np.dot(row[:2],uv)+support(row[:2])-row[2])
            if excess>0 and (i not in allowances or excess>allowances[i]+tol or excess>cap):accepted=False
    return accepted


def native_aperture_candidate(env,subject,target,p,family):
    import numpy as np
    import mujoco
    from .native_domain import native_physical_geoms
    from .stack_push import native_box_support
    model=env.sim.model._model;data=env.sim.data._data
    aperture=target if family=='F07' else subject;rotation,origin=_frame(env,aperture,p)
    geom=env.sim.model.geom_name2id(p['shaft_geom']);r=np.asarray(data.geom_xmat[geom]).reshape(3,3);center=np.asarray(data.geom_xpos[geom]);axis=p['shaft_axis'];kind=int(model.geom_type[geom]);size=np.asarray(model.geom_size[geom])
    half=float(size[axis] if kind==6 else size[1]);direction=r[:,axis]
    a=rotation.T@(center-half*direction-origin);b=rotation.T@(center+half*direction-origin)
    if kind==6:
        radial_axes=[i for i in range(3) if i!=axis];relative=rotation.T@r
        radial=[sum(abs(float(relative[row,k]))*float(size[k]) for k in radial_axes) for row in (0,1)]
        section=dict(kind='box',axes=[relative[:2,k].tolist() for k in radial_axes],sizes=[float(size[k]) for k in radial_axes])
    else:
        radial=[float(size[0]),float(size[0])];section=dict(kind='circular',radius=float(size[0]))
    through=through_bore(a,b,radial,p,cross_section=section)
    obj=env.get_object(subject);sid=env.sim.model.body_name2id(obj.root_body);subject_geoms=set(native_physical_geoms(model,sid))
    target_body=env.sim.model.body_name2id(env.get_object(target).root_body);target_geoms=set(native_physical_geoms(model,target_body))
    pair=[(i,c) for i,c in enumerate(data.contact[:data.ncon]) if (int(c.geom1) in subject_geoms and int(c.geom2) in target_geoms) or (int(c.geom2) in subject_geoms and int(c.geom1) in target_geoms)]
    penetration=max([max(0.,-float(c.dist)) for _,c in pair]+[0.])
    if family=='F08' and not through and penetration<=p['max_pair_penetration_m']:
        through=native_observed_inner_faces(env,subject,p)
    released=not env._check_grasp(env.robots[0].gripper,obj.contact_geoms) and not env.check_contact(env.robots[0].gripper,obj)
    seat=False;hook=False;load=0.;external=False
    if family=='F06' and p.get('require_seat_support',True):
        seat_geom=env.sim.model.geom_name2id(p['seat_support_geom']);sample=native_box_support(model,data,sid,seat_geom,dict(support_margin_m=p['seat_support_margin_m']))
        seat=sample['contact'] and sample['footprint_inside'] and abs(sample['bottom_gap_m'])<=p['seat_tolerance_m'] and sample['support_up_dot']>=p['seat_min_up_dot'] and sample['penetration_m']<=p['max_pair_penetration_m']
    if family=='F08':
        allowed={env.sim.model.geom_name2id(name) for name in p['allowed_support_geoms']};walls={env.sim.model.geom_name2id(name) for name in p['wall_geoms']};force=np.zeros(6);upward=0.
        for i,c in enumerate(data.contact[:data.ncon]):
            g1,g2=int(c.geom1),int(c.geom2)
            if (g1 in subject_geoms)==(g2 in subject_geoms):continue
            other=g2 if g1 in subject_geoms else g1
            if other not in allowed:external=True
            if (g1 in walls and g2==geom) or (g2 in walls and g1==geom):
                hook=True;mujoco.mj_contactForce(model,data,i,force)
                world=np.asarray(c.frame).reshape(3,3).T@force[:3]
                upward+=float(world[2])*(1 if g2 in subject_geoms else -1)
        bodies={int(model.geom_bodyid[g]) for g in subject_geoms};mass=sum(float(model.body_mass[b]) for b in bodies)
        gravity=-float(model.opt.gravity[2]);require(mass>0 and gravity>0,'hanging requires real mass and downward gravity')
        load=upward/(mass*gravity)
    return aperture_goal_valid(family,p,through=through,released=bool(released),seat_supported=bool(seat),hook_contact=bool(hook),load_fraction=load,external_contact=external,penetration_m=penetration,linear_speed_m_s=float(np.linalg.norm(data.cvel[sid][3:])),angular_speed_rad_s=float(np.linalg.norm(data.cvel[sid][:3])))
