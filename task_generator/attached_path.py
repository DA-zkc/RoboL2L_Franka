"""Measured grasp-frame transport through the actual shared scene."""
from task_proposer.contracts import require


def measure_attached_transport(context,condition,grasp,target,morphology,*,parameters,heartbeat):
    """One finite carried-object corridor, not a dynamic grasp or full policy."""
    import mujoco
    import numpy as np
    from task_generator.kinematics import clone_native_data,find_pose_witness,_rotation_error
    from task_generator.path_search import find_attached_path
    from task_generator.native_candidates import install_candidate_joints
    def missing(reason,**values):return dict(status='unknown',reason=reason,samples_checked=0,**values)
    if grasp.get('status')!='pass':return missing('actual_bilateral_grasp_candidate_missing')
    if target.get('status')!='pass':return missing('actual_target_candidate_missing')
    model=context.model;wrapper=context.entry.sim.model;subject=condition['subject'].split('.')[0];binding=context.bindings[subject]
    free=[j for j in binding['joint_ids'] if model.jnt_type[j]==0]
    require(len(free)==1,'attached transport requires actual free subject')
    robot=context.entry.robots[0];arm=[int(wrapper.joint_name2id(name)) for name in robot.robot_model.joints]
    site=int(wrapper.site_name2id(morphology['site_name']));body=binding['body_id'];held=clone_native_data(model,context.data)
    held.qpos[:]=np.asarray(grasp['qpos']);mujoco.mj_forward(model,held)
    movable=[int(wrapper.joint_name2id(name)) for name in [*robot.robot_model.joints,*robot.gripper.joints]]
    allowed={int(model.jnt_qposadr[j]) for j in movable}
    other=[i for i in range(model.nq) if i not in allowed]
    require(np.array_equal(held.qpos[other],context.data.qpos[other]),'grasp candidate cannot move other scene entities')
    proposed=clone_native_data(model,context.data);install_candidate_joints(context,proposed,target['joint_values'])
    source_rotation=np.asarray(held.xmat[body]).reshape(3,3);destination_rotation=np.asarray(proposed.xmat[body]).reshape(3,3)
    delta=destination_rotation@source_rotation.T
    hand_position=proposed.xpos[body]+delta@(held.site_xpos[site]-held.xpos[body]);hand_rotation=delta@held.site_xmat[site].reshape(3,3)
    # Target IK must see the payload at its destination, while every other
    # scene coordinate stays in the actual source/stage state. The path itself
    # still starts at the measured grasp; this private endpoint is not a reset.
    endpoint=clone_native_data(model,held);address=int(model.jnt_qposadr[free[0]])
    endpoint.qpos[address:address+7]=proposed.qpos[address:address+7]
    mujoco.mj_forward(model,endpoint)
    source_hand_rotation=held.site_xmat[site].reshape(3,3).copy()
    relative_position=source_hand_rotation.T@(held.xpos[body]-held.site_xpos[site])
    relative_rotation=source_hand_rotation.T@source_rotation
    def project_attachment(native_model,data):
        # Match the swept rigid attachment at the achieved IK pose, including
        # residual pose error; leave every other scene coordinate untouched.
        rotation=data.site_xmat[site].reshape(3,3)
        data.qpos[address:address+3]=data.site_xpos[site]+rotation@relative_position
        quaternion=np.empty(4)
        mujoco.mju_mat2Quat(quaternion,(rotation@relative_rotation).reshape(9))
        data.qpos[address+3:address+7]=quaternion
    heartbeat();ik=find_pose_witness(model,endpoint,site,arm,hand_position,parameters=parameters,seed=context.seed,target_rotation=hand_rotation,state_projector=project_attachment)
    if ik['status']!='pass':return missing('finite_attached_target_ik_miss',ik=ik)
    groups=[[int(wrapper.geom_name2id(name)) for name in names] for names in morphology['pad_geom_groups']]
    arm_target=held.qpos.copy()
    for joint in arm:arm_target[int(model.jnt_qposadr[joint])]=ik['qpos'][int(model.jnt_qposadr[joint])]
    path=find_attached_path(model,held,site,arm,arm_target,object_joint_id=free[0],pad_geom_groups=groups,object_geom_ids=sorted(binding['geom_ids'].values()),gripper_root_body_id=int(wrapper.body_name2id(robot.gripper.root_body)),parameters=parameters,seed=context.seed,heartbeat=heartbeat)
    if path['status']!='pass':return dict(path,ik=ik,scope='actual_attached_scene_corridor_not_complete_manipulation_strategy')
    final=clone_native_data(model,held);final.qpos[:]=path['qpos'];mujoco.mj_forward(model,final)
    position_error=float(np.linalg.norm(final.xpos[body]-proposed.xpos[body]));_,rotation_error=_rotation_error(final.xmat[body].reshape(3,3),destination_rotation)
    reaches=position_error<=parameters['position_tolerance_m'] and rotation_error<=parameters['rotation_tolerance_rad']
    return dict(status='pass' if reaches else 'unknown',reason='native_measured_attachment_corridor' if reaches else 'attached_endpoint_differs_from_target',samples_checked=path['samples_checked'],ik=ik,path=path,position_error_m=position_error,rotation_error_rad=rotation_error,
                scope='actual_attached_scene_corridor_not_complete_manipulation_strategy')
