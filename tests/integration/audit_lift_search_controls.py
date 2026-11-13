"""Actual exported Panda search controls; finite misses remain unknown."""
import argparse,json,os
from pathlib import Path
from types import SimpleNamespace


def main():
    parser=argparse.ArgumentParser()
    for name in ('native-binding','witness','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    import mujoco
    import numpy as np
    from task_proposer.artifacts import file_ref,read_ref
    from task_proposer.contracts import require
    from task_generator.importers.native_check import compare_models
    from task_generator.kinematics import find_pose_witness,check_local_sweep,check_attached_sweep
    sidecar=read_ref(file_ref(args.native_binding));witness=read_ref(file_ref(args.witness))
    require(sidecar['model_fields_sha256']==witness['binding']['native_binding']['model_fields_sha256'] and sidecar['config']==witness['binding']['config'] and sidecar['build_manifest']==witness['binding']['build_manifest'],'native control inputs differ')
    read_ref(sidecar['exported_model'],json_value=False)
    model=mujoco.MjModel.from_xml_path(sidecar['exported_model']['path'])
    fields={name:np.asarray(value) for name,value in sidecar['model_fields'].items()}
    comparison=compare_models(SimpleNamespace(**fields),model);require(comparison['status']=='pass','exported control model differs from actual source model')
    site=int(model.site('gripper0_grip_site').id)
    arm=[int(model.joint('robot0_joint'+str(i)).id) for i in range(1,8)]
    hand=[int(model.joint('gripper0_finger_joint'+str(i)).id) for i in (1,2)]
    joints=arm+hand;target_binding=sidecar['target'];object_joint=int(model.joint(target_binding['joint_name']).id)
    require(int(model.jnt_qposadr[object_joint])==target_binding['qpos_indices'][0] and int(model.jnt_dofadr[object_joint])==target_binding['qvel_indices'][0],'actual source joint addresses differ')
    profile=witness['metadata']['applied_physics_profile']
    parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=float(np.deg2rad(5)),damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=profile['max_penetration_m'],allowed_contact_depth_m=profile['allowed_contact_depth_m'],sweep_translation_step_m=.005,sweep_rotation_step_rad=float(np.deg2rad(2)),sweep_joint_step=float(np.deg2rad(2)))
    def state(row):
        data=mujoco.MjData(model);q=np.asarray(row['qpos']);require(q.shape==data.qpos.shape and np.isfinite(q).all(),'invalid recorded actual state');data.qpos[:]=q;mujoco.mj_forward(model,data);return data
    phases={phase:[row for row in witness['rows'] if row['phase']==phase] for phase in ('approach','descend','close','grasp_hold')}
    positives=[]
    for phase in ('approach','descend','grasp_hold'):
        row=phases[phase][-1];data=state(row)
        outcome=find_pose_witness(model,data,site,joints,row['eef'],parameters=parameters,seed=witness['seed'],target_rotation=witness['metadata']['target_rotation'])
        positives.append(dict(phase=phase,result=outcome));require(outcome['status']=='pass','actual source key pose control absent')
    data=state(phases['approach'][-1]);before=data.qpos.copy();unreachable=[100.,100.,100.]
    ik=find_pose_witness(model,data,site,joints,unreachable,parameters=parameters,seed=witness['seed'])
    require(ik['status']=='unknown' and ik['reason']=='finite_ik_search_exhausted','finite IK miss falsely became a proof')
    target=data.qpos.copy();joint=arm[0];target[int(model.jnt_qposadr[joint])]=float(model.jnt_range[joint,1]+.1)
    sweep=check_local_sweep(model,data,site,joints,target,parameters=parameters)
    require(sweep['status']=='unknown','finite path miss falsely became a proof')
    require(np.array_equal(data.qpos,before),'search control changed source state')
    # Lifted object translated away from both true pads cannot be attached.
    data=state(phases['grasp_hold'][-1]);data.qpos[target_binding['qpos_indices'][0]]+=.2;mujoco.mj_forward(model,data)
    pad_names=witness['binding']['native_binding']['pad_names'];pads=[[int(model.geom(name).id) for name in group] for group in pad_names]
    gripper_body=int(model.body('gripper0_right_gripper').id)
    attachment=check_attached_sweep(model,data,site,arm,data.qpos.copy(),object_joint_id=object_joint,pad_geom_groups=pads,object_geom_ids=witness['binding']['native_binding']['object_geom_ids'],gripper_root_body_id=gripper_body,parameters=parameters)
    require(attachment['status']=='unknown' and attachment['reason']=='bilateral_gripper_contact_missing','noncontact attachment control escaped')
    result=dict(schema_version='private_lift_search_controls_v1',qualified=False,status='pass',native_binding=file_ref(args.native_binding),dynamic_witness=file_ref(args.witness),producer=file_ref(Path(__file__)),model_comparison=comparison,search_parameters=parameters,key_pose_positive_controls=positives,bad_cases=[dict(kind='ik_search_miss',check_id='oracle.key_poses',target_position_m=unreachable,expected_status='unknown',observed=ik),dict(kind='path_search_miss',check_id='oracle.local_approach',target_qpos=target.tolist(),expected_status='unknown',observed=sweep),dict(kind='missing_true_pad_contact',check_id='oracle.attached_lift',expected_status='unknown',observed=attachment)],scope='actual_source_model_private_search_controls_not_environment_qualification')
    args.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with os.fdopen(os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(result,stream,allow_nan=False)
    print(json.dumps(dict(status='pass',positive_poses=len(positives),finite_misses=2,missing_contact='unknown',qualified=False)))


if __name__=='__main__':main()
