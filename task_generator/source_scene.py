"""Read complete source BDDL instance inventories without goal-only filtering."""
import hashlib
import re
from task_proposer.contracts import require


def parse_source_scene(text,source_ref):
    tokens=re.findall(r'\(|\)|[^\s()]+',re.sub(r';[^\n]*','',text));stack=[];root=[]
    for token in tokens:
        if token=='(':
            node=[];(stack[-1] if stack else root).append(node);stack.append(node)
        elif token==')':require(bool(stack),'unbalanced source BDDL');stack.pop()
        else:require(bool(stack),'source BDDL token outside expression');stack[-1].append(token)
    require(not stack and len(root)==1 and root[0][0]=='define','invalid source BDDL')
    sections={s[0]:s[1:] for s in root[0][1:] if isinstance(s,list)}
    instances=[]
    for kind in ('fixtures','objects'):
        values=sections.get(':'+kind,[]);pending=[]
        i=0
        while i<len(values):
            if values[i]=='-':
                require(pending and i+1<len(values),'invalid typed source instance list')
                instances.extend(dict(name=name,category=values[i+1],kind=kind[:-1]) for name in pending);pending=[];i+=2
            else:pending.append(values[i]);i+=1
        require(not pending,'untyped source instances')
    regions=[]
    for r in sections.get(':regions',[]):
        fields={v[0]:v[1:] for v in r[1:]}
        ranges=fields.get(':ranges',[[]])[0]
        yaw=fields.get(':yaw_rotation',[[[0.,0.]]])[0]
        while yaw and isinstance(yaw[0],list):yaw=yaw[0]
        regions.append(dict(name=r[0],target=fields[':target'][0],ranges=[[float(x) for x in bounds] for bounds in ranges],yaw_rotation=[float(x) for x in yaw]))
    return dict(schema_version='source_scene_inventory_v1',source_ref=source_ref,source_sha256=hashlib.sha256(text.encode()).hexdigest(),problem=sections['problem'][0],instances=instances,regions=regions,initial_relations=sections.get(':init',[]),goal=sections.get(':goal',[]),objects_of_interest=sections.get(':obj_of_interest',[]),source_text=text)


def inspect_source_assets(categories):
    """Installed source factory/file inventory; no model or environment creation."""
    import inspect
    from pathlib import Path
    from runtime_plugins.tg_generated_env import native_benchmark
    import importlib
    factory=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs.objects').get_object_fn
    rows={}
    for category in sorted(set(categories)):
        obj=factory(category)(name='source_probe');folder=Path(obj.folder)
        files={Path(obj.file).resolve()}
        for element in obj.asset.iter():
            for attribute in ('file','fileleft','fileright','fileup','filedown','filefront','fileback'):
                if element.get(attribute):
                    path=Path(element.get(attribute));files.add((path if path.is_absolute() else folder/path).resolve())
        template=lambda name:name.replace('source_probe','{entity}')
        rows[category]=dict(category=category,source_xml=str(Path(obj.file).resolve()),factory_file=str(Path(inspect.getfile(type(obj))).resolve()),source_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)},native_binding=dict(body=template(obj.root_body),joints=[template(x) for x in obj.joints],geoms=[template(x) for x in obj.contact_geoms],sites=[template(x) for x in sorted(set(obj.sites)|{s.get('name') for s in obj.get_obj().iter('site') if s.get('name')})]),bottom_offset_m=list(map(float,obj.bottom_offset)),top_offset_m=list(map(float,obj.top_offset)),rotation=getattr(obj,'rotation',None),rotation_axis=getattr(obj,'rotation_axis',None))
    return rows


def native_quaternion_rpy(quaternion):
    """Convert the quaternion actually assigned to MuJoCo, in native wxyz order."""
    import math
    require(len(quaternion)==4 and all(math.isfinite(v) for v in quaternion),'finite native quaternion required')
    norm=math.sqrt(sum(v*v for v in quaternion));require(norm>0,'nonzero native quaternion required')
    w,x,y,z=[v/norm for v in quaternion]
    return [math.atan2(2*(w*x+y*z),1-2*(x*x+y*y)),math.asin(max(-1.,min(1.,2*(w*y-z*x)))),math.atan2(2*(w*z+x*y),1-2*(y*y+z*z))]


def inspect_source_scene_poses(scene,source_assets):
    """Use the installed benchmark sampler exactly as its native reset consumes it."""
    import importlib,inspect
    from pathlib import Path
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    base=native_benchmark().__name__.rsplit('.',1)[0]
    regions_module=importlib.import_module(base+'.envs.regions')
    objects_module=importlib.import_module(base+'.envs.objects')
    native_sampler=importlib.import_module(base+'.envs.regions.base_region_sampler')
    instances={r['name']:r for r in scene['instances']};regions={r['target']+'_'+r['name']:r for r in scene['regions']}
    placements={r[1]:regions[r[2]] for r in scene['initial_relations'] if r[0].lower()=='on' and r[2] in regions}
    result={};rng=np.random.get_state()
    try:
        for name,instance in instances.items():
            if instance['category'] in ('table','floor'):continue
            region=placements[name];asset=source_assets[instance['category']]
            if instance['kind']=='fixture':
                cls=regions_module.MultiRegionRandomSampler;rotation=region.get('yaw_rotation',[0.,0.]);axis='z'
            else:
                cls=regions_module.get_region_samplers(scene['problem'].lower(),instances[region['target']]['category'])
                rotation=asset['rotation'];axis=asset['rotation_axis']
            # Choose a nominal source draw, without disturbing global randomness.
            def midpoint(value):
                if isinstance(value,dict):return {k:midpoint(v) for k,v in value.items()}
                if isinstance(value,(list,tuple)):return [sum(value)/len(value)]*2
                return value
            sampler=cls.__new__(cls);sampler.rotation=midpoint(rotation);sampler.rotation_axis=axis
            np.random.seed(0);quat=sampler._sample_quat()
            obj=objects_module.get_object_fn(instance['category'])(name='source_pose_probe')
            if hasattr(obj,'init_quat'):quat=native_sampler.quat_multiply(quat,obj.init_quat)
            path=Path(inspect.getfile(cls)).resolve()
            result[name]=dict(native_quaternion_wxyz=list(map(float,quat)),rpy_rad=native_quaternion_rpy(quat),sampler_class=cls.__name__,sampler_source=dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest()),scope='actual_sampler_output_as_native_reset_assigns_it')
    finally:np.random.set_state(rng)
    return result


def import_scene_backgrounds(catalog,annotations,config,scene,source_assets,*,core_instances,workspace_translation_m,source_poses):
    """Preserve every source instance when transplanting an explicit scene workspace.

    Source floor/table is an arena, not a fabricated movable asset. The caller
    supplies and records the workspace translation; this is not original-world
    replay. Every nonarena instance must have a source asset adapter.
    """
    import copy
    import math
    from .catalog_projection import record_sha256
    from .config import resolve_bindings
    from task_proposer.contracts import validate_document
    n=copy.deepcopy(catalog);a=copy.deepcopy(annotations);c=copy.deepcopy(config);task=c['definition']
    source_names={r['name']:r for r in scene['instances']};require(set(core_instances)<=set(source_names),'unknown core source instance')
    nonarena=[r for r in scene['instances'] if r['category'] not in ('table','floor')]
    names=dict(core_instances);regions={r['target']+'_'+r['name']:r for r in scene['regions']}
    placements={r[1]:regions[r[2]] for r in scene['initial_relations'] if r[0].lower()=='on' and r[2] in regions}
    for instance in nonarena:
        name=instance['name'];row=source_assets[instance['category']]
        require(not row.get('measurement_error'),'source instance geometry unavailable: '+name)
        if name in names:continue
        require(row.get('native_kind','object')==('fixture' if instance['kind']=='fixture' else 'object'),'source fixture factory kind mismatch')
        if instance['kind']=='object':require(len(row['native_binding']['joints'])==1 and row['native_binding']['joints'][0].endswith('_joint0'),'background dynamic articulation adapter required: '+name)
        mid='manifest:source_scene/'+record_sha256(dict(category=row['category'],source_hashes=row['source_hashes']))
        physical='physical:source_scene/'+mid.split('/')[-1]
        asset={k:copy.deepcopy(row[k]) for k in ('category','source_xml','source_hashes','native_binding','source_refs','measured_source_envelope')}
        asset.update(asset_ref='asset:source_scene/'+mid.split('/')[-1],native_kind=row.get('native_kind','object'),native_parts=dict(surface=dict(kind='body',name=row['native_binding']['body'])),status='candidate_only',enabled=False,calibration_status='pending',calibration_refs=[],pending_calibration_reason='New complete-source background scope requires real geometry and calibration checks.',collision_geometry=True,runtime_compatible=True,units='m_kg_s',unit_source_ref='https://mujoco.readthedocs.io/en/3.3.0/overview.html#modeling')
        parts=[dict(name='body',kind='body',native_kind='body',native_ref=row['native_binding']['body'],affordances=[],profile_ref=physical)]
        if row.get('scalar_joints'):
            asset['scalar_joints']=copy.deepcopy(row['scalar_joints'])
            parts.extend(dict(name=j['joint_ref'],kind='joint',native_kind='joint',native_ref=j['joint_ref'],affordances=[],profile_ref=physical,unit='m' if j['joint_type']=='slide' else 'rad') for j in row['scalar_joints'])
        asset['semantic_parts']=parts;n['assets'][mid]=asset;digest=record_sha256(asset)
        a['assets'][mid]=dict(native_sha256=digest,semantics=dict(source_ref=scene['source_ref'],affordances=[],physical_definition_ref=physical,native_orientation_rpy_rad=[0,0,0],allowed_vary=['object_xy','object_yaw'],parts=parts))
        a['profiles'][physical]=dict(native_kind='asset',native_ref=mid,native_sha256=digest,profile=dict(id=physical,kind='physical',summary='Complete original source background collision asset; no functional affordance inferred.',source_refs=asset['source_refs']),parameter_domains=[],locked_constraints=['Original source asset bytes and geometry; calibration pending.'])
        names[name]=name;task['entities'].append(dict(id=name,asset_ref=asset['asset_ref'],role='distractor',affordance_refs=[]))
        c['asset_bindings'].append(dict(entity=name,asset_ref=asset['asset_ref'],manifest_id=mid))
        c['initialization_parameters'].append(dict(entity=name,position_m=[0,0,0],rpy_rad=[0,0,0],position_distribution='uniform_disk_xy',rotation_distribution='uniform_yaw',position_radius_m=0.,rotation_radius_rad=0.,joints=[dict(joint_ref=j['joint_ref'].format(entity=name),distribution='constant',range_rad_or_m=[0.,0.]) for j in row.get('scalar_joints',[])]))
        task['scene']['relations'].append(dict(kind='fixed_to' if instance['kind']=='fixture' else 'on',subject=name,target='workspace.table'))
    for instance in nonarena:
        name=instance['name'];row=source_assets[instance['category']];region=placements.get(name)
        require(region and len(region['ranges'])==1,'source object placement needs one explicit source region: '+name)
        bounds=region['ranges'][0];p=next(p for p in c['initialization_parameters'] if p['entity']==names[name])
        require(name in source_poses,'actual source sampler pose missing: '+name)
        rpy=list(source_poses[name]['rpy_rad'])
        # Use measured local corners in the actual source nominal orientation.
        x,y,z=rpy;cx,sx=math.cos(x),math.sin(x);cy,sy=math.cos(y),math.sin(y);cz,sz=math.cos(z),math.sin(z)
        bottom=min(-sy*px+cy*sx*py+cy*cx*pz for px in (row['measured_source_envelope']['collision_lower_m'][0],row['measured_source_envelope']['collision_upper_m'][0]) for py in (row['measured_source_envelope']['collision_lower_m'][1],row['measured_source_envelope']['collision_upper_m'][1]) for pz in (row['measured_source_envelope']['collision_lower_m'][2],row['measured_source_envelope']['collision_upper_m'][2]))
        p.update(position_m=[(bounds[0]+bounds[2])/2+workspace_translation_m[0],(bounds[1]+bounds[3])/2+workspace_translation_m[1],workspace_translation_m[2]-bottom],rpy_rad=rpy,position_radius_m=0.,rotation_radius_rad=0.)
    task['references'][0]['changes']=['Preserve every nonarena source scene instance and source XY layout; translate source workspace by '+str(workspace_translation_m)+' meters into the generated workspace. This is an explicit transplant, not original-world replay.']
    c['parameter_sources']=[dict(json_pointer='/initialization_parameters/'+str(i),source_ref=task['scene']['workspace_profile'],kind='hard_profile',explanation='Original source region center/orientation plus explicit workspace translation; actual seed checks remain required.') for i in range(len(c['initialization_parameters']))]
    for i,initial in enumerate(c['initialization_parameters']):
        if initial['joints']:
            binding=next(b for b in c['asset_bindings'] if b['entity']==initial['entity'])
            c['parameter_sources'].append(dict(json_pointer='/initialization_parameters/'+str(i)+'/joints',source_ref=a['assets'][binding['manifest_id']]['semantics']['physical_definition_ref'],kind='hard_profile',explanation='Actual source scalar limits; source zero state explicitly initialized.'))
    a['revision']+=':complete-source-scene-'+scene['source_sha256'];a['source_refs']=sorted(set(a['source_refs'])|{scene['source_ref']})
    validate_document('resolved_config_v1',c);resolve_bindings(c,n,mode='calibration')
    return dict(native_catalog=n,annotations=a,config=c,source_scene_inventory=scene,instance_bindings=names,workspace_translation_m=workspace_translation_m)


def bind_public_source_region(catalog,annotations,config,scene,*,condition_id,source_region,label,color,translation_m,instruction,support_height_m):
    """Derive a new visible-region task scope from an actual BDDL region."""
    import copy
    from .catalog_projection import record_sha256
    from .config import resolve_bindings
    n=copy.deepcopy(catalog);a=copy.deepcopy(annotations);c=copy.deepcopy(config);task=c['definition']
    condition=next(row for row in task['goal']['conditions'] if row['id']==condition_id)
    regions={r['target']+'_'+r['name']:r for r in scene['regions']};region=regions[source_region]
    require(len(region['ranges'])==1,'public source rectangle needs one actual region')
    bounds=region['ranges'][0];old=condition['profile_ref'];profile=copy.deepcopy(n['profiles'][old])
    profile.update(region_xy_lower_m=[bounds[i]+translation_m[i] for i in range(2)],region_xy_upper_m=[bounds[i+2]+translation_m[i] for i in range(2)],public_goal_visibility='ordinary_rgb_visible_region_and_instruction',task_delivery_status='pending_native_public_region_render_check',region_provenance=dict(kind='actual_source_bddl_region',source_sha256=scene['source_sha256'],source_region=source_region,workspace_translation_m=translation_m),public_region=dict(schema_version='public_goal_region_v1',label=label,color=color,support_height_m=support_height_m,source_region_name=source_region,source_refs=[scene['source_ref']],source_xy_lower_m=bounds[:2],source_xy_upper_m=bounds[2:],translation_m=translation_m),enabled=False,calibration_status='pending',calibration_refs=[])
    if scene.get('source_artifact'):profile['public_region']['source_artifact']=copy.deepcopy(scene['source_artifact'])
    profile['source_refs']=sorted(set(profile['source_refs'])|{scene['source_ref']});new=old+':public-'+record_sha256(profile)[:16];n['profiles'][new]=profile
    wrapper=copy.deepcopy(a['profiles'][old]);wrapper.update(native_ref=new,native_sha256=record_sha256(profile));wrapper['profile'].update(id=new,source_refs=profile['source_refs'],summary='Source BDDL goal rectangle represented by an ordinary RGB border and explicit public instruction; native visibility/calibration pending.');a['profiles'][new]=wrapper
    wrapper['profile'].setdefault('parameters',{}).update({key:copy.deepcopy(profile[key]) for key in ('region_xy_lower_m','region_xy_upper_m')})
    require(len(task['references'])==1,'source-region derivation requires one source scope before composition')
    reference=task['references'][0];sid=reference['structure_id'];new_sid=sid+':public-'+record_sha256(profile)[:16]
    def replace(value):
        if isinstance(value,list):return [replace(v) for v in value]
        if isinstance(value,dict):return {k:replace(v) for k,v in value.items()}
        return new if value==old else value
    structure=replace(copy.deepcopy(n['structures'][sid]));structure.update(enabled=False,calibration_status='pending',calibration_refs=[],pending_calibration_reason='Visible source-region task is a new scope; native render, geometry and calibration pending.')
    structure['source_refs']=sorted(set(structure['source_refs'])|{scene['source_ref']});n['structures'][new_sid]=structure
    annotation=replace(copy.deepcopy(a['structures'][sid]));annotation['structure'].update(structure_id=new_sid,source_refs=structure['source_refs']);annotation['native_sha256']=record_sha256(structure);a['structures'][new_sid]=annotation
    reference.update(structure_id=new_sid,source_refs=structure['source_refs']);reference['changes'].append('Use the actual source BDDL region '+source_region+' with a visible '+label+' and matching public task instruction; no private oracle trace is exposed.')
    condition['profile_ref']=new;task['instruction']=instruction
    # Add the composable version of the new source scope without regenerating prior scopes.
    from .capabilities import derive_composable_catalog
    subset=dict(n,structures={new_sid:structure});semantic=dict(a,structures={new_sid:annotation})
    derived=derive_composable_catalog(subset,semantic)
    n['structures'].update(derived['native_catalog']['structures']);a['structures'].update(derived['annotations']['structures'])
    a['revision']+=':public-source-region-v1'
    resolve_bindings(c,n,mode='calibration')
    return dict(native_catalog=n,annotations=a,config=c)
