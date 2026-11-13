"""Export exact source ToolHang objects on the installed native SDK.

No newer environment class is loaded into an older SDK. Optional fixed support
requires explicit native poses accepted by the pinned spatial checker. This is
an adapted candidate, not a stable physical witness or qualified source task.
"""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--source-root',type=Path,action='append',required=True);p.add_argument('--source-ref',action='append',required=True);p.add_argument('--unit-source-ref',required=True)
    p.add_argument('--source-dir',type=Path,required=True);p.add_argument('--parent-scene-xml',type=Path,required=True)
    p.add_argument('--runtime-ref',required=True);p.add_argument('--preassembled-poses',type=Path);p.add_argument('--fixed-support',action='store_true');a=p.parse_args()
    import numpy as np
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset
    from runtime_plugins.tg_generated_env.source_factories import compile_source_toolhang,export_toolhang_source_closure
    require(not a.output.exists(),'source ToolHang output exists')
    require(not a.fixed_support or a.preassembled_poses is not None,'fixed support requires explicit preassembled native body poses')
    source_poses=json.loads(a.preassembled_poses.read_text()) if a.preassembled_poses else None
    env=compile_source_toolhang(a.source_dir,a.parent_scene_xml,poses=source_poses)
    try:
        assembled=bool(env._check_frame_assembled()) if source_poses is not None else None
        require(not a.fixed_support or assembled,'source frame is not actually assembled in supplied native poses')
        closure=export_toolhang_source_closure(a.source_dir,a.output/'source-closure')
        model=env.sim.model._model;data=env.sim.data._data;records={};poses={}
        for label,obj in (('tool',env.tool),('frame',env.frame),('stand',env.stand)):
            fixed=a.fixed_support and label!='tool';manifest=export_procedural_asset(obj,a.output/label,source_refs=a.source_ref+[a.runtime_ref],unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=model,fixed_base=fixed)
            digest=hashlib.sha256(Path(manifest['exported_xml']).read_bytes()).hexdigest();letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12]);category='tg_toolhang_'+label+'_'+letters
            cls=register_procedural_asset(category,manifest['exported_xml'],physical_geoms=manifest['native_binding']['geoms']);verify_native_asset(cls(name='native_probe'),manifest)
            bid=int(env.sim.model.body_name2id(obj.root_body));r=np.asarray(data.xmat[bid]).reshape(3,3);o=np.asarray(data.xpos[bid]);poses[label]=dict(position_m=o.tolist(),quaternion_wxyz=data.xquat[bid].tolist())
            sites={name.replace(obj.naming_prefix,'{entity}_',1):(r.T@(np.asarray(data.site_xpos[env.sim.model.site_name2id(name)])-o)).tolist() for name in obj.sites}
            geoms={name.replace(obj.naming_prefix,'{entity}_',1):dict(type=int(model.geom_type[env.sim.model.geom_name2id(name)]),size=model.geom_size[env.sim.model.geom_name2id(name)].tolist(),position_m=(r.T@(np.asarray(data.geom_xpos[env.sim.model.geom_name2id(name)])-o)).tolist(),rotation=(r.T@np.asarray(data.geom_xmat[env.sim.model.geom_name2id(name)]).reshape(3,3)).tolist()) for name in obj.contact_geoms}
            records['manifest:robosuite/ToolHang/'+label]=dict(manifest,asset_ref='asset:robosuite/ToolHang/'+label+'@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=manifest['exported_xml'],sha256=digest),native_kind='fixture' if fixed else 'object',collision_geometry=bool(manifest['native_binding']['geoms']),runtime_compatible=True,runtime_compatibility_evidence='Pinned original factories and arguments constructed on installed SDK, compiled in actual parent context and serialized objects reloaded. Not a complete newer ToolHang environment. Physical source fidelity and family calibration pending.',measured_source_sites=sites,measured_source_geoms=geoms,source_native_pose=poses[label],source_definition_closure=closure)
        # Source tool-hole wall loop and original hook collider are named by
        # the ORIGINAL ToolHang checker. Measure their actual native frame.
        wall_names=['tool_hole1_hc_'+str(i) for i in range(env.tool_args['ngeoms'])]
        gids=[env.sim.model.geom_name2id(name) for name in wall_names]
        tid=env.sim.model.body_name2id(env.tool.root_body);tr=np.asarray(data.xmat[tid]).reshape(3,3);to=np.asarray(data.xpos[tid])
        centers=np.asarray([tr.T@(np.asarray(data.geom_xpos[g])-to) for g in gids]);center=centers.mean(axis=0)
        covariance=(centers-center).T@(centers-center);_,vectors=np.linalg.eigh(covariance);normal=vectors[:,0]
        if normal[2]<0:normal=-normal
        seed=np.eye(3)[int(np.argmin(abs(normal)))];u=seed-normal*np.dot(seed,normal);u=u/np.linalg.norm(u);v=np.cross(normal,u);basis=np.column_stack((u,v,normal))
        distances=[];thickness=[]
        for g in gids:
            if int(model.geom_type[g])!=6:raise ValueError('source hanging hole requires an additional non-box aperture adapter')
            c=basis.T@(tr.T@(np.asarray(data.geom_xpos[g])-to)-center);r=basis.T@tr.T@np.asarray(data.geom_xmat[g]).reshape(3,3);size=np.asarray(model.geom_size[g]);axial=int(np.argmax(abs(r[2])));radial=[i for i in range(3) if i!=axial];rr=r[:2,radial]
            closest=c[:2]+rr@np.clip(rr.T@(-c[:2]),-size[radial],size[radial]);distances.append(float(np.linalg.norm(closest)));thickness.append(float(size[axial]))
        records['manifest:robosuite/ToolHang/tool']['measured_source_bore']=dict(aperture_role='subject',aperture_shape='circular',aperture_center_m=center.tolist(),aperture_rotation=basis.tolist(),aperture_radius_m=min(distances),aperture_half_thickness_m=max(thickness),wall_geoms=[name.replace(env.tool.naming_prefix,'{entity}_',1) for name in wall_names],source='actual_original_hole_wall_box_faces_not_whole_asset_AABB')
        hook=env.sim.model.geom_name2id('frame_horizontal_frame');records['manifest:robosuite/ToolHang/frame']['measured_source_shaft']=dict(shaft_geom='{entity}_horizontal_frame',shaft_axis=int(np.argmax(model.geom_size[hook])),geom_type=int(model.geom_type[hook]),geom_size_m=model.geom_size[hook].tolist(),source='actual_original_ToolHang_hook_collider')
        proof=a.output/'source-construction-evidence.json';proof.write_text(canonical(dict(status='source_frame_assembled_spatial_only' if a.fixed_support else 'source_objects_compiled',source_refs=a.source_ref+[a.runtime_ref],source_poses_sha256=hashlib.sha256(a.preassembled_poses.read_bytes()).hexdigest() if a.preassembled_poses else None,source_parent_xml=dict(path=str(a.parent_scene_xml.resolve()),sha256=hashlib.sha256(a.parent_scene_xml.read_bytes()).hexdigest()),source_checker='_check_frame_assembled' if assembled is not None else None,source_checker_result=assembled,source_poses=poses,adapter_scope='fixed support extraction, physical stability pending' if a.fixed_support else 'unaltered free source objects; no source environment/whole-task claim',source_stand_args=env.stand_args,source_frame_args=env.frame_args,source_tool_args=env.tool_args,qualified=False))+'\n')
        evidence=dict(path=str(proof.resolve()),sha256=hashlib.sha256(proof.read_bytes()).hexdigest())
        if a.fixed_support:
            for record in records.values():record['preassembled_evidence']=evidence
        (a.output/'candidate-records.json').write_text(canonical(dict(assets=records,source_construction_evidence=evidence,production_enabled=False))+'\n');print(json.dumps(dict(output=str(a.output/'candidate-records.json'),qualified=False,production_enabled=False)))
    finally:
        del env


if __name__=='__main__':main()
