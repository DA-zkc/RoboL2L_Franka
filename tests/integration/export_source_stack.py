"""Export original realized Stack cubeA/cubeB from one coordinated CPU scene."""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--source-root',type=Path,action='append',required=True)
    p.add_argument('--source-ref',action='append',required=True)
    p.add_argument('--unit-source-ref',required=True)
    p.add_argument('--seed',type=int,default=1001)
    a=p.parse_args()
    import numpy as np
    import robosuite
    from task_proposer.identity import canonical
    from task_generator.geometry import body_collision_bounds,transform_bounds
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset
    if a.output.exists():raise ValueError('source Stack output already exists')
    np.random.seed(a.seed)
    env=robosuite.make('Stack',robots='Panda',has_renderer=False,has_offscreen_renderer=False,use_camera_obs=False)
    records={}
    try:
        env.reset();model=env.sim.model._model;data=env.sim.data._data
        for attribute in ('cubeA','cubeB'):
            obj=getattr(env,attribute);bid=int(env.sim.model.body_name2id(obj.root_body))
            bounds=body_collision_bounds(model,data,bid);rotation=np.asarray(data.xmat[bid]).reshape(3,3);origin=np.asarray(data.xpos[bid])
            lower=np.full(3,np.inf);upper=np.full(3,-np.inf)
            for gid in bounds['geom_ids']:
                aabb=np.asarray(model.geom_aabb[gid]);r=rotation.T@np.asarray(data.geom_xmat[gid]).reshape(3,3);t=rotation.T@(np.asarray(data.geom_xpos[gid])-origin)
                lo,hi=transform_bounds(aabb[:3].tolist(),aabb[3:].tolist(),r.tolist(),t.tolist())
                lower=np.minimum(lower,lo);upper=np.maximum(upper,hi)
            measured=dict(frame='source_object_root_body',lower_m=lower.tolist(),upper_m=upper.tolist(),size_m=(upper-lower).tolist(),body_mass_kg=float(model.body_mass[bid]),body_inertia_kg_m2=model.body_inertia[bid].tolist(),collision_geoms=[dict(name=env.sim.model.geom_id2name(g),type=int(model.geom_type[g]),size=model.geom_size[g].tolist()) for g in bounds['geom_ids']],source='actual_original_Stack_MjModel_MjData',scope='compiled_collision_bounds_not_grasp_or_cavity_proof')
            manifest=export_procedural_asset(obj,a.output/attribute,source_refs=a.source_ref,unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=model)
            digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest();letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12])
            category='tg_stack_cube_'+attribute[-1].lower()+'_'+letters
            cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms']);probe=cls(name='native_probe');verify_native_asset(probe,manifest)
            records['manifest:robosuite/Stack/'+attribute]=dict(manifest,asset_ref='asset:robosuite/Stack/'+attribute+'@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),native_kind='object',collision_geometry=bool(manifest['native_binding']['geoms']),runtime_compatible=True,runtime_compatibility_evidence='Original Stack environment constructed and realized source cube exported/reloaded; generated stack goal, native source fidelity and calibration pending.',measured_source_geometry=measured)
        (a.output/'candidate-records.json').write_text(canonical(dict(assets=records,source_task='robosuite/Stack',production_enabled=False))+'\n')
        print(json.dumps(dict(output=str(a.output/'candidate-records.json'),source_objects=list(records),production_enabled=False,qualified=False)))
    finally:env.close()


if __name__=='__main__':main()
