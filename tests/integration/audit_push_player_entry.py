"""Fresh original-adapter F05 candidate; source qpos are robot targets, never state.

Normal motion uses only legal native eight-dimensional wrapper actions. The sole
qpos assignment below belongs to a separately labeled suspended-copy control.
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
from types import SimpleNamespace


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,str(path));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def main():
    p=argparse.ArgumentParser()
    for key in ('source-report','artifact-root','output','contract','shared-helper','registration-tool'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--contract-sha256',required=True);p.add_argument('--gpu',required=True);p.add_argument('--paced-reference',action='store_true');p.add_argument('--tracking-tolerance-rad',type=float,default=.01);a=p.parse_args()
    sys.path.append(str(a.artifact_root.resolve()))
    from task_proposer.artifacts import file_ref,read_ref,seal,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from task_generator.native_worker import verify_runtime
    from task_generator.training_runner import original_main_binding
    from task_generator.geometry import body_collision_bounds
    from task_generator.physics import measure_native,judge_native
    from task_generator.importers.native_check import FIELDS,compare_models
    from runtime_plugins.tg_generated_env import register_suites
    from runtime_plugins.tg_generated_env.stack_push import native_box_support,native_push_sample,region_contains
    import numpy as np
    import mujoco
    require(not a.output.exists(),'new immutable actual-entry experiment directory required');a.output.mkdir(parents=True,mode=0o700)
    contract_ref=dict(path=str(a.contract.resolve()),sha256=a.contract_sha256);read_ref(contract_ref,json_value=False);contract=load(a.contract,'_actual_entry_push_contract')
    shared_ref=file_ref(a.shared_helper);shared=load(a.shared_helper,'_actual_entry_gripper_rgb')
    original=original_main_binding();tool_ref=file_ref(a.registration_tool)
    require(tool_ref==original['files']['tools/register_libero_family.py'],'actual original registration tool required');tool=load(a.registration_tool,'_original_push_entry_tool')
    source_ref=file_ref(a.source_report);source=read_ref(source_ref,a.artifact_root);source_run=read_ref(source['binding'],a.artifact_root)
    require(source['schema_version']=='private_stack_push_experiment_v1' and source_run['family']=='F05' and source['summary']['physics_status']=='pass','actual physical F05 source candidate required')
    lock_ref=source_run['runtime_lock'];lock=verify_runtime(lock_ref,a.artifact_root);require(lock['gpu']==a.gpu and sys.executable==lock['python'],'actual source GPU/native Python required')
    code=Path(lock['code_manifest']['path']).parent;sdk=read_ref(lock['sdk_lock']);origins={}
    for name,base in sdk['module_roots'].items():
        module=importlib.import_module(name);path=Path(module.__file__).resolve();base=Path(base).resolve();require(path.is_relative_to(base),'actual entry SDK import escaped lock')
        ref=file_ref(path);require(ref['sha256']==sdk['files'][name+'/'+path.relative_to(base).as_posix()],'actual entry SDK source hash changed');origins[name]=ref
    for name in ('task_generator','task_proposer','runtime_plugins'):
        path=Path(importlib.import_module(name).__file__).resolve();require(path==code/name/'__init__.py','actual entry outer origin changed');origins[name]=file_ref(path)
    build=read_ref(source['compiled_build'],a.artifact_root);config=read_ref(build['config']);require(config==read_ref(source_run['config']) and config['definition']['family']=='F05','source exact task/config changed')
    bundle=Path(build['config']['path']).parent;registry=file_ref(bundle/'registry-native.json');rows_registry=read_ref(registry)['suites'];require(len(rows_registry)==1,'one exact source registry required');register_suites(registry['path']);suite=rows_registry[0]['name'];seed=source_run['seed']
    profile_ref=source['profile'];physics_profile=read_ref(profile_ref)['physics'];require(physics_profile['profile_ref']==config['verification_profile'],'exact source numeric caps required')
    runtime=tool.LiberoRuntime(lock['runtime_root'],a.gpu)
    require(runtime.options['init_mode']=='seeded' and runtime.options['post_settle_steps']==10,'original actual adapter seeded/postsettle protocol required')
    provenance=seal(a.output,runtime.provenance())
    binding=dict(schema_version='actual_entry_push_run_v1',source_report=source_ref,source_run=source['binding'],compiled_build=source['compiled_build'],config=build['config'],registry=registry,suite=suite,seed=seed,runtime_lock=lock_ref,code_manifest=lock['code_manifest'],helper=file_ref(Path(__file__)),contract=contract_ref,shared_helper=shared_ref,original_main=original,registration_tool=tool_ref,source_provenance=provenance,runtime_options=runtime.options,actual_execution=dict(pid=os.getpid(),parent_pid=os.getppid(),python=file_ref(sys.executable),prefix=sys.prefix,origins=origins),qualified=False,profile_enabled=False)
    publish(a.output/'run-binding.json',canonical(binding).encode())
    adapter=runtime.adapter_class(**runtime.options);rows=[];samples=[];phase='player_entry_reset'
    try:
        snapshot=tool.capture_snapshot(adapter,suite+':0',seed);snapshot_ref=seal(a.output,snapshot)
        wrapper=adapter.native_env;env=wrapper.env;robot=env.robots[0];model=env.sim.model._model;data=env.sim.data._data;controller=robot.controller
        require(env._tg['config']==config and env._tg['calibration_only'],'actual source task changed at original entry')
        require(type(controller).__name__=='JointPositionController' and controller.impedance_mode=='fixed' and controller.control_dim==7 and env.action_dim==8 and robot.gripper.dof==1,'actual original seven-joint/eight-action controller unsupported')
        require(np.array_equal(controller.input_max,np.ones(7)) and np.array_equal(controller.input_min,-np.ones(7)) and np.array_equal(controller.output_min,-controller.output_max) and (np.asarray(controller.output_max)>0).all(),'actual joint delta scaling unsupported')
        control=dict(controller_class=type(controller).__name__,controller_source=file_ref(inspect.getfile(type(controller))),set_goal_source=file_ref(inspect.getfile(controller.set_goal)),control_dim=7,action_dim=8,impedance_mode=controller.impedance_mode,input_max=np.asarray(controller.input_max).tolist(),output_max=np.asarray(controller.output_max).tolist(),control_freq_hz=float(controller.control_freq),semantics='actual_original_native_relative_joint_delta_plus_zero_gripper_action')
        for ref in (control['controller_source'],control['set_goal_source']):
            origin=Path(ref['path']).resolve();base=Path(sdk['module_roots']['robosuite']).resolve();require(origin.is_relative_to(base) and ref['sha256']==sdk['files']['robosuite/'+origin.relative_to(base).as_posix()],'actual native controller source escaped SDK inventory')
        fields={name:np.asarray(getattr(model,name)).tolist() for name in FIELDS};comparison=compare_models(SimpleNamespace(**read_ref(source['model_fields'])),SimpleNamespace(**fields));require(comparison['status']=='pass' and len(comparison['checks'])==41,'actual entry physical model41 differs from source candidate')
        fields_ref=seal(a.output,fields);comparison_ref=seal(a.output,dict(comparison,scope='actual_adapter_model41_vs_hash_bound_source_wrapper_model41'))
        rgb=shared.save_reset_rgb(adapter._raw_observation,a.output/'actual-entry-rgb.npz')
        obj=env.get_object('a');body=int(env.sim.model.body_name2id(obj.root_body));geoms=set(body_collision_bounds(model,data,body)['geom_ids']);require(len(geoms)==1 and int(model.geom_type[next(iter(geoms))])==6,'actual source free box required');feature=float(min(2*model.geom_size[next(iter(geoms))]))
        joint=int(env.sim.model.joint_name2id(obj.joints[0]));require(int(model.jnt_type[joint])==0 and int(model.body_parentid[body])==0,'actual world-root free target required');qids=list(range(int(model.jnt_qposadr[joint]),int(model.jnt_qposadr[joint])+7));vids=list(range(int(model.jnt_dofadr[joint]),int(model.jnt_dofadr[joint])+6))
        require(qids==source['native_addresses']['a']['qpos_indices'] and vids==source['native_addresses']['a']['qvel_indices'],'actual source target address binding changed')
        arm_joints=[int(env.sim.model.joint_name2id(name)) for name in robot.robot_model.joints];arm_qids=[int(model.jnt_qposadr[j]) for j in arm_joints];require(len(arm_qids)==7 and all(int(model.jnt_type[j])==3 for j in arm_joints),'actual source robot seven hinge addresses required')
        table=int(env.sim.model.geom_name2id('table_collision'));require(int(model.geom_type[table])==6,'actual table box required');rotation=data.geom_xmat[table].reshape(3,3).copy();table_normal=rotation[:,2]
        table_geometry=dict(geom_id=table,geom_name='table_collision',world_position=data.geom_xpos[table].tolist(),world_rotation=rotation.tolist(),half_size=model.geom_size[table].tolist(),top_normal=table_normal.tolist(),top_plane_point=(data.geom_xpos[table]+table_normal*model.geom_size[table,2]).tolist())
        leaf=config['definition']['goal']['conditions'][0];profile=env._tg['profiles'][leaf['profile_ref']];process=dict(env._tg['profiles'][profile['process_profile']],**profile);pushers={int(env.sim.model.geom_name2id(name)) for name in process['pusher_geoms']};monitor=env._tg_push[leaf['id']]
        def native_monitor():return dict(seen=bool(monitor.seen),contact_seen=bool(monitor.contact_seen),violated=bool(monitor.violated),valid=bool(monitor.valid),bridge_process_ok=env._tg_bridge.tracker.process_ok)
        entry_monitor=native_monitor()
        def physical_sample():
            measured,bounds=native_push_sample(env,'a',process);measured['table_contact']=any((int(c.geom1) in geoms and int(c.geom2)==table) or (int(c.geom2) in geoms and int(c.geom1)==table) for c in data.contact[:data.ncon]);support_force=0.;pusher_force=0.;contacts=[]
            for index,c in enumerate(data.contact[:data.ncon]):
                pair={int(c.geom1),int(c.geom2)}
                if not pair&geoms:continue
                force=np.zeros(6);mujoco.mj_contactForce(model,data,index,force)
                if table in pair:support_force+=float(force[0])
                if pair&pushers:pusher_force+=float(force[0])
                contacts.append(dict(geom_pair=sorted(pair),signed_distance_m=float(c.dist),normal_force_n=float(force[0])))
            return dict(time=float(data.time),phase=phase,process=measured,forces=dict(support_normal_force_n=support_force,pusher_normal_force_n=pusher_force,actual_contacts=contacts),support_geometry=native_box_support(model,data,body,table,dict(support_margin_m=0.)),support_normal_velocity_m_s=contract.support_normal_velocity(data.qvel[vids].tolist(),table_geometry),target_qpos=data.qpos[qids].tolist(),target_qvel=data.qvel[vids].tolist(),actual_subtree_com_world=data.subtree_com[body].tolist(),native_monitor=native_monitor(),leaf_region_geometry=bool(region_contains(bounds['lower_m'],bounds['upper_m'],process)))
        def record(action=None,reference=None,source_index=None):
            full=env.observe_generated_goal();sample=physical_sample();measurement=measure_native(model,data,[body]);checks=judge_native(measurement,physics_profile)
            rows.append(dict(phase=phase,time=float(data.time),action=action,source_reference_row=source_index,joint_reference=reference,actual_controller_goal_qpos=None if controller.goal_qpos is None else np.asarray(controller.goal_qpos).tolist(),qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),eef=data.site_xpos[int(robot.eef_site_id)].tolist(),full_native_goal=full,native_monitor=native_monitor(),independent_leaf_terminal=bool(sample['leaf_region_geometry'] and not sample['process']['grasped'] and not env.check_contact(robot.gripper,obj)),physics=measurement,physics_checks=checks,physics_pass=all(c['status']=='pass' for c in checks),support_sample=sample))
            return sample
        samples.append(record())
        original_observer=env._observe_push_monitors
        def measured_observer():original_observer();samples.append(physical_sample())
        env._observe_push_monitors=measured_observer
        plan=shared.panda_initial_hold_plan(model,data,robot);require(plan['status']=='supported','actual source Panda servo mapping unsupported');setup=shared.apply_initial_hold(plan,data,robot);require(setup['status']=='supported','native source initial gripper preflight failed')
        # The shared source's historical OSC label is not this entry protocol.
        # The actual called gripper API receives one zero; actual wrapper rows
        # below receive eight-dimensional native JointPosition actions.
        plan['schema_version']='private_actual_entry_push_gripper_hold_v1'
        plan['source_refs']['native_controller']=plan['source_refs'].pop('osc_controller')
        plan['hold_action']=[0.]*8;plan['ee_policy']=control['semantics']
        setup.pop('actual_sdk_zero_action',None)
        setup.update(actual_sdk_gripper_action=[0.],actual_native_hold_action=[0.]*8)
        aperture=None;prior_phase=None
        horizon=int(env.horizon);native_start_timestep=int(env.timestep)
        require(horizon==int(runtime.options['horizon']),'original native horizon changed')
        native_budget=horizon-native_start_timestep;planned=len(source['rows'])-1
        require(native_budget>=planned,'source references exceed original remaining native horizon')
        waits_left=native_budget-planned;added_waits=0;executed=0;completed_references=0;reference_complete=True
        for index,source_row in enumerate(source['rows'][1:],1):
            phase=source_row['phase']
            if phase=='settle_open' and prior_phase!='settle_open':
                desired=contract.push_open_ctrl_targets(plan,feature_m=feature);latent=shared.initial_gripper_latent_targets(desired,plan['actuator_ctrlrange']);before=data.qpos.copy();before_time=float(data.time);robot.gripper.current_action=np.asarray(latent);robot.grip_action(gripper=robot.gripper,gripper_action=np.zeros(1))
                require(np.array_equal(data.qpos,before) and float(data.time)==before_time and np.allclose(data.ctrl[plan['actuator_ids']],desired,rtol=0,atol=1e-12),'actual partial aperture preflight changed state/scaling')
                aperture=dict(desired_position_ctrl=desired,latent_targets=latent,actual_position_ctrl=data.ctrl[plan['actuator_ids']].tolist(),actual_sdk_gripper_action=[0.],qpos_unchanged=True,time_unchanged=True)
            if phase in ('initial_hold','settle_open'):
                reference=dict(action=[0.]*8,unclipped_joint_action=[0.]*7,clipped=[False]*7,scope='actual_native_zero_joint_delta_hold')
            else:
                target=[source_row['qpos'][i] for i in arm_qids];reference=contract.joint_delta_action(data.qpos[arm_qids].tolist(),target,np.asarray(controller.output_max).tolist());reference['target_joint_qpos']=target
            reference['waiting_for_joint_tracking']=False
            action=np.asarray(reference['action']);require(action.shape==(8,) and np.isfinite(action).all(),'actual finite eight-dimensional action required');wrapper.step(action);samples.append(record(action.tolist(),reference,index));executed+=1
            if a.paced_reference and phase not in ('initial_hold','settle_open'):
                while not contract.joint_reference_reached(data.qpos[arm_qids].tolist(),target,tolerance_rad=a.tracking_tolerance_rad):
                    if waits_left<=0:
                        reference_complete=False;break
                    repeated=contract.joint_delta_action(data.qpos[arm_qids].tolist(),target,np.asarray(controller.output_max).tolist())
                    repeated.update(target_joint_qpos=target,waiting_for_joint_tracking=True)
                    action=np.asarray(repeated['action']);wrapper.step(action);samples.append(record(action.tolist(),repeated,index));executed+=1;added_waits+=1;waits_left-=1
                if not reference_complete:break
            completed_references+=1;prior_phase=phase
        require(len(rows)==executed+1 and executed<=native_budget and all(len(row['action'])==8 for row in rows[1:]),'actual source reference/action count or original horizon violated')
        pacing=dict(enabled=bool(a.paced_reference),tracking_tolerance_rad=a.tracking_tolerance_rad,native_horizon=horizon,native_start_timestep=native_start_timestep,native_remaining_budget=native_budget,planned_source_references=planned,completed_source_references=completed_references,executed_steps=executed,added_tracking_waits=added_waits,reference_complete=reference_complete,scope='prospective_robot_target_progress_only_original_model_controller_action_scaling_horizon_and_physical_checks_unchanged')
        expected_steps=1/control['control_freq_hz'];require(all(math.isclose(b['time']-a['time'],expected_steps,rel_tol=1e-6,abs_tol=1e-8) for a,b in zip(rows,rows[1:])),'actual native control timing changed')
        gaps=[b['time']-a['time'] for a,b in zip(samples,samples[1:])];require(min(gaps)>=-1e-10 and max(gaps)<=float(model.opt.timestep)+1e-8,'actual high-frequency process observation gap')
        kwargs=dict(feature_m=feature,support_height_m=process['support_height_m'],max_lift_m=process['max_lift_m'],max_penetration_m=physics_profile['allowed_contact_depth_m'].get(':'.join(map(str,sorted([table,next(iter(geoms))]))),physics_profile['max_penetration_m']))
        floor=contract.evaluate_floor_support(samples,**kwargs);strict=floor['strict_contact_history'];physics_ok=all(row['physics_pass'] for row in rows)
        final_monitor=native_monitor();candidate=reference_complete and physics_ok and not entry_monitor['violated'] and rows[-1]['full_native_goal']['success'] and floor['valid']
        normal_report=dict(schema_version='private_actual_entry_push_candidate_v1',status='pass' if candidate else 'fail' if not physics_ok else 'unknown',binding=file_ref(a.output/'run-binding.json'),original_entry_snapshot=snapshot_ref,entry_monitor=entry_monitor,sticky_invalid_at_entry=entry_monitor['violated'],control=control,reference_pacing=pacing,model_fields=fields_ref,model41_comparison=comparison_ref,reset_rgb=rgb,source_table_geometry=table_geometry,target_addresses=dict(joint_id=joint,qpos_indices=qids,qvel_indices=vids),robot_joint_qpos_indices=arm_qids,initial_gripper_setup=setup,push_aperture_setup=aperture,rows=rows,physics_step_samples=samples,physics_step_cadence=dict(samples=len(samples),max_gap_s=max(gaps),expected_timestep_s=float(model.opt.timestep)),strict_contact_diagnostic=strict,geometry_floor_diagnostic=floor,final_native_monitor=final_monitor,final_full_native_goal=rows[-1]['full_native_goal'],final_independent_leaf_terminal=rows[-1]['independent_leaf_terminal'],physics_status='pass' if physics_ok else 'fail',target_region_provenance=profile['region_provenance'],task_delivery_status=profile['task_delivery_status'],normal_physical_state_assignments=0,qualified=False,profile_enabled=False,scope='new_actual_original_adapter_entry_native_joint_action_candidate_not_OSC_dynamic_replay_or_Player_policy')
        publish(a.output/'normal-candidate.json',canonical(normal_report).encode())
    finally:adapter.close()
    # Fresh original adapter, same reset protocol. This copy is first a genuine
    # reopen; only then is one explicitly fault-labeled free-body Z modified.
    reopened=runtime.adapter_class(**runtime.options)
    try:
        snapshot2=tool.capture_snapshot(reopened,suite+':0',seed);comparison=tool.verify_reopen(snapshot,snapshot2);reopen_ref=seal(a.output,snapshot2)
        env2=reopened.native_env.env;model2=env2.sim.model._model;data2=env2.sim.data._data;obj2=env2.get_object('a');bid2=int(env2.sim.model.body_name2id(obj2.root_body));jid2=int(env2.sim.model.joint_name2id(obj2.joints[0]));index=int(model2.jnt_qposadr[jid2])+2;before=float(data2.qpos[index]);time_before=float(data2.time)
        data2.qpos[index]=before+.05  # ONLY the separate injected-negative copy.
        env2.sim.forward();env2.observe_generated_goal();bounds=body_collision_bounds(model2,data2,bid2);geoms2=set(bounds['geom_ids']);sample2,_=native_push_sample(env2,'a',process)
        sample2['table_contact']=any((int(c.geom1) in geoms2 and int(c.geom2)==table) or (int(c.geom2) in geoms2 and int(c.geom1)==table) for c in data2.contact[:data2.ncon])
        negative_geometry=native_box_support(model2,data2,bid2,table,dict(support_margin_m=0.));bad_support_force=0.;bad_push_force=0.;bad_contacts=[]
        for contact_index,contact in enumerate(data2.contact[:data2.ncon]):
            pair={int(contact.geom1),int(contact.geom2)}
            if not pair&geoms2:continue
            force=np.zeros(6);mujoco.mj_contactForce(model2,data2,contact_index,force)
            if table in pair:bad_support_force+=float(force[0])
            if pair&pushers:bad_push_force+=float(force[0])
            bad_contacts.append(dict(geom_pair=sorted(pair),signed_distance_m=float(contact.dist),normal_force_n=float(force[0])))
        require(not negative_geometry['contact'] and negative_geometry['bottom_gap_m']>.04 and float(data2.time)==time_before,'actual suspended-copy control did not create forward-only floating state')
        negative_sample=dict(time=float(data2.time),phase='explicit_suspended_copy_fault',process=sample2,forces=dict(support_normal_force_n=bad_support_force,pusher_normal_force_n=bad_push_force,actual_contacts=bad_contacts),support_geometry=negative_geometry,support_normal_velocity_m_s=contract.support_normal_velocity(data2.qvel[vids].tolist(),table_geometry))
        bad=contract.evaluate_floor_support([negative_sample],**kwargs);require(not bad['valid'] and not bad['spatial_support_band_complete'],'known suspended-copy geometry control was not detected by the actual support band')
        negative=seal(a.output,dict(schema_version='actual_entry_push_suspended_control_v1',normal_candidate_eligible=False,baseline_entry=reopen_ref,patch=dict(field='data.qpos',index=index,before=before,after=float(data2.qpos[index]),delta_z_m=.05,solver_advanced=False),actual_sample=negative_sample,diagnostic=bad,native_monitor=dict(violated=bool(env2._tg_push[leaf['id']].violated),valid=bool(env2._tg_push[leaf['id']].valid)),status='detected',reason='actual_source_box_bottom_above_native_table_geometry_floor',qualified=False,profile_enabled=False))
    finally:reopened.close()
    normal_report['actual_fresh_entry_reopen']=dict(snapshot=reopen_ref,comparison=comparison);normal_report['known_suspended_control']=negative
    require(original_main_binding()==original,'original sources changed during actual-entry experiment')
    verify_runtime(lock_ref,a.artifact_root)
    publish(a.output/'report.json',canonical(normal_report).encode())
    print(json.dumps(dict(output=str(a.output/'report.json'),status=normal_report['status'],physics_status=normal_report['physics_status'],entry_monitor=entry_monitor,final_monitor=final_monitor,full_native_goal=normal_report['final_full_native_goal'],leaf_terminal=normal_report['final_independent_leaf_terminal'],strict_contact=strict,floor_diagnostic=floor,reopen=comparison,negative_control='detected',rows=len(rows),physics_samples=len(samples),qualified=False)))


if __name__=='__main__':main()
