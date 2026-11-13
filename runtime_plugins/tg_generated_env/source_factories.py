"""Load exact pinned source factories into our namespace, never patch SDK."""
import ast
import hashlib
import math
from pathlib import Path
import sys
from types import ModuleType
from task_proposer.contracts import require

EXPECTED={'source-generated_objects.py':'a80e39a697345423a9f6c783ae71b7d168fc95329d4f223da8b5781a58a0c6bc',
          'source-hollow_cylinder.py':'431721ea93408c788377fa128d61b5d368d903dbcf24e920608e9a338762d248',
          'source-cone.py':'20899e187f3e104332dcb5e9039cac9cc9452a26fecf997a86abb845e5e86a42',
          'source-hook_frame.py':'db712c12fdee35fe897a6f603f90897daac7b3f7e79ab8a5c6c48eae32a03d99',
          'source-stand_with_mount.py':'5f4485113a27694f4eadbe88eb9b21eabdda67afbcfb7d8bed3df0f14deecc84',
          'source-ratcheting_wrench.py':'5382e1e83d7b007006c70975b16f0bf6b10793782f73cbefbb219995c37964e7'}
TOOLHANG_SHA256='e9bf145628fd31f34c746ba1d516c270871cfef1d1d440b8e71b8cf099fcf3bc'
PINNED='5ce6643f3092639d08f7b0f90ed1c6a84f50552c'


def export_toolhang_source_closure(source_dir,destination):
    source_dir=Path(source_dir).resolve(strict=True);destination=Path(destination).resolve()
    require(not destination.exists(),'source closure destination exists')
    raw={}
    for name,digest in {**EXPECTED,'source-tool_hang.py':TOOLHANG_SHA256}.items():
        data=(source_dir/name).read_bytes()
        require(hashlib.sha256(data).hexdigest()==digest,'pinned factory source hash mismatch')
        raw[name]=data
    destination.mkdir(parents=True);refs=[]
    for name,data in raw.items():
        path=destination/name;path.write_bytes(data)
        refs.append(dict(path=str(path),sha256=hashlib.sha256(data).hexdigest()))
    return refs


def construct_source_toolhang(source_dir):
    """Real source objects on the installed SDK; never execute its newer env.

    Constructing these unmodified factories is the compatibility check. An
    incompatible native SDK base API must fail;
    substituting geometry, removing arguments, or patching SDK is forbidden.
    """
    arguments=source_toolhang_arguments(Path(source_dir)/'source-tool_hang.py')
    factories=load_toolhang_factories(source_dir)
    objects={label:factories[cls](**arguments[key]) for label,cls,key in (
        ('stand','StandWithMount','stand_args'),('frame','HookFrame','frame_args'),
        ('tool','RatchetingWrenchObject','real_tool_args'))}
    return dict(objects=objects,stand_args=arguments['stand_args'],
                frame_args=arguments['frame_args'],tool_args=arguments['real_tool_args'])


def validate_toolhang_poses(poses):
    require(isinstance(poses,dict) and set(poses)=={'stand','frame','tool'},'complete source ToolHang poses required')
    for value in poses.values():
        require(isinstance(value,dict) and set(value)=={'position_m','quaternion_wxyz'},'explicit source body pose required')
        position=value['position_m'];quaternion=value['quaternion_wxyz']
        require(isinstance(position,list) and isinstance(quaternion,list) and len(position)==3 and len(quaternion)==4,'invalid source pose dimensions')
        require(all(type(v) in (int,float) and math.isfinite(v) for v in position+quaternion),'nonfinite source pose')
        require(abs(sum(v*v for v in quaternion)-1.)<1e-8,'source pose quaternion must already be unit length')
    return poses


def compile_source_toolhang(source_dir,parent_scene_xml,*,poses=None):
    """Object-only native model in actual source compiler/default context.

    This deliberately does not instantiate the incompatible newer environment
    class. Spatial checker acceptance is separate from physical qualification.
    """
    import copy
    from types import SimpleNamespace
    import xml.etree.ElementTree as ET
    import numpy as np
    import mujoco
    if poses is not None:validate_toolhang_poses(poses)
    objects=construct_source_toolhang(source_dir)
    parent=ET.parse(parent_scene_xml).getroot();compiler=parent.find('compiler')
    require(compiler is not None and compiler.get('angle')=='radian','actual source parent radians compiler required')
    root=ET.Element('mujoco');root.append(copy.deepcopy(compiler))
    defaults=parent.find('default')
    if defaults is not None:root.append(copy.deepcopy(defaults))
    assets=ET.SubElement(root,'asset');world=ET.SubElement(root,'worldbody')
    for obj in objects['objects'].values():
        for asset in obj.asset:assets.append(copy.deepcopy(asset))
        world.append(copy.deepcopy(obj.get_obj()))
    model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'));data=mujoco.MjData(model)
    for label,pose in (poses or {}).items():
        obj=objects['objects'][label];require(len(obj.joints)==1,'source rigid free body required')
        jid=int(model.joint(obj.joints[0]).id);require(int(model.jnt_type[jid])==0,'source free joint required')
        address=int(model.jnt_qposadr[jid]);data.qpos[address:address+7]=pose['position_m']+pose['quaternion_wxyz']
    mujoco.mj_forward(model,data)
    # The pinned spatial checker only reads these actual native arrays/IDs.
    model_api=SimpleNamespace(_model=model,body_name2id=lambda name:int(model.body(name).id),site_name2id=lambda name:int(model.site(name).id),geom_name2id=lambda name:int(model.geom(name).id))
    data_api=SimpleNamespace(_data=data,site_xpos=data.site_xpos,geom_xpos=data.geom_xpos)
    env=SimpleNamespace(sim=SimpleNamespace(model=model_api,data=data_api),**objects['objects'],**{key:objects[key] for key in ('stand_args','frame_args','tool_args')})
    env.obj_geom_id={'stand_base':int(model.geom('stand_base').id),**{'stand_wall_'+str(i):int(model.geom('stand_wall'+str(i)).id) for i in range(4)}}
    env.obj_site_id={name:int(model.site(name).id) for name in ('frame_hang_site','frame_mount_site','frame_intersection_site','stand_mount_site','tool_hole1_center')}
    if objects['frame_args'].get('tip_size') is not None:env.obj_site_id['frame_tip_site']=int(model.site('frame_tip_site').id)
    checker=source_frame_checker(Path(source_dir)/'source-tool_hang.py')
    env._check_frame_assembled=lambda:checker(env)
    return env


def load_toolhang_factories(source_dir):
    source_dir=Path(source_dir).resolve(strict=True);raw={}
    for filename,digest in EXPECTED.items():
        path=source_dir/filename;data=path.read_bytes()
        require(hashlib.sha256(data).hexdigest()==digest,'pinned factory source hash mismatch')
        raw[filename]=data
    closure=hashlib.sha256(('native-source-imports-v2\n'+'\n'.join(EXPECTED.values())).encode()).hexdigest()[:12]
    result={}
    for filename,data in raw.items():
        path=source_dir/filename;digest=EXPECTED[filename]
        name=__package__+'._source_'+path.stem.replace('-','_')+'_'+digest[:12]+'_'+closure
        if name in sys.modules:module=sys.modules[name]
        else:
            module=ModuleType(name);module.__file__=str(path);module.__package__=__package__
            tree=ast.parse(data,filename=str(path))
            # Route dependencies to exact pinned source classes. Crucially the
            # pinned CompositeObject preserves geom_condims absent in SDK 1.4.
            # Every constructor/physical expression remains original source.
            routed={}
            class Imports(ast.NodeTransformer):
                def visit_ImportFrom(self,node):
                    if node.module!='robosuite.models.objects':return node
                    kept=[];replacement=[]
                    for alias in node.names:
                        if alias.name in result:
                            routed[alias.name]=routed.get(alias.name,0)+1
                            replacement.append(ast.copy_location(ast.ImportFrom(module=result[alias.name].__module__,names=[alias],level=0),node))
                        else:kept.append(alias)
                    if kept:replacement.insert(0,ast.copy_location(ast.ImportFrom(module=node.module,names=kept,level=node.level),node))
                    return replacement
            tree=Imports().visit(tree);ast.fix_missing_locations(tree)
            required={} if filename=='source-generated_objects.py' else ({'CompositeBodyObject':1,'HollowCylinderObject':1} if filename=='source-ratcheting_wrench.py' else {'CompositeObject':1,**({'ConeObject':1} if filename=='source-hook_frame.py' else {})})
            require(routed==required,'pinned source import adapter no longer matches')
            sys.modules[name]=module
            try:exec(compile(tree,str(path),'exec'),module.__dict__)
            except Exception:
                sys.modules.pop(name,None);raise
        for class_name in ('CompositeObject','CompositeBodyObject','HollowCylinderObject','ConeObject','HookFrame','StandWithMount','RatchetingWrenchObject'):
            if hasattr(module,class_name) and getattr(module,class_name).__module__==name:result[class_name]=getattr(module,class_name)
    require(set(result)=={'CompositeObject','CompositeBodyObject','HollowCylinderObject','ConeObject','HookFrame','StandWithMount','RatchetingWrenchObject'},'source factory closure incomplete')
    return result


def source_toolhang_arguments(source):
    source=Path(source).resolve(strict=True);raw=source.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==TOOLHANG_SHA256,'pinned ToolHang argument source hash mismatch')
    tree=ast.parse(raw);wanted={'stand_args','frame_args','real_tool_args'};result={}
    for node in ast.walk(tree):
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Attribute) and isinstance(node.targets[0].value,ast.Name) and node.targets[0].value.id=='self' and node.targets[0].attr in wanted:
            key=node.targets[0].attr;require(key not in result,'ambiguous source constructor arguments')
            result[key]=eval(compile(ast.Expression(node.value),str(source),'eval'),{'dict':dict,'__builtins__':{}})
    require(set(result)==wanted,'source constructor arguments missing')
    return result


def source_frame_checker(source):
    source=Path(source).resolve(strict=True);raw=source.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==TOOLHANG_SHA256,'pinned frame-checker source hash mismatch')
    nodes=[node for node in ast.walk(ast.parse(raw)) if isinstance(node,ast.FunctionDef) and node.name=='_check_frame_assembled']
    require(len(nodes)==1,'source spatial checker missing/ambiguous')
    import numpy as np
    namespace={'np':np};tree=ast.Module(body=nodes,type_ignores=[])
    exec(compile(tree,str(source),'exec'),namespace)
    return namespace['_check_frame_assembled']
