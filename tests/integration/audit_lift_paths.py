"""Private finite continuous kinematic candidates; never full task qualification."""
import argparse,hashlib,importlib,importlib.util,json,os
from pathlib import Path


def evaluation_profile(caps,chosen):
    """A new replay may tighten the frozen caps, never relax them implicitly."""
    import copy,math
    from task_proposer.contracts import require
    fields={'profile_ref','max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m','workspace_bounds_m','allowed_contact_depth_m'}
    require(set(chosen)==fields and chosen['profile_ref']==caps['profile_ref'],'explicit bound physical evaluation profile required')
    for key in ('max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m'):
        value=chosen[key];require(type(value) in (int,float) and math.isfinite(value) and 0<=value<=caps[key],'evaluation threshold exceeds native cap')
    bounds=chosen['workspace_bounds_m']
    require(isinstance(bounds,list) and len(bounds)==2 and all(isinstance(v,list) and len(v)==3 for v in bounds),'explicit evaluation workspace required')
    require(all(type(lo) in (int,float) and type(hi) in (int,float) and math.isfinite(lo) and math.isfinite(hi) and a<=lo<=hi<=b for lo,hi,a,b in zip(*bounds,*caps['workspace_bounds_m'])),'evaluation workspace exceeds native cap')
    pairs=chosen['allowed_contact_depth_m'];require(isinstance(pairs,dict),'explicit evaluation contact map required')
    for key,value in pairs.items():
        ids=key.split(':');require(len(ids)==2 and all(v.isdigit() and str(int(v))==v for v in ids) and int(ids[0])<int(ids[1]),'invalid evaluation geom pair')
        require(type(value) in (int,float) and math.isfinite(value) and value>=0,'invalid evaluation contact threshold')
    for key in set(pairs)|set(caps['allowed_contact_depth_m']):
        require(pairs.get(key,chosen['max_penetration_m'])<=caps['allowed_contact_depth_m'].get(key,caps['max_penetration_m']),'evaluation pair threshold exceeds native cap')
    return copy.deepcopy(chosen)


def main():
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--witness',type=Path,required=True);p.add_argument('--profile',type=Path,required=True);p.add_argument('--evaluation-profile',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    # Explicit adjacent dependency, independent of cwd/tests package discovery.
    shared=Path(__file__).resolve().with_name('audit_lift_oracle.py')
    spec=importlib.util.spec_from_file_location('private_lift_oracle_contract',shared)
    contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from task_generator.kinematics import check_local_sweep,check_attached_sweep,find_pose_witness
    from task_proposer.contracts import require,parse_json
    from task_proposer.artifacts import file_ref,read_ref
    import mujoco
    import numpy as np
    witness_ref=file_ref(a.witness);evidence=read_ref(witness_ref)
    require(evidence.get('schema_version')=='private_lift_dynamic_witness_v4','fresh v4 evidence required; old measurements cannot promote')
    profile_ref=file_ref(a.profile);trusted_profile=read_ref(profile_ref);register_native_problem();module=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper=importlib.import_module(module+'.envs').OffScreenRenderEnv(bddl_file_name=str(a.bundle/'task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(evidence['seed']);wrapper.reset();env=wrapper.env
        require(env._tg['calibration_only'] and env._tg['config']['definition']['family']=='F01','only F01 calibration replay supported')
        model=env.sim.model._model;robot=env.robots[0];site=int(robot.eef_site_id)
        subject=contract.calibration_subject(env._tg['config']);obj=env.get_object(subject)
        body=env.sim.model.body_name2id(obj.root_body)
        expected=contract.capture_binding(a.bundle,a.profile,Path(__file__),env,model,env.sim.data._data,body,robot,evidence['seed'])
        require(expected['profile']==profile_ref,'trusted profile changed before native capture')
        profile=contract.derive_native_profile(model,env.sim.data._data,body,env.sim.model.body_name2id(robot.robot_model.root_body),trusted_profile)
        producers=[file_ref(shared),file_ref(shared.with_name('audit_lift_oracle_vertical.py'))]
        contract.verify_reset_rgb(evidence['reset_rgb'])
        phases=contract.validate_dynamic_witness(evidence,expected_binding=expected,applied_profile=profile,allowed_producers=producers)
        evaluation_ref=None
        if a.evaluation_profile is not None:
            evaluation_ref=file_ref(a.evaluation_profile)
            profile=evaluation_profile(profile,read_ref(evaluation_ref))
        lookup=lambda name:int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,name))
        arm=[lookup(f'robot0_joint{i}') for i in range(1,8)];hand=[lookup(name) for name in robot.gripper.joints]
        require(all(j>=0 for j in arm+hand),'native robot joint binding missing')
        robot_joints=arm+hand;qids=[int(model.jnt_qposadr[j]) for j in robot_joints]
        parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=float(np.deg2rad(5)),damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=profile['max_penetration_m'],allowed_contact_depth_m=profile['allowed_contact_depth_m'],sweep_translation_step_m=.005,sweep_rotation_step_rad=float(np.deg2rad(2)),sweep_joint_step=float(np.deg2rad(2)))
        def state(row):
            data=mujoco.MjData(model);q=np.asarray(row['qpos']);require(q.shape==data.qpos.shape and np.isfinite(q).all(),'invalid native trajectory state')
            data.qpos[:]=q;mujoco.mj_forward(model,data);return data
        # One clone persists through ALL segments. Only robot coordinates move;
        # recorded object motion is deliberately not spliced between segments.
        candidate=state(phases['settle_open'][-1])
        paths=contract.check_continuous_approach(model,candidate,site,robot_joints,qids,phases['approach']+phases['descend'],parameters,sweep=check_local_sweep,forward=mujoco.mj_forward)
        # Closure/contact is a separate measured dynamic witness. No continuity
        # through closing is claimed for the preceding robot-only candidate.
        closed=phases['close'][-1];held=phases['grasp_hold'][-1]
        data=state(closed);target=data.qpos.copy();arm_qids=[int(model.jnt_qposadr[j]) for j in arm];target[arm_qids]=np.asarray(held['qpos'])[arm_qids]
        binding=next(b for b in env._tg['binding_map'] if b['entity']==subject)
        pad_names=expected['native_binding']['pad_names'];pad_ids=[[env.sim.model.geom_name2id(name) for name in group] for group in pad_names]
        attached=check_attached_sweep(model,data,site,arm,target,object_joint_id=lookup(binding['joints'][0]),pad_geom_groups=pad_ids,object_geom_ids=expected['native_binding']['object_geom_ids'],gripper_root_body_id=int(env.sim.model.body_name2id(robot.gripper.root_body)),parameters=parameters)
        key_poses=[]
        for role,phase in [('pregrasp','approach'),('grasp','descend'),('lift','grasp_hold')]:
            row=phases[phase][-1];copy=state(row)
            outcome=find_pose_witness(model,copy,site,robot_joints,row['eef'],parameters=parameters,seed=evidence['seed'],target_rotation=evidence['metadata']['target_rotation'])
            key_poses.append(dict(role=role,phase=phase,target_position_m=row['eef'],target_rotation=evidence['metadata']['target_rotation'],source_qpos_sha256=hashlib.sha256(json.dumps(row['qpos'],separators=(',',':')).encode()).hexdigest(),result=outcome))
        passed=evidence['status']=='pass' and bool(paths) and all(x['result']['status']=='pass' for x in paths) and attached['status']=='pass' and all(x['result']['status']=='pass' for x in key_poses)
        read_ref(witness_ref);contract.verify_binding_files(expected);contract.verify_binding_files(evidence['binding'])
        if evaluation_ref is not None:read_ref(evaluation_ref)
        result=dict(schema_version='private_lift_path_witness_v4',status='pass' if passed else 'unknown',seed=evidence['seed'],scope='private_finite_kinematic_candidates_not_complete_solvability_proof',qualified=False,profile_enabled=False,binding=expected,dynamic_evidence=witness_ref,evaluation_profile=evaluation_ref,evaluated_physics_profile=profile,search_parameters=parameters,key_poses=key_poses,key_pose_scope='independent_collision_checked_pose_existence_from_measured_configurations_not_reset_to_pose_plan',approach_scope='single_continuous_robot_only_kinematic_candidate_fixed_nonrobot_coordinates_not_dynamic_replay',closure_scope='separate_recorded_dynamic_closure_contact_witness_no_path_connection_claim',attached_scope='alternative_finite_rigid_attachment_path_not_recorded_dynamic_lift_replay',approach=paths,attached_lift=attached)
    finally:wrapper.close()
    a.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with os.fdopen(os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as out:json.dump(result,out,allow_nan=False)
    print(json.dumps(dict(status=result['status'],seed=result['seed'],approach_segments=len(paths),approach_unknown=sum(x['result']['status']!='pass' for x in paths),attached_status=attached['status'])))

if __name__=='__main__':main()
