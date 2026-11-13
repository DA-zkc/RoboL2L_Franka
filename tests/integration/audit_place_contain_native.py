"""Actual candidate F02/F03 generated scene, checker controls and manipulation.

One scene/model at a time. Teleported checker states are explicitly separate
from the fresh reset dynamic Oracle, which uses only original native actions.
No readiness, qualification, API/model call, Player or training is performed.
"""
import argparse,copy,gc,hashlib,importlib,importlib.util,inspect,itertools,json,math,os,sys
from pathlib import Path
from types import SimpleNamespace


def main():
    p=argparse.ArgumentParser();p.add_argument('--lock',type=Path,required=True);p.add_argument('--lock-sha256',required=True);p.add_argument('--family',choices=('F02','F03'),required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--seed',type=int,default=31001);a=p.parse_args()
    from task_proposer.artifacts import read_ref,file_ref,publish
    from task_proposer.contracts import require,validate_document
    from task_proposer.identity import canonical
    from task_generator.compiler import build
    from task_generator.native_worker import verify_runtime
    from task_generator.importers.native_check import FIELDS,compare_models
    from task_generator.geometry import body_collision_bounds,transform_bounds
    from task_generator.physics import measure_native,judge_native
    from task_generator.kinematics import _rotation_error,find_pose_witness,check_attached_sweep,check_local_sweep
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.native_export import export_native_model
    from runtime_plugins.tg_generated_env.parts import source_part_bindings
    lock_ref=dict(path=str(a.lock.resolve()),sha256=a.lock_sha256);lock=read_ref(lock_ref);require(lock['helper']==file_ref(__file__),'native helper differs from caller-pinned source')
    def module(ref,name):
        read_ref(ref,json_value=False);spec=importlib.util.spec_from_file_location(name,ref['path']);loaded=importlib.util.module_from_spec(spec);spec.loader.exec_module(loaded);return loaded
    placement=module(lock['placement'],'pinned_family_placement_geometry');contract=module(lock['contract'],'pinned_panda_measurement_contract')
    runtime=verify_runtime(lock['runtime_lock'],lock['repo_root']);code=Path(runtime['code_manifest']['path']).parent
    require(Path(sys.prefix).resolve()==Path(runtime['python']).parent.parent.resolve() and Path.cwd()==Path(runtime['runtime_root']),'actual isolated native interpreter/cwd required')
    require(os.environ.get('CUDA_VISIBLE_DEVICES')==runtime['gpu'] and os.environ.get('MUJOCO_EGL_DEVICE_ID')==runtime['egl_device_id'] and os.environ.get('EGL_PLATFORM')=='device','pre-start GPU/EGL environment differs from exact runtime lock')
    import mujoco,numpy as np
    require(not a.output.exists(),'new immutable experiment directory required');a.output.mkdir(parents=True,mode=0o700)
    def write(path,value):return file_ref(publish(path,canonical(value).encode()))
    audit=read_ref(lock['audit']);family=a.family;subject_category,target_category=('akita_black_bowl','plate') if family=='F02' else ('alphabet_soup','basket');target='support' if family=='F02' else 'container'
    source=audit['tasks'][family];assets={};source_url='https://github.com/Zxy-MLlab/LIBERO-PRO/blob/47aaa8038930bcdc84ab9ea2867e2ffc8039ab4a/libero/libero/bddl_files/'+('libero_spatial/' if family=='F02' else 'libero_object/')+Path(source['source']['path']).name
    expected_goal='(And (On akita_black_bowl_1 plate_1))' if family=='F02' else '(And (In alphabet_soup_1 basket_1_contain_region))'
    require(' '.join(source['text'].split()).find(expected_goal)>=0,'original complete source goal changed')
    boxes={category:placement.source_boxes(audit['assets'][category]) for category in (subject_category,target_category)}
    for category in (subject_category,target_category):
        row=audit['assets'][category]
        for path,sha in row['source_hashes'].items():require(file_ref(path)['sha256']==sha,'original source asset closure changed')
        assets['manifest:native/'+category]=dict(asset_ref='asset:native/'+category+'@'+row['source_xml']['sha256'],category=category,status='candidate_only',units='m_kg_s',unit_source_ref='https://mujoco.readthedocs.io/en/3.3.0/overview.html#modeling',source_refs=[source_url],source_hashes=row['source_hashes'],collision_geometry=True,runtime_compatible=True,pending_calibration_reason='Independent new F02/F03 actual native experiment, numeric calibration and production gates pending',native_binding=row['native_binding'],native_parts=source_part_bindings(row['native_binding']),source_xml=row['source_xml']['path'],native_kind='object')
    certificate=None
    if family=='F03':
        certificate=placement.certify_basket_cavity(boxes[target_category],floor='source_probe_g1',walls=['source_probe_g'+str(i) for i in range(2,6)],opening_lower=[-.06108,-.06108,.00236],opening_upper=[.06108,.06108,.14134],max_penetration_m=.001)
        write(a.output/'source-cavity-certificate.json',certificate)
    config=read_ref(lock['base_config']);task=config['definition'];task['task_id']='native_candidate_'+family.lower()+'_source_pair_v1';task['family']=family;task['gap_id']='native_experiment:'+family;task['instruction']='Grasp the original '+subject_category+' and '+('place it on the original plate and release it.' if family=='F02' else 'place it fully inside the original basket and release it.')
    task['entities']=[dict(id='object',role='target',asset_ref=assets['manifest:native/'+subject_category]['asset_ref'],affordance_refs=['graspable']),dict(id=target,role=target,asset_ref=assets['manifest:native/'+target_category]['asset_ref'],affordance_refs=['support_surface' if family=='F02' else 'open_interior'])]
    goal_ref='goal:native/'+family.lower()+'_released_candidate_v1';checker_ref='checker:native/'+family.lower()+'_released_candidate_v1';verify_ref='verify:'+family+'_candidate_v1';sid='structure:native/'+family.lower()+'_source_pair_v1'
    task['goal']=dict(mode='simultaneous_terminal',conditions=[dict(id='placed',predicate='on_released' if family=='F02' else 'inside_released',subject='object',target=target if family=='F02' else target+'.contain_region',profile_ref=goal_ref)],order_edges=[],process_constraints=[],checker_profile=checker_ref)
    task['references']=[dict(structure_id=sid,role_bindings=[dict(role='object',entities=['object']),dict(role=target,entities=[target])],source_refs=[source_url],changes=['Preserve the source goal pair and native part; instantiate a new isolated tabletop candidate with only the two core source objects. Source background clutter is not claimed to be reproduced.'])]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for name in ('object',target)];task['scene']['layout_intent']='New candidate tabletop layout from measured source collision bottoms; each object initially supported and goal false.'
    task['verification_profile']=verify_ref;task['initialization']['required_initial_conditions']=['goal_false_at_reset','required_supports_present',target+'_ready']
    config['asset_bindings']=[dict(entity=name,asset_ref=assets['manifest:native/'+category]['asset_ref'],manifest_id='manifest:native/'+category) for name,category in [('object',subject_category),(target,target_category)]]
    plane=read_ref(lock['table_binding'])['support']['point_m'][2];config['initialization_parameters']=[]
    for name,category,y in [('object',subject_category,-.12),(target,target_category,.15)]:
        low,_=placement.collision_bounds(boxes[category]);config['initialization_parameters'].append(dict(entity=name,position_m=[-.1,y,plane-low[2]+.0005],rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]))
    config.update(verification_profile=verify_ref,checker_profile=checker_ref,parameter_sources=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Manual checker/Oracle acceptance candidate from exact source OBB collision bottoms and previously measured same tabletop plane; zero variation for first actual native diagnostic, not a formal LLM proposal or qualified domain.')])
    refs={config['runtime_profile'],verify_ref,checker_ref,task['scene']['workspace_profile'],task['initialization']['profile_ref'],goal_ref};profiles={ref:dict(source_refs=[source_url],calibration_status='pending') for ref in refs};profiles[verify_ref]['enabled']=False
    if certificate:profiles[goal_ref].update(cavity_lower_m=certificate['lower_m'],cavity_upper_m=certificate['upper_m'],max_penetration_m=.001,geometry_certificate=file_ref(a.output/'source-cavity-certificate.json'))
    catalog=dict(assets=assets,structures={sid:dict(family=family,roles=['object',target],predicates=['on_released' if family=='F02' else 'inside_released'],source_refs=[source_url],max_conditions=1)},profiles=profiles,runtime_lock=dict(robot='MountedPanda',mujoco=mujoco.__version__,robosuite='1.4.0',libero_commit='47aaa8038930bcdc84ab9ea2867e2ffc8039ab4a'),asset_roots=[])
    validate_document('resolved_config_v1',config);write(a.output/'config.json',config);write(a.output/'catalog.json',catalog)
    manifest=build(config,a.output/'bundle',catalog,mode='calibration');register_native_problem();prefix=native_benchmark().__name__.rsplit('.',1)[0];wrapper_type=importlib.import_module(prefix+'.envs').OffScreenRenderEnv
    def fields(model):return {f:(getattr(model,f).tolist() if hasattr(getattr(model,f),'tolist') else getattr(model,f)) for f in FIELDS}
    def new():
        wrapper=wrapper_type(bddl_file_name=str(a.output/'bundle/task.bddl'),camera_heights=64,camera_widths=64);wrapper.seed(a.seed);obs=wrapper.reset();return wrapper,wrapper.env,obs
    # Stage1live export. CPU recompilation starts only AFTER this scene closes.
    wrapper,env,obs=new()
    try:
        live=fields(env.sim.model._model);initial_qpos=env.sim.data.qpos.tolist();initial_goal=env.observe_generated_goal();require(not initial_goal['success'],'candidate solved at reset')
        actual_geometry={}
        for name,category in [('object',subject_category),(target,target_category)]:
            model=env.sim.model._model;obj=env.get_object(name);bid=int(env.sim.model.body_name2id(obj.root_body));actual_geometry[name]=[]
            for expected in boxes[category]:
                native=expected['name'].replace('source_probe',name);gid=int(env.sim.model.geom_name2id(native));require(int(model.geom_type[gid])==6 and int(model.geom_bodyid[gid])==bid,'source box body/type changed')
                require(np.allclose(model.geom_pos[gid],expected['center_m'],rtol=0,atol=1e-12) and np.allclose(model.geom_size[gid],expected['half_size_m'],rtol=0,atol=1e-12),'actual compiled source box pose/size changed')
                rot=placement._rotation(model.geom_quat[gid].tolist());require(np.allclose(rot,expected['rotation'],rtol=0,atol=1e-12),'actual source box orientation changed');actual_geometry[name].append(dict(name=native,id=gid,center_m=model.geom_pos[gid].tolist(),half_size_m=model.geom_size[gid].tolist(),rotation=rot))
        exports=export_native_model(env,a.output/'bundle/native-model',[lock['source_root']])
        write(a.output/'live-model-fields.json',live);write(a.output/'actual-source-boxes.json',actual_geometry)
        initial_rgb=contract.save_reset_rgb(obs,a.output/'initial-reset-rgb.npz')
    finally:wrapper.close();del wrapper,env;model=None;gc.collect()
    cpu=mujoco.MjModel.from_xml_path(exports[0]['path']);reloaded=fields(cpu);comparison=compare_models(SimpleNamespace(**live),SimpleNamespace(**reloaded));del cpu;gc.collect();require(comparison['status']=='pass','actual exported/recompiled model41 differs')
    comparison_ref=write(a.output/'native-comparison.json',dict(comparison,exported_mjcf=exports[0],source_live_fields=file_ref(a.output/'live-model-fields.json')));manifest['native_files']+=exports+[comparison_ref];write(a.output/'final-build-manifest.json',manifest)
    # Stage2checker controls, then fresh RESET real manipulation in one scene.
    wrapper,env,obs=new();rows=[];checker=[];error=None;native_step_original=None;instrumented_sim=None;substep_stream=None;active_phase=None
    try:
        model=env.sim.model._model;data=env.sim.data._data;robot=env.robots[0];site=int(robot.eef_site_id);controller=robot.controller
        require(fields(model)==live and data.qpos.tolist()==initial_qpos,'fresh native model/seeded reset differs')
        objects={name:env.get_object(name) for name in ('object',target)};bodies={name:int(env.sim.model.body_name2id(obj.root_body)) for name,obj in objects.items()};geoms={name:set(body_collision_bounds(model,data,bid)['geom_ids']) for name,bid in bodies.items()};joints={name:next(b for b in env._tg['binding_map'] if b['entity']==name)['joints'][0] for name in bodies}
        base=read_ref(lock['caps']);base=dict(base,profile_ref=verify_ref);robot_root=int(env.sim.model.body_name2id(robot.robot_model.root_body));derived=[contract.derive_native_profile(model,data,bid,robot_root,base) for bid in bodies.values()];profile=derived[0]
        for other in derived[1:]:
            for key,value in other['allowed_contact_depth_m'].items():profile['allowed_contact_depth_m'][key]=min(profile['allowed_contact_depth_m'].get(key,profile['max_penetration_m']),value)
        write(a.output/'candidate-physics-profile.json',profile)
        require(type(controller).__name__=='OperationalSpaceController' and controller.control_dim==6 and controller.use_delta and env.action_dim==7,'original fixed OSC/Panda candidate controller required')
        pads=robot.gripper.important_geoms;pad_ids=[[int(env.sim.model.geom_name2id(n)) for n in pads[key]] for key in ('left_fingerpad','right_fingerpad')]
        def observe(phase,action=None):
            goal=env.observe_generated_goal();physics=measure_native(model,data,list(bodies.values()));contacts=[];bilateral=[False,False];upward=0.
            for i in range(data.ncon):
                c=data.contact[i];pair={int(c.geom1),int(c.geom2)};force=np.zeros(6);mujoco.mj_contactForce(model,data,i,force);world=np.asarray(c.frame).reshape(3,3).T@force[:3]
                contacts.append(dict(pair=sorted(pair),geom1=int(c.geom1),geom2=int(c.geom2),signed_distance_m=float(c.dist),force_contact_frame=force.tolist(),contact_frame=np.asarray(c.frame).tolist(),contact_position_m=np.asarray(c.pos).tolist()))
                if pair&geoms['object']:
                    for side,ids in enumerate(pad_ids):
                        if pair&set(ids) and c.dist<=0 and force[0]>0:bilateral[side]=True
                    if pair&geoms[target]:upward+=float(world[2])*(1 if int(c.geom2) in geoms['object'] else -1)
            weld=model.body_weldid[bodies['object']];mass=float(np.sum(model.body_mass[model.body_weldid==weld]));weight=mass*abs(float(model.opt.gravity[2]))
            row=dict(phase=phase,action=action,time=float(data.time),qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),eef=data.site_xpos[site].tolist(),object_position=data.xpos[bodies['object']].tolist(),target_position=data.xpos[bodies[target]].tolist(),object_quaternion=data.xquat[bodies['object']].tolist(),goal=goal,grasped=bool(env._check_grasp(robot.gripper,objects['object'].contact_geoms)),gripper_contact=bool(env.check_contact(robot.gripper,objects['object'])),bilateral_pad_force=all(bilateral),target_support_load_ratio=upward/weight if weight else None,contacts=contacts,physics=physics,physical_checks=judge_native(physics,profile));rows.append(row);return row
        def step(action,phase):
            nonlocal active_phase
            active_phase=phase;wrapper.step(action);return observe(phase,np.asarray(action).tolist())
        def setup_hold():
            plan=contract.panda_initial_hold_plan(model,data,robot);result=contract.apply_initial_hold(plan,data,robot);require(result['status']=='supported','initial source gripper hold unsupported');return result
        def close_scene():
            nonlocal wrapper,env,model,data,robot,controller,objects,attached_start,native_step_original,instrumented_sim
            if instrumented_sim is not None:instrumented_sim.step=native_step_original
            native_step_original=instrumented_sim=None
            wrapper.close();wrapper=env=model=data=robot=controller=objects=attached_start=None;gc.collect()
        def refresh_bindings():
            nonlocal model,data,robot,site,controller,objects,bodies,geoms,joints,pad_ids
            model=env.sim.model._model;data=env.sim.data._data;robot=env.robots[0];site=int(robot.eef_site_id);controller=robot.controller
            require(fields(model)==live and data.qpos.tolist()==initial_qpos,'independent native case reset/model changed')
            objects={name:env.get_object(name) for name in ('object',target)};bodies={name:int(env.sim.model.body_name2id(obj.root_body)) for name,obj in objects.items()};geoms={name:set(body_collision_bounds(model,data,bid)['geom_ids']) for name,bid in bodies.items()};joints={name:next(b for b in env._tg['binding_map'] if b['entity']==name)['joints'][0] for name in bodies};pads=robot.gripper.important_geoms;pad_ids=[[int(env.sim.model.geom_name2id(n)) for n in pads[key]] for key in ('left_fingerpad','right_fingerpad')]
        target_bounds=body_collision_bounds(model,data,bodies[target]);obj_lower,obj_upper=placement.collision_bounds(boxes[subject_category])
        # Each reset has new live bindings; hard_reset replaces model/data/robot.
        # Deliberate installed states test checker semantics ONLY, no Oracle claim.
        for case_index,(name,delta,do_settle) in enumerate([('released_on_or_inside_target',[0.,0.,0.],True),('outside_target',[.3,0.,0.],True),('above_without_contact',[0.,0.,.18],False)]):
            if case_index:
                close_scene();wrapper,env,obs=new();refresh_bindings()
            setup_hold();destination=data.xpos[bodies[target]].copy();destination[2]=target_bounds['upper_m'][2]-obj_lower[2]+.008
            if family=='F03':destination[2]=data.xpos[bodies[target]][2]+certificate['lower_m'][2]-obj_lower[2]+.003
            destination+=np.asarray(delta);env.sim.data.set_joint_qpos(joints['object'],destination.tolist()+[1.,0.,0.,0.]);env.sim.data.set_joint_qvel(joints['object'],[0.]*6);env.sim.forward()
            if do_settle:
                for _ in range(100):step(np.array([0.]*6+[-1.]),'checker_only_settle')
            result=observe('checker_only_query');before=dict(qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),time=float(data.time),tracker=copy.deepcopy(vars(env._tg_bridge.tracker)));queries=[bool(env._check_success()) for _ in range(20)];after=dict(qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),time=float(data.time),tracker=copy.deepcopy(vars(env._tg_bridge.tracker)))
            checker.append(dict(name=name,scope='installed_native_state_checker_only_not_manipulation',expected_success=name=='released_on_or_inside_target',observed=result,pure=before==after and len(set(queries))==1,queries=queries))
        write(a.output/'checker-controls.json',checker)
        close_scene();wrapper,env,obs=new();refresh_bindings();require(not env._check_success(),'fresh Oracle starts successful');hold_setup=setup_hold();rows=[];reset_rgb=contract.save_reset_rgb(obs,a.output/'oracle-reset-rgb.npz')
        instrumented_sim=env.sim;native_step_original=instrumented_sim.step;native_step_source=file_ref(inspect.getfile(type(instrumented_sim).step));substep_stream=(a.output/'native-physics-substeps.jsonl').open('x');substep_count=0;substep_bad={};substep_dt=float(model.opt.timestep);substep_start_time=float(data.time)
        low_substeps=[];lift_streak=0;low_capture_complete=False
        def observed_native_step(*args,**kwargs):
            nonlocal substep_count,lift_streak,low_capture_complete
            require(env.sim is instrumented_sim and env.sim.data._data is data,'private step observer has stale reset bindings')
            before_time=float(data.time);before_qpos=data.qpos.tolist();native_step_original(*args,**kwargs)
            require(math.isclose(float(data.time)-before_time,substep_dt,rel_tol=1e-8,abs_tol=1e-12),'original simulator step count/timestep changed')
            substep_count+=1;physics=measure_native(model,data,list(bodies.values()));checks=judge_native(physics,profile)
            for check in checks:
                if check['status']!='pass':substep_bad[check['check_id']]=substep_bad.get(check['check_id'],0)+1
            observation=dict(index=substep_count,phase=active_phase,before_time=before_time,time=float(data.time),before_qpos=before_qpos,qpos=data.qpos.tolist(),qvel=data.qvel.tolist(),physics=physics,physical_checks=checks)
            substep_stream.write(canonical(observation)+'\n')
            if active_phase=='close' or (active_phase=='lift' and not low_capture_complete):
                bilateral=[False,False];contact_rows=[]
                for i in range(data.ncon):
                    c=data.contact[i];pair={int(c.geom1),int(c.geom2)}
                    if not pair&geoms['object']:continue
                    force=np.zeros(6);mujoco.mj_contactForce(model,data,i,force);contact_rows.append(dict(geom1=int(c.geom1),geom2=int(c.geom2),signed_distance_m=float(c.dist),force_contact_frame=force.tolist(),contact_frame=np.asarray(c.frame).tolist(),contact_position_m=np.asarray(c.pos).tolist()))
                    for side,ids in enumerate(pad_ids):
                        if pair&set(ids) and c.dist<=0 and force[0]>0:bilateral[side]=True
                low_substeps.append(dict(observation,actual_contacts=contact_rows,bilateral_pad_force=all(bilateral)))
                if active_phase=='lift':
                    lift_streak=lift_streak+1 if all(bilateral) else 0
                    if lift_streak*substep_dt>=.05:low_capture_complete=True
        instrumented_sim.step=observed_native_step
        observe('initial_reset')
        for _ in range(20):step(np.zeros(7),'initial_hold')
        for _ in range(20):step(np.array([0.]*6+[-1.]),'settle_open')
        object_rotation=data.xmat[bodies['object']].reshape(3,3).copy();start_rotation=data.site_xmat[site].reshape(3,3).copy();midpoint=np.mean([np.mean(data.geom_xpos[g],axis=0) for g in pad_ids],axis=0);offset=start_rotation.T@(midpoint-data.site_xpos[site]);jaw=start_rotation.T@(np.mean(data.geom_xpos[pad_ids[0]],axis=0)-np.mean(data.geom_xpos[pad_ids[1]],axis=0));jaw[2]=0;jaw/=np.linalg.norm(jaw)
        width=np.asarray(obj_upper)-obj_lower
        if family=='F02':
            grasp_plan=placement.rim_grasp_candidate(boxes[subject_category],'source_probe_g30');center=np.asarray(grasp_plan['center_local_m']);world_jaw=object_rotation@np.asarray(grasp_plan['jaw_axis_local'])
        else:
            center=(np.asarray(obj_lower)+obj_upper)/2;center[2]=obj_lower[2]+width[2]*.65;world_jaw=object_rotation[:,int(np.argmin(width[:2]))].copy();grasp_plan=dict(center_local_m=center.tolist(),scope='finite_source_collision_bounds_pinch_candidate_not_grasp_certificate')
        world_jaw[2]=0;world_jaw/=np.linalg.norm(world_jaw);local_z=np.array([0.,0.,1.]);world_z=-local_z;rotation=np.column_stack([world_jaw,np.cross(world_z,world_jaw),world_z])@np.column_stack([jaw,np.cross(local_z,jaw),local_z]).T
        grasp=data.xpos[bodies['object']]+object_rotation@center-rotation@offset;write(a.output/'grasp-candidate.json',dict(grasp_plan,eef_target_m=grasp.tolist(),eef_rotation=rotation.tolist(),actual_source_geometry=file_ref(a.output/'actual-source-boxes.json')))
        def move(position,grip,phase,count):
            for _ in range(count):
                action=np.zeros(7);action[:3]=np.clip((position-data.site_xpos[site])/np.asarray(controller.output_max)[:3],-1,1);angular,_=_rotation_error(rotation,data.site_xmat[site].reshape(3,3));action[3:6]=np.clip(angular/np.asarray(controller.output_max)[3:6],-1,1);action[-1]=grip;step(action,phase)
        move(grasp+np.array([0.,0.,.16]),-1,'approach',80);move(grasp,-1,'descend',80);move(grasp,1,'close',40);move(grasp+np.array([0.,0.,.22]),1,'lift',100);move(grasp+np.array([0.,0.,.22]),1,'grasp_hold',20)
        destination=data.xpos[bodies[target]].copy();carry=data.site_xpos[site].copy();carry[:2]+=destination[:2]-data.xpos[bodies['object']][:2];move(carry,1,'carry',100)
        target_top=body_collision_bounds(model,data,bodies[target])['upper_m'][2];bottom=body_collision_bounds(model,data,bodies['object'])['lower_m'][2];lower=data.site_xpos[site].copy();lower[2]+=target_top+.008-bottom;move(lower,1,'lower',80);move(lower,-1,'release',40);move(lower+np.array([0.,0.,.18]),-1,'retreat',80);move(lower+np.array([0.,0.,.18]),-1,'placed_hold',20)
        tail=[r for r in rows if r['phase']=='placed_hold'];held=[r for r in rows if r['phase']=='grasp_hold'];physical=not substep_bad and all(all(c['status']=='pass' for c in row['physical_checks']) for row in rows);placed=all(r['goal']['success'] and not r['grasped'] and not r['gripper_contact'] and r['target_support_load_ratio'] is not None and r['target_support_load_ratio']>=.5 for r in tail);grasped=all(r['grasped'] and r['bilateral_pad_force'] for r in held)
        parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=math.radians(5),damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=profile['max_penetration_m'],allowed_contact_depth_m=profile['allowed_contact_depth_m'],sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2),sweep_joint_step=math.radians(2))
        arm=[int(model.joint('robot0_joint'+str(i)).id) for i in range(1,8)];hand=[int(model.joint(n).id) for n in robot.gripper.joints];robot_joints=arm+hand;qids=[int(model.jnt_qposadr[j]) for j in robot_joints]
        def clone(row):
            value=mujoco.MjData(model);value.qpos[:]=row['qpos'];mujoco.mj_forward(model,value);return value
        by_phase=lambda phase:[r for r in rows if r['phase']==phase]
        keyposes=[]
        for role,phase in [('pregrasp','approach'),('grasp','grasp_hold'),('above_target','carry'),('release','lower'),('retreat','retreat')]:
            row=by_phase(phase)[-1];result=find_pose_witness(model,clone(row),site,robot_joints,row['eef'],parameters=parameters,seed=a.seed,target_rotation=rotation.tolist());keyposes.append(dict(role=role,phase=phase,result=result))
        approach=contract.check_continuous_approach(model,clone(by_phase('settle_open')[-1]),site,robot_joints,qids,by_phase('approach')+by_phase('descend'),parameters,sweep=check_local_sweep,forward=mujoco.mj_forward)
        closure=by_phase('close')[-1];lift_rows=by_phase('lift');loaded_rows=lift_rows+by_phase('grasp_hold')+by_phase('carry')+by_phase('lower')
        if closure['grasped'] and closure['bilateral_pad_force']:attachment_row=closure
        else:
            pairs=[(first,last) for first,last in zip(lift_rows,lift_rows[1:]) if all(r['grasped'] and r['bilateral_pad_force'] for r in (first,last))]
            attachment_row=pairs[0][1] if pairs else by_phase('grasp_hold')[-1]
        prefix_rows=[closure]+[r for r in loaded_rows if r['time']<=attachment_row['time']]
        prefix_sweep=placement.sweep_recorded_configurations(model,prefix_rows,list(bodies.values()),profile,parameters)
        attached_start=clone(attachment_row);arm_qids=[int(model.jnt_qposadr[j]) for j in arm];attached_segments=[];attached_planned=[r for r in loaded_rows if r['time']>attachment_row['time']]
        for recorded in attached_planned:
            attached_target=placement.arm_only_target(attached_start.qpos.tolist(),recorded['qpos'],arm_qids)
            result=check_attached_sweep(model,attached_start,site,arm,attached_target,object_joint_id=int(model.joint(joints['object']).id),pad_geom_groups=pad_ids,object_geom_ids=sorted(geoms['object']),gripper_root_body_id=int(env.sim.model.body_name2id(robot.gripper.root_body)),parameters=parameters)
            attached_segments.append(dict(phase=recorded['phase'],source_time=recorded['time'],result=result))
            if result['status']!='pass':break
            attached_start.qpos[:]=result['qpos'];mujoco.mj_forward(model,attached_start)
        attached=dict(status='pass' if len(attached_segments)==len(attached_planned) and all(r['result']['status']=='pass' for r in attached_segments) else 'unknown',segments=attached_segments,scope='continuous_piecewise_arm_only_targets_no_recorded_nonrobot_splicing')
        finite_pass=all(r['result']['status']=='pass' for r in keyposes) and all(r['result']['status']=='pass' for r in approach) and attached['status']=='pass' and prefix_sweep['status']=='pass'
        finite=write(a.output/'finite-paths.json',dict(schema_version='private_place_contain_finite_paths_v1',keyposes=keyposes,approach=approach,attached_carry=attached,recorded_full_scene_low_prefix=prefix_sweep,attachment_start_time=attachment_row['time'],parameters=parameters,status='pass' if finite_pass else 'unknown',scope='finite_pose_existence_robot_only_approach_and_alternative_rigid_carry_not_complete_solvability_or_dynamic_path_replay',qualified=False))
        substep_stream.flush();os.fsync(substep_stream.fileno());substep_stream.close();substep_stream=None
        require(math.isclose(substep_count*substep_dt,float(data.time)-substep_start_time,rel_tol=1e-8,abs_tol=1e-8),'private observer missed or inserted native integration steps')
        substep_receipt=write(a.output/'native-physics-substep-summary.json',dict(schema_version='private_native_substep_observations_v1',native_step_source=native_step_source,original_physics_timestep_s=substep_dt,original_native_steps=substep_count,observed_duration_s=float(data.time)-substep_start_time,original_step_count_agrees=math.isclose(substep_count*substep_dt,float(data.time)-substep_start_time,rel_tol=1e-8,abs_tol=1e-8),failed_check_counts=substep_bad,raw_states=file_ref(a.output/'native-physics-substeps.jsonl'),low_prefix_states=write(a.output/'native-low-prefix.json',low_substeps),low_prefix_completed=low_capture_complete,private_observer_only_no_added_step_forward_qpos_or_controller_change=True,scope='after_original_MjSim_step_native_states_contacts_no_extra_forward',qualified=False))
        loaded_duration=held[-1]['time']-by_phase('lift')[-1]['time'];placed_duration=tail[-1]['time']-by_phase('retreat')[-1]['time'];require(loaded_duration+1e-8>=1. and placed_duration+1e-8>=1.,'full independent loaded and placed hold seconds required')
        stability_caps=lock['stability_caps'];require(stability_caps==dict(translation_drift_m=.01,rotation_drift_rad=math.radians(5),tail_linear_speed_m_s=.02,tail_angular_speed_rad_s=.2,support_gap_m=.005),'shared engineering stability caps changed')
        object_dof=int(model.jnt_dofadr[int(model.joint(joints['object']).id)])
        def stable_hold(boundary,values):
            all_values=[boundary,*values];tail_values=[r for r in values if r['time']>=values[-1]['time']-.2-1e-8]
            q=boundary['object_quaternion'];metrics=dict(translation_drift_m=max(math.dist(r['object_position'],boundary['object_position']) for r in all_values),rotation_drift_rad=max(2*math.acos(min(1.,abs(sum(a*b for a,b in zip(q,r['object_quaternion']))))) for r in all_values),tail_linear_speed_m_s=max(math.hypot(*r['qvel'][object_dof:object_dof+3]) for r in tail_values),tail_angular_speed_rad_s=max(math.hypot(*r['qvel'][object_dof+3:object_dof+6]) for r in tail_values),observed_duration_s=values[-1]['time']-boundary['time'],tail_span_s=tail_values[-1]['time']-tail_values[0]['time'])
            return dict(status='pass' if metrics['observed_duration_s']+1e-8>=1. and metrics['tail_span_s']+1e-8>=.2 and all(metrics[k]<=stability_caps[k] for k in ('translation_drift_m','rotation_drift_rad','tail_linear_speed_m_s','tail_angular_speed_rad_s')) else 'unknown',measurements=metrics,caps=stability_caps)
        hold_stability=dict(loaded_grasp=stable_hold(by_phase('lift')[-1],held),placed_released=stable_hold(by_phase('retreat')[-1],tail));holds_stable=all(v['status']=='pass' for v in hold_stability.values())
        dynamic=dict(schema_version='private_place_contain_dynamic_v1',protocol_version='loaded_grasp_hold_after_lift_v2',loaded_grasp_hold_duration_s=loaded_duration,placed_hold_duration_s=placed_duration,hold_stability=hold_stability,native_physics_substeps=substep_receipt,family=family,seed=a.seed,status='pass' if physical and placed and grasped and finite_pass and holds_stable else 'unknown',finite_paths=finite,finite_paths_pass=finite_pass,physics_pass=physical,placed_released_load_observed=placed,grasp_bilateral_observed=grasped,rows=rows,initial_hold_setup=hold_setup,reset_rgb=reset_rgb,profile=file_ref(a.output/'candidate-physics-profile.json'),source_config=file_ref(a.output/'config.json'),source_catalog=file_ref(a.output/'catalog.json'),model_fields_sha256=hashlib.sha256(canonical(live).encode()).hexdigest(),scope='actual_fresh_reset_native_actions_grasp_transport_release_and_target_load_not_production_qualification',qualified=False)
        write(a.output/'oracle.json',dynamic)
    except Exception as exc:error=dict(type=type(exc).__name__,message=str(exc));write(a.output/'partial-observations.json',dict(error=error,rows=rows,checker=checker,qualified=False))
    finally:
        if instrumented_sim is not None:instrumented_sim.step=native_step_original
        instrumented_sim=native_step_original=None
        if substep_stream is not None:substep_stream.close()
        if wrapper is not None:wrapper.close()
        wrapper=env=model=data=robot=controller=objects=attached_start=None;gc.collect()
    # Fresh scene reset after prior scene destroyed; no second concurrent scene.
    wrapper,env,obs=new()
    try:fresh=dict(model_equal=fields(env.sim.model._model)==live,qpos_equal=env.sim.data.qpos.tolist()==initial_qpos,goal_false=not env._check_success())
    finally:wrapper.close();del wrapper,env;gc.collect()
    execution=dict(runtime_lock=lock['runtime_lock'],code_manifest=runtime['code_manifest'],isolation_manifest=runtime['isolation_manifest'],python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),helper=file_ref(__file__),placement=lock['placement'],contract=lock['contract'],startup_environment={k:os.environ.get(k) for k in ('CUDA_VISIBLE_DEVICES','MUJOCO_EGL_DEVICE_ID','MUJOCO_GL','PYOPENGL_PLATFORM','EGL_PLATFORM','LIBERO_CONFIG_PATH','PYTHONPATH','PYTHONHOME')},origins={name:file_ref(importlib.import_module(name).__file__) for name in ('task_generator.compiler','task_generator.geometry','task_generator.physics','task_generator.kinematics','runtime_plugins.tg_generated_env.native_domain','libero','robosuite','mujoco','numpy')})
    summary=dict(schema_version='place_contain_native_experiment_v1',family=family,source_goal=source,source_pair_categories=[subject_category,target_category],model_comparison=comparison_ref,fresh_reopen=fresh,checker_controls=file_ref(a.output/'checker-controls.json') if (a.output/'checker-controls.json').exists() else None,oracle=file_ref(a.output/'oracle.json') if (a.output/'oracle.json').exists() else None,error=error,execution=execution,source_lock=lock_ref,qualified=False,profile_enabled=False,training_started=False,scope='manual_source_pair_candidate_environment_checker_physics_and_finite_private_manipulation_experiment')
    read_ref(lock_ref);verify_runtime(lock['runtime_lock'],lock['repo_root']);write(a.output/'report.json',summary);print(canonical(dict(report=file_ref(a.output/'report.json'),family=family,oracle_status=read_ref(summary['oracle'])['status'] if summary['oracle'] else 'unknown',checker_cases=len(checker),error=error,qualified=False)))


if __name__=='__main__':main()
