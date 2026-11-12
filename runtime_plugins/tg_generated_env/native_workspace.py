"""Source-backed fixed Panda installation and explicit arena selection.

Mount transforms act on the robot only. Asset initialization remains in world
coordinates; no scene/object translation or reachability proof is fabricated.
"""
import copy
import math
from pathlib import Path
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require


def _vector(value,size,label):
    require(isinstance(value,(list,tuple)) and len(value)==size and all(type(x) in (int,float) and math.isfinite(x) for x in value),'finite '+label+' required')
    return list(map(float,value))


def rpy_quaternion(rpy):
    r,p,y=[x/2 for x in _vector(rpy,3,'mount rotation')];cr,sr=math.cos(r),math.sin(r);cp,sp=math.cos(p),math.sin(p);cy,sy=math.cos(y),math.sin(y)
    return [cr*cp*cy+sr*sp*sy,sr*cp*cy-cr*sp*sy,cr*sp*cy+sr*cp*sy,cr*cp*sy-sr*sp*cy]


def _multiply(a,b):
    w,x,y,z=a;v,i,j,k=b
    return [w*v-x*i-y*j-z*k,w*i+x*v+y*k-z*j,w*j-x*k+y*v+z*i,w*k+x*j-y*i+z*v]


def transform_pose(pose,transform):
    position=_vector(transform['position_m'],3,'mount translation');q=rpy_quaternion(transform['rpy_rad']);source=_vector(pose['position_m'],3,'source mount position')
    rotated=_multiply(_multiply(q,[0.,*source]),[q[0],-q[1],-q[2],-q[3]])[1:]
    return dict(position_m=[a+b for a,b in zip(position,rotated)],quaternion_wxyz=_multiply(q,pose['quaternion_wxyz']))


def validate_workspace_source_closure(xml_refs,evidence):
    """Bind every native file dependency to exact immutable source evidence."""
    import xml.etree.ElementTree as ET
    from .native_file_dependencies import NativeFileDependencies
    refs={str(Path(ref['path']).resolve(strict=True)):ref for ref in evidence}
    for ref in evidence:read_ref(ref,json_value=False)
    used={}
    def locked_read(path):
        key=str(path.resolve(strict=True))
        require(key in refs,'workspace dependency missing from source evidence: '+key)
        raw=read_ref(refs[key],json_value=False);used[key]=refs[key];return raw
    for ref in xml_refs:
        path=Path(ref['path']).resolve(strict=True);raw=locked_read(path)
        NativeFileDependencies(ET.fromstring(raw),path.parent,[],read_file=locked_read)
    return [used[key] for key in sorted(used)]


def source_body_pose(frame,evidence):
    """Measure only the complete fixed reference-frame ancestor chain."""
    from .native_source_frame import read_fixed_source_body_pose
    return read_fixed_source_body_pose(frame,evidence)


def arena_geom_asset_payload(model,index):
    """Fingerprint the actual compiled mesh topology or heightfield samples."""
    import hashlib
    from task_proposer.identity import canonical
    kind=int(model.geom_type[index])
    if kind not in (1,7):return None
    asset=int(model.geom_dataid[index]);require(asset>=0,'source arena asset binding missing')
    def values(value):return value.tolist() if hasattr(value,'tolist') else copy.deepcopy(value)
    if kind==7:
        va=int(model.mesh_vertadr[asset]);vn=int(model.mesh_vertnum[asset]);fa=int(model.mesh_faceadr[asset]);fn=int(model.mesh_facenum[asset])
        payload=dict(vertices=values(model.mesh_vert[va:va+vn]),faces=values(model.mesh_face[fa:fa+fn]))
        sizes=dict(vertices=vn,faces=fn)
    else:
        address=int(model.hfield_adr[asset]);rows=int(model.hfield_nrow[asset]);columns=int(model.hfield_ncol[asset])
        payload=dict(size=values(model.hfield_size[asset]),data=values(model.hfield_data[address:address+rows*columns]))
        sizes=dict(rows=rows,columns=columns)
    return dict(kind='mesh' if kind==7 else 'hfield',counts=sizes,sha256=hashlib.sha256(canonical(payload).encode()).hexdigest())


def source_arena_geometry(ref):
    """Capture every source geom, including visual and unrelated obstacles."""
    import mujoco
    model=mujoco.MjModel.from_xml_path(ref['path']);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    result=[]
    for index in range(model.ngeom):
        geom=dict(name=model.geom(index).name,type=int(model.geom_type[index]),size=model.geom_size[index].tolist(),position_m=data.geom_xpos[index].tolist(),rotation_matrix=data.geom_xmat[index].tolist(),contype=int(model.geom_contype[index]),conaffinity=int(model.geom_conaffinity[index]))
        geom['contact_parameters']={field:getattr(model,'geom_'+field)[index].tolist() for field in ('friction','solref','solimp','margin','gap','condim','priority','solmix')}
        geom['asset_payload']=arena_geom_asset_payload(model,index)
        result.append(geom)
    return result


def verify_arena_geometry(model,data,expected):
    """Match the full source inventory to the actual assembled native model."""
    def equal(a,b):return len(a)==len(b) and all(abs(float(x)-float(y))<=1e-9 for x,y in zip(a,b))
    used=set();matched=[]
    for geom in expected:
        found=None
        for index in range(model.ngeom):
            if index in used or (geom['name'] and model.geom(index).name!=geom['name']):continue
            if int(model.geom_type[index])!=geom['type'] or int(model.geom_contype[index])!=geom['contype'] or int(model.geom_conaffinity[index])!=geom['conaffinity']:continue
            if 'asset_payload' in geom and arena_geom_asset_payload(model,index)!=geom['asset_payload']:continue
            def contact_equal(field,value):
                native=getattr(model,'geom_'+field)[index]
                return equal(native,value) if isinstance(value,list) else abs(float(native)-float(value))<=1e-9
            if not all(contact_equal(field,value) for field,value in geom.get('contact_parameters',{}).items()):continue
            if all(equal(a,b) for a,b in ((model.geom_size[index],geom['size']),(data.geom_xpos[index],geom['position_m']),(data.geom_xmat[index],geom['rotation_matrix']))):
                found=index;break
        require(found is not None,'actual source arena geometry differs or is missing: '+str(geom['name']))
        used.add(found);matched.append(dict(source_name=geom['name'],native_geom_id=found))
    return dict(scope='all_source_arena_geoms_shape_world_pose_collision_masks_and_contact_parameters',geoms_checked=len(expected),matched=matched)


def workspace_robot_options(workspace):
    """Pass an explicit SDK mount choice without changing legacy defaults."""
    mount=(workspace or {}).get('robot_mount',{})
    if 'mount_type' not in mount:return {}
    value=mount['mount_type']
    require(value is None or isinstance(value,str) and bool(value.strip()),'mount type must be null or an SDK model name')
    return dict(mount_types=value)


def configure_robot_mount(env,workspace):
    # LIBERO fixes mount_types="default" in its constructor. Select the SDK
    # robot configuration before its normal _load_model creates any geometry.
    options=workspace_robot_options(workspace)
    if options:
        for config in env.robot_configs:config['mount_type']=options['mount_types']


def validate_workspace_profile(profile,parameters=None):
    workspace=profile.get('native_workspace')
    if workspace is None:
        require(not parameters,'workspace mount parameters need an explicit source workspace profile')
        return None
    require(isinstance(workspace,dict) and workspace.get('schema_version')=='fixed_panda_workspace_v1','typed source workspace configuration required')
    result=copy.deepcopy(workspace);arena=result['arena'];mount=result['robot_mount']
    require(arena.get('type') in ('table','floor'),'explicit native arena type required')
    require(result['anchor']==('workspace.table' if arena['type']=='table' else 'workspace.world'),'workspace anchor differs from physical arena')
    require(mount.get('frame')=='robot_root_body','explicit native fixed robot root frame required')
    position=_vector(mount['position_m'],3,'source mount position');q=rpy_quaternion(mount['rpy_rad'])
    evidence=result.get('source_evidence');require(isinstance(evidence,list) and evidence,'actual source workspace evidence required')
    for ref in evidence:read_ref(ref,json_value=False)
    read_ref(arena['scene_xml'],json_value=False)
    frame=mount['source_frame'];read_ref(frame['xml_ref'],json_value=False)
    require(frame['xml_ref'] in evidence and arena['scene_xml'] in evidence,'arena and robot source frame must bind workspace evidence')
    validate_workspace_source_closure([frame['xml_ref'],arena['scene_xml']],evidence)
    if arena['type']=='table':
        require(all(x>0 for x in _vector(arena['table_full_size_m'],3,'source table dimensions')),'positive source table dimensions required')
        _vector(arena['table_offset_m'],3,'source table offset')
    actual=source_body_pose(frame,evidence)
    require(max(abs(a-b) for a,b in zip(actual['position_m'],position))<=1e-9 and abs(abs(sum(a*b for a,b in zip(actual['quaternion_wxyz'],q)))-1)<=1e-9,'source robot pose differs from declared source frame')
    result['source_arena_geometry']=source_arena_geometry(arena['scene_xml'])
    if arena['type']=='table':
        tables=[geom for geom in result['source_arena_geometry'] if geom['name']=='table_collision']
        require(len(tables)==1,'source table collision geometry missing')
        table=tables[0]
        require(all(abs(2*x-y)<=1e-9 for x,y in zip(table['size'],arena['table_full_size_m'])) and all(abs(x-y)<=1e-9 for x,y in zip([*table['position_m'][:2],table['position_m'][2]+table['size'][2]],arena['table_offset_m'])),'table parameters differ from actual source arena geometry')
    parameters=parameters or {};require(set(parameters)<={'mount_transform'},'unknown workspace parameter')
    transform=parameters.get('mount_transform',result.get('mount_transform',dict(position_m=[0.,0.,0.],rpy_rad=[0.,0.,0.])))
    require(isinstance(transform,dict) and set(transform)=={'position_m','rpy_rad'},'explicit rigid mount transform required')
    final=transform_pose(actual,transform);result['source_robot_pose']=actual;result['mount_transform']=copy.deepcopy(transform)
    result['robot_mount']=dict(frame='robot_root_body',source_frame=frame,**final)
    if 'mount_type' in mount:
        workspace_robot_options({'robot_mount':mount})
        result['robot_mount']['mount_type']=mount['mount_type']
    result['asset_initialization_frame']='world_no_automatic_transform'
    return result


def configure_workspace_arena(env,workspace):
    if workspace is None:return
    arena=workspace['arena'];env._arena_type=arena['type'];env._arena_xml=arena['scene_xml']['path']
    if arena['type']=='table':
        env.table_full_size=tuple(arena['table_full_size_m']);env.table_offset=tuple(arena['table_offset_m']);env.workspace_offset=tuple(arena['table_offset_m'])
    else:env.workspace_offset=(0.,0.,0.)


def load_source_workspace_model(env,sdk_base,*,arena_factory=None):
    """Reuse the locked SDK lifecycle with one instance-local arena adapter.

    Function globals are copied, never temporarily patched. The original
    closure (including zero-argument super), defaults and keyword defaults
    remain intact, so robot/fixture/task assembly follows the installed SDK.
    """
    from types import FunctionType
    if arena_factory is None:arena_factory=source_arena
    original=sdk_base._load_model
    require('EmptyArena' in original.__globals__,'locked SDK floor arena hook missing')
    namespace=dict(original.__globals__,EmptyArena=arena_factory)
    loader=FunctionType(original.__code__,namespace,original.__name__,original.__defaults__,original.__closure__)
    loader.__kwdefaults__=original.__kwdefaults__
    return loader(env)


def source_arena(*,xml,floor_style='light-gray',wall_style='light-gray-plaster'):
    """Load source MJCF without SDK texture replacement or collision recolor.

    The two known legacy style arguments are accepted for lifecycle compatibility;
    source XML materials remain authoritative. Unknown options raise TypeError.
    """
    import numpy as np
    from robosuite.models.arenas import Arena
    from robosuite.models.base import MujocoXML
    class SourceArena(Arena):
        def __init__(self):
            MujocoXML.__init__(self,xml)
            self.bottom_pos=np.zeros(3)
            self.floor=self.worldbody.find("./geom[@name='floor']")
            # Arena.set_origin/set_camera do not need a hard-coded geom name.
            # Keep this optional compatibility attribute without editing source.
            if self.floor is None:
                planes=self.worldbody.findall("./geom[@type='plane']")
                self.floor=planes[0] if len(planes)==1 else None
            self._tg_source_style_policy=dict(source_materials_preserved=True,legacy_floor_style=floor_style,legacy_wall_style=wall_style)
    return SourceArena()


def apply_robot_mount(robot_model,workspace):
    if workspace is None:return
    root=robot_model.worldbody.find("body[@name='"+robot_model.root_body+"']")
    require(root is not None and root.find('freejoint') is None and root.find('joint') is None,'native Panda mount must remain fixed')
    pose=workspace['robot_mount'];position=_vector(pose['position_m'],3,'native mount position')
    q=pose.get('quaternion_wxyz') or rpy_quaternion(pose['rpy_rad']);_vector(q,4,'native mount quaternion')
    root.set('pos',' '.join(format(v,'.17g') for v in position));root.set('quat',' '.join(format(v,'.17g') for v in q))
    for key in ('euler','axisangle','xyaxes','zaxis'):root.attrib.pop(key,None)


def verify_robot_mount(model,data,root_body,workspace):
    if workspace is None:return None
    body=int(model.body(root_body).id);require(int(model.body_parentid[body])==0 and int(model.body_jntnum[body])==0,'native robot base must remain fixed to world')
    actual=dict(position_m=data.xpos[body].tolist(),quaternion_wxyz=data.xquat[body].tolist());expected=workspace['robot_mount']
    require(max(abs(a-b) for a,b in zip(actual['position_m'],expected['position_m']))<=1e-9 and abs(abs(sum(a*b for a,b in zip(actual['quaternion_wxyz'],expected['quaternion_wxyz'])))-1)<=1e-9,'actual native robot mount pose differs from config')
    arena=verify_arena_geometry(model,data,workspace['source_arena_geometry'])
    return dict(schema_version='native_workspace_pose_receipt_v1',robot_root_body=root_body,actual_world_pose=actual,source_frame=expected['source_frame'],mount_transform=workspace['mount_transform'],arena=workspace['arena'],arena_geometry=arena,anchor=workspace['anchor'],fixed_base=True,reachability_validated=False)
