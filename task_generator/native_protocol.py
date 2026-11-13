"""Frozen engineering protocol; task measurements and development calibration are separate."""
import math


def default_protocol(*,preflight_seed=1001):
    hold=dict(duration_s=1.,settled_window_s=.2,max_displacement_m=.01,max_rotation_rad=math.radians(5),max_linear_speed_m_s=.02,max_angular_speed_rad_s=.2)
    return dict(schema_version='native_verifier_protocol_v1',calibration_status='pending',
        basis='compatibility-audit section 5.1 engineering starting values, not calibrated admission',preflight_seed=preflight_seed,
        runtime_options=dict(init_mode='seeded',horizon=1000,camera_height=128,camera_width=128,post_settle_steps=20,control_frequency=20.),
        physics=dict(max_penetration_m=.003,max_revolute_violation_rad=1e-5,max_prismatic_violation_m=1e-5,
                     workspace_policy='source_scene_and_conservative_robot_reach',pair_feature_fraction=.05,precision_clearance_divisor=4),
        kinematics=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=math.radians(5),
                        damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.003,
                        sweep_translation_step_m=.005,sweep_rotation_step_rad=math.radians(2),sweep_joint_step=math.radians(2)),
        initial_hold_probe=dict(hold,bounded_pose_jitter=dict(displacement_m=.0005,rotation_rad=math.radians(.5))),max_local_probe_duration_s=1.,max_checker_control_steps=1000,
        automatic_search=dict(gripper_closure_samples=33,target_stability=dict(hold),precision_clearance_divisor=4,push_probe=dict(duration_s=.2,translation_per_control_m=.005)),
        named_contact_allowances=[])


def derive_workspace_bounds(context,*,with_evidence=False):
    """Conservative physical envelope, not a tabletop product-domain limit.

    This bounds the existing entity-root position check. Fixed infinite source
    planes remain native colliders; only explicitly measured finite components
    contribute volume. Plane-only sources contribute their actual root anchor.
    The original robot reach and envelope expansion arithmetic is unchanged.
    """
    import numpy as np
    from task_generator.geometry import body_collision_inventory
    from task_proposer.contracts import require
    model=context.model;data=context.data;robot=context.entry.robots[0]
    root=int(context.entry.sim.model.body_name2id(robot.robot_model.root_body));descendants={root}
    for body in range(root+1,model.nbody):
        if int(model.body_parentid[body]) in descendants:descendants.add(body)
    require(all(2<=int(model.geom_type[g])<=7 for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants),'root-position workspace requires bounded robot reach geometry')
    reach=sum(float(np.linalg.norm(model.body_pos[body])) for body in descendants if body!=root)
    reach+=sum(float(max(abs(x) for x in model.jnt_range[j])) for j in range(model.njnt) if int(model.jnt_bodyid[j]) in descendants and int(model.jnt_type[j])==2)
    reach+=max([float(np.linalg.norm(model.geom_pos[g]))+float(np.linalg.norm(model.geom_aabb[g][:3]))+float(np.linalg.norm(model.geom_aabb[g][3:])) for g in range(model.ngeom) if int(model.geom_bodyid[g]) in descendants]+[0.])
    radius=0.;bounds=[];inventories={};anchors={}
    for entity,binding in context.bindings.items():
        inventory=body_collision_inventory(model,data,binding['body_id']);inventories[entity]=inventory
        reasons=[row['reason'] for row in inventory['unresolved_planes']]
        require(not reasons and not inventory['unsupported_geom_ids'],'root-position workspace geometry unresolved: '+entity+' '+str(reasons or inventory['unsupported_geom_ids']))
        bound=inventory['whole_asset_bounds'] or inventory['finite_component_bounds']
        if bound is not None:
            lo=np.asarray(bound['lower_m']);hi=np.asarray(bound['upper_m']);bounds.append((lo,hi));radius=max(radius,float(np.linalg.norm(hi-lo)))
        else:
            # A plane has no finite volume/radius. This is solely the original
            # root-coordinate check, not containment of its infinite surface.
            anchor=np.asarray(data.xpos[binding['body_id']]);require(np.isfinite(anchor).all(),'finite source root anchor required')
            anchors[entity]=anchor.tolist();bounds.append((anchor,anchor))
    center=data.xpos[root];lower=center-reach-radius;upper=center+reach+radius
    for lo,hi in bounds:lower=np.minimum(lower,lo-radius);upper=np.maximum(upper,hi+radius)
    result=[lower.tolist(),upper.tolist()]
    if not with_evidence:return result
    return dict(bounds_m=result,evidence=dict(schema_version='native_root_position_workspace_v1',
        scope='entity_root_positions_from_finite_components_and_fixed_planes_not_whole_scene_containment',
        robot_reach_m=float(reach),finite_component_radius_m=float(radius),plane_only_root_anchors_m=anchors,
        source_geometry=inventories,collision_geometry_unchanged=True))


def pair_depth_cap(*,robot_pair,first_feature_m,second_feature_m,base_cap_m=.003,feature_fraction=.05,clearance_m=None):
    from task_proposer.contracts import require
    require(base_cap_m>0 and feature_fraction>0 and first_feature_m>0 and second_feature_m>0,'positive source collision feature sizes required')
    cap=base_cap_m if robot_pair else min(base_cap_m,feature_fraction*min(first_feature_m,second_feature_m))
    if clearance_m is not None:
        require(clearance_m>0,'positive measured functional clearance required');cap=min(cap,clearance_m/4)
    return cap


def derive_named_pair_caps(context,physics,overrides=()):
    """Freeze source-named caps for all actual physical collision pairs."""
    import numpy as np
    from task_proposer.contracts import require
    model=context.model;wrapper=context.entry.sim.model;robot=context.entry.robots[0]
    root=int(wrapper.body_name2id(robot.robot_model.root_body));robot_bodies={root}
    for body in range(root+1,model.nbody):
        if int(model.body_parentid[body]) in robot_bodies:robot_bodies.add(body)
    physical=[g for g in range(model.ngeom) if model.geom_contype[g] or model.geom_conaffinity[g]];features={};names={}
    for geom in physical:
        name=wrapper.geom_id2name(geom);require(name,'source physical collider requires stable native name');names[geom]=name
        sizes=[float(x)*2 for x in model.geom_aabb[geom][3:] if float(x)>1e-12]
        features[geom]=min(sizes) if sizes else float('inf')
    rows={}
    for i,a in enumerate(physical):
        for b in physical[i+1:]:
            first=features[a];second=features[b]
            # Unbounded floor planes borrow the bounded partner's feature.
            if not math.isfinite(first):first=second
            if not math.isfinite(second):second=first
            if not math.isfinite(first):continue
            key=tuple(sorted((names[a],names[b])))
            cap=pair_depth_cap(robot_pair=int(model.geom_bodyid[a]) in robot_bodies or int(model.geom_bodyid[b]) in robot_bodies,first_feature_m=first,second_feature_m=second,base_cap_m=physics['max_penetration_m'],feature_fraction=physics.get('pair_feature_fraction',.05))
            rows[key]=dict(geoms=list(key),max_depth_m=cap,source='actual_collision_feature_cap_not_calibrated_threshold')
    for override in overrides:
        key=tuple(sorted(override['geoms']));require(key in rows and 0<=override['max_depth_m']<=rows[key]['max_depth_m'],'contact override exceeds actual source feature cap');rows[key]=dict(override)
    return [rows[key] for key in sorted(rows)]
