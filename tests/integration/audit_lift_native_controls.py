"""Private actual-model bindings and physics fault controls; no qualification."""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    for name in ('bundle','witness','profile','output'): parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    import mujoco
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem, native_physical_geoms
    from task_proposer.artifacts import file_ref, read_ref
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from task_generator.importers.native_check import FIELDS
    from task_generator.physics import measure_native,judge_native

    source=read_ref(file_ref(args.witness));binding=source['binding'];build=file_ref(args.bundle/'build-manifest.json');manifest=read_ref(build)
    require(binding['schema_version']=='private_lift_binding_v4' and binding['build_manifest']==build and binding['config']==manifest['config'],'actual v4 build/witness binding required')
    require(source['status']=='pass','control source must be a complete observed positive witness')
    register_native_problem();package=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper=importlib.import_module(package+'.envs').OffScreenRenderEnv(bddl_file_name=str(args.bundle/'task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(source['seed']);wrapper.reset();env=wrapper.env
        model=env.sim.model._model;data=env.sim.data._data
        require(env._tg['config']==read_ref(manifest['config']),'actual native config differs')
        fields={field:np.asarray(getattr(model,field)).tolist() for field in FIELDS}
        model_hash=hashlib.sha256(canonical(fields).encode()).hexdigest()
        require(model_hash==binding['native_binding']['model_fields_sha256'],'actual native model differs from observed witness')
        require(hashlib.sha256(canonical(data.qpos.tolist()).encode()).hexdigest()==binding['native_binding']['initial_qpos_sha256'],'actual seeded reset differs from observed witness')
        task=env._tg['config']['definition'];conditions=task['goal']['conditions']
        require(task['family']=='F01' and len(conditions)==1,'single-object F01 controls only')
        subject=conditions[0]['subject'];obj=env.get_object(subject)
        body=int(env.sim.model.body_name2id(obj.root_body))
        contract_path=Path(binding['contract_helper']['path']);read_ref(binding['contract_helper'],json_value=False)
        spec=importlib.util.spec_from_file_location('bound_lift_contract',contract_path);contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
        robot=env.robots[0];robot_root=int(env.sim.model.body_name2id(robot.robot_model.root_body))
        expected=contract.capture_binding(args.bundle,args.profile,Path(binding['helper']['path']),env,model,data,body,robot,source['seed'])
        profile=contract.derive_native_profile(model,data,body,robot_root,read_ref(file_ref(args.profile)))
        contract.verify_reset_rgb(source['reset_rgb'])
        contract.validate_dynamic_witness(source,expected_binding=expected,applied_profile=profile,allowed_producers=[binding['helper']])
        robot_bodies={robot_root}
        while True:
            expanded=robot_bodies|{i for i in range(1,model.nbody) if int(model.body_parentid[i]) in robot_bodies}
            if expanded==robot_bodies:break
            robot_bodies=expanded
        robot_geoms=[g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in robot_bodies]
        actual=next(b for b in manifest['binding_map'] if b['entity']==subject);require(len(actual['joints'])==1,'one target joint required')
        joint=int(model.joint(actual['joints'][0]).id);qpos=list(range(int(model.jnt_qposadr[joint]),int(model.jnt_qposadr[joint])+7));dofs=list(range(int(model.jnt_dofadr[joint]),int(model.jnt_dofadr[joint])+6))
        require(int(model.jnt_type[joint])==0 and int(model.jnt_bodyid[joint])==body and int(model.body_parentid[body])==0,'target pose requires actual world-root free joint')
        geoms=sorted(native_physical_geoms(model,body));root_rotation=data.xmat[body].reshape(3,3)
        geometry=[]
        for geom in geoms:
            require(int(model.geom_type[geom])==6,'F01 source cube needs actual box collision geometry')
            rotation=root_rotation.T@data.geom_xmat[geom].reshape(3,3);center=root_rotation.T@(data.geom_xpos[geom]-data.xpos[body]);half=model.geom_size[geom,:3]
            corners=[(center+rotation@(half*np.asarray([x,y,z]))).tolist() for x in (-1,1) for y in (-1,1) for z in (-1,1)]
            geometry.append(dict(geom_id=geom,name=model.geom(geom).name,type='box',center_local_m=center.tolist(),rotation_local=rotation.tolist(),half_size_m=half.tolist(),corners_local_m=corners))
        table=[g for g in range(model.ngeom) if model.geom(g).name=='table_collision']
        require(len(table)==1 and int(model.geom_type[table[0]])==6,'actual named source table box required')
        support=table[0];basis=data.geom_xmat[support].reshape(3,3);normal=basis[:,2];center=data.geom_xpos[support];half=model.geom_size[support,:3];point=center+normal*half[2]
        require(np.allclose(normal,[0,0,1],atol=1e-12,rtol=0),'only actual horizontal table source supported')
        require(any(r==dict(kind='on',subject=subject,target='workspace.table') for r in task['scene']['relations']),'source table relation required')
        def measured():
            measurements=measure_native(model,data,[body]);checks=judge_native(measurements,profile)
            return dict(measurements=measurements,checks=checks)
        baseline=measured();require(all(c['status']=='pass' for c in baseline['checks']),'positive actual physics baseline failed')
        original=dict(qpos=data.qpos.copy(),qvel=data.qvel.copy(),mass=model.body_mass.copy(),inertia=model.body_inertia.copy(),contype=model.geom_contype.copy(),conaffinity=model.geom_conaffinity.copy())
        controls=[]
        def restore():
            data.qpos[:]=original['qpos'];data.qvel[:]=original['qvel'];model.body_mass[:]=original['mass'];model.body_inertia[:]=original['inertia'];model.geom_contype[:]=original['contype'];model.geom_conaffinity[:]=original['conaffinity'];mujoco.mj_forward(model,data)
        def save(name,cid,injection):
            result=measured();status=next(c['status'] for c in result['checks'] if c['check_id']==cid)
            controls.append(dict(name=name,check_id=cid,expected_status='fail',observed_status=status,injection=injection,**result));require(status=='fail','actual native fault escaped: '+name)
            restore()
        data.qvel[dofs[0]]=float('nan');save('nonfinite_target_velocity','native_state_finite',dict(field='data.qvel',index=dofs[0],value='NaN',solver_advanced=False))
        group=np.flatnonzero(model.body_weldid==model.body_weldid[body]);model.body_mass[group]=0;model.body_inertia[group]=0
        save('zero_dynamic_group_mass','mass_inertia_valid',dict(weld_body_ids=group.tolist(),body_mass=0,body_inertia=0,solver_advanced=False))
        bounded=next(j for j in range(model.njnt) if model.jnt_limited[j] and model.jnt_type[j] in (2,3));address=int(model.jnt_qposadr[bounded]);value=float(model.jnt_range[bounded,1]+.1);data.qpos[address]=value
        save('out_of_source_joint_limit','joint_limits',dict(joint_name=model.joint(bounded).name,qpos_index=address,value=value,solver_advanced=False))
        model.geom_contype[geoms]=0;model.geom_conaffinity[geoms]=0
        save('missing_target_collision','collision_geometry',dict(geom_ids=geoms,contype=0,conaffinity=0,solver_advanced=False))
        data.qpos[qpos[2]]=float(point[2]);mujoco.mj_forward(model,data)
        save('target_intersects_source_table','penetration',dict(qpos_index=qpos[2],value=float(point[2]),source_table_geom=support,forward_only=True))
        outside=float(profile['workspace_bounds_m'][1][0]+1);data.qpos[qpos[0]]=outside;mujoco.mj_forward(model,data)
        save('target_outside_workspace','target_workspace',dict(qpos_index=qpos[0],value=outside,forward_only=True))
        require(np.array_equal(data.qpos,original['qpos']) and np.array_equal(data.qvel,original['qvel']),'fault controls changed final native reset')
        result=dict(schema_version='lift_native_binding_v1',qualified=False,profile_enabled=False,config=manifest['config'],build_manifest=build,exported_model=file_ref(args.bundle/'native-model/model.xml'),source_witness=file_ref(args.witness),producer=file_ref(Path(__file__)),execution=binding['execution'],model_fields_sha256=model_hash,model_fields=fields,robot=dict(root_body_id=robot_root,body_ids=sorted(robot_bodies),geom_ids=robot_geoms),native_binding_arrays=dict(body_parentid=model.body_parentid.tolist(),geom_bodyid=model.geom_bodyid.tolist(),jnt_bodyid=model.jnt_bodyid.tolist(),jnt_qposadr=model.jnt_qposadr.tolist(),jnt_dofadr=model.jnt_dofadr.tolist()),target=dict(subject=subject,body_id=body,joint_id=joint,joint_name=model.joint(joint).name,joint_type='free',parent_body_id=int(model.body_parentid[body]),qpos_indices=qpos,qvel_indices=dofs,collision_geometry=geometry),support=dict(relation=dict(kind='on',subject=subject,target='workspace.table'),geom_ids=table,geom_names=[model.geom(support).name],geom_type='box',point_m=point.tolist(),normal=normal.tolist(),center_m=center.tolist(),rotation=basis.tolist(),half_size_m=half.tolist()),baseline=baseline,physics_fault_controls=controls,scope='actual_source_model_bindings_and_explicit_private_fault_copies_not_qualification')
    finally: wrapper.close()
    args.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with os.fdopen(os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(result,stream,allow_nan=False)
    print(json.dumps(dict(status='pass',physics_bad_controls=len(controls),model_fields_sha256=model_hash,qualified=False)))


if __name__=='__main__':main()
