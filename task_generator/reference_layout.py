"""Finite CPU source-composition layouts; never a production domain restriction."""
import copy
from task_proposer.contracts import require


def source_component_entities(config):
    entities=[row['id'] for row in config['definition']['entities']]
    if not config['definition'].get('composition'):return [entities]
    groups={}
    for entity in entities:
        prefix,separator,tail=entity.partition('_')
        require(prefix=='component' and separator and '_' in tail,'explicit source component entity mapping required')
        index,name=tail.split('_',1);require(index.isdigit() and name,'invalid reference component entity binding')
        groups.setdefault(int(index),[]).append(entity)
    require(sorted(groups)==list(range(len(groups))),'source component groups must be complete')
    return [groups[index] for index in sorted(groups)]


def install_reference_initialization(model,data,bindings,parameters):
    """Reconstruct declared pre-physics entity poses, never a displaced export state."""
    import math
    import mujoco
    rows={row['entity']:row for row in bindings}
    for parameter in parameters:
        row=rows[parameter['entity']];body=model.body(row['body']).id
        x,y,z=[v/2 for v in parameter['rpy_rad']]
        cx,sx,cy,sy,cz,sz=math.cos(x),math.sin(x),math.cos(y),math.sin(y),math.cos(z),math.sin(z)
        quat=[cx*cy*cz+sx*sy*sz,sx*cy*cz-cx*sy*sz,cx*sy*cz+sx*cy*sz,cx*cy*sz-sx*sy*cz]
        roots=[model.joint(name).id for name in row['joints'] if model.joint(name).type[0]==0]
        require(len(roots)<=1,'ambiguous source initialization root')
        if roots:
            joint=roots[0];adr=model.jnt_qposadr[joint];data.qpos[adr:adr+7]=[*parameter['position_m'],*quat]
            dof=model.jnt_dofadr[joint];data.qvel[dof:dof+6]=0
        else:
            require(model.body_parentid[body]==0,'fixed source root must be world-bound')
            model.body_pos[body]=parameter['position_m'];model.body_quat[body]=quat
        for setting in parameter.get('joints',[]):
            joint=model.joint(setting['joint_ref']).id
            data.qpos[model.jnt_qposadr[joint]]=sum(setting['range_rad_or_m'])/2
            data.qvel[model.jnt_dofadr[joint]]=0
    mujoco.mj_forward(model,data)


def audit_reference_fixture_goal_frames(config,native_catalog,changes):
    """Fail closed on explicit world goals needing a separate source transform."""
    moved={row['entity'] for row in changes};records=[]
    world_fields={'world_position_m','world_center_m','region_xy_lower_m','region_xy_upper_m','support_height_m','public_region'}
    def world_paths(value,path=''):
        result=[]
        if isinstance(value,dict):
            for key,child in value.items():
                pointer=path+'/'+key
                if key in world_fields or (key in ('frame','coordinate_frame','coordinate_system') and child=='world'):result.append(pointer)
                result.extend(world_paths(child,pointer))
        elif isinstance(value,list):
            for index,child in enumerate(value):result.extend(world_paths(child,path+'/'+str(index)))
        return result
    for condition in config['definition']['goal']['conditions']:
        bound={condition['subject'].split('.')[0]}
        if condition.get('target'):bound.add(condition['target'].split('.')[0])
        if not bound.intersection(moved):continue
        profile=native_catalog['profiles'][condition['profile_ref']];paths=world_paths(profile)
        require(not paths,'reference fixture goal needs explicit world-profile translation: '+condition['id']+' '+str(paths))
        records.append(dict(condition_id=condition['id'],profile_ref=condition['profile_ref'],fixture_entities=sorted(bound.intersection(moved)),explicit_world_fields=paths,basis='native_profile_has_no_explicit_world_goal_binding; original_body_local_or_joint_semantics_retained'))
    return records


def project_reference_fixture_mounts(config,model,data,bindings,*,source_geometry_refs):
    """Explicit reference workspace transplant; never rewrite production input.

    Place fixed-to-table fixture collision support on the actual table plane.
    Dynamic entities and body-local functional geometry are unchanged.
    """
    import math
    import numpy as np
    import mujoco
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    result=copy.deepcopy(config);rows={r['entity']:r for r in bindings};parameters={p['entity']:p for p in result['initialization_parameters']}
    positions=model.body_pos.copy();quaternions=model.body_quat.copy();spec=mujoco.mjtState.mjSTATE_INTEGRATION
    state=np.empty(mujoco.mj_stateSize(model,spec));mujoco.mj_getState(model,data,state,spec);changes=[]
    try:
        install_reference_initialization(model,data,bindings,result['initialization_parameters'])
        table=model.geom('table_collision').id;require(int(model.geom_type[table])==6,'source mounting needs actual box table support')
        frame=data.geom_xmat[table].reshape(3,3);normal=frame[:,2];origin=data.geom_xpos[table]+normal*model.geom_size[table,2]
        for relation in config['definition']['scene']['relations']:
            if relation['kind']!='fixed_to' or relation['target']!='workspace.table':continue
            entity=relation['subject'];row=rows[entity];body=model.body(row['body']).id
            require(model.body_parentid[body]==0 and not any(int(model.joint(n).type[0])==0 for n in row['joints']),'reference fixture mounting requires actual fixed root')
            measurements=[]
            for geom in native_physical_geoms(model,body):
                kind=int(model.geom_type[geom]);n=data.geom_xmat[geom].reshape(3,3).T@normal;size=model.geom_size[geom]
                center=float(normal@(data.geom_xpos[geom]-origin))
                if kind==2:lower=center-float(size[0])
                elif kind==3:lower=center-float(size[0]+abs(n[2])*size[1])
                elif kind==4:lower=center-float(np.linalg.norm(n*size))
                elif kind==5:lower=center-float(size[0]*np.linalg.norm(n[:2])+size[1]*abs(n[2]))
                elif kind==6:lower=center-float(np.abs(n)@size)
                elif kind==7:
                    mesh=int(model.geom_dataid[geom]);start=int(model.mesh_vertadr[mesh]);count=int(model.mesh_vertnum[mesh]);require(count>0,'actual mesh support vertices missing')
                    lower=center+float(np.min(np.asarray(model.mesh_vert[start:start+count])@n))
                else:raise ValueError('unsupported unbounded source fixture mounting geometry')
                require(math.isfinite(lower),'nonfinite actual fixture support projection')
                measurements.append(dict(geom=model.geom(geom).name,geom_type=kind,lower_along_table_normal_m=lower))
            require(measurements,'reference fixture collision support missing');delta=-min(r['lower_along_table_normal_m'] for r in measurements)
            if abs(delta)<=1e-12:continue
            parameter=parameters[entity];before=copy.deepcopy(parameter);translation=(normal*delta).tolist()
            parameter['position_m']=[a+b for a,b in zip(parameter['position_m'],translation)]
            changes.append(dict(entity=entity,original_initialization=before,projected_initialization=copy.deepcopy(parameter),translation_m=translation,table_frame=dict(position_m=origin.tolist(),rotation=frame.tolist()),native_geometry=measurements,source_geometry_refs=source_geometry_refs,scope='explicit_reference_workspace_transplant_not_original_benchmark_reset_or_production_rewrite'))
        return dict(config=result,changes=changes)
    finally:
        model.body_pos[:]=positions;model.body_quat[:]=quaternions;mujoco.mj_setState(model,data,state,spec);mujoco.mj_forward(model,data)


def find_reference_layout(model,data,bindings,component_entities,relations,*,max_penetration_m,grid_points=9,search=True,settle_duration_s=.1,preferred_translations=None,heartbeat=lambda:None):
    """Measure rigid XY placements with actual contacts and original support.

    The candidate grid derives from the actual table and scene bounds. Its miss
    is unknown, never unsupported. Every source body/joint is retained. Internal
    source cross-entity contacts are also checked. Component translations cannot
    repair internal source overlaps; full native admission remains separate.
    """
    import itertools,math
    import numpy as np
    import mujoco
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    from runtime_plugins.tg_generated_env.initialization import observe_workspace_support
    from task_generator.geometry import body_collision_bounds
    from task_generator.physics import static_cross_entity_contacts
    require(type(grid_points) is int and grid_points>=2 and math.isfinite(max_penetration_m) and max_penetration_m>=0,'explicit finite layout search protocol required')
    rows={row['entity']:row for row in bindings};flat=[entity for group in component_entities for entity in group]
    require(len(flat)==len(set(flat)) and set(flat)==set(rows),'complete disjoint source component entity partition required')
    table=int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_GEOM,'table_collision'));require(table>=0,'actual source arena table required')
    original_pos=model.body_pos.copy();original_quat=model.body_quat.copy();original=mujoco.MjData(model)
    spec=mujoco.mjtState.mjSTATE_INTEGRATION;state=np.empty(mujoco.mj_stateSize(model,spec));mujoco.mj_getState(model,data,state,spec)
    mujoco.mj_setState(model,original,state,spec);mujoco.mj_forward(model,original)
    body_ids={entity:int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_BODY,row['body'])) for entity,row in rows.items()}
    require(all(value>=0 for value in body_ids.values()),'source layout body missing')
    owners={};entity_geoms={};free={}
    for index,group in enumerate(component_entities):
        for entity in group:
            body=body_ids[entity];geoms=native_physical_geoms(model,body);entity_geoms[entity]=set(geoms)
            for geom in geoms:owners[geom]=index
            joints=[int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,name)) for name in rows[entity]['joints']]
            roots=[joint for joint in joints if model.jnt_type[joint]==0]
            require(len(roots)<=1,'ambiguous source free root');free[entity]=roots[0] if roots else None
            if not roots:require(int(model.body_parentid[body])==0,'fixed component root must be world-bound')
    static_contacts=None
    def install(deltas):
        nonlocal static_contacts
        model.body_pos[:]=original_pos;model.body_quat[:]=original_quat;mujoco.mj_setState(model,data,state,spec)
        for group,delta in zip(component_entities,deltas):
            shift=np.array([delta[0],delta[1],0.])
            for entity in group:
                joint=free[entity]
                if joint is None:model.body_pos[body_ids[entity]]+=shift
                else:
                    adr=int(model.jnt_qposadr[joint]);data.qpos[adr:adr+3]+=shift
        mujoco.mj_forward(model,data)
        static_contacts=static_cross_entity_contacts(model,data,list(body_ids.values()))
    def measure(active=None):
        nonlocal static_contacts
        if static_contacts is None:static_contacts=static_cross_entity_contacts(model,data,list(body_ids.values()))
        collisions=[];internal=[]
        measured_contacts=[dict(geom_pair=[int(c.geom1),int(c.geom2)],penetration_m=max(0.,-float(c.dist)),measurement='native_solver_contact') for c in data.contact[:data.ncon]]
        measured_contacts.extend(static_contacts)
        for contact in measured_contacts:
            a,b=contact['geom_pair'];oa,ob=owners.get(a),owners.get(b)
            if oa is None and ob is None:continue
            if active is not None and ((oa is not None and oa not in active) or (ob is not None and ob not in active)):continue
            if contact['penetration_m']<=max_penetration_m:continue
            row=dict(geoms=[model.geom(a).name,model.geom(b).name],depth_m=contact['penetration_m'],measurement=contact['measurement'])
            (internal if oa is not None and oa==ob else collisions).append(row)
        supports=[]
        for relation in relations:
            entity=relation['subject']
            if relation['kind']!='on' or relation['target']!='workspace.table':continue
            owner=next(i for i,group in enumerate(component_entities) if entity in group)
            if active is not None and owner not in active:continue
            supports.append(dict(entity=entity,satisfied=observe_workspace_support(model,data,entity_geoms[entity],table)))
        return dict(pass_=not collisions and not internal and all(row['satisfied'] for row in supports),cross_contacts=collisions,source_internal_contacts=internal,table_support=supports)
    entity_joints={int(model.joint(name).id) for row in bindings for name in row['joints']}
    obstacle_qpos=[];obstacle_dofs=[]
    for joint in range(model.njnt):
        if joint in entity_joints:continue
        kind=int(model.jnt_type[joint]);qa=int(model.jnt_qposadr[joint]);da=int(model.jnt_dofadr[joint])
        obstacle_qpos.extend(range(qa,qa+({0:7,1:4}.get(kind,1))))
        obstacle_dofs.extend(range(da,da+({0:6,1:3}.get(kind,1))))
    def settled_measure(active=None):
        measured=measure(active)
        if measured['cross_contacts'] or measured['source_internal_contacts']:return measured
        worst=[]
        for _ in range(math.ceil(settle_duration_s/model.opt.timestep)):
            # CPU placement treats the original robot as a fixed obstacle;
            # this is not an original-controller stability certificate.
            data.qpos[obstacle_qpos]=original.qpos[obstacle_qpos];data.qvel[obstacle_dofs]=0
            mujoco.mj_step(model,data)
            data.qpos[obstacle_qpos]=original.qpos[obstacle_qpos];data.qvel[obstacle_dofs]=0;mujoco.mj_forward(model,data)
            current=measure(active)
            if current['cross_contacts'] or current['source_internal_contacts']:
                worst.extend(current['cross_contacts']+current['source_internal_contacts']);break
        measured=measure(active)
        measured['robot_observation_mode']='fixed_original_reset_obstacle_not_controller_probe'
        measured['settle_duration_s']=float(data.time-original.time)
        measured['settle_cross_contacts']=worst
        measured['pass_']=measured['pass_'] and not worst
        return measured
    require(math.isfinite(settle_duration_s) and settle_duration_s>=0,'finite settling observation required')
    initial=settled_measure();attempts=0
    install([[0.,0.] for _ in component_entities])
    try:
        if initial['pass_']:return dict(status='pass',translations=[[0.,0.,0.] for _ in component_entities],initial=initial,selected=initial,samples_checked=1,reason='original_source_composition_layout_measured')
        if preferred_translations is not None:
            require(len(preferred_translations)==len(component_entities) and all(len(v)==3 and v[2]==0 and all(math.isfinite(x) for x in v) for v in preferred_translations),'finite rigid XY layout hint required')
            install(preferred_translations);hint=settled_measure()
            if hint['pass_']:return dict(status='pass',translations=preferred_translations,initial=initial,selected=hint,samples_checked=2,reason='prior_measured_layout_rechecked_with_source_reset_duration')
            install([[0.,0.] for _ in component_entities])
        if initial['source_internal_contacts']:return dict(status='unknown',translations=None,initial=initial,samples_checked=1,reason='source_internal_cross_entity_penetration_requires_source_repair')
        if not search:return dict(status='unknown',translations=None,initial=initial,samples_checked=1,reason='reference_layout_recorded_without_repair')
        rotation=data.geom_xmat[table].reshape(3,3);extent=np.abs(rotation)@model.geom_size[table];center=data.geom_xpos[table]
        pools=[]
        for group in component_entities:
            relevant=[entity for entity in group if any(r['subject']==entity and r['kind']=='on' and r['target']=='workspace.table' for r in relations)] or group
            bounds=[body_collision_bounds(model,original,body_ids[entity]) for entity in relevant]
            lower=np.min([row['lower_m'] for row in bounds],axis=0);upper=np.max([row['upper_m'] for row in bounds],axis=0);anchor=(lower+upper)/2
            axes=[]
            for axis in (0,1):
                lo=float(center[axis]-extent[axis]-anchor[axis]);hi=float(center[axis]+extent[axis]-anchor[axis])
                axes.append(sorted(set([0.,*np.linspace(lo,hi,grid_points).tolist()])))
            pool=[(x,y) for x,y in itertools.product(*axes)];pool.sort(key=lambda pair:pair[0]*pair[0]+pair[1]*pair[1]);pools.append(pool)
        chosen=[[0.,0.] for _ in component_entities];found=None;candidate_errors=[]
        def visit(index):
            nonlocal attempts,found
            for delta in pools[index]:
                heartbeat();chosen[index]=list(delta);attempts+=1;phase='install'
                try:
                    install(chosen)
                    # Unplaced components must not physically disturb a partial
                    # assignment during pruning. Settle only complete scenes.
                    phase='measure';measured=measure(set(range(index+1)))
                    if measured['cross_contacts'] or measured['source_internal_contacts']:continue
                    if index+1==len(pools):
                        phase='settle';measured=settled_measure()
                        if not measured['pass_']:continue
                        found=(copy.deepcopy(chosen),measured);return True
                except mujoco.FatalError as error:
                    candidate_errors.append(dict(stage=phase,error=str(error),translations=copy.deepcopy(chosen),status='unknown'))
                    model.body_pos[:]=original_pos;model.body_quat[:]=original_quat
                    mujoco.mj_setState(model,data,state,spec)
                    continue
                if visit(index+1):return True
            return False
        visit(0)
        if found:return dict(status='pass',translations=[[x,y,0.] for x,y in found[0]],initial=initial,selected=found[1],samples_checked=attempts,candidate_errors=candidate_errors,reason='finite_actual_collision_and_support_layout',scope='reference_candidate_not_environment_admission')
        return dict(status='unknown',translations=None,initial=initial,samples_checked=attempts,candidate_errors=candidate_errors,reason='finite_source_composition_layout_search_miss')
    finally:
        model.body_pos[:]=original_pos;model.body_quat[:]=original_quat;mujoco.mj_setState(model,data,state,spec);mujoco.mj_forward(model,data)


def validate_layout_settling_protocol(protocol, observations):
    """Require a measured original-entry or complete initial-hold time window."""
    import math
    duration=protocol['duration_s']
    require(math.isfinite(duration) and duration>0,'actual source settling protocol required')
    for row in observations:
        entry=row.get('initial',{}).get('time_s',-1)
        if math.isclose(entry,duration,rel_tol=0,abs_tol=1e-9):return
        hold=row.get('initial_hold',{});start=hold.get('initial_time_s');span=hold.get('duration_s')
        if not isinstance(start,(int,float)) or not isinstance(span,(int,float)):continue
        if not math.isfinite(start) or not math.isfinite(span) or start<0 or span<=0:continue
        rows=hold.get('rows',[])
        if not rows:continue
        end=rows[-1].get('time_s',-1)
        if math.isclose(start+span,duration,rel_tol=0,abs_tol=1e-9) and math.isclose(end,duration,rel_tol=0,abs_tol=1e-9):return
    require(False,'settling duration must match actual original adapter entry or complete initial hold observation')


def prepare_reference_layout_matrix(matrix_ref,build_refs,artifact_root,output,*,max_penetration_m,settling_protocol,grid_points=9,allow_initialization_override=False,layout_hints=None,heartbeat=lambda:None):
    """Check all actual compiled controls and version common composition layouts."""
    import math
    from pathlib import Path
    import mujoco
    import numpy as np
    from task_proposer.artifacts import read_ref,seal
    from .reference_variants import compose_reference_configs
    from .runtime_preparation import seal_prepared_source_matrix
    root=Path(artifact_root).resolve();out=Path(output).resolve();require(out.is_relative_to(root),'reference layout output escapes artifact root')
    require(isinstance(settling_protocol,dict) and math.isfinite(settling_protocol['duration_s']) and settling_protocol['duration_s']>0,'actual source settling protocol required')
    require(bool(settling_protocol.get('source_refs')),'source settling evidence required')
    observations=[read_ref(ref,root) for ref in settling_protocol['source_refs']]
    validate_layout_settling_protocol(settling_protocol,observations)
    matrix=read_ref(matrix_ref,root);native=read_ref(matrix['native_catalog_ref'],root);semantic=read_ref(matrix['annotations_ref'],root)
    configs={row['case_id']:read_ref(row['config_ref'],root) for row in matrix['cases']}
    sources=[configs[row['case_id']] for row in matrix['cases'] if row['variation']['kind']=='source']
    rows=[];measurements=[]
    for row in matrix['cases']:
        heartbeat();key=row['case_id'];config=configs[key];build_ref=build_refs[key];build=read_ref(build_ref,root)
        original_config=read_ref(build['config'],root)
        if original_config!=config:
            require(allow_initialization_override,'layout model/config source mismatch')
            old=copy.deepcopy(original_config);new=copy.deepcopy(config)
            old_initial=old.pop('initialization_parameters');new_initial=new.pop('initialization_parameters')
            require(old==new,'layout override must preserve all asset, geometry, robot, goal and source bindings')
            require({p['entity'] for p in old_initial}=={p['entity'] for p in new_initial},'layout override entity inventory changed')
        models=[ref for ref in build['native_files'] if ref['path'].endswith('/native-model/model.xml')];states=[ref for ref in build['native_files'] if ref['path'].endswith('/native-states.json')]
        require(len(models)==len(states)==1,'one actual compiled source model/reset required')
        read_ref(models[0],root,json_value=False);saved=read_ref(states[0],root)[0];model=mujoco.MjModel.from_xml_path(models[0]['path']);data=mujoco.MjData(model)
        require(len(saved)==1+model.nq+model.nv+model.na,'actual original flattened state layout mismatch')
        data.time=saved[0];data.qpos[:]=saved[1:1+model.nq];data.qvel[:]=saved[1+model.nq:1+model.nq+model.nv]
        if model.na:data.act[:]=saved[-model.na:]
        mujoco.mj_forward(model,data)
        install_reference_initialization(model,data,build['binding_map'],config['initialization_parameters'])
        composed=row['variation']['kind']=='composition';groups=source_component_entities(config) if composed else [[e['id'] for e in config['definition']['entities']]]
        measured=find_reference_layout(model,data,build['binding_map'],groups,config['definition']['scene']['relations'],max_penetration_m=max_penetration_m,grid_points=grid_points,search=composed,settle_duration_s=settling_protocol['duration_s'],preferred_translations=(layout_hints or {}).get(key),heartbeat=heartbeat)
        measured.update(case_id=key,source_build=build_ref,source_model=models[0],source_state=states[0],initialization_basis='config_pre_physics_poses_and_joints',input_config=row['config_ref'],compiled_config=build['config'],initialization_override=original_config!=config,settling_protocol=settling_protocol);measurements.append(measured);seal(out/'measurements',measured)
        updated=config;translations=[]
        if composed:
            components=[]
            for index,group in enumerate(groups):
                sid=config['definition']['references'][index]['structure_id'];matches=[]
                for source in sources:
                    source_sid=source['definition']['references'][0]['structure_id'];base=source_sid if source_sid.endswith(':composable-v1') else source_sid+':composable-v1'
                    if sid.startswith(base+':binding-'):matches.append(source)
                require(len(matches)==1,'reference component source must be unambiguous');source=matches[0];components.append(source)
                prefix='component_'+str(index)+'_';original={p['entity']:p for p in source['initialization_parameters']};actual={p['entity']:p for p in config['initialization_parameters']}
                require({name[len(prefix):] for name in group}==set(original),'component source inventory changed')
                deltas=[[a-b for a,b in zip(actual[name]['position_m'],original[name[len(prefix):]]['position_m'])] for name in group]
                require(all(all(math.isclose(a,b,rel_tol=0,abs_tol=1e-10) for a,b in zip(delta,deltas[0])) for delta in deltas),'source composition is not a rigid translation')
                shift=measured['translations'][index] if measured['status']=='pass' else [0.,0.,0.]
                translations.append([a+b for a,b in zip(deltas[0],shift)])
            value=compose_reference_configs(components,native,semantic,task_id=config['definition']['task_id'],translations=translations)
            updated=value['config'];native=value['native_catalog'];semantic=value['annotations']
            require(len(updated['definition']['entities'])==len(config['definition']['entities']),'source layout cannot drop entities')
        ref=seal(out/'configs',updated) if composed else row['config_ref']
        rows.append(dict(row,config_ref=ref,variation=dict(row['variation'],layout_status=measured['status'],component_translations_m=translations if composed else [[0,0,0]])))
        del model,data
    result=seal_prepared_source_matrix(dict(matrix,cases=rows),native,semantic,root,out/'inputs')
    evidence=seal(out/'receipts',dict(schema_version='actual_reference_layout_projection_v1',source_matrix=matrix_ref,matrix_ref=result,measurements=measurements,qualified=False,scope='finite_CPU_source_composition_layout_not_native_admission'))
    return dict(matrix_ref=result,layout_receipt_ref=evidence,status='pass' if all(row['status']=='pass' for row in measurements) else 'unknown',cases=len(rows))
