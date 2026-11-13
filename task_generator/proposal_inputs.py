"""Connect a real outer snapshot to the unified source catalog and API pipeline.

No evidence, feedback, model response or calibration is synthesized here.
"""
import copy
from .catalog_projection import project_catalog, project_generator_inputs, record_sha256
from task_proposer.contracts import require, validate_document


# Explicit public source parameters; never serialize arbitrary native profile keys.
PUBLIC_SOURCE_PARAMETERS=frozenset(('aperture_relation','min_insertion_depth_m','require_seat_support','lift_clearance_m','support_height_m','cavity_lower_m','cavity_upper_m','max_penetration_m','mechanism','joint_ref','joint_type','axis','limits','target_interval','state_label','require_released','aperture_role','aperture_shape','aperture_center_m','aperture_rotation','aperture_half_extents_m','aperture_radius_m','aperture_half_thickness_m','min_axis_alignment','min_through_m','clearance_margin_m','geometry_tolerance_m','max_pair_penetration_m','stable_duration_s','max_linear_speed_m_s','max_angular_speed_rad_s','region_xy_lower_m','region_xy_upper_m','max_lift_m','public_region','aperture_halfplanes','shaft_geom','shaft_axis','wall_geoms','allowed_support_geoms','seat_support_geom','seat_tolerance_m','seat_support_margin_m','seat_min_up_dot','min_load_fraction','hanging_contact_semantics'))


def source_parameter_annotations(native_catalog, annotations):
    from .public_source_geometry import public_asset_geometry,public_preassembly_evidence
    result=copy.deepcopy(annotations);proof_cache={}
    for row in result['profiles'].values():
        native=native_catalog['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']]
        parameters={k:copy.deepcopy(v) for k,v in native.items() if k in PUBLIC_SOURCE_PARAMETERS}
        if row['native_kind']=='asset':
            parameters.update(public_asset_geometry(native_catalog,native,proof_cache))
            capability=result.get('assets',{}).get(row['native_ref'],{}).get('semantics',{}).get('seed_capability')
            if capability:
                parameters['seed_capability']={k:copy.deepcopy(capability[k]) for k in ('allowed_vary','pose_status','pose_reason','articulation_status','articulation_reason','scope') if k in capability}
        elif native.get('preassembled_evidence'):
            refs=native['preassembled_evidence']
            if isinstance(refs,dict):refs=[refs]
            parameters['source_preassembly_evidence']=[public_preassembly_evidence(ref,proof_cache)[0] for ref in refs]
        if native.get('benchmark_goal'):
            parameters['benchmark_goal']={k:copy.deepcopy(v) for k,v in native['benchmark_goal'].items() if k in ('joint_refs','target','threshold_l2','comparison')}
        if native.get('source_joint_couplings'):
            parameters['source_joint_couplings']=[{k:copy.deepcopy(v) for k,v in coupling.items() if k in ('joint1','joint2','polycoef')} for coupling in native['source_joint_couplings']]
        if row['native_kind']=='asset' and native.get('evidence_source_joint_constraints'):
            constraints=native['evidence_source_joint_constraints']
            parameters['source_joint_constraints']={k:copy.deepcopy(constraints[k]) for k in ('joints','equalities')}
            if 'equation' in constraints:parameters['source_joint_constraints']['equation']=constraints['equation']
        if row['native_kind']=='asset' and native.get('measured_source_envelope'):
            envelope=native['measured_source_envelope']
            parameters.update({k:copy.deepcopy(envelope[k]) for k in ('collision_lower_m','collision_upper_m','collision_radius_m')})
            parameters['geometry_scope']='Outer source collision envelope only; not a functional affordance certificate.'
            inventory=native.get('evidence_source_joint_constraints',{}).get('collision_inventory',{})
            if inventory.get('fixed_planes') and inventory.get('whole_asset_bounds') is None:
                for key in ('collision_lower_m','collision_upper_m','collision_radius_m'):parameters.pop(key,None)
                parameters['finite_component_bounds']=copy.deepcopy(inventory.get('finite_component_bounds'))
                parameters['geometry_scope']='Unbounded source includes fixed planes. Finite-component bounds describe only finite colliders at the source reference state, not the whole asset or a reachability certificate.'
        if parameters:row['profile']['parameters']=parameters
    result['revision']+=':public-source-parameters-v2'
    return result


def bind_catalog_snapshot(snapshot, native_catalog, annotations):
    projection=project_catalog(native_catalog, source_parameter_annotations(native_catalog,annotations))
    require(not projection['diagnostics'], 'catalog projection has unresolved source annotations')
    result=copy.deepcopy(snapshot)
    require(result.get('example_only') is False, 'actual outer evidence snapshot required')
    result['task_space'].update(projection['catalog'])
    for row in result['task_space']['families']:
        row['capability_status']=projection['capability_status'][row['family']]
    result['snapshot_id']='unified-'+record_sha256(result)
    validate_document('proposer_inputs_v1',result)
    return result


def prepare_proposal_request(snapshot, native_catalog, annotations, *, pipeline_root, model_config, batch_id):
    """Return existing api_driver.execute_request-compatible coverage request."""
    from task_proposer.pipeline import ProposalPipeline
    bound=bind_catalog_snapshot(snapshot,native_catalog,annotations)
    return ProposalPipeline(pipeline_root,model_config).start(bound,batch_id)


def prepare_resolution_request(task, native_catalog, annotations, *, pipeline_root, model_config, review_request_id):
    """Require the actual accepted review and source-complete projection before resolve."""
    from task_proposer.pipeline import ProposalPipeline
    projection=project_generator_inputs(task,native_catalog,source_parameter_annotations(native_catalog,annotations))
    if projection['status']!='projected':
        return dict(status='awaiting_calibration' if all(d['code']=='calibration_unavailable' for d in projection['diagnostics']) else 'unavailable_inputs',diagnostics=projection['diagnostics'],requests=[])
    request=ProposalPipeline(pipeline_root,model_config).resolve(review_request_id,projection['generator_inputs'])
    return dict(status='awaiting_model',requests=[request])
