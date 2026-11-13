"""Private original-Player-entry reset/hold measurements. Never qualifies tasks."""
import argparse,hashlib,importlib.util,json,math,os
from pathlib import Path


def validate_entry_rows(rows,control_freq_hz,duration_s,*,action_dim=7):
    from task_proposer.contracts import require
    finite=lambda x:type(x) in (int,float) and math.isfinite(x)
    require(finite(control_freq_hz) and control_freq_hz>0 and finite(duration_s) and duration_s>0,'positive native timing required')
    require(type(action_dim) is int and action_dim>0,'explicit actual native action dimension required')
    count=math.ceil(control_freq_hz*duration_s)
    require(len(rows)==count+1 and rows[0]['phase']=='player_entry_reset' and all(r['phase']=='initial_hold' for r in rows[1:]),'complete entry reset/hold phases required')
    width=len(rows[0]['qpos']);require(width>0,'actual native qpos required')
    for i,row in enumerate(rows):
        require(finite(row['time']) and len(row['qpos'])==width and all(finite(v) for v in row['qpos']),'finite consistent native entry state required')
        require(row['action'] is None if i==0 else row['action']==[0.]*action_dim,'entry hold must use original native zero action')
        if i:require(row['time']>rows[i-1]['time'] and math.isclose(row['time']-rows[i-1]['time'],1/control_freq_hz,rel_tol=1e-6,abs_tol=1e-8),'strict native entry timing required')
    require(rows[-1]['time']-rows[0]['time']+1e-8>=duration_s,'entry hold duration missing')
    return True


def load_module(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def main():
    parser=argparse.ArgumentParser()
    for name in ('bundle','profile','contract-helper','registration-tool','registration-root','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--seed',type=int,required=True);args=parser.parse_args()
    import mujoco
    import numpy as np
    from task_proposer.artifacts import file_ref,read_ref
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env import register_suites
    from cap_harness.libero.adapter import LiberoAdapter
    from task_generator.physics import measure_native,judge_native
    from task_generator.geometry import body_collision_bounds
    require(not args.output.exists(),'entry output already exists')
    args.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    def private(path,value):
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(value,stream,allow_nan=False)
        return file_ref(path)
    tool_ref=file_ref(args.registration_tool)
    require(tool_ref['sha256']=='072e66dd1cb04a0e8b8f66ba4c091a3cf7b7f910a8fdbb92bf4d3e786465db57','original registration tool changed')
    tool=load_module(args.registration_tool,'original_lift_entry_registration')
    contract=load_module(args.contract_helper,'original_lift_measurement_contract')
    source_provenance=file_ref(args.registration_root/'provenance.json');provenance=read_ref(source_provenance);options=provenance['runtime_options']
    require(options.get('init_mode')=='seeded' and options.get('post_settle_steps')==10,'original seeded entry options required')
    registry_ref=file_ref(args.bundle/'registry-native.json');registry=read_ref(registry_ref);require(len(registry['suites'])==1,'one exact registered native task required')
    suite=registry['suites'][0]['name'];register_suites(registry_ref['path']);task_ref=suite+':0'
    adapter=LiberoAdapter(**options);rows=[]
    try:
        # This unchanged original function calls the actual adapter reset and
        # captures only after its own source-defined post-settle implementation.
        snapshot=tool.capture_snapshot(adapter,task_ref,args.seed)
        snapshot_ref=private(args.output.with_suffix('.entry-snapshot.json'),snapshot)
        registered=args.registration_root/'initial'/('seed-'+str(args.seed)+'.json')
        original_ref=file_ref(registered) if registered.exists() else None
        original_comparison=None if original_ref is None else tool.verify_reopen(read_ref(original_ref),snapshot)
        wrapper=adapter.native_env;env=wrapper.env;robot=env.robots[0];model=env.sim.model._model;data=env.sim.data._data
        config=env._tg['config'];require(config['definition']['family']=='F01' and env._tg['calibration_only'],'only actual F01 calibration entry supported')
        subject=contract.calibration_subject(config);obj=env.get_object(subject);body=int(env.sim.model.body_name2id(obj.root_body))
        binding=contract.capture_binding(args.bundle,args.profile,Path(__file__),env,model,data,body,robot,args.seed)
        controller=robot.controller;action_dim=int(env.action_dim)
        require(type(controller).__name__=='JointPositionController' and controller.impedance_mode=='fixed','only actual original fixed JointPosition entry supported')
        require(action_dim==int(controller.control_dim)+robot.gripper.dof and np.array_equal(controller.input_min,-controller.input_max) and np.array_equal(controller.output_min,-controller.output_max),'actual native zero joint delta mapping unsupported')
        import inspect
        control=dict(controller_class=type(controller).__name__,controller_module=type(controller).__module__,controller_source=file_ref(inspect.getfile(type(controller))),set_goal_source=file_ref(inspect.getfile(controller.set_goal)),robot_control_source=file_ref(inspect.getfile(robot.control)),control_dim=int(controller.control_dim),action_dim=action_dim,gripper_dof=int(robot.gripper.dof),impedance_mode=controller.impedance_mode,input_min=np.asarray(controller.input_min).tolist(),input_max=np.asarray(controller.input_max).tolist(),output_min=np.asarray(controller.output_min).tolist(),output_max=np.asarray(controller.output_max).tolist(),semantics='actual_original_JointPositionController_relative_joint_zero_delta_plus_gripper_zero_action')
        # The shared helper supplies actual model/runtime/actuator measurements;
        # its OSC trajectory protocol and labels do not describe this entry.
        binding['schema_version']='private_player_entry_native_binding_v1'
        binding['protocol']=dict(protocol_version='actual_adapter_joint_zero_hold_v2',control_freq_hz=float(controller.control_freq),hold_duration_s=1.,tail_duration_s=.2,action_dim=action_dim,control=control)
        plan=binding['native_binding']['initial_hold_plan']
        plan['schema_version']='private_player_entry_gripper_hold_plan_v1'
        plan['source_refs']['native_controller']=plan['source_refs'].pop('osc_controller')
        plan['hold_action']=[0.]*action_dim;plan['ee_policy']=control['semantics']
        joint=next(j for j in snapshot['joints'] if j in env._tg['binding_map'][0]['joints'])
        velocity=binding['native_binding']['target_velocity_binding'];qadr=int(model.jnt_qposadr[velocity['joint_id']]);qids=list(range(qadr,qadr+7))
        require(snapshot['joints'][joint]['qpos']==[float(data.qpos[i]) for i in qids],'actual original entry snapshot/qpos changed')
        trusted=read_ref(file_ref(args.profile));profile=contract.derive_native_profile(model,data,body,int(env.sim.model.body_name2id(robot.robot_model.root_body)),trusted)
        rgb=contract.save_reset_rgb(adapter._raw_observation,args.output.with_suffix('.reset-rgb.npz'))
        plan=binding['native_binding']['initial_hold_plan'];require(plan['status']=='supported','actual initial gripper goal unsupported')
        def record(phase,action=None):
            goal=env.observe_generated_goal();physics=measure_native(model,data,[body]);bounds=body_collision_bounds(model,data,body)
            contacts=[]
            for i in range(data.ncon):
                contact=data.contact[i];force=np.zeros(6);mujoco.mj_contactForce(model,data,i,force)
                contacts.append(dict(geom_pair=sorted([int(contact.geom1),int(contact.geom2)]),signed_distance_m=float(contact.dist),normal_force_n=float(force[0])))
            rows.append(dict(phase=phase,action=action,time=float(data.time),qpos=data.qpos.tolist(),object_position=data.xpos[body].tolist(),object_quaternion=data.xquat[body].tolist(),target_freebody_velocity=contract.sample_target_velocity(data.qvel,velocity),gripper_qpos=[float(data.qpos[i]) for i in plan['joint_qpos_indices']],gripper_actuator_ctrl=[float(data.ctrl[i]) for i in plan['actuator_ids']],gripper_current_action=np.asarray(robot.gripper.current_action).tolist(),physics=physics,physical_checks=judge_native(physics,profile),goal=goal,collision_bounds=bounds,contacts=contacts))
        record('player_entry_reset')
        before=data.qpos.copy();before_time=float(data.time)
        robot.gripper.current_action=np.array(plan['latent_targets'],dtype=float,copy=True)
        gripper_action=np.zeros(robot.gripper.dof)
        robot.grip_action(gripper=robot.gripper,gripper_action=gripper_action)
        require(np.array_equal(data.qpos,before) and float(data.time)==before_time,'private gripper preflight changed physical state/time')
        require(np.allclose(robot.gripper.current_action,plan['latent_targets'],rtol=0,atol=1e-12) and np.allclose(data.ctrl[plan['actuator_ids']],plan['desired_position_ctrl'],rtol=0,atol=1e-12),'original SDK gripper path failed initial-position target')
        setup=dict(status='supported',plan=plan,actual_sdk_gripper_action=gripper_action.tolist(),actual_native_hold_action=[0.]*action_dim,actual_current_action=np.asarray(robot.gripper.current_action).tolist(),actual_position_ctrl=data.ctrl[plan['actuator_ids']].tolist(),qpos_unchanged=True,time_unchanged=True)
        hz=float(robot.controller.control_freq);duration=1.;count=math.ceil(hz*duration)
        for _ in range(count):
            action=np.zeros(action_dim);wrapper.step(action);record('initial_hold',action.tolist())
        validate_entry_rows(rows,hz,duration,action_dim=action_dim)
        hold=contract.hold_observations(rows,tail_duration_s=.2,phase='initial_hold')
        entry=dict(schema_version='player_entry_binding_v2',kind='original_LiberoAdapter_seeded_reset',registration_tool=tool_ref,source_provenance=source_provenance,registry=registry_ref,suite=suite,task_id=0,seed=args.seed,runtime_options=options,actual_adapter_source=file_ref(inspect.getfile(LiberoAdapter)),initial_snapshot=snapshot_ref,registered_initial_sample=original_ref,registered_initial_comparison=original_comparison,target_qpos_indices=qids,initial_qpos_sha256=binding['native_binding']['initial_qpos_sha256'],control=control,native_state_scope='after_actual_adapter_reset_and_original_post_settle')
    finally:adapter.close()
    # A fresh original adapter checks the same seeded entry after the hold copy
    # has been destroyed; no Player episode or state is consumed.
    reopened_adapter=LiberoAdapter(**options)
    try:reopened=tool.capture_snapshot(reopened_adapter,task_ref,args.seed)
    finally:reopened_adapter.close()
    reopened_ref=private(args.output.with_suffix('.reopen-snapshot.json'),reopened);comparison=tool.verify_reopen(snapshot,reopened)
    result=dict(schema_version='private_player_entry_hold_v2',seed=args.seed,binding=binding,entry_binding=entry,helper=file_ref(Path(__file__)),contract_helper=file_ref(args.contract_helper),reset_rgb=rgb,initial_hold_setup=setup,initial_hold_observations=hold,control_freq_hz=hz,duration_s=duration,tail_duration_s=.2,rows=rows,applied_physics_profile=profile,actual_entry_reopen=dict(snapshot=reopened_ref,comparison=comparison),status='observations_collected',qualified=False,profile_enabled=False,scope='actual_original_Player_entry_reset_and_private_one_second_joint_zero_delta_hold_not_environment_qualification')
    contract.verify_binding_files(binding);contract.verify_reset_rgb(rgb);read_ref(file_ref(args.profile))
    private(args.output,result)
    print(json.dumps(dict(status=result['status'],seed=args.seed,rows=len(rows),original_initial_compared=original_ref is not None,entry_reopen='pass',qualified=False)))


if __name__=='__main__':main()
