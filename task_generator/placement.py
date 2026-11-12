"""Source-box geometry for candidate F02/F03 experiments, never readiness.

An open container requires explicit physical floor/four-wall identities and a
source interior site. No cavity is inferred from an outer object AABB/name.
"""
from collections import Counter
import hashlib,itertools,json,math
import xml.etree.ElementTree as ET
from task_proposer.contracts import require
from task_generator.geometry import transform_bounds


def _vector(text,default):
    values=list(map(float,text.split())) if text is not None else list(default)
    require(len(values)==len(default) and all(math.isfinite(x) for x in values),'finite explicit source vector required');return values


def _rotation(q):
    norm=math.hypot(*q);require(norm>0,'source quaternion is zero');w,x,y,z=[v/norm for v in q]
    return [[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]


def source_boxes(row):
    require(hashlib.sha256(row['source_xml_text'].encode()).hexdigest()==row['source_xml']['sha256'],'original source XML bytes changed')
    original=ET.fromstring(row['source_xml_text']);body=ET.fromstring(row['assembled_object_xml'])
    names={name.replace('{entity}','source_probe') for name in row['native_binding']['geoms']}
    geoms=[g for g in body.iter('geom') if g.get('name') in names]
    require(len(geoms)==len(names) and all(g in list(body) for g in geoms),'complete direct-root source physical boxes required')
    def physical(g):return json.dumps({k:v for k,v in g.attrib.items() if k!='name'},sort_keys=True)
    raw=[g for g in original.iter('geom') if g.get('group')=='0' and not (g.get('contype')=='0' and g.get('conaffinity')=='0')]
    require(Counter(map(physical,geoms))==Counter(map(physical,raw)),'assembled physical attributes differ from exact source XML')
    result=[]
    for g in geoms:
        require(g.get('type')=='box' and not any(g.get(k) is not None for k in ('euler','axisangle','xyaxes','zaxis')),'explicit source collision boxes/quaternions only')
        size=_vector(g.get('size'),[0.,0.,0.]);require(all(v>0 for v in size),'positive source box extents required')
        result.append(dict(name=g.get('name'),center_m=_vector(g.get('pos'),[0.,0.,0.]),half_size_m=size,rotation=_rotation(_vector(g.get('quat'),[1.,0.,0.,0.]))))
    return result


def collision_bounds(boxes):
    require(boxes,'actual collision boxes required');lo=[math.inf]*3;hi=[-math.inf]*3
    for box in boxes:
        a,b=transform_bounds([0.]*3,box['half_size_m'],box['rotation'],box['center_m']);lo=[min(x,y) for x,y in zip(lo,a)];hi=[max(x,y) for x,y in zip(hi,b)]
    return lo,hi


def _dot(a,b):return sum(x*y for x,y in zip(a,b))


def certify_basket_cavity(boxes,*,floor,walls,opening_lower,opening_upper,max_penetration_m):
    """Prove an interior box from inward physical halfspaces and finite walls.

    The mildly tilted source floor has a contact band, bounded by the EXISTING
    pair-depth cap. The caller must still measure every actual pair penetration;
    this certificate is not a collision, stability or native execution receipt.
    """
    require(len(boxes)==5 and len(walls)==len(set(walls))==4 and set([floor,*walls])=={b['name'] for b in boxes},'explicit complete floor/four-wall source identities required')
    require(type(max_penetration_m) in (int,float) and math.isfinite(max_penetration_m) and 0<=max_penetration_m<=.001,'existing F03 experimental penetration cap cannot widen')
    require(len(opening_lower)==len(opening_upper)==3 and all(math.isfinite(x) for x in opening_lower+opening_upper) and all(a<b for a,b in zip(opening_lower,opening_upper)),'finite source interior site bounds required')
    opening=[(a+b)/2 for a,b in zip(opening_lower,opening_upper)];source={b['name']:b for b in boxes};planes={}
    for name in [floor,*walls]:
        box=source[name];axis=min(range(3),key=lambda i:box['half_size_m'][i]);n=[row[axis] for row in box['rotation']]
        if _dot(n,[a-b for a,b in zip(opening,box['center_m'])])<0:n=[-v for v in n]
        planes[name]=dict(normal=n,offset=_dot(n,box['center_m'])+box['half_size_m'][axis],thin_axis=axis)
    fn=planes[floor]['normal'];require(fn[2]>.95,'physical floor must face upward')
    directions=[]
    for name in walls:
        n=planes[name]['normal'];axis=max((0,1),key=lambda i:abs(n[i]));require(abs(n[axis])>.95 and abs(n[2])<.2,'unsupported physical wall orientation')
        directions.append((axis,n[axis]>0))
    require(set(directions)=={(0,False),(0,True),(1,False),(1,True)},'physical walls do not enclose four source sides')
    def candidate(scale):
        lo=[opening[i]-(opening_upper[i]-opening_lower[i])*scale/2 for i in (0,1)];hi=[2*opening[i]-lo[i] for i in (0,1)]
        heights=[(planes[floor]['offset']-fn[0]*x-fn[1]*y)/fn[2] for x,y in itertools.product(*zip(lo,hi))]
        low=max(opening_lower[2],min(heights));high=opening_upper[2]
        for name in walls:
            box=source[name];thin=planes[name]['thin_axis'];normal=planes[name]['normal']
            side=max((0,1),key=lambda i:abs(normal[i]));adjacent=[list(v) for v in zip(lo,hi)];adjacent[side]=[lo[side] if normal[side]>0 else hi[side]]
            for axis in range(3):
                if axis==thin:continue
                v=[row[axis] for row in box['rotation']]
                for sign in (-1,1):
                    a=sign*v[2];rest=max(sign*(v[0]*x+v[1]*y-_dot(v,box['center_m'])) for x,y in itertools.product(*adjacent))
                    if abs(a)<1e-12:
                        if rest>box['half_size_m'][axis]+1e-12:return None
                    elif a>0:high=min(high,(box['half_size_m'][axis]-rest)/a)
                    else:low=max(low,(box['half_size_m'][axis]-rest)/a)
        if not low<high:return None
        lower=lo+[low];upper=hi+[high];corners=list(itertools.product(*zip(lower,upper)))
        if any(min(_dot(p['normal'],q)-p['offset'] for q in corners)<-1e-12 for name,p in planes.items() if name!=floor):return None
        band=max(0.,max(planes[floor]['offset']-_dot(fn,q) for q in corners))
        if band>max_penetration_m:return None
        return lower,upper,band
    require(candidate(0.) is not None,'source interior site lies in solid geometry or lacks finite wall coverage')
    a=0.;b=1.
    for _ in range(60):
        mid=(a+b)/2
        if candidate(mid) is None:b=mid
        else:a=mid
    require(a>.1,'no nontrivial physical interior certificate')
    lower,upper,band=candidate(a)
    return dict(schema_version='source_box_cavity_certificate_v1',lower_m=lower,upper_m=upper,physical_geom_names=[floor,*walls],inner_planes=planes,max_floor_contact_band_depth_m=band,max_penetration_m=max_penetration_m,source_opening_lower_m=opening_lower,source_opening_upper_m=opening_upper,scope='source_box_wall_halfspaces_with_bounded_floor_contact_band_not_outer_aabb',native_verified=False,qualified=False)


def rim_grasp_candidate(boxes,source_geom):
    """One finite pinch candidate at an explicitly selected source wall OBB.

    This is geometric search input only. Actual pads, joint limits, collision,
    forces and lift/transport must still be observed in the native experiment.
    """
    matches=[box for box in boxes if box['name']==source_geom];require(len(matches)==1,'explicit source rim box missing or ambiguous')
    box=matches[0];thin=min(range(3),key=lambda i:box['half_size_m'][i]);normal=[row[thin] for row in box['rotation']]
    require(math.hypot(*normal[:2])>.95 and abs(normal[2])<.35,'source rim must be a near-vertical wall, not a floor')
    length=math.hypot(*normal[:2]);axis=[normal[0]/length,normal[1]/length,0.]
    return dict(source_geom=source_geom,center_local_m=list(box['center_m']),jaw_axis_local=axis,source_wall_half_thickness_m=box['half_size_m'][thin],scope='finite_source_wall_pinch_candidate_not_grasp_certificate')


def arm_only_target(current_qpos,recorded_qpos,arm_qpos_indices):
    require(len(current_qpos)==len(recorded_qpos)>0 and all(type(v) in (float,int) and math.isfinite(v) for v in list(current_qpos)+list(recorded_qpos)),'finite complete recorded/current native qpos required')
    require(arm_qpos_indices and len(set(arm_qpos_indices))==len(arm_qpos_indices) and all(type(i) is int and 0<=i<len(current_qpos) for i in arm_qpos_indices),'distinct actual native arm qpos addresses required')
    result=list(current_qpos)
    for i in arm_qpos_indices:result[i]=recorded_qpos[i]
    return result


def interpolate_configuration(first,last,fraction,quaternion_addresses):
    require(len(first)==len(last)>0 and type(fraction) in (float,int) and 0<=fraction<=1 and all(type(v) in (float,int) and math.isfinite(v) for v in list(first)+list(last)),'finite bounded configuration interpolation required')
    result=[a+(b-a)*fraction for a,b in zip(first,last)];used=set()
    for address in quaternion_addresses:
        require(type(address) is int and 0<=address<=len(first)-4 and not used.intersection(range(address,address+4)),'distinct actual quaternion qpos addresses required');used.update(range(address,address+4))
        a=list(first[address:address+4]);b=list(last[address:address+4]);require(all(math.isclose(math.hypot(*q),1.,rel_tol=1e-6,abs_tol=1e-6) for q in (a,b)),'actual unit quaternion required')
        dot=_dot(a,b)
        if dot<0:b=[-v for v in b];dot=-dot
        dot=min(1.,dot)
        if dot>.9995:q=[x+(y-x)*fraction for x,y in zip(a,b)]
        else:
            theta=math.acos(dot);q=[(math.sin((1-fraction)*theta)*x+math.sin(fraction*theta)*y)/math.sin(theta) for x,y in zip(a,b)]
        norm=math.hypot(*q);result[address:address+4]=[v/norm for v in q]
    return result


def sweep_recorded_configurations(model,rows,body_ids,profile,parameters):
    """Finite FULL-scene interpolation of a measured dynamic prefix.

    Robot-only and rigid-attachment contracts do not apply before a grasp has
    formed. Nonrobot coordinates follow this same locked actual trace, with
    correct freejoint quaternion interpolation. This is geometric evidence,
    NOT new dynamic integration or an independent object-motion planner.
    """
    import mujoco
    import numpy as np
    from task_generator.physics import measure_native,judge_native
    require(rows and all(len(r['qpos'])==model.nq for r in rows),'complete recorded native configurations required')
    quaternions=[int(model.jnt_qposadr[j])+(3 if int(model.jnt_type[j])==0 else 0) for j in range(model.njnt) if int(model.jnt_type[j]) in (0,1)]
    data=mujoco.MjData(model);segments=[]
    for first,last in zip(rows,rows[1:]):
        require(last['time']>first['time'],'strict source chronology required');count=1
        while True:
            previous=None;refine=False;checked=0;failure=None
            for index in range(count+1):
                data.qpos[:]=interpolate_configuration(first['qpos'],last['qpos'],index/count,quaternions);mujoco.mj_forward(model,data);checked+=1
                checks=judge_native(measure_native(model,data,body_ids),profile)
                bad=[c for c in checks if c['status']!='pass']
                if bad:failure=bad;break
                positions=np.array(data.xpos);rotations=np.array(data.xquat)
                if previous is not None:
                    translation=float(np.max(np.linalg.norm(positions-previous[0],axis=1)));dots=np.abs(np.sum(rotations*previous[1],axis=1));angle=float(np.max(2*np.arccos(np.clip(dots,0,1))))
                    if translation>parameters['sweep_translation_step_m'] or angle>parameters['sweep_rotation_step_rad']:refine=True;break
                previous=(positions.copy(),rotations.copy())
            if failure is not None:
                segments.append(dict(first_time=first['time'],last_time=last['time'],samples_checked=checked,status='unknown',observed_failed_checks=failure));return dict(status='unknown',segments=segments,scope='recorded_full_scene_geometry_interpolation_not_robot_only_or_rigid_attachment_or_new_dynamic_proof')
            if not refine:break
            count*=2
        segments.append(dict(first_time=first['time'],last_time=last['time'],samples_checked=checked,status='pass'))
    return dict(status='pass',segments=segments,scope='recorded_full_scene_geometry_interpolation_not_robot_only_or_rigid_attachment_or_new_dynamic_proof')
