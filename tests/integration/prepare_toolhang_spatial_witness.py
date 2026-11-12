"""Prepare ACTUAL native poses accepted by the pinned source spatial checker.

This helper compiles a native object model and therefore requires the resource
coordinator's explicit window. It does not establish source dynamics/stability,
manipulation reachability, hanging load support or production qualification.
Historical newline-normalized source cache is preserved and explicitly traced.
"""
import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    for name in ('source-dir','parent-scene-xml','source-byte-audit','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--support-top-m',type=float,required=True)
    parser.add_argument('--max-pair-penetration-m',type=float,default=.001)
    a=parser.parse_args()
    import numpy as np
    import mujoco
    from task_proposer.contracts import require
    from task_generator.geometry import body_collision_bounds
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    from runtime_plugins.tg_generated_env.source_factories import compile_source_toolhang,validate_toolhang_poses
    require(not a.output.exists(),'source spatial witness output exists')
    require(np.isfinite(a.support_top_m) and np.isfinite(a.max_pair_penetration_m) and a.max_pair_penetration_m>=0,'invalid spatial fixture parameters')
    audit=json.loads(a.source_byte_audit.read_text())
    require(len(audit['files'])==7 and all(row['ast_identical'] and row['remove_one_newline_matches'] for row in audit['files']),'historical source byte adaptation audit missing')
    for row in audit['files']:
        require(hashlib.sha256((a.source_dir/row['file']).read_bytes()).hexdigest()==row['cache_sha256'],'historical source bytes differ from audited cache')
    env=compile_source_toolhang(a.source_dir,a.parent_scene_xml)
    model=env.sim.model._model;data=env.sim.data._data
    objects={'stand':env.stand,'frame':env.frame,'tool':env.tool}
    bids={name:int(model.body(obj.root_body).id) for name,obj in objects.items()}
    bounds={name:body_collision_bounds(model,data,bid) for name,bid in bids.items()}
    relative_bottom={name:float(box['lower_m'][2]-data.xpos[bids[name],2]) for name,box in bounds.items()}
    mount=int(model.site('frame_mount_site').id)
    frame_mount_xy=np.asarray(data.site_xpos[mount,:2])-np.asarray(data.xpos[bids['frame'],:2])
    walls=[int(model.geom('stand_wall'+str(i)).id) for i in range(4)]
    opening_xy=np.mean([data.geom_xpos[g,:2] for g in walls],axis=0)-np.asarray(data.xpos[bids['stand'],:2])
    base=int(model.geom('stand_base').id)
    require(int(model.geom_type[base])==6,'original stand base must be actual box')
    base_top_relative=float(data.geom_xpos[base,2]+model.geom_size[base,2]-data.xpos[bids['stand'],2])
    stand=[.10,0.,a.support_top_m-relative_bottom['stand']]
    tool=[-.15,-.25,a.support_top_m-relative_bottom['tool']]
    frame_xy=np.asarray(stand[:2])+opening_xy-frame_mount_xy
    frame_z=stand[2]+base_top_relative-relative_bottom['frame']
    poses={name:dict(position_m=position,quaternion_wxyz=[1.,0.,0.,0.]) for name,position in [('stand',stand),('frame',[float(frame_xy[0]),float(frame_xy[1]),frame_z]),('tool',tool)]}
    def install(values):
        validate_toolhang_poses(values)
        for name,obj in objects.items():
            require(len(obj.joints)==1,'source free-joint ambiguity')
            jid=int(model.joint(obj.joints[0]).id);require(int(model.jnt_type[jid])==0,'source rigid free joint required')
            address=int(model.jnt_qposadr[jid]);data.qpos[address:address+7]=values[name]['position_m']+values[name]['quaternion_wxyz']
        data.qvel[:]=0.;mujoco.mj_forward(model,data)
    sgeom=set(native_physical_geoms(model,bids['stand']));fgeom=set(native_physical_geoms(model,bids['frame']))
    trials=[];accepted=False
    for offset in (0.,1e-6,-1e-6):
        poses['frame']['position_m'][2]=frame_z+offset;install(poses)
        penetration=max([max(0.,-float(c.dist)) for c in data.contact[:data.ncon] if (int(c.geom1) in sgeom and int(c.geom2) in fgeom) or (int(c.geom2) in sgeom and int(c.geom1) in fgeom)]+[0.])
        assembled=bool(env._check_frame_assembled());trials.append(dict(frame_vertical_offset_m=offset,source_checker=assembled,pair_penetration_m=penetration))
        if assembled and penetration<=a.max_pair_penetration_m:accepted=True;break
    a.output.mkdir(parents=True)
    actual={name:dict(position_m=data.xpos[bid].tolist(),quaternion_wxyz=data.xquat[bid].tolist()) for name,bid in bids.items()}
    report=dict(status='source_spatial_checker_accepted' if accepted else 'unknown_source_preassembly_witness',scope='actual_native_source_spatial_checker_only_for_explicit_fixed_root_variant',source_checker='_check_frame_assembled',source_checker_result=bool(env._check_frame_assembled()),source_poses=actual,source_byte_adaptation_audit=dict(path=str(a.source_byte_audit.resolve()),sha256=hashlib.sha256(a.source_byte_audit.read_bytes()).hexdigest()),support_top_m=a.support_top_m,max_pair_penetration_m=a.max_pair_penetration_m,trials=trials,original_source_environment_run=False,source_dynamic_stability_proven=False,hanging_load_support_proven=False,qualified=False,production_enabled=False)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    if accepted:(a.output/'native-poses.json').write_text(json.dumps(validate_toolhang_poses(actual),indent=2)+'\n')
    print(json.dumps(report))
    require(accepted,'no original-checker-accepted physical spatial witness found; keep unknown')


if __name__=='__main__':main()
