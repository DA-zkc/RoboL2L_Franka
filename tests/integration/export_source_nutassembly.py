"""Export real native NutAssembly nuts and source arena pegs for calibration.

One original CPU scene; source geometry/physics copied, no generated task or
model response authored. Aperture measurements use actual wall box geometry.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace


def source_category(label,digest):
    # Keep original peg1/peg2 labels in catalog refs and XML source bindings;
    # only the isolated registration category uses the required alphabet.
    labels={'square':'square','round':'round','peg1':'peg_one','peg2':'peg_two'}
    if label not in labels:raise ValueError('unknown source NutAssembly object')
    letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12])
    return 'tg_nut_'+labels[label]+'_'+letters


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--source-root',type=Path,action='append',required=True)
    parser.add_argument('--source-ref',action='append',required=True)
    parser.add_argument('--unit-source-ref',required=True)
    parser.add_argument('--seed',type=int,default=1001)
    a=parser.parse_args()
    import numpy as np
    import robosuite
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset,native_physical_geoms
    from task_generator.geometry import body_collision_bounds,transform_bounds
    if a.output.exists():raise ValueError('NutAssembly source output exists')
    np.random.seed(a.seed)
    env=robosuite.make('NutAssembly',robots='Panda',has_renderer=False,has_offscreen_renderer=False,use_camera_obs=False)
    records={}
    try:
        env.reset();model=env.sim.model._model;data=env.sim.data._data
        def export(label,obj,fixed=False,native=True):
            manifest=export_procedural_asset(obj,a.output/label,source_refs=a.source_ref,unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=model if native else None,fixed_base=fixed)
            digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest();category=source_category(label,digest)
            cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms']);verify_native_asset(cls(name='native_probe'),manifest)
            record=dict(manifest,asset_ref='asset:robosuite/NutAssembly/'+label+'@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),native_kind='fixture' if fixed else 'object',collision_geometry=bool(manifest['native_binding']['geoms']),runtime_compatible=True,runtime_compatibility_evidence='Original NutAssembly source scene constructed and source primitive object exported/reloaded; generated insertion scene and qualification pending.')
            records['manifest:robosuite/NutAssembly/'+label]=record;return record
        for index,label in enumerate(('square','round')):
            obj=env.nuts[index];record=export(label,obj)
            bid=env.sim.model.body_name2id(obj.root_body);rotation=np.asarray(data.xmat[bid]).reshape(3,3);origin=np.asarray(data.xpos[bid])
            count=4 if label=='square' else 8;walls=list(obj.contact_geoms[:count]);local=[];nearest=[]
            for name in walls:
                gid=env.sim.model.geom_name2id(name);assert int(model.geom_type[gid])==6
                c=rotation.T@(np.asarray(data.geom_xpos[gid])-origin);r=rotation.T@np.asarray(data.geom_xmat[gid]).reshape(3,3);size=np.asarray(model.geom_size[gid])
                closest=c[:2]+r[:2,:2]@np.clip(r[:2,:2].T@(-c[:2]),-size[:2],size[:2]);nearest.append(float(np.linalg.norm(closest)))
                local.append(dict(name=name,center_m=c.tolist(),rotation=r.tolist(),size_m=size.tolist()))
            template=lambda name:name.replace(obj.naming_prefix,'{entity}_',1)
            bore=dict(aperture_role='subject',aperture_center_m=[0.,0.,0.],aperture_rotation=np.eye(3).tolist(),aperture_shape='rectangular' if label=='square' else 'circular',aperture_half_thickness_m=float(local[0]['size_m'][2]),wall_geoms=[template(name) for name in walls],source='actual_source_collision_wall_boxes_and_source_center_site_not_whole_asset_AABB',wall_measurements=local)
            if label=='square':bore['aperture_half_extents_m']=[float(local[3]['center_m'][0]-local[3]['size_m'][0]),float(local[1]['center_m'][1]-local[1]['size_m'][1])]
            else:bore['aperture_radius_m']=min(nearest)
            record['measured_source_bore']=bore
        # Arena pegs have no object factory. Copy their ACTUAL assembled bodies,
        # add identifier names to originally anonymous geoms, and select only
        # source material/texture dependencies referenced by those bodies.
        for label in ('peg1','peg2'):
            source_body=env.model.worldbody.find(".//body[@name='"+label+"']");assert source_body is not None
            body=copy.deepcopy(source_body)
            for index,element in enumerate(body.iter('geom')):
                if not element.get('name'):element.set('name',label+'_g'+str(index))
            needed=[]
            for element in body.iter():
                for kind in ('material','texture','mesh','hfield'):
                    if element.get(kind):needed.append((kind,element.get(kind)))
            import xml.etree.ElementTree as ET
            asset=ET.Element('asset');seen=set()
            while needed:
                kind,name=needed.pop()
                if (kind,name) in seen:continue
                seen.add((kind,name));source=env.model.asset.find(kind+"[@name='"+name+"']");assert source is not None
                asset.append(copy.deepcopy(source))
                for child in source.iter():
                    for dependency in ('material','texture','mesh','hfield'):
                        if child.get(dependency):needed.append((dependency,child.get(dependency)))
            bid=env.sim.model.body_name2id(label);bounds=body_collision_bounds(model,data,int(bid));r0=np.asarray(data.xmat[bid]).reshape(3,3);o=np.asarray(data.xpos[bid]);lower=np.full(3,np.inf);upper=np.full(3,-np.inf)
            for g in bounds['geom_ids']:
                box=np.asarray(model.geom_aabb[g]);r=r0.T@np.asarray(data.geom_xmat[g]).reshape(3,3);t=r0.T@(np.asarray(data.geom_xpos[g])-o)
                lo,hi=transform_bounds(box[:3].tolist(),box[3:].tolist(),r.tolist(),t.tolist());lower=np.minimum(lower,lo);upper=np.maximum(upper,hi)
            proxy=SimpleNamespace(name=label,naming_prefix=label+'_',asset=asset,get_obj=lambda body=body:body,bottom_offset=[0.,0.,float(lower[2])],top_offset=[0.,0.,float(upper[2])],horizontal_radius=float(np.linalg.norm(np.maximum(abs(lower[:2]),abs(upper[:2])))))
            record=export(label,proxy,fixed=True,native=False)
            record['measured_source_geometry']=dict(frame='source_root_body',lower_m=lower.tolist(),upper_m=upper.tolist(),source='actual_source_PegsArena_native_geometry',original_world_position=data.xpos[bid].tolist(),original_world_quaternion=data.xquat[bid].tolist())
        (a.output/'candidate-records.json').write_text(canonical(dict(assets=records,source_task='robosuite/NutAssembly',production_enabled=False))+'\n')
        print(json.dumps(dict(output=str(a.output/'candidate-records.json'),assets=list(records),qualified=False,production_enabled=False)))
    finally:env.close()


if __name__=='__main__':main()
