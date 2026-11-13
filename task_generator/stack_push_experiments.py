"""Disabled F04/F05 native experiment contracts; no family admission or simulator."""
import copy
import math
from task_proposer.contracts import require

PUSH_SOURCE_URL='https://github.com/Zxy-MLlab/LIBERO-PRO/blob/47aaa8038930bcdc84ab9ea2867e2ffc8039ab4a/libero/libero/bddl_files/libero_goal/push_the_plate_to_the_front_of_the_stove.bddl'
PUSH_SOURCE_SHA='26f22f8ad39a4b2b344b049115c45661a877fa0b4821fb78246725e7e87d8c0b'


def prepare_candidate(template, source_catalog, assets, *, family, support_height_m, pusher_geoms):
    require(family in ('F04','F05'), 'stack/push experiment family required')
    require(type(support_height_m) in (int,float) and math.isfinite(support_height_m), 'measured support height required')
    config=copy.deepcopy(template);catalog=copy.deepcopy(source_catalog)
    names=['a','b'] if family=='F04' else ['a'];selected={};bindings=[];initial=[]
    refs=set()
    for name in names:
        asset=copy.deepcopy(assets['manifest:robosuite/Stack/'+('cubeA' if name=='a' else 'cubeB')])
        measured=asset.get('measured_source_geometry',{});sizes=measured.get('size_m',[])
        require(len(sizes)==3 and all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in sizes)
                and measured.get('body_mass_kg',0)>0 and len(measured.get('lower_m',[]))==3,
                'actual measured source geometry/mass required')
        require(asset.get('source_refs') and asset.get('source_hashes') and asset.get('procedural_xml'), 'locked source asset closure required')
        refs.update(asset['source_refs'])
        asset.update(status='candidate_only',pending_calibration_reason='New family native experiment, no calibrated/qualified profile.')
        key=f'experiment:{family}:source:{name}';selected[key]=asset
        bindings.append(dict(entity=name,asset_ref=asset['asset_ref'],manifest_id=key))
        xy=([0.,-.12] if name=='a' else [.12,.12]) if family=='F04' else [-.04,0.]
        initial.append(dict(entity=name,position_m=[*xy,support_height_m-measured['lower_m'][2]],rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]))
    if family=='F05':refs.add(PUSH_SOURCE_URL)
    refs=sorted(refs);verify=f'verify:{family}:native_experiment_v1';checker=f'checker:{family}:native_experiment_v1';leaf=f'goal:{family}:native_experiment_v1';structure=f'structure:{family}:native_experiment_v1'
    task=config['definition'];task.update(task_id='diagnostic_'+family.lower()+'_source_stack_v1',family=family,purpose='coverage',gap_id='experiment:'+family,
        instruction='Stack source cube a on source cube b and release it.' if family=='F04' else 'Push source cube a along its support table into the target region without grasping or lifting it.')
    task['learning_intent'].update(question='Actual native environment and finite private controller/path candidate, not an LLM task proposal.',condition_delta='New separated source Stack layout and family-specific goal/process.',observable_evidence='Source-bound RGB, model41, physics, native contacts/actions and finite candidate outcomes.')
    predicate='stack_stable' if family=='F04' else 'pushed_to_region'
    task['references']=[dict(structure_id=structure,source_refs=refs,changes=['Diagnostic generated task from faithful source assets; not complete source task coverage or qualification.'],role_bindings=[dict(role=name,entities=[name]) for name in names])]
    task['entities']=[dict(id=name,asset_ref=selected[bindings[index]['manifest_id']]['asset_ref'],role='target',affordance_refs=['source:stackable' if family=='F04' else 'source:rigid_pushable']) for index,name in enumerate(names)]
    task['scene'].update(relations=[dict(kind='on',subject=name,target='workspace.table') for name in names],layout_intent='Initially separated source objects on the measured table, goal false.')
    task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='goal_a',predicate=predicate,subject='a',target='b' if family=='F04' else 'workspace.push_goal',profile_ref=leaf)],order_edges=[],process_constraints=[],checker_profile=checker)
    common_profiles={}
    original_ids={'runtime':config['runtime_profile'],'workspace':task['scene']['workspace_profile'],'init':task['initialization']['profile_ref']}
    for kind,old in original_ids.items():
        profile=copy.deepcopy(source_catalog.get('profiles',{}).get(old,{}))
        profile.update(source_refs=sorted(set(profile.get('source_refs',[]))|set(refs)),calibration_status='pending',scope='family_specific_diagnostic_source_geometry_or_fixed_Panda_not_F01_qualification')
        profile.pop('calibration_refs',None);profile.pop('enabled',None)
        common_profiles[kind+':'+family+':native_experiment_v1']=profile
    task['scene']['workspace_profile']='workspace:'+family+':native_experiment_v1'
    task['initialization']['profile_ref']='init:'+family+':native_experiment_v1'
    task['runtime_profile']='runtime:'+family+':native_experiment_v1'
    task['verification_profile']=verify;config.update(asset_bindings=bindings,initialization_parameters=initial,verification_profile=verify,checker_profile=checker,runtime_profile=task['runtime_profile'])
    config['parameter_sources']=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Explicit private diagnostic layout; z bound to measured source lower collider and source table profile, independently verified in native model.')]
    catalog['assets']=selected;catalog['structures']={structure:dict(family=family,roles=names,predicates=[predicate],source_refs=refs,max_conditions=1)}
    catalog['profiles']=common_profiles
    profiles=catalog['profiles']
    for key in (verify,checker):profiles[key]=dict(source_refs=refs,calibration_status='pending',enabled=False,scope='diagnostic_native_experiment_only')
    if family=='F04':
        profiles[leaf]=dict(support_geom='b_g0',base_support_geom='table_collision',support_criterion='center_of_mass_contact_v1',support_tolerance_m=.002,support_margin_m=0.,min_support_up_dot=.99,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02,stable_duration_s=.2,max_penetration_m=.001,source_refs=refs,calibration_status='pending',scope='unchanged_historical_stack_diagnostic_parameters_not_calibration')
    else:
        require(pusher_geoms and len(set(pusher_geoms))==len(pusher_geoms) and all(isinstance(v,str) and v for v in pusher_geoms), 'actual named source pusher geoms required')
        process='process:F05:physics_step_push_experiment_v1';task['goal']['process_constraints']=[process]
        catalog['structures'][structure].update(source_benchmark_reference=PUSH_SOURCE_URL,source_bddl_sha256=PUSH_SOURCE_SHA,source_goal='On plate_1 main_table_stove_front_region',source_goal_scope='source_terminal_only_does_not_prove_pushing_process',candidate_substitutions='source Stack cubeA instead of plate; new XY region instead of stove-relative source region; explicit non-grasp process added')
        profiles[leaf]=dict(region_xy_lower_m=[.08,-.06],region_xy_upper_m=[.20,.06],require_released=True,process_profile=process,source_refs=refs,calibration_status='pending',region_provenance=dict(kind='candidate_design',scope='new private diagnostic XY target, not original benchmark coordinates'),public_goal_visibility='not_supplied_diagnostic_only',task_delivery_status='blocked_until_normal_public_instruction_or_visible_goal_region')
        profiles[process]=dict(type='native_push_monitor_v1',support_height_m=support_height_m,max_lift_m=.005,pusher_geoms=list(pusher_geoms),observation_cadence='physics_step',min_push_force_n=0.,source_refs=refs,calibration_status='pending',scope='explicit_diagnostic_process_constraint_not_enabled_threshold')
    return config,catalog


def summarize_candidate(family, rows, *, expected_phases, process_valid=None):
    require(family in ('F04','F05') and rows, 'nonempty native family observations required')
    require(expected_phases and len(set(expected_phases))==len(expected_phases), 'explicit nonempty ordered phase contract required')
    require(all(type(row.get('time')) in (int,float) and math.isfinite(row['time']) and type(row.get('goal')) is bool and type(row.get('physics_pass')) is bool for row in rows), 'typed finite native raw observations required')
    require(all(b['time']>a['time'] for a,b in zip(rows,rows[1:])), 'strict native control time order required')
    phases=[]
    for row in rows:
        if not phases or phases[-1]!=row['phase']:phases.append(row['phase'])
    complete=phases==expected_phases
    physics=all(row['physics_pass'] for row in rows)
    candidate=complete and not rows[0]['goal'] and rows[-1]['goal'] and (family!='F05' or process_valid is True)
    return dict(schema_version='stack_push_experiment_summary_v1',family=family,status='fail' if not physics else 'pass' if candidate else 'unknown',candidate_complete=complete,physics_status='pass' if physics else 'fail',observed_goal_at_end=rows[-1]['goal'],process_valid=process_valid,observed_steps=len(rows)-1,qualified=False,profile_enabled=False,oracle_scope='finite_recorded_dynamic_candidate_only_not_full_solvability_or_environment_qualification')


def position_reference(start,target,step,count):
    """Finite controller candidate interpolation; never edits model/state/limits."""
    require(type(count) is int and count>0 and type(step) is int and 1<=step<=count,'positive bounded phase step/count required')
    require(len(start)==len(target)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in list(start)+list(target)), 'finite actual Cartesian start/target required')
    ratio=step/count;weight=ratio*ratio*(3.-2.*ratio)
    return [float(a+(b-a)*weight) for a,b in zip(start,target)]


def evaluate_push_history(samples, *, support_height_m, max_lift_m):
    """Recompute necessary planar/contact evidence; never trust monitor status."""
    require(samples,'nonempty actual physics-step pushing observations required')
    seen=False;violated=False;supported=True;prior=None
    for row in samples:
        now=row['time'];process=row['process'];forces=row['forces']
        require(type(now) in (int,float) and math.isfinite(now) and (prior is None or now>=prior),'native physics-step times must be finite and ordered')
        prior=now
        require(all(type(process[k]) is bool for k in ('table_contact','grasped','contact_push')),'actual typed contact/grasp observations required')
        require(type(process['bottom_height_m']) in (int,float) and math.isfinite(process['bottom_height_m']),'actual finite push body bottom required')
        require(all(type(forces[k]) in (int,float) and math.isfinite(forces[k]) and forces[k]>=0 for k in ('support_normal_force_n','pusher_normal_force_n')),'actual finite nonnegative native contact forces required')
        require(process['contact_push']==(forces['pusher_normal_force_n']>0),'native contact-push flag contradicts actual force')
        seen=seen or (process['contact_push'] and not process['grasped'])
        violated=violated or process['grasped'] or process['bottom_height_m']-support_height_m>max_lift_m
        supported=supported and process['table_contact']
    return dict(valid=bool(seen and not violated and supported),contact_observed=seen,violated=bool(violated),continuous_table_contact=bool(supported),samples=len(samples),scope='necessary_physics_step_process_observations_not_full_qualification')


def push_open_ctrl_targets(plan, *, feature_m):
    """Prospective intermediate source-servo aperture, not a joint-limit change."""
    require(plan.get('status')=='supported' and type(feature_m) in (int,float) and math.isfinite(feature_m) and feature_m>0,'supported actual source gripper plan/feature required')
    ranges=plan.get('actuator_ctrlrange',[]);require(len(ranges)==2,'two actual source servo ranges required')
    values=[];extents=[];signs=[]
    for bounds in ranges:
        require(len(bounds)==2 and all(type(x) in (int,float) and math.isfinite(x) for x in bounds),'finite actual source servo range required')
        low,high=bounds
        require((low==0 and high>0) or (high==0 and low<0),'unsupported source signed finger servo range')
        extents.append(max(abs(low),abs(high)));signs.append(1. if low==0 else -1.)
    require(signs==[1.,-1.] and math.isclose(extents[0],extents[1],rel_tol=0,abs_tol=1e-12),'source mirrored Panda finger range required')
    width=.75*extents[0]
    require(2*width>feature_m+2e-5,'source aperture cannot fit actual target with numerical clearance')
    return [sign*width for sign in signs]


def with_pose_domain(config,catalog, *, xy_radius_m,yaw_radius_rad):
    """A separate candidate layout domain, never retroactive repeat coverage."""
    require(config['definition']['family']=='F04','pose-repeat experiment currently supports F04 only')
    require(type(xy_radius_m) in (int,float) and 0<xy_radius_m<=.005 and type(yaw_radius_rad) in (int,float) and 0<yaw_radius_rad<=.05,'explicit small diagnostic pose domain required')
    result=copy.deepcopy(config);profiles=copy.deepcopy(catalog)
    result['definition']['task_id']+='_pose_domain_v1'
    result['definition']['initialization']['allowed_vary']=['object_xy','object_yaw']
    for row in result['initialization_parameters']:
        row['position_radius_m']=xy_radius_m;row['rotation_radius_rad']=yaw_radius_rad
    ref=result['definition']['initialization']['profile_ref']
    profiles['profiles'][ref]['pose_domain_provenance']=dict(kind='candidate_design',position_radius_m=xy_radius_m,yaw_radius_rad=yaw_radius_rad,source='new bounded diagnostic layout variation, not a source-benchmark numerical claim')
    result['parameter_sources'][0]['explanation']='New candidate-design bounded XY disk/yaw initialization domain; actual sampled native poses and seeds are saved, asset/robot/physics unchanged.'
    return result,profiles


def joint_delta_action(current,target,output_max):
    """Actual fixed JointPosition delta scaling; returns values, never state edits."""
    require(len(current)==len(target)==len(output_max)==7,'actual seven-joint native controller required')
    require(all(type(x) in (int,float) and math.isfinite(x) for x in list(current)+list(target)+list(output_max)) and all(x>0 for x in output_max),'finite native joint delta scaling required')
    raw=[(b-a)/scale for a,b,scale in zip(current,target,output_max)]
    return dict(action=[max(-1.,min(1.,value)) for value in raw]+[0.],unclipped_joint_action=raw,clipped=[abs(value)>1 for value in raw],scope='actual_native_position_delta_reference_not_qpos_state_replay')


def evaluate_floor_support(samples, *, feature_m,support_height_m,max_lift_m,max_penetration_m):
    """Versioned spatial support-band diagnostic; never changes native checker."""
    require(type(feature_m) in (int,float) and math.isfinite(feature_m) and feature_m>0 and type(max_penetration_m) in (int,float) and math.isfinite(max_penetration_m) and max_penetration_m>=0,'actual source feature/existing penetration cap required')
    strict=evaluate_push_history(samples,support_height_m=support_height_m,max_lift_m=max_lift_m)
    floor=max(1e-5,1e-4*feature_m);spatial=True;forces=False;gaps=[];velocities=[]
    for row in samples:
        geometry=row.get('support_geometry',{});velocity=row.get('support_normal_velocity_m_s')
        require(type(velocity) in (int,float) and math.isfinite(velocity),'actual finite support-normal velocity required')
        require(type(geometry.get('com_inside')) is bool and type(geometry.get('bottom_gap_m')) in (int,float) and math.isfinite(geometry['bottom_gap_m']) and type(geometry.get('support_up_dot')) in (int,float) and math.isfinite(geometry['support_up_dot']),'actual bound source table geometry/COM support required')
        gap=geometry['bottom_gap_m'];gaps.append(gap);velocities.append(abs(velocity))
        spatial=spatial and geometry['com_inside'] and geometry['support_up_dot']>0 and -max_penetration_m<=gap<=floor
        forces=forces or row['forces']['support_normal_force_n']>0
    return dict(schema_version='push_source_table_geometry_floor_diagnostic_v1',valid=bool(strict['contact_observed'] and not strict['violated'] and spatial and forces),strict_contact_history=strict,geometry_floor_m=floor,source_feature_m=feature_m,spatial_support_band_complete=bool(spatial),positive_source_support_force_observed=bool(forces),max_gap_m=max(gaps),min_gap_m=min(gaps),max_abs_support_normal_velocity_m_s=max(velocities),qualified=False,profile_enabled=False,scope='versioned_source_table_box_COM_contact_band_diagnostic_not_core_checker_or_full_stability_qualification')


def support_normal_velocity(free_qvel,table_geometry):
    """Use the actual source-table unit normal, independent of report variables."""
    normal=table_geometry.get('top_normal')
    require(isinstance(normal,list) and len(normal)==3 and len(free_qvel)==6 and all(type(x) in (int,float) and math.isfinite(x) for x in normal+list(free_qvel)),'actual table geometry normal and native free velocity required')
    require(math.isclose(sum(x*x for x in normal),1.,rel_tol=0,abs_tol=1e-8),'actual source table normal must be a unit vector')
    return sum(a*b for a,b in zip(free_qvel[:3],normal))


def joint_reference_reached(current,target, *, tolerance_rad):
    """Pace prospective robot targets from measured joints, never ease checks."""
    require(len(current)==len(target)==7 and type(tolerance_rad) in (int,float) and math.isfinite(tolerance_rad) and tolerance_rad>0,'seven finite joints and positive tracking tolerance required')
    require(all(type(x) in (int,float) and math.isfinite(x) for x in list(current)+list(target)),'finite actual joint tracking values required')
    return max(abs(a-b) for a,b in zip(current,target))<=tolerance_rad
