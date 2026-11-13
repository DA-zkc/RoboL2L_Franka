"""Source-bound functional frames, independently checked against actual geometry.

These are geometric ingredients, never reachability, release, gap, retreat,
contact-load, stability or calibration claims. No trajectory is generated here.
"""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
import copy
import math
from task_proposer.contracts import require


def box_support_faces(center,rotation,half_size):
    """Six exact solid-box face patches; no outer bounds used as a cavity."""
    from task_generator.geometry import transform_bounds
    transform_bounds([0,0,0],half_size,rotation,center)
    axes=[[rotation[i][j] for i in range(3)] for j in range(3)];rows=[]
    for axis in range(3):
        first=(axis+1)%3;second=(axis+2)%3
        for sign in (-1,1):
            x=axes[first];y=[sign*v for v in axes[second]];z=[sign*v for v in axes[axis]]
            rows.append(dict(position_m=[center[i]+sign*half_size[axis]*axes[axis][i] for i in range(3)],rotation=[[x[i],y[i],z[i]] for i in range(3)],dimensions=dict(half_extents_m=[half_size[first],half_size[second]])))
    return rows


def collect_functional_records(context,condition):
    import numpy as np
    from .native_domain import native_physical_geoms
    from .apertures import verify_native_aperture,_frame
    from task_generator.placement import certify_basket_cavity
    from task_proposer.artifacts import read_ref
    model=context.model;data=context.data;env=context.entry;p=condition_profile(context.profiles,condition)
    subject=condition['subject'];target=(condition.get('target') or '').split('.')[0];records=[]
    def source_refs(entity):
        asset=next(a for a in env._tg['assets'] if a['entity']==entity)
        build=getattr(context,'build',None)
        if build:
            # Cite the closed build's asset manifest and exported byte closure,
            # never reintroduce historical absolute source paths into evidence.
            manifests=[ref for ref in build['asset_manifests'] if read_ref(ref).get('entity')==entity]
            require(len(manifests)==1,'one closed source asset manifest required')
            native=[ref for ref in build['native_files'] if '/native-model/' in ref['path']]
            require(any(ref['path'].endswith('/model.xml') for ref in native),'closed actual native source model missing')
            return copy.deepcopy(manifests+native)
        # Standalone source-factory CPU checks have no runtime build; their
        # source byte refs are not production native admission evidence.
        return [dict(path=path,sha256=sha) for path,sha in sorted(asset['source_hashes'].items())]
    def record(kind,entity,position,rotation,native,dimensions,certificate):
        body=context.bindings[entity]['body_name']
        records.append(dict(kind=kind,entity=entity,frame=dict(position_m=np.asarray(position).tolist(),rotation=np.asarray(rotation).tolist(),body=body,coordinate_system='world'),source_refs=source_refs(entity),native_refs=native,dimensions=dimensions,certificate=certificate))
    def body_frame(entity):
        bid=context.bindings[entity]['body_id'];return bid,np.asarray(data.xpos[bid]),np.asarray(data.xmat[bid]).reshape(3,3)
    predicate=condition['predicate']
    if predicate in ('on_released','stack_stable'):
        require(target in context.bindings,'support target needs actual source entity')
        bid,origin,body_r=body_frame(target);physical=native_physical_geoms(model,bid)
        explicit=p.get('support_geom');geoms=[env.sim.model.geom_name2id(explicit)] if explicit else physical
        require(set(geoms)<=set(physical),'support surface does not bind target physical geometry')
        for g in geoms:
            kind=int(model.geom_type[g]);center=np.asarray(data.geom_xpos[g]);rotation=np.asarray(data.geom_xmat[g]).reshape(3,3);name=model.geom(g).name;size=np.asarray(model.geom_size[g])
            if kind==6:
                for face in box_support_faces(center.tolist(),rotation.tolist(),size.tolist()):
                    record('support',target,face['position_m'],face['rotation'],dict(geoms=[name]),face['dimensions'],dict(kind='actual_box_face',source_geom_type=kind,scope='physical_surface_patch_not_support_or_stability_proof'))
            elif kind==5:
                for sign in (-1,1):
                    frame=rotation@np.diag([1,sign,sign]);point=center+sign*size[1]*rotation[:,2]
                    record('support',target,point,frame,dict(geoms=[name]),dict(shape='disk',radius_m=float(size[0])),dict(kind='actual_cylinder_cap',scope='physical_surface_patch_not_stability_proof'))
            elif kind==7:
                mesh=int(model.geom_dataid[g]);va=int(model.mesh_vertadr[mesh]);vn=int(model.mesh_vertnum[mesh]);fa=int(model.mesh_faceadr[mesh]);fn=int(model.mesh_facenum[mesh]);vertices=np.asarray(model.mesh_vert[va:va+vn]);faces=np.asarray(model.mesh_face[fa:fa+fn])
                for triangle_index,indices in enumerate(faces):
                    triangle=vertices[indices];normal=np.cross(triangle[1]-triangle[0],triangle[2]-triangle[0]);norm=float(np.linalg.norm(normal))
                    if norm<=1e-14:continue
                    normal/=norm;offsets=(vertices-triangle[0])@normal
                    if np.max(offsets)>1e-9:
                        if np.min(offsets)<-1e-9:continue
                        normal=-normal
                    x=triangle[1]-triangle[0];x/=np.linalg.norm(x);y=np.cross(normal,x);local_frame=np.column_stack((x,y,normal));point=triangle.mean(axis=0);polygon=(triangle-point)@local_frame
                    record('support',target,center+rotation@point,rotation@local_frame,dict(geoms=[name],mesh_triangle_index=triangle_index),dict(shape='polygon',polygon_vertices_m=polygon[:,:2].tolist()),dict(kind='actual_mesh_convex_support_triangle',all_mesh_vertices_behind_face=True,scope='physical_surface_subset_not_stability_proof'))
        require(records,'source support surface shape has no certified primitive/mesh patch')
    if predicate=='inside_released':
        require(p.get('geometry_certificate'),'source cavity needs existing physical-wall certificate')
        original=read_ref(p['geometry_certificate']);require(original.get('schema_version')=='source_box_cavity_certificate_v1','unsupported source cavity certificate')
        bid,origin,rotation=body_frame(target);physical=set(native_physical_geoms(model,bid));boxes=[]
        names={name:name.replace('source_probe',target) for name in original['physical_geom_names']}
        for source_name,native_name in names.items():
            g=env.sim.model.geom_name2id(native_name);require(g in physical and int(model.geom_type[g])==6,'cavity source wall differs from actual physical box')
            boxes.append(dict(name=source_name,center_m=(rotation.T@(data.geom_xpos[g]-origin)).tolist(),rotation=(rotation.T@data.geom_xmat[g].reshape(3,3)).tolist(),half_size_m=model.geom_size[g].tolist()))
        require(set(names.values())=={model.geom(g).name for g in physical},'cavity certificate omits actual collision geometry')
        floor=max(original['inner_planes'],key=lambda name:original['inner_planes'][name]['normal'][2]);walls=[name for name in names if name!=floor]
        proof=certify_basket_cavity(boxes,floor=floor,walls=walls,opening_lower=original['source_opening_lower_m'],opening_upper=original['source_opening_upper_m'],max_penetration_m=original['max_penetration_m'])
        require(np.allclose(proof['lower_m'],p['cavity_lower_m'],rtol=0,atol=1e-9) and np.allclose(proof['upper_m'],p['cavity_upper_m'],rtol=0,atol=1e-9),'actual cavity differs from source profile')
        record('cavity',target,origin,rotation,dict(geoms=list(names.values())),dict(lower_m=proof['lower_m'],upper_m=proof['upper_m'],entry_lower_m=original['source_opening_lower_m'],entry_upper_m=original['source_opening_upper_m'],entry_axes=[0,1],entry_axis=2),dict(kind='source_wall_halfspaces_recomputed_in_actual_native_model',source_certificate=p['geometry_certificate'],proof=proof))
        records[-1]['source_refs'].append(p['geometry_certificate'])
    if predicate in ('inserted','threaded','hung'):
        verify_native_aperture(env,subject,target,p)
        aperture=target if p['aperture_role']=='target' else subject;shaft_entity=subject if aperture==target else target
        rotation,origin=_frame(env,aperture,p)
        dimensions=dict(shape=p['aperture_shape'],half_thickness_m=p['aperture_half_thickness_m'])
        for field,key in [('aperture_radius_m','radius_m'),('aperture_half_extents_m','half_extents_m'),('aperture_halfplanes','halfplanes')]:
            if field in p:dimensions[key]=copy.deepcopy(p[field])
        record('bore',aperture,origin,rotation,dict(geoms=p['wall_geoms']),dimensions,dict(kind='actual_closed_wall_loop_empty_bore',geometry_tolerance_m=p['geometry_tolerance_m'],scope='source_geometry_not_fit_or_contact_proof'))
        g=env.sim.model.geom_name2id(p['shaft_geom']);r=data.geom_xmat[g].reshape(3,3);size=model.geom_size[g];axis=p['shaft_axis'];kind=int(model.geom_type[g]);indices=[(axis+1)%3,(axis+2)%3,axis]
        if kind==6:dimensions=dict(half_length_m=float(size[axis]),cross_section=dict(kind='rectangle',half_extents_m=[float(size[i]) for i in indices[:2]]))
        else:dimensions=dict(half_length_m=float(size[1]+(size[0] if kind==3 else 0)),segment_half_length_m=float(size[1]),cross_section=dict(kind='circle',radius_m=float(size[0])),primitive='capsule' if kind==3 else 'cylinder')
        record('shaft',shaft_entity,data.geom_xpos[g],r[:,indices],dict(geoms=[p['shaft_geom']]),dimensions,dict(kind='actual_source_shaft_primitive',source_geom_type=kind,scope='source_geometry_not_fit_or_stability_proof'))
        if predicate=='hung':
            records[-1]['certificate']['allowed_support_geoms']=copy.deepcopy(p.get('allowed_support_geoms',[p['shaft_geom']]))
            records[-1]['certificate']['installation_scope']='actual_source_fixture_binding; contact/load still measured per candidate'
            for ref in p.get('preassembled_evidence',[]):
                read_ref(ref);records[-1]['source_refs'].append(copy.deepcopy(ref))
            base=context.bindings[shaft_entity]['body_id']
            records[-1]['certificate']['actual_fixed_world_base']=int(model.body_parentid[base])==0 and not any(int(model.jnt_type[j])==0 for j in range(int(model.body_jntadr[base]),int(model.body_jntadr[base]+model.body_jntnum[base])))
    if predicate=='joint_in_state':
        from .articulated import verify_native_joint
        jid=env.sim.model.joint_name2id(p['joint_ref']);verify_native_joint(model,jid,p)
        axis=np.asarray(data.xaxis[jid]);hint=np.eye(3)[int(np.argmin(abs(axis)))];x=np.cross(hint,axis);x/=np.linalg.norm(x);y=np.cross(axis,x)
        record('joint',subject,data.xanchor[jid],np.column_stack((x,y,axis)),dict(joints=[p['joint_ref']]),dict(joint_type=p['joint_type'],limits=model.jnt_range[jid].tolist(),target_interval=p['target_interval']),dict(kind='actual_named_source_scalar_axis_limits',scope='source_geometry_not_mechanism_path_proof'))
    return dict(schema_version='source_functional_records_v1',condition_id=condition['id'],records=records,qualified=False)


def collect_scene_support_patches(context,*,exclude_entities=()):
    """Actual collision surface patches for finite placement search, not proof.

    Includes bound scene bodies and the source arena table. No global height or
    assumed vertical axis is introduced; native checks judge every candidate.
    """
    import numpy as np
    from .native_domain import native_physical_geoms
    model=context.model;data=context.data;excluded=set(exclude_entities);geoms=set()
    for entity,binding in context.bindings.items():
        if entity not in excluded:geoms.update(native_physical_geoms(model,binding['body_id']))
    try:table=int(context.entry.sim.model.geom_name2id('table_collision'))
    except (ValueError,KeyError):table=-1
    if table>=0:geoms.add(table)
    gravity=np.asarray(model.opt.gravity);records=[]
    refs=[ref for ref in getattr(context,'build',{}).get('native_files',[]) if '/native-model/' in ref['path']]
    for geom in sorted(geoms):
        if not (model.geom_contype[geom] or model.geom_conaffinity[geom]):continue
        kind=int(model.geom_type[geom]);center=np.asarray(data.geom_xpos[geom]);rotation=np.asarray(data.geom_xmat[geom]).reshape(3,3);size=model.geom_size[geom];faces=[]
        if kind==6:faces=box_support_faces(center.tolist(),rotation.tolist(),size.tolist())
        elif kind in (0,5):
            for sign in ((1,) if kind==0 else (-1,1)):
                frame=rotation@np.diag([1,sign,sign]);point=center if kind==0 else center+sign*size[1]*rotation[:,2]
                faces.append(dict(position_m=point.tolist(),rotation=frame.tolist(),dimensions=dict(shape='plane') if kind==0 else dict(shape='disk',radius_m=float(size[0]))))
        for face in faces:
            normal=np.asarray(face['rotation'])[:,2]
            if float(normal@(-gravity))<=1e-12:continue
            records.append(dict(kind='support',frame=dict(position_m=face['position_m'],rotation=face['rotation']),dimensions=face['dimensions'],native_refs=dict(geoms=[model.geom(geom).name]),source_refs=copy.deepcopy(refs),certificate=dict(kind='actual_collision_primitive_surface',scope='finite_source_surface_candidate_not_support_or_stability_proof')))
    return records
