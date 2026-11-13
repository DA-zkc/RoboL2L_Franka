"""Export pinned source ButtonObject lever with its exact Kitchen materials.

This performs one CPU asset compile, no robot scene/GPU. It constructs original
hash-verified source class/material calls instead of reconstructing dimensions.
"""
import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

PINNED='74eab7f88214c21ca1ae8617c2b2f8d19718a9ed'
EXPECTED={'task-zoo-button.xml':'c9a91f6d2ac9d3a208d371bb9aabf6e12240ee370312e5810930c94f98af6bae',
          'task-zoo-button_object.py':'f990440e041569b295d97decf597ee13388323fd0c50f6e2f8aa3a124328980e',
          'task-zoo-kitchen.py':'121a5599a9743d84a667269d10ba106231c3c362f6cbbc8070deec49a4d3c649'}


def source_materials(raw,material_type):
    from task_proposer.contracts import require
    functions=[node for node in ast.walk(ast.parse(raw)) if isinstance(node,ast.FunctionDef) and node.name=='_load_model']
    require(len(functions)==1,'source Kitchen model method missing/ambiguous')
    context={'CustomMaterial':material_type,'__builtins__':{}};materials={}
    for node in functions[0].body:
        if not isinstance(node,ast.Assign) or len(node.targets)!=1 or not isinstance(node.targets[0],ast.Name):continue
        name=node.targets[0].id
        if name in ('tex_attrib','mat_attrib'):context[name]=ast.literal_eval(node.value)
        elif name in ('darkwood','metal','redwood') and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id=='CustomMaterial':
            materials[name]=eval(compile(ast.Expression(node.value),'<pinned-Kitchen-material>','eval'),context)
    require(set(materials)=={'darkwood','metal','redwood'},'source Kitchen material assignments changed')
    return materials


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source-dir',type=Path,required=True)
    p.add_argument('--source-root',type=Path,action='append',required=True)
    p.add_argument('--parent-scene-xml',type=Path,required=True)
    p.add_argument('--unit-source-ref',required=True)
    p.add_argument('--runtime-ref',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset,native_physical_geoms
    from robosuite.utils.mjcf_utils import CustomMaterial,add_material
    import mujoco
    require(not a.output.exists(),'source lever output already exists')
    raw={name:(a.source_dir/name).read_bytes() for name in EXPECTED}
    require(all(hashlib.sha256(raw[name]).hexdigest()==digest for name,digest in EXPECTED.items()),'pinned source lever content hash mismatch')
    source=a.output/'source';source.mkdir(parents=True)
    (source/'button.xml').write_bytes(raw['task-zoo-button.xml'])
    module_path=source/'button_object.py';module_path.write_bytes(raw['task-zoo-button_object.py'])
    spec=importlib.util.spec_from_file_location('tg_pinned_source_button',module_path)
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    obj=module.ButtonObject(name='source_lever')
    # Execute only the original three CustomMaterial assignment calls from the
    # verified Kitchen source; source dimensions/physics are never synthesized.
    materials=source_materials(raw['task-zoo-kitchen.py'],CustomMaterial)
    for name in ('darkwood','metal','redwood'):
        texture,material,_,_=add_material(root=obj.worldbody,naming_prefix=obj.naming_prefix,custom_material=copy.deepcopy(materials[name]))
        obj.asset.append(texture);obj.asset.append(material)
    # Preserve the actual declared parent compiler angle context. The source
    # button file alone has none and must not be compiled with degree defaults.
    parent=ET.parse(a.parent_scene_xml).getroot();compiler=parent.find('compiler')
    require(compiler is not None and compiler.get('angle')=='radian','source parent radians context missing')
    root=ET.Element('mujoco');root.append(copy.deepcopy(compiler));root.append(copy.deepcopy(obj.asset))
    defaults=copy.deepcopy(parent.find('default'))
    object_defaults=obj.root.find('default')
    if defaults is None and object_defaults is not None:defaults=copy.deepcopy(object_defaults)
    elif defaults is not None and object_defaults is not None:
        for child in object_defaults:defaults.append(copy.deepcopy(child))
    if defaults is not None:root.append(defaults)
    world=ET.SubElement(root,'worldbody');world.append(copy.deepcopy(obj.get_obj()))
    model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))
    refs=['https://github.com/ARISE-Initiative/robosuite-task-zoo/blob/'+PINNED+'/robosuite_task_zoo/models/kitchen/button.xml',a.runtime_ref]
    manifest=export_procedural_asset(obj,a.output/'asset',source_refs=refs,unit_source_ref=a.unit_source_ref,source_roots=a.source_root+[source],native_model=model)
    digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest()
    letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12]);category='tg_source_lever_'+letters
    cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms'])
    reloaded=cls(name='native_probe');verify_native_asset(reloaded,manifest)
    jid=int(model.joint('source_lever_hinge').id)
    scalar=dict(joint_ref='{entity}_hinge',joint_type='hinge',axis=model.jnt_axis[jid].tolist(),limits=model.jnt_range[jid].tolist(),mechanism='pivot_lever',source_refs=refs,geometry_refs=['sha256:'+EXPECTED['task-zoo-button.xml']+'#body=switch'])
    record=dict(manifest,asset_ref='asset:task-zoo/source-lever@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),native_kind='fixture',scalar_joints=[scalar],collision_geometry=bool(native_physical_geoms(model,int(model.body(obj.root_body).id))),runtime_compatible=True,source_compiler_context=dict(path=str(a.parent_scene_xml.resolve()),sha256=hashlib.sha256(a.parent_scene_xml.read_bytes()).hexdigest()),runtime_compatibility_evidence='Pinned source ButtonObject and exact Kitchen material calls constructed; asset compiled with original source radians context. Generated scene, physical and family calibration pending.')
    (a.output/'candidate-record.json').write_text(canonical(record)+'\n')
    print(json.dumps(dict(output=str(a.output/'candidate-record.json'),category=category,production_enabled=False,qualified=False)))


if __name__=='__main__':main()
