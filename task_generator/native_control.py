"""Bounded original-controller probes inside one private native context.

These probes preserve the caller's integration state and robot/controller latent
objects. They are local evidence producers, never complete task strategies.
"""
import copy
import math
from task_proposer.contracts import require


def joint_position_action(context,target_qpos,*,gripper_action=0.):
    """Map an IK target to the unchanged original JOINT_POSITION action scale."""
    import numpy as np
    from task_generator.oracle_checks import MissingChecker
    controller=context.entry.robots[0].controller
    if getattr(controller,'name',None)!='JOINT_POSITION':raise MissingChecker('original source joint-position action adapter required')
    target=np.asarray(target_qpos,dtype=float);indices=list(controller.qpos_index)
    require(target.shape==(context.model.nq,) and np.isfinite(target).all(),'full finite native IK joint target required')
    desired=target[indices]-context.data.qpos[indices]
    lo=np.asarray(controller.output_min);hi=np.asarray(controller.output_max);a=np.asarray(controller.input_min);b=np.asarray(controller.input_max)
    require(lo.shape==hi.shape==a.shape==b.shape==desired.shape and np.all(hi>lo),'actual joint controller scale mismatch')
    delta=np.clip(desired,lo,hi);command=a+(delta-lo)/(hi-lo)*(b-a)
    mode=controller.impedance_mode;prefix=[]
    if mode in ('variable','variable_kp'):
        kp=np.asarray(controller.kp)
        if mode=='variable':prefix.extend(np.divide(controller.kd,2*np.sqrt(kp),out=np.zeros_like(kp),where=kp>0).tolist())
        prefix.extend(kp.tolist())
    else:require(mode=='fixed','unknown source joint impedance mode')
    require(math.isfinite(gripper_action) and -1<=gripper_action<=1,'source normalized gripper action required')
    result=[*prefix,*command.tolist(),float(gripper_action)]
    require(len(result)==context.entry.action_dim,'original joint/gripper action layout changed')
    return result


def synchronize_gripper_target(context,target):
    """Prime only a private source formatter, then retain its target with zero."""
    import numpy as np
    from task_generator.oracle_checks import MissingChecker
    gripper=context.entry.robots[0].gripper
    if type(gripper).__name__!='PandaGripper' or gripper.dof!=1:
        raise MissingChecker('source gripper endpoint action adapter required')
    speed=float(gripper.speed)
    require(math.isfinite(speed) and speed>0 and math.isfinite(target) and -1<=target<=1,'finite original gripper target required')
    steps=round((1-target)/speed)
    require(abs(1-steps*speed-target)<1e-9,'gripper target must be reachable by original formatter increments')
    expected=np.array([-target,target])
    if not np.allclose(gripper.format_action(np.array([0.])),expected,rtol=0.,atol=1e-12):
        for _ in range(math.ceil(2/speed)+1):gripper.format_action(np.array([1.]))
        for _ in range(steps):gripper.format_action(np.array([-1.]))
    require(np.allclose(gripper.format_action(np.array([0.])),expected,rtol=0.,atol=1e-12),'source gripper target synchronization failed')
    return 0.


def source_gripper_openings(context):
    """Source reset/init apertures plus maximum opening, never an asset limit."""
    import numpy as np
    from task_generator.oracle_checks import MissingChecker
    gripper=context.entry.robots[0].gripper;model=context.model;wrapper=context.entry.sim.model
    if type(gripper).__name__!='PandaGripper' or gripper.dof!=1:
        raise MissingChecker('source gripper aperture action adapter required')
    actuators=[int(wrapper.actuator_name2id(n)) for n in gripper.actuators]
    joints=[int(wrapper.joint_name2id(n)) for n in gripper.joints]
    require(len(actuators)==len(joints)==2 and all(a>=0 for a in actuators) and all(j>=0 for j in joints),'actual source gripper actuator/joint bindings required')
    require(all(int(model.actuator_trnid[a,0])==j and int(model.actuator_trntype[a])==0 and float(model.actuator_gear[a,0])==1. for a,j in zip(actuators,joints)),'source direct gripper position transmission required')
    ranges=np.asarray(model.actuator_ctrlrange[actuators]);bias=ranges.mean(axis=1);weight=(ranges[:,1]-ranges[:,0])/2
    require(np.all(weight>0),'actual source gripper control ranges required')
    speed=float(gripper.speed);require(math.isfinite(speed) and speed>0,'source gripper increment required')
    observed=np.asarray([context.data.qpos[model.jnt_qposadr[j]] for j in joints]);rows=[];seen=set()
    for basis,positions in [('actual_reset_aperture',observed),('source_init_aperture',np.asarray(gripper.init_qpos)),('source_maximum_opening',bias+weight*np.array([1.,-1.]))]:
        normalized=(positions-bias)/weight;target=float(np.clip((-normalized[0]+normalized[1])/2,-1.,1.))
        target=float(np.clip(1-round((1-target)/speed)*speed,-1.,1.));key=round(target,12)
        if key in seen:continue
        seen.add(key);q=bias+weight*np.array([-target,target])
        rows.append(dict(normalized_target=target,joint_values={name:[float(v)] for name,v in zip(gripper.joints,q)},basis=basis))
    return rows


def target_hold_action(context,conditions):
    """Synchronize a private original Panda gripper to the required goal mode.

    Call only inside the probe's copied robots or a fresh checker replay entry.
    Installing candidate finger qpos does not update the SDK's incremental
    current_action. Use its original formatter to reach the endpoint before
    stepping; never replace the controller or directly write actuator controls.
    """
    import numpy as np
    from task_generator.oracle_checks import MissingChecker
    gripper=context.entry.robots[0].gripper
    if type(gripper).__name__!='PandaGripper' or gripper.dof!=1:
        raise MissingChecker('source gripper endpoint action adapter required')
    speed=float(gripper.speed)
    require(math.isfinite(speed) and speed>0,'source gripper formatter speed required')
    # Locked PandaGripper source: -1 opens, +1 closes; its two actuator
    # targets increment by [-1,+1] * speed * sign(action), clipped to [-1,1].
    command=1. if any(c['predicate']=='lifted_held' for c in conditions) else -1.
    expected=np.array([-command,command])
    for _ in range(math.ceil(2./speed)+1):
        formatted=np.asarray(gripper.format_action(np.array([command])),dtype=float)
        if formatted.shape==(2,) and np.allclose(formatted,expected,rtol=0.,atol=1e-12):break
    else:raise MissingChecker('original gripper formatter endpoint semantics changed')
    return joint_position_action(context,context.data.qpos,gripper_action=command)


def controller_probe(context,*,joint_values,action,duration_s,max_duration_s,heartbeat,observe=None):
    import mujoco
    import numpy as np
    from task_generator.kinematics import clone_native_data
    from task_generator.native_context import temporary_native_state
    from task_generator.native_candidates import install_candidate_joints
    from task_generator.physics import measure_native
    require(type(duration_s) in (int,float) and math.isfinite(duration_s) and 0<duration_s<=max_duration_s,'bounded original-controller probe required')
    env=context.entry;model=context.model;action_function=action if callable(action) else None;command=None if action_function else np.asarray(action,dtype=float)
    if command is not None:require(command.shape==(env.action_dim,) and np.isfinite(command).all(),'actual controller action dimension required')
    data=clone_native_data(model,context.data);install_candidate_joints(context,data,joint_values)
    initial_qpos=data.qpos.tolist();initial_qvel=data.qvel.tolist();initial_time_s=float(data.time)
    originals=env.robots;rows=[];policy_actions=[];dt=float(model.opt.timestep);count=math.ceil(duration_s/dt)
    policy_steps=max(1,round(float(env.control_timestep)/dt));bodies=[b['body_id'] for b in context.bindings.values()]
    with temporary_native_state(context,data) as live:
        try:
            # Original fixed SDK objects, same actual simulation, independent
            # controller/gripper goals and recent-state buffers for this probe.
            env.robots=[copy.deepcopy(robot,{id(env.sim):env.sim}) for robot in originals]
            for robot in env.robots:
                controller=getattr(robot,'controller',None)
                if hasattr(controller,'qpos_index'):controller.update(force=True)
            for index in range(count):
                heartbeat();policy_step=index%policy_steps==0
                if policy_step:
                    if action_function:command=np.asarray(action_function(context),dtype=float)
                    require(command.shape==(env.action_dim,) and np.isfinite(command).all(),'actual controller action dimension required')
                    policy_actions.append(dict(time_s=float(live.time),action=command.tolist()))
                env._pre_action(command.copy(),policy_step=policy_step)
                mujoco.mj_step(model,live)
                row=dict(time_s=float(live.time),physics=measure_native(model,live,bodies),
                         positions={str(b):live.xpos[b].tolist() for b in bodies},
                         quaternions={str(b):live.xquat[b].tolist() for b in bodies},
                         velocities={str(b):live.cvel[b].tolist() for b in bodies},
                         ctrl=live.ctrl.tolist())
                if observe is not None:row['observation']=observe(context)
                rows.append(row)
            spec=mujoco.mjtState.mjSTATE_INTEGRATION;final_state=np.empty(mujoco.mj_stateSize(model,spec));mujoco.mj_getState(model,live,final_state,spec)
        finally:env.robots=originals
    return dict(samples_checked=len(rows),rows=rows,action=policy_actions[0]['action'],policy_actions=policy_actions,duration_s=duration_s,final_integration_state=final_state.tolist(),
                initial_qpos=initial_qpos,initial_qvel=initial_qvel,initial_time_s=initial_time_s,physics_timestep_s=dt,
                scope='bounded_original_controller_local_probe_not_task_rollout')
