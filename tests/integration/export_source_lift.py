"""Export the realized original robosuite Lift cube in a coordinated CPU scene.

This is calibration evidence preparation, never a proposal/model-response writer.
"""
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
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset
    np.random.seed(a.seed)
    env=robosuite.make('Lift',robots='Panda',has_renderer=False,has_offscreen_renderer=False,use_camera_obs=False)
    try:
        env.reset();obj=env.cube
        from task_generator.geometry import body_collision_bounds,transform_bounds
        raw=env.sim.model._model;data=env.sim.data._data
        bid=int(env.sim.model.body_name2id(obj.root_body))
        bounds=body_collision_bounds(raw,data,bid)
        root_rotation=np.asarray(data.xmat[bid]).reshape(3,3);root_position=np.asarray(data.xpos[bid])
        lower=np.full(3,np.inf);upper=np.full(3,-np.inf)
        measured_geoms=[]
        for gid in bounds['geom_ids']:
            aabb=np.asarray(raw.geom_aabb[gid]);rotation=root_rotation.T@np.asarray(data.geom_xmat[gid]).reshape(3,3)
            translation=root_rotation.T@(np.asarray(data.geom_xpos[gid])-root_position)
            lo,hi=transform_bounds(aabb[:3].tolist(),aabb[3:].tolist(),rotation.tolist(),translation.tolist())
            lower=np.minimum(lower,lo);upper=np.maximum(upper,hi)
            measured_geoms.append(dict(name=env.sim.model.geom_id2name(gid),geom_type=int(raw.geom_type[gid]),size=np.asarray(raw.geom_size[gid]).tolist(),aabb_local=aabb.tolist(),collision_contype=int(raw.geom_contype[gid]),collision_conaffinity=int(raw.geom_conaffinity[gid])))
        measured_geometry=dict(frame='source_object_root_body',lower_m=lower.tolist(),upper_m=upper.tolist(),size_m=(upper-lower).tolist(),body_mass_kg=float(raw.body_mass[bid]),body_inertia_kg_m2=np.asarray(raw.body_inertia[bid]).tolist(),body_inertial_position_m=np.asarray(raw.body_ipos[bid]).tolist(),body_inertial_quaternion_wxyz=np.asarray(raw.body_iquat[bid]).tolist(),collision_geoms=measured_geoms,world_bounds=bounds,source='actual_original_Lift_native_MjModel_MjData',scope='compiled_collision_bounds_and_inertia_not_grasp_or_cavity_proof')
        manifest=export_procedural_asset(obj,a.output,source_refs=a.source_ref,unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=raw)
        digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest()
        # Official register_object splits capitals/digits; use an all-letter hash.
        letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12])
        category='tg_lift_cube_'+letters
        cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms'])
        reloaded=cls(name='native_probe');verify_native_asset(reloaded,manifest)
        from task_proposer.identity import canonical
        record=dict(manifest,asset_ref='asset:robosuite/Lift-realized-cube@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),collision_geometry=bool(reloaded.contact_geoms),runtime_compatible=True,runtime_compatibility_evidence='Original robosuite Lift scene constructed; realized cube exported and native object factory reloaded. Generated scene/family checks pending.',source_seed=a.seed,measured_source_geometry=measured_geometry)
        (a.output/'candidate-record.json').write_text(canonical(record)+'\n')
        print(json.dumps(dict(output=str(a.output/'candidate-record.json'),category=category,production_enabled=False)))
    finally:env.close()


if __name__=='__main__':main()
