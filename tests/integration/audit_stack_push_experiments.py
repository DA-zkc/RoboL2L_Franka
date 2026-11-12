"""Private serial F04/F05 environment and finite native candidate experiments.

One compile wrapper closes before the independent candidate wrapper opens.
No original Player/SDK/frozen source is edited; no profile is enabled.
"""
import argparse
import hashlib
import importlib
import importlib.util
import inspect
import json
import math
import os
from pathlib import Path
import sys
import time


def main():
    p=argparse.ArgumentParser()
    for name in ('output','artifact-root','template-config','template-catalog','source-assets','contract','shared-helper','runtime-lock'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--contract-sha256',required=True);p.add_argument('--family',choices=('F04','F05'),required=True)
    p.add_argument('--seed',type=int,default=21001);p.add_argument('--gpu',default='3')
    p.add_argument('--prepare-only',action='store_true');p.add_argument('--xy-radius-m',type=float,default=0.);p.add_argument('--yaw-radius-rad',type=float,default=0.);a=p.parse_args()
    from task_proposer.artifacts import file_ref,read_ref,seal,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from task_generator.native_worker import verify_runtime,freeze_native_compile_runtime,NativeCompileCallback
    from task_generator.worker import NativeSkip
    from task_generator.geometry import body_collision_bounds,transform_bounds
    from task_generator.physics import measure_native,judge_native
    from task_generator.kinematics import _rotation_error,find_pose_witness,check_local_sweep
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem,native_physical_geoms
    from runtime_plugins.tg_generated_env.stack_push import native_box_support,native_push_sample
    from task_generator.importers.native_check import FIELDS,compare_models
    import numpy as np
    import mujoco
    import robosuite
    require(not a.output.exists(),'fresh immutable experiment directory required')
    a.output.mkdir(parents=True,mode=0o700)
    raw=read_ref(dict(path=str(a.contract.resolve()),sha256=a.contract_sha256),json_value=False)
    spec=importlib.util.spec_from_file_location('_stack_push_experiment_contract',str(a.contract.resolve()));contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
    shared_ref=file_ref(a.shared_helper)
    shared_spec=importlib.util.spec_from_file_location('_locked_shared_rgb_gripper_contract',shared_ref['path']);shared=importlib.util.module_from_spec(shared_spec);shared_spec.loader.exec_module(shared)
    lock_ref=file_ref(a.runtime_lock);source_lock=verify_runtime(lock_ref,a.artifact_root)
    require(sys.executable==source_lock['python'],'actual locked native interpreter required')
    code=Path(source_lock['code_manifest']['path']).parent
    sdk=read_ref(source_lock['sdk_lock']);origins={}
    for name,root in sdk['module_roots'].items():
        imported=importlib.import_module(name);path=Path(imported.__file__).resolve();base=Path(root).resolve()
        require(path.is_relative_to(base),'actual Oracle SDK module escaped compile lock '+name)
        ref=file_ref(path);require(ref['sha256']==sdk['files'][name+'/'+path.relative_to(base).as_posix()],'actual Oracle SDK source hash changed '+name)
        origins[name]=ref
    for name in ('task_generator','task_proposer','runtime_plugins'):
        module=importlib.import_module(name);require(Path(module.__file__).resolve()==code/name/'__init__.py','frozen package origin changed '+name)
    source_ref=file_ref(a.source_assets);assets=read_ref(source_ref)['assets']
    original_catalog=read_ref(file_ref(a.template_catalog));template=read_ref(file_ref(a.template_config))
    from robosuite.models.grippers import PandaGripper
    gripper=PandaGripper(idn=0)
    support=original_catalog['profiles']['goal:lift_held_v1']['support_height_m']
    config,catalog=contract.prepare_candidate(template,original_catalog,assets,family=a.family,support_height_m=support,pusher_geoms=list(gripper.contact_geoms))
    if a.xy_radius_m or a.yaw_radius_rad:config,catalog=contract.with_pose_domain(config,catalog,xy_radius_m=a.xy_radius_m,yaw_radius_rad=a.yaw_radius_rad)
    catalog['asset_roots']=[str(a.source_assets.resolve().parent)]
    push_source=None
    if a.family=='F05':
        base=Path(sdk['module_roots']['libero'])
        matches=[path for path in base.rglob('push_the_plate_to_the_front_of_the_stove.bddl') if path.parent.name=='libero_goal']
        require(len(matches)==1,'unambiguous actual original push source required')
        push_source=file_ref(matches[0]);require(push_source['sha256']==contract.PUSH_SOURCE_SHA,'actual original pushing benchmark source changed')
        require(sdk['files']['libero/'+matches[0].relative_to(base).as_posix()]==push_source['sha256'],'push source not in actual SDK lock')
    catalog['runtime_lock']=dict(robot='MountedPanda',mujoco=mujoco.__version__,robosuite=robosuite.__version__,scope='independent_F04_F05_diagnostic_calibration_runtime')
    config_ref=seal(a.output,config);catalog_ref=seal(a.output,catalog)
    runtime=freeze_native_compile_runtime(a.artifact_root,runtime_root=source_lock['runtime_root'],frozen_code_root=code,helper_script=source_lock['helper_script']['path'],catalog=catalog_ref,module_roots=read_ref(source_lock['sdk_lock'])['module_roots'],source_roots=[*source_lock['source_roots'],str(a.source_assets.resolve().parent)],gpu=a.gpu,mode='calibration',seed=a.seed)
    binding=dict(schema_version='stack_push_experiment_run_v1',family=a.family,seed=a.seed,config=config_ref,catalog=catalog_ref,runtime_lock=runtime,borrowed_sdk_code_lock=lock_ref,actual_execution=dict(pid=os.getpid(),parent_pid=os.getppid(),python=file_ref(sys.executable),prefix=sys.prefix,sdk_imports=origins),source_assets=source_ref,push_benchmark_source=push_source,source_inputs=[file_ref(a.template_config),file_ref(a.template_catalog)],helper=file_ref(Path(__file__)),contract=file_ref(a.contract),shared_helper=shared_ref,code_manifest=source_lock['code_manifest'],qualified=False,profile_enabled=False,scope='private_family_native_experiment_not_service_or_formal_qualification')
    publish(a.output/'run-binding.json',canonical(binding).encode())
    if a.prepare_only:
        print(json.dumps(dict(status='prepared_only',binding=file_ref(a.output/'run-binding.json'),native_scenes=0)));return
    renewals=[]
    def heartbeat():renewals.append(time.monotonic())
    callback=NativeCompileCallback(runtime,a.artifact_root)
    compiled=callback(config,a.output/'compile',heartbeat)
    if isinstance(compiled,NativeSkip):
        report=dict(schema_version='stack_push_experiment_diagnostic_v1',status='unknown',family=a.family,reason=compiled.reason,evidence=compiled.evidence,binding=file_ref(a.output/'run-binding.json'),qualified=False,profile_enabled=False)
        publish(a.output/'diagnostic.json',canonical(report).encode());print(json.dumps(report));return
    manifest=read_ref(compiled);bundle=Path(manifest['config']['path']).parent
    register_native_problem();module=native_benchmark().__name__.rsplit('.',1)[0]
    wrapper=importlib.import_module(module+'.envs').OffScreenRenderEnv(bddl_file_name=str(bundle/'task.bddl'),camera_heights=64,camera_widths=64)
    rows=[];physics_rows=[];phase='initial';current_action=None
    try:
        wrapper.seed(a.seed);reset=wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data
        require(env._tg['calibration_only'] and env._tg['config']==config,'fresh independent family calibration build required')
        live=compare_models(model,mujoco.MjModel.from_xml_path(str(bundle/'native-model/model.xml')))
        require(live['status']=='pass' and len(live['checks'])==41,'fresh live/reopened exported model41 differs')
        live['scope']='actual_candidate_wrapper_live_vs_exact_compiled_export_model41';live_ref=seal(a.output,live)
        model_fields=seal(a.output,{name:np.asarray(getattr(model,name)).tolist() for name in FIELDS})
        reset_rgb=shared.save_reset_rgb(reset,a.output/'reset-rgb.npz')
        require(reset_rgb['status']=='pass','actual reset RGB invalid')
        robot=env.robots[0];controller=robot.controller;site=int(robot.eef_site_id)
        require(type(controller).__name__=='OperationalSpaceController' and controller.control_dim==6 and controller.use_delta and controller.impedance_mode=='fixed' and env.action_dim==7,'unsupported native diagnostic controller')
        require(np.array_equal(controller.input_max,np.ones(6)) and np.array_equal(controller.input_min,-np.ones(6)) and np.array_equal(controller.output_min,-controller.output_max),'unsupported source OSC scaling')
        names=['a','b'] if a.family=='F04' else ['a'];objects={name:env.get_object(name) for name in names};bodies={name:int(env.sim.model.body_name2id(obj.root_body)) for name,obj in objects.items()}
        table=int(env.sim.model.geom_name2id('table_collision'));require(int(model.geom_type[table])==6,'actual source table box required')
        table_top=float(data.geom_xpos[table,2]+model.geom_size[table,2]);require(abs(table_top-support)<=1e-8,'source support profile differs from actual table')
        source_checks=[];features={};object_geoms={}
        for name,body in bodies.items():
            asset=assets['manifest:robosuite/Stack/'+('cubeA' if name=='a' else 'cubeB')];geoms=native_physical_geoms(model,body);object_geoms[name]=set(geoms)
            measured=asset['measured_source_geometry'];size=np.asarray(measured['size_m'])
            valid=len(geoms)==1 and int(model.geom_type[geoms[0]])==6 and np.allclose(2*model.geom_size[geoms[0]],size,rtol=1e-12,atol=1e-12) and math.isclose(float(model.body_mass[body]),measured['body_mass_kg'],rel_tol=1e-12,abs_tol=1e-12)
            require(valid,'actual source box dimensions/mass changed '+name);features[name]=float(min(size));source_checks.append(dict(entity=name,actual_mass_kg=float(model.body_mass[body]),actual_size_m=(2*model.geom_size[geoms[0]]).tolist(),scope='original_measured_dimensions_mass_and_exact_serialized_source_hash_not_new_whole_source_model41_recapture'))
        robot_root=int(env.sim.model.body_name2id(robot.robot_model.root_body));robot_bodies={robot_root}
        for body in range(robot_root+1,model.nbody):
            if int(model.body_parentid[body]) in robot_bodies:robot_bodies.add(body)
        robot_geoms={g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in robot_bodies};pair_caps={}
        for i in range(model.ngeom):
            for j in range(i+1,model.ngeom):
                if i in robot_geoms or j in robot_geoms:pair_caps[f'{i}:{j}']=.003
                else:
                    involved=[features[name] for name,gids in object_geoms.items() if i in gids or j in gids]
                    if involved:pair_caps[f'{i}:{j}']=min(.003,.05*min(involved))
        physics_profile=dict(profile_ref=config['verification_profile'],max_penetration_m=min(.003,.05*min(features.values())),max_revolute_violation_rad=.001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[float(data.geom_xpos[table,0]-model.geom_size[table,0]),float(data.geom_xpos[table,1]-model.geom_size[table,1]),table_top-.005],[float(data.geom_xpos[table,0]+model.geom_size[table,0]),float(data.geom_xpos[table,1]+model.geom_size[table,1]),table_top+.5]],allowed_contact_depth_m=pair_caps)
        profile_ref=seal(a.output,dict(stage='diagnostic_caps_from_compatibility_audit5.1_not_calibrated_thresholds',enabled=False,physics=physics_profile,source_features_m=features))
        gripper_plan=shared.panda_initial_hold_plan(model,data,robot);initial_hold=shared.apply_initial_hold(gripper_plan,data,robot)
        require(initial_hold['status']=='supported','unsupported actual initial gripper latent mapping')
        native_addresses={}
        for name,obj in objects.items():
            joint=int(env.sim.model.joint_name2id(obj.joints[0]));require(int(model.jnt_type[joint])==0,'actual target free joint required')
            native_addresses[name]=dict(joint_id=joint,qpos_indices=list(range(int(model.jnt_qposadr[joint]),int(model.jnt_qposadr[joint])+7)),qvel_indices=list(range(int(model.jnt_dofadr[joint]),int(model.jnt_dofadr[joint])+6)))
        leaf=config['definition']['goal']['conditions'][0];leaf_profile=env._tg['profiles'][leaf['profile_ref']]
        push_profile=None if a.family=='F04' else dict(env._tg['profiles'][leaf_profile['process_profile']],**leaf_profile)
        def push_sample():
            if push_profile is None:return None
            sample,bounds=native_push_sample(env,'a',push_profile)
            sample.update(bottom_gap_m=float(bounds['lower_m'][2]-table_top),table_contact=any((int(c.geom1) in object_geoms['a'] and int(c.geom2)==table) or (int(c.geom2) in object_geoms['a'] and int(c.geom1)==table) for c in data.contact[:data.ncon]),monitor_valid=bool(env._tg_push['goal_a'].valid),monitor_contact_seen=bool(env._tg_push['goal_a'].contact_seen),monitor_violated=bool(env._tg_push['goal_a'].violated))
            return sample
        original_monitor=env._observe_push_monitors
        def support_and_push_forces():
            support_force=0.;pusher_force=0.;contact_rows=[]
            pusher_ids=set() if push_profile is None else {int(env.sim.model.geom_name2id(name)) for name in push_profile['pusher_geoms']}
            for index,contact in enumerate(data.contact[:data.ncon]):
                pair={int(contact.geom1),int(contact.geom2)}
                if not pair&object_geoms['a']:continue
                force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force)
                if table in pair:support_force+=float(force[0])
                if pair&pusher_ids:pusher_force+=float(force[0])
                contact_rows.append(dict(geom_pair=sorted(pair),signed_distance_m=float(contact.dist),normal_force_n=float(force[0])))
            return dict(support_normal_force_n=support_force,pusher_normal_force_n=pusher_force,actual_contacts=contact_rows)
        def observed_monitor():
            original_monitor()
            if push_profile is not None:
                physics_rows.append(dict(time=float(data.time),phase=phase,process=push_sample(),forces=support_and_push_forces(),target_qpos=data.qpos[native_addresses['a']['qpos_indices']].tolist(),target_qvel=data.qvel[native_addresses['a']['qvel_indices']].tolist()))
        env._observe_push_monitors=observed_monitor
        def record(label,action=None):
            goal=env.observe_generated_goal();measurement=measure_native(model,data,list(bodies.values()));judged=judge_native(measurement,physics_profile)
            contacts=[]
            for index,c in enumerate(data.contact[:data.ncon]):
                pair={int(c.geom1),int(c.geom2)}
                if not any(pair&geoms for geoms in object_geoms.values()):continue
                force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force);contacts.append(dict(geom_pair=sorted(pair),signed_distance_m=float(c.dist),normal_force_n=float(force[0])))
            source_support={name:native_box_support(model,data,body,table,dict(support_margin_m=0.)) for name,body in bodies.items()}
            row=dict(time=float(data.time),phase=label,action=None if action is None else action.tolist(),eef=data.site_xpos[site].tolist(),eef_rotation=data.site_xmat[site].reshape(3,3).tolist(),qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),goal=bool(goal['success']),goal_details=goal,physics=measurement,physics_checks=judged,physics_pass=all(check['status']=='pass' for check in judged),contacts=contacts,table_support=source_support,grasped={name:bool(env._check_grasp(robot.gripper,obj.contact_geoms)) for name,obj in objects.items()},gripper_contact={name:bool(env.check_contact(robot.gripper,obj)) for name,obj in objects.items()},process=push_sample())
            if a.family=='F04':row['stack_support']=native_box_support(model,data,bodies['a'],int(env.sim.model.geom_name2id(leaf_profile['support_geom'])),leaf_profile)
            rows.append(row);return row
        record('initial');require(not rows[0]['goal'],'generated task already solved at reset')
        def step(action,label):
            nonlocal phase,current_action
            phase=label;current_action=action.copy();wrapper.step(action);record(label,action)
        idle=np.zeros(env.action_dim)
        for _ in range(20):step(idle,'initial_hold')
        push_aperture_setup=None
        if a.family=='F05':
            desired=contract.push_open_ctrl_targets(gripper_plan,feature_m=features['a'])
            latent=shared.initial_gripper_latent_targets(desired,gripper_plan['actuator_ctrlrange'])
            before=data.qpos.copy();time_before=float(data.time)
            robot.gripper.current_action=np.asarray(latent,dtype=float)
            robot.grip_action(gripper=robot.gripper,gripper_action=np.zeros(1))
            require(np.array_equal(data.qpos,before) and float(data.time)==time_before and np.allclose(data.ctrl[gripper_plan['actuator_ids']],desired,rtol=0,atol=1e-12),'actual SDK partial aperture preflight changed state or control mapping')
            push_aperture_setup=dict(kind='candidate_controller_target_only_no_model_or_qpos_edit',desired_position_ctrl=desired,latent_targets=latent,actual_position_ctrl=data.ctrl[gripper_plan['actuator_ids']].tolist(),actual_sdk_gripper_action=[0.],qpos_unchanged=True,time_unchanged=True,source_refs=gripper_plan['source_refs'])
            idle[-1]=0.
        else:idle[-1]=-1
        for _ in range(20):step(idle,'settle_open')
        start=row_start=rows[-1];rotation=data.site_xmat[site].reshape(3,3).copy();pads=robot.gripper.important_geoms
        pad_groups=[[int(env.sim.model.geom_name2id(name)) for name in pads[key]] for key in ('left_fingerpad','right_fingerpad')]
        centers=[np.mean(data.geom_xpos[ids],axis=0) for ids in pad_groups];jaw=centers[0]-centers[1]
        local_jaw=rotation.T@jaw;local_jaw[2]=0;local_jaw/=np.linalg.norm(local_jaw);local_z=np.array([0.,0.,1.]);world_z=np.array([0.,0.,-1.]);world_jaw=np.array([1.,0.,0.])
        target_rotation=np.column_stack([world_jaw,np.cross(world_z,world_jaw),world_z])@np.column_stack([local_jaw,np.cross(local_z,local_jaw),local_z]).T
        midpoint_local=rotation.T@((centers[0]+centers[1])/2-data.site_xpos[site])
        bounds=body_collision_bounds(model,data,bodies['a']);center=(np.asarray(bounds['lower_m'])+bounds['upper_m'])/2
        grasp=center-target_rotation@midpoint_local;grasp[2]+=features['a']/4
        targets={};errors={}
        def move(target,grip,label,count):
            targets[label]=np.asarray(target).tolist()
            actual_start=data.site_xpos[site].copy()
            for index in range(count):
                reference=np.asarray(contract.position_reference(actual_start.tolist(),np.asarray(target).tolist(),index+1,count))
                action=np.zeros(env.action_dim);angle,_=_rotation_error(target_rotation,data.site_xmat[site].reshape(3,3))
                action[:3]=np.clip((reference-data.site_xpos[site])/np.asarray(controller.output_max)[:3],-1,1);action[3:6]=np.clip(angle/np.asarray(controller.output_max)[3:6],-1,1);action[-1]=grip;step(action,label)
            errors[label]=float(np.linalg.norm(target-data.site_xpos[site]))
        if a.family=='F04':
            move(grasp+np.array([0.,0.,.12]),-1,'approach',80);move(grasp,-1,'descend',80);move(grasp,1,'close',40);move(grasp+np.array([0.,0.,.14]),1,'lift',100)
            offset=data.xpos[bodies['a']]-data.site_xpos[site];base=body_collision_bounds(model,data,bodies['b']);root_goal=np.array([data.xpos[bodies['b'],0],data.xpos[bodies['b'],1],base['upper_m'][2]+features['a']/2+.001]);place=root_goal-offset
            move(place+np.array([0.,0.,.12]),1,'transfer',100);move(place,1,'place',100);move(place,-1,'release',40);move(place+np.array([0.,0.,.12]),-1,'retreat',80);move(place+np.array([0.,0.,.12]),-1,'finish',20)
            phases=['initial','initial_hold','settle_open','approach','descend','close','lift','transfer','place','release','retreat','finish']
        else:
            # One open source finger contacts the rear cube face; the other stays
            # beyond the cube. No fabricated attachment or grasp close action.
            local_centers=[rotation.T@(point-data.site_xpos[site]) for point in centers];transformed=[target_rotation@point for point in local_centers];rear=int(np.argmin([point[0] for point in transformed]));pad_id=pad_groups[rear][0];pad_half=float(np.max(model.geom_size[pad_id]))
            push=grasp.copy();push[0]=float(bounds['lower_m'][0])-.004-pad_half-transformed[rear][0]
            pad_world_rotation=target_rotation@rotation.T@data.geom_xmat[pad_id].reshape(3,3)
            pad_z_half=float(np.sum(np.abs(pad_world_rotation[2])*model.geom_size[pad_id]))
            desired_pad_z=max(float(center[2]),table_top+pad_z_half+.003)
            push[2]=desired_pad_z-float((target_rotation@midpoint_local)[2])
            move(push+np.array([0.,0.,.12]),0.,'approach',80);move(push,0.,'descend',80)
            destination=push+np.array([.19,0.,0.]);move(destination,0.,'push',320)
            disengaged=data.site_xpos[site].copy()+np.array([0.,.08,0.])
            move(disengaged,0.,'disengage',60);move(disengaged+np.array([0.,0.,.12]),0.,'retreat',80);move(disengaged+np.array([0.,0.,.12]),0.,'finish',20)
            phases=['initial','initial_hold','settle_open','approach','descend','push','disengage','retreat','finish']
        process_history=None
        if a.family=='F05':
            process_history=contract.evaluate_push_history(physics_rows,support_height_m=push_profile['support_height_m'],max_lift_m=push_profile['max_lift_m'])
        manipulation_history=None
        if a.family=='F05':
            manipulation=[row for row in physics_rows if row['phase'] not in ('initial_hold','settle_open')]
            manipulation_history=contract.evaluate_push_history(manipulation,support_height_m=push_profile['support_height_m'],max_lift_m=push_profile['max_lift_m'])
            manipulation_history['scope']='post_initial_hold_and_settle_manipulation_only_not_reset_support_qualification'
        process_valid=None if a.family=='F04' else bool(env._tg_push['goal_a'].valid and process_history['valid'])
        summary=contract.summarize_candidate(a.family,rows,expected_phases=phases,process_valid=process_valid)
        arm=[int(env.sim.model.joint_name2id(name)) for name in robot.robot_model.joints];hand=[int(env.sim.model.joint_name2id(name)) for name in robot.gripper.joints];qids=[int(model.jnt_qposadr[j]) for j in arm+hand]
        parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=float(np.deg2rad(5)),damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=physics_profile['max_penetration_m'],allowed_contact_depth_m=pair_caps,sweep_translation_step_m=.005,sweep_rotation_step_rad=float(np.deg2rad(2)),sweep_joint_step=float(np.deg2rad(2)))
        def copy_state(row):
            copy=mujoco.MjData(model);copy.qpos[:]=row['qpos'];mujoco.mj_forward(model,copy);return copy
        approach_rows=[row for row in rows if row['phase'] in ('approach','descend')]
        paths=shared.check_continuous_approach(model,copy_state(start),site,arm+hand,qids,approach_rows,parameters,sweep=check_local_sweep,forward=mujoco.mj_forward)
        poses=[]
        for role,label in [('precontact','approach'),('contact','descend'),('retracted','retreat')]:
            row=next(row for row in reversed(rows) if row['phase']==label)
            found=find_pose_witness(model,copy_state(row),site,arm+hand,row['eef'],target_rotation=np.asarray(row['eef_rotation']),parameters=parameters,seed=a.seed)
            poses.append(dict(role=role,source_phase=label,source_qpos_sha256=hashlib.sha256(canonical(row['qpos']).encode()).hexdigest(),result=found))
        miss=find_pose_witness(model,copy_state(rows[-1]),site,arm+hand,[100.,100.,100.],target_rotation=target_rotation,parameters=parameters,seed=a.seed)
        require(miss['status']=='unknown','finite unreachable-pose control must remain unknown')
        physics_cadence=None
        if physics_rows:
            gaps=[b['time']-a['time'] for a,b in zip(physics_rows,physics_rows[1:])];physics_cadence=dict(samples=len(physics_rows),max_gap_s=max(gaps),expected_timestep_s=float(model.opt.timestep),complete=max(gaps)<=float(model.opt.timestep)+1e-8)
        result=dict(schema_version='private_stack_push_experiment_v1',summary=summary,binding=file_ref(a.output/'run-binding.json'),compiled_build=compiled,live_model41_comparison=live_ref,model_fields=model_fields,profile=profile_ref,reset_rgb=reset_rgb,actual_source_checks=source_checks,reset_scope='direct_wrapper_reset_not_original_Player_adapter_entry',target_region_provenance=None if a.family=='F04' else leaf_profile['region_provenance'],public_goal_visibility='source_objects_visible' if a.family=='F04' else leaf_profile['public_goal_visibility'],task_delivery_status='not_formally_qualified' if a.family=='F04' else leaf_profile['task_delivery_status'],native_addresses=native_addresses,controller=dict(class_name=type(controller).__name__,source=file_ref(inspect.getfile(type(controller))),action_dim=env.action_dim,control_dim=controller.control_dim,frequency_hz=float(controller.control_freq),output_max=np.asarray(controller.output_max).tolist()),initial_gripper_plan=gripper_plan,initial_hold_setup=initial_hold,push_aperture_setup=push_aperture_setup,parameters=parameters,servo_reference='per_phase_smoothstep_position_same_native_controller_and_phase_counts_v2',targets=targets,phase_errors_m=errors,rows=rows,physics_step_process_observations=physics_rows,physics_step_cadence=physics_cadence,independent_push_history=process_history,manipulation_push_history=manipulation_history,finite_key_poses=poses,local_approach=paths,approach_scope='single_clone_robot_only_fixed_nonrobot_kinematic_candidate_before_contact_manipulation',finite_miss_control=miss,qualified=False,profile_enabled=False,scope='diagnostic_dynamic_and_local_finite_candidates_not_formal_environment_qualification')
        publish(a.output/'report.json',canonical(result).encode())
        print(json.dumps(dict(output=str(a.output/'report.json'),family=a.family,summary=summary,key_poses=[pose['result']['status'] for pose in poses],approach_unknown=sum(row['result']['status']!='pass' for row in paths),phase_errors_m=errors,physics_step_cadence=physics_cadence)))
    finally:wrapper.close()


if __name__=='__main__':main()
