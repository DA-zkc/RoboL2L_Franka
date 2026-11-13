"""Explicit private native faults. These records are NEVER normal entry seeds."""
import argparse,hashlib,importlib.util,json,math,os
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    for key in ('entry','dynamic','evaluation-profile','output'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    import mujoco
    import numpy as np
    from task_proposer.artifacts import read_ref,file_ref
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from task_generator.physics import measure_native,judge_native
    from task_generator.geometry import body_collision_bounds
    from task_generator.importers.native_check import FIELDS
    from runtime_plugins.tg_generated_env import register_suites
    from cap_harness.libero.adapter import LiberoAdapter
    require(not a.output.exists(),'fault output exists; preserve historical controls')
    a.output.mkdir(parents=True,mode=0o700)
    base_ref=file_ref(a.entry);base=read_ref(base_ref);dynamic_ref=file_ref(a.dynamic);dynamic=read_ref(dynamic_ref);evaluation_ref=file_ref(a.evaluation_profile);evaluation=read_ref(evaluation_ref)
    require(base['schema_version']=='private_player_entry_hold_v2' and base['binding']['config']==dynamic['binding']['config'] and base['seed']==dynamic['seed'],'matching actual v2 entry/dynamic required')
    contract_ref=base['contract_helper'];read_ref(contract_ref,json_value=False)
    spec=importlib.util.spec_from_file_location('fault_native_lift_contract',contract_ref['path']);contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
    contract.verify_binding_files(base);contract.verify_reset_rgb(base['reset_rgb'])
    source=base['entry_binding'];registry=read_ref(source['registry']);register_suites(source['registry']['path']);task_ref=source['suite']+':0';seed=base['seed']
    helper_ref=file_ref(Path(__file__))
    def save(path,value):
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as out:json.dump(value,out,allow_nan=False)
        return file_ref(path)
    cases=[]
    specifications=[('unsupported_initial_pose','initial_conditions','fail'),('target_velocity_kick','initial_hold_stability','fail'),('goal_already_true','goal_false_at_reset','fail'),('blank_rgb_copy','reset_rgb','fail'),('missing_grasp_hold','oracle.grasp_hold','unknown')]
    for kind,cid,expected_status in specifications:
        adapter=LiberoAdapter(**source['runtime_options']);rows=[]
        try:
            adapter.reset(task_ref,seed);wrapper=adapter.native_env;env=wrapper.env;robot=env.robots[0];model=env.sim.model._model;data=env.sim.data._data
            require(env._tg['config']==read_ref(base['binding']['config']),'fault model config differs')
            fields={key:np.asarray(getattr(model,key)).tolist() for key in FIELDS};model_hash=hashlib.sha256(canonical(fields).encode()).hexdigest()
            require(model_hash==base['binding']['native_binding']['model_fields_sha256'],'fault actual41field model differs')
            require(hashlib.sha256(canonical(data.qpos.tolist()).encode()).hexdigest()==source['initial_qpos_sha256'],'fault baseline is not the original actual seeded entry')
            subject=contract.calibration_subject(env._tg['config']);obj=env.get_object(subject);body=int(env.sim.model.body_name2id(obj.root_body));target=base['binding']['native_binding']['target_velocity_binding'];qids=source['target_qpos_indices'];dofs=target['linear_dof_indices']+target['angular_dof_indices']
            original_bundle=Path(base['binding']['build_manifest']['path']).parent
            fresh=contract.capture_binding(original_bundle,Path(base['binding']['profile']['path']),Path(__file__),env,model,data,body,robot,seed)
            require(all(fresh[key]==base['binding'][key] for key in ('build_manifest','config','profile')) and fresh['native_binding']['model_fields_sha256']==model_hash and fresh['native_binding']['initial_qpos_sha256']==source['initial_qpos_sha256'],'fresh fault-source runtime/model/reset differs')
            require(all(fresh['execution'][key]==base['binding']['execution'][key] for key in ('code_manifest','isolation_manifest','python')),'fresh fault process escaped baseline frozen runtime')
            controller_ref=fresh['execution']['origins'][type(robot.controller).__module__]
            require(controller_ref==source['control']['controller_source'],'fresh fault controller source differs')
            actual_control=dict(controller_class=type(robot.controller).__name__,control_dim=int(robot.controller.control_dim),action_dim=int(env.action_dim))
            require(actual_control=={key:source['control'][key] for key in actual_control},'fault copy changed original controller/action dimensions')
            rgb_source=adapter._raw_observation
            if kind=='blank_rgb_copy':rgb_source={key:np.zeros_like(value) if key.endswith('_image') else value for key,value in rgb_source.items()}
            rgb=contract.save_reset_rgb(rgb_source,a.output/(kind+'.reset-rgb.npz'))
            baseline_qpos=data.qpos.copy();baseline_time=float(data.time);patch={}
            if kind=='unsupported_initial_pose':
                data.qpos[qids[2]]+=.05;patch=dict(kind='explicit_private_free_pose_offset',qpos_index=qids[2],offset_m=.05)
            elif kind in ('goal_already_true','missing_grasp_hold'):
                source_index,held=next((i,row) for i,row in reversed(list(enumerate(dynamic['rows']))) if row['phase']=='grasp_hold');q=np.asarray(held['qpos']);require(q.shape==data.qpos.shape,'source held pose dimensions differ');data.qpos[:]=q
                patch=dict(kind='explicit_private_recorded_held_pose',source_dynamic=dynamic_ref,source_phase='grasp_hold',source_row_index=source_index,source_qpos_sha256=hashlib.sha256(canonical(q.tolist()).encode()).hexdigest(),forward_only_before_observation=True)
                if kind=='missing_grasp_hold':data.qpos[qids[0]]+=.2;patch.update(target_qpos_index=qids[0],additional_offset_m=.2)
            elif kind=='blank_rgb_copy':patch=dict(kind='explicit_private_observation_corruption',operation='zeros_like_each_original_reset_image',source_rgb=base['reset_rgb']['raw_npz'])
            mujoco.mj_forward(model,data)
            plan=contract.panda_initial_hold_plan(model,data,robot);require(plan['status']=='supported','fault copy initial-gripper mapping unsupported')
            before=data.qpos.copy();before_time=float(data.time);robot.gripper.current_action=np.array(plan['latent_targets'],copy=True);gripper_action=np.zeros(robot.gripper.dof);robot.grip_action(gripper=robot.gripper,gripper_action=gripper_action)
            require(np.array_equal(data.qpos,before) and float(data.time)==before_time and np.allclose(data.ctrl[plan['actuator_ids']],plan['desired_position_ctrl'],rtol=0,atol=1e-12),'fault private gripper preflight changed state or failed')
            def record(phase,action=None):
                contacts=[]
                for index in range(data.ncon):
                    c=data.contact[index];force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force);contacts.append(dict(geom_pair=sorted([int(c.geom1),int(c.geom2)]),signed_distance_m=float(c.dist),normal_force_n=float(force[0])))
                physics=measure_native(model,data,[body])
                rows.append(dict(phase=phase,time=float(data.time),action=action,qpos=data.qpos.tolist(),object_position=data.xpos[body].tolist(),object_quaternion=data.xquat[body].tolist(),target_freebody_velocity=contract.sample_target_velocity(data.qvel,target),goal=env.observe_generated_goal(),grasped=bool(env._check_grasp(robot.gripper,obj.contact_geoms)),gripper_contact=bool(env.check_contact(robot.gripper,obj)),controller_goal_qpos=None if robot.controller.goal_qpos is None else np.asarray(robot.controller.goal_qpos).tolist(),gripper_qpos=[float(data.qpos[i]) for i in plan['joint_qpos_indices']],gripper_current_action=np.asarray(robot.gripper.current_action).tolist(),gripper_actuator_ctrl=data.ctrl[plan['actuator_ids']].tolist(),contacts=contacts,collision_bounds=body_collision_bounds(model,data,body),physics=physics,selected_profile_physical_checks=judge_native(physics,evaluation)))
            record('fault_initial_state')
            if kind=='target_velocity_kick':data.qvel[dofs[0]]=1.;patch=dict(kind='explicit_private_velocity_impulse_before_first_hold_step',dof_index=dofs[0],velocity_m_s=1.,baseline_qvel_m_s=rows[0]['target_freebody_velocity']['linear_qvel_m_s'])
            hz=float(robot.controller.control_freq);steps=math.ceil(hz)
            for _ in range(steps):
                action=np.zeros(env.action_dim);wrapper.step(action);record('fault_hold',action.tolist())
            drift=max(float(np.linalg.norm(np.asarray(row['object_position'])-np.asarray(rows[0]['object_position']))) for row in rows[1:]);initial_success=rows[0]['goal']['success'];grasp_hold_observed=all(row['goal']['success'] and row['grasped'] for row in rows[1:])
            # These are native diagnostic assertions, not fabricated verifier
            # report statuses. Independent producer functions judge raw rows.
            if kind=='unsupported_initial_pose':require(rows[0]['collision_bounds']['lower_m'][2]-base['rows'][0]['collision_bounds']['lower_m'][2]>.049,'suspension fault did not create actual unsupported initial geometry')
            if kind=='target_velocity_kick':require(drift>.01,'actual velocity fault did not violate the declared hold drift cap')
            if kind=='goal_already_true':require(initial_success is True,'recorded held pose did not make actual initial checker true')
            if kind=='blank_rgb_copy':require(rgb['status']=='unknown','numeric blank image unexpectedly valid')
            if kind=='missing_grasp_hold':require(not grasp_hold_observed and all(not row['grasped'] and not row['goal']['success'] for row in rows),'missing native grasp control did not remain unheld')
            preflight=dict(actual_sdk_gripper_action=gripper_action.tolist(),actual_initial_gripper_qpos=plan['initial_gripper_qpos'],desired_position_ctrl=plan['desired_position_ctrl'],latent_targets=plan['latent_targets'],actual_position_ctrl=rows[0]['gripper_actuator_ctrl'],actual_current_action=rows[0]['gripper_current_action'],qpos_unchanged=True,time_unchanged=True)
            record_value=dict(schema_version='private_player_entry_fault_v2',normal_entry_eligible=False,qualified=False,kind=kind,check_id=cid,expected_status=expected_status,baseline_entry=base_ref,source_dynamic=dynamic_ref,config=base['binding']['config'],build_manifest=base['binding']['build_manifest'],execution=fresh['execution'],fresh_binding=fresh,baseline_execution=base['binding']['execution'],model_fields_sha256=model_hash,producer=helper_ref,evaluation_profile=evaluation_ref,source_entry_binding=source,actual_control=actual_control,gripper_preflight=preflight,baseline_qpos_sha256=hashlib.sha256(canonical(baseline_qpos.tolist()).encode()).hexdigest(),baseline_time_s=baseline_time,fault_injection=patch,reset_rgb=rgb,control_freq_hz=hz,duration_s=rows[-1]['time']-rows[0]['time'],rows=rows,observations=dict(initial_goal_success=initial_success,translation_drift_m=drift,grasp_hold_observed=grasp_hold_observed),scope='explicit_known_fault_in_fresh_provenance_bound_private_native_copy_not_a_generated_good_seed')
            ref=save(a.output/(kind+'.json'),record_value);cases.append(dict(kind=kind,check_id=cid,expected_status=expected_status,evidence=ref))
        finally:adapter.close()
    index=dict(schema_version='private_player_entry_fault_index_v2',producer=helper_ref,baseline_entry=base_ref,evaluation_profile=evaluation_ref,cases=cases,qualified=False,normal_entry_eligible=False)
    save(a.output/'index.json',index);print(json.dumps(dict(actual_fault_cases=len(cases),qualified=False,normal_entry_eligible=False)))


if __name__=='__main__':main()
