"""Compile/export hash-verified original MimicGen Needle/RingTripod classes.

CPU asset inventory only. Bore dimensions come from actual collision wall boxes,
not the outer object AABB or source's insufficient center-distance success test.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

EXPECTED={'needle.py':'816793277a01a543c1ad01c0ca737b1c63d7edac87016367873e1a66067aaf16','ring_tripod.py':'18564b6c78be0004c0e3f8c16e1ffb3119d37b3827df7944704e0083e8a62148'}
BLOBS={'needle.py':'f50d9bcbadcae815e6a309c0cc541affa44d1ae5','ring_tripod.py':'4c8d57391b05426398a43b12d26d3d65e7c5e445'}
PINNED='c0fbff22ba40060f05a917a80817f3f5c20731e7'


def verify_threading_sources(source_dir):
    from task_proposer.contracts import require
    result={}
    for name,digest in EXPECTED.items():
        raw=(Path(source_dir)/name).read_bytes()
        require(hashlib.sha256(raw).hexdigest()==digest,'pinned Threading source hash mismatch')
        require(hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==BLOBS[name],'pinned Threading Git blob mismatch')
        result[name]=raw
    return result


def load_threading_sources(source_dir):
    raw=verify_threading_sources(source_dir);result={}
    closure=hashlib.sha256(b''.join(raw.values())).hexdigest()[:12]
    for filename,data in raw.items():
        source=(Path(source_dir)/filename).resolve(strict=True)
        name='runtime_plugins.tg_generated_env._threading_'+source.stem+'_'+closure
        if name in sys.modules:module=sys.modules[name]
        else:
            spec=importlib.util.spec_from_file_location(name,source);module=importlib.util.module_from_spec(spec);sys.modules[name]=module
            try:exec(compile(data,str(source),'exec'),module.__dict__)
            except Exception:sys.modules.pop(name,None);raise
        result[source.stem]=module
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--source-root',type=Path,action='append',required=True);p.add_argument('--parent-scene-xml',type=Path,required=True);p.add_argument('--unit-source-ref',required=True);p.add_argument('--runtime-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    import numpy as np
    import mujoco
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset
    from task_generator.geometry import body_collision_bounds
    require(not a.output.exists(),'Threading source output exists')
    classes=load_threading_sources(a.source_dir)
    needle=classes['needle'].NeedleObject(name='source_needle');ring=classes['ring_tripod'].RingTripodObject(name='source_ring')
    parent=ET.parse(a.parent_scene_xml).getroot();compiler=parent.find('compiler');require(compiler is not None and compiler.get('angle')=='radian','actual source parent radians compiler required')
    root=ET.Element('mujoco');root.append(copy.deepcopy(compiler));defaults=parent.find('default')
    if defaults is not None:root.append(copy.deepcopy(defaults))
    asset=ET.SubElement(root,'asset');world=ET.SubElement(root,'worldbody')
    for obj in (needle,ring):
        for element in obj.asset:asset.append(copy.deepcopy(element))
        world.append(copy.deepcopy(obj.get_obj()))
    model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'));data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    closure_dir=a.output/'source-closure';closure_dir.mkdir(parents=True);source_closure=[]
    for name,raw in verify_threading_sources(a.source_dir).items():
        path=closure_dir/name;path.write_bytes(raw);source_closure.append(dict(path=str(path.resolve()),sha256=EXPECTED[name],git_blob_sha1=BLOBS[name]))
    records={}
    for label,obj in (('needle',needle),('ring',ring)):
        refs=['https://github.com/NVlabs/mimicgen/blob/'+PINNED+'/mimicgen/models/robosuite/objects/composite/'+('needle.py' if label=='needle' else 'ring_tripod.py'),a.runtime_ref]
        manifest=export_procedural_asset(obj,a.output/label,source_refs=refs,unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=model)
        digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest();letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12]);category='tg_threading_'+label+'_'+letters
        cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms']);verify_native_asset(cls(name='native_probe'),manifest)
        bid=int(model.body(obj.root_body).id);bounds=body_collision_bounds(model,data,bid)
        records['manifest:mimicgen/Threading/'+label]=dict(manifest,asset_ref='asset:mimicgen/Threading/'+label+'@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),native_kind='object',collision_geometry=bool(manifest['native_binding']['geoms']),runtime_compatible=True,runtime_compatibility_evidence='Pinned original source class constructed and compiled in source parent context; generated environment and threading calibration pending.',source_definition_closure=source_closure,measured_source_geometry=dict(frame='source_root_body_at_identity_source_pose',bounds=bounds,body_mass_kg=float(model.body_mass[bid]),body_inertia_kg_m2=model.body_inertia[bid].tolist()))
    # The original ring uses a source 6x6 perimeter of physical boxes, normal x.
    # Derive the actual central empty rectangle from its four inner wall faces.
    gids=[int(model.geom('source_ring_ring_'+str(i)).id) for i in range(ring.num_ring_geoms)]
    center=np.mean([data.geom_xpos[g] for g in gids],axis=0);basis=np.asarray([[0,0,1],[1,0,0],[0,1,0]],dtype=float)
    projected=[]
    for g in gids:
        require(int(model.geom_type[g])==6,'source ring wall must be box')
        c=basis.T@(np.asarray(data.geom_xpos[g])-center);r=basis.T@np.asarray(data.geom_xmat[g]).reshape(3,3);half=abs(r)@np.asarray(model.geom_size[g]);projected.append((c,half))
    extents=[]
    for axis in (0,1):
        faces=[abs(float(c[axis]))-float(half[axis]) for c,half in projected if abs(float(c[1-axis]))<=float(half[1-axis])+1e-9]
        require(faces and min(faces)>0,'source ring has no certified central opening');extents.append(min(faces))
    rb=int(model.body(ring.root_body).id);rr=np.asarray(data.xmat[rb]).reshape(3,3)
    bore=dict(aperture_role='target',aperture_shape='rectangular',aperture_center_m=(rr.T@(center-np.asarray(data.xpos[rb]))).tolist(),aperture_rotation=(rr.T@basis).tolist(),aperture_half_extents_m=extents,aperture_half_thickness_m=float(projected[0][1][2]),wall_geoms=['{entity}_ring_'+str(i) for i in range(ring.num_ring_geoms)],source='actual_source_perimeter_collision_box_inner_faces_not_outer_AABB')
    records['manifest:mimicgen/Threading/ring']['measured_source_bore']=bore
    records['manifest:mimicgen/Threading/needle']['measured_source_shaft']=dict(shaft_geom='{entity}_needle',shaft_axis=1,source='actual_original_NeedleObject_long_box_axis',geom_size_m=model.geom_size[int(model.geom('source_needle_needle').id)].tolist())
    (a.output/'candidate-records.json').write_text(canonical(dict(assets=records,production_enabled=False))+'\n');print(json.dumps(dict(output=str(a.output/'candidate-records.json'),qualified=False,production_enabled=False)))


if __name__=='__main__':main()
