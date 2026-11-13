"""Explicit source-bound asset variants, preserving task structure and counts.

These helpers create new calibration inputs. They do not mutate active catalog
pointers, revive suspended assets or transfer qualification between variants.
"""
import copy
from task_proposer.contracts import require


def replace_asset(config,entity,manifest_id,asset,*,source_reset=None):
    result=copy.deepcopy(config)
    row=next(e for e in result['definition']['entities'] if e['id']==entity);row['asset_ref']=asset['asset_ref']
    binding=next(b for b in result['asset_bindings'] if b['entity']==entity)
    binding.update(manifest_id=manifest_id,asset_ref=asset['asset_ref'])
    initial=next(p for p in result['initialization_parameters'] if p['entity']==entity)
    reset={} if source_reset is None else source_reset
    require(set(reset)=={j['joint_ref'].format(entity=entity) for j in asset.get('scalar_joints',[])},'complete explicit source reset coordinates required')
    require(all(j['limits'][0]<=reset[j['joint_ref'].format(entity=entity)]<=j['limits'][1] for j in asset.get('scalar_joints',[])),'source reset value needs an explicit valid reference')
    initial['joints']=[dict(joint_ref=j['joint_ref'].format(entity=entity),distribution='constant',range_rad_or_m=[reset[j['joint_ref'].format(entity=entity)]]*2) for j in asset.get('scalar_joints',[])]
    return result


def source_rotary_profile(entity,*,source_ref,geometry_ref,knob_joint,passive_joint,target,threshold_l2,coefficient,source_joint,require_released):
    """Use the source paired burner goal; scalar bounds are only necessary.

    The full strict L2 criterion is evaluated by the actual named coordinates.
    Its angular projection must never replace that two-coordinate criterion.
    """
    require(len(target)==2 and threshold_l2>0 and coefficient!=0,'actual paired source goal required')
    require(type(require_released) is bool,'explicit source release requirement required')
    main=entity+'_'+knob_joint;passive=entity+'_'+passive_joint
    limits=list(source_joint['limits'])
    return dict(joint_ref=main,joint_type=source_joint['joint_type'],axis=list(source_joint['axis']),limits=limits,mechanism='rotary_knob',state_label='on',require_released=require_released,
        release_requirement_source=dict(source_artifact=copy.deepcopy(source_ref),basis='source_joint_pair_goal_has_no_release_requirement' if not require_released else 'explicit_source_release_requirement'),
        target_interval=[max(limits[0],target[0]-threshold_l2),min(limits[1],target[0]+threshold_l2)],source_refs=[source_ref['path'],geometry_ref['path']],geometry_refs=[copy.deepcopy(geometry_ref)],
        source_joint_couplings=[dict(joint1=main,joint2=passive,polycoef=[0,coefficient,0,0,0],source_refs=[geometry_ref['path']],source_artifact=copy.deepcopy(geometry_ref))],
        benchmark_goal=dict(joint_refs=[main,passive],target=list(target),threshold_l2=threshold_l2,source_refs=[source_ref['path']],source_artifact=copy.deepcopy(source_ref),comparison='strict_l2_less_than'),
        adaptation_scope='actual_source_Kitchen_rotary_burner_variant_not_the_suspended_LIBERO_stove_asset',calibration_status='pending',enabled=False,calibration_refs=[],pending_calibration_reason='New source-bound paired rotary fixture variant requires actual goal, physics and local-witness validation.')


def bind_source_joint_goal(catalog,annotations,manifest_id,profile,*,entity,affordance):
    """Expose an explicit source joint operation through normal public semantics.

    Measured native joint facts validate the declaration; they do not infer an
    operation from a name. The caller supplies the source goal and capability.
    Asset geometry, existing capabilities and original goal thresholds persist.
    """
    from .catalog_projection import record_sha256
    from runtime_plugins.tg_generated_env.articulated import MECHANISMS,validate_articulation
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    asset=native['assets'][manifest_id];annotation=semantic['assets'][manifest_id]
    require(annotation['native_sha256']==record_sha256(asset),'source asset annotation digest mismatch')
    family=next((f for f,(mechanism,kind) in MECHANISMS.items() if (mechanism,kind)==(profile.get('mechanism'),profile.get('joint_type'))),None)
    require(family is not None,'explicit registered source joint mechanism required');validate_articulation(family,profile)
    evidence=asset.get('evidence_source_joint_constraints',{})
    require(evidence.get('schema_version')=='source_joint_constraints_v1','actual measured source joint metadata required')
    measured={j['joint_ref'].format(entity=entity):j for j in evidence['joints']}
    declarations={j['joint_ref'].format(entity=entity):j for j in asset['scalar_joints']}
    name=profile['joint_ref'];require(name in measured and name in declarations,'source goal names undeclared scalar joint')
    for key in ('joint_type','limits','axis'):
        require(profile[key]==measured[name][key]==declarations[name][key],'source joint goal differs from actual type/limits/axis')
    for coupling in profile.get('source_joint_couplings',[]):
        matching=[row for row in evidence['equalities'] if row.get('active') is True and row['joint1'].format(entity=entity)==coupling['joint1'] and row.get('joint2') and row['joint2'].format(entity=entity)==coupling['joint2'] and row['polycoef']==coupling['polycoef']]
        require(len(matching)==1,'source joint goal differs from actual source equality')
    require(all(n in measured for n in profile.get('benchmark_goal',{}).get('joint_refs',[])),'benchmark goal coordinate absent from actual source')
    require(isinstance(affordance,str) and affordance,'explicit source operation affordance required')
    new=copy.deepcopy(profile);new.update(enabled=False,calibration_status='pending',calibration_refs=[])
    ref='goal:source_joint/'+record_sha256(new);native['profiles'][ref]=new
    parameters={k:copy.deepcopy(v) for k,v in new.items() if k not in ('source_refs','calibration_refs','calibration_status','enabled','pending_calibration_reason')}
    semantic['profiles'][ref]=dict(native_kind='profile',native_ref=ref,native_sha256=record_sha256(new),profile=dict(id=ref,kind='goal',summary='Explicit source joint goal bound to measured native coordinates and dependencies; fresh calibration required.',source_refs=new['source_refs'],parameters=parameters),parameter_domains=[],locked_constraints=['Preserve actual source joint limits, complete dependencies and the unchanged source goal criterion.'])
    s=annotation['semantics'];s['affordances']=sorted(set(s['affordances'])|{affordance})
    proof=dict(profile_ref=ref,source_refs=copy.deepcopy(new['source_refs']),geometry_refs=copy.deepcopy(new['geometry_refs']),joint_ref=name,qualification_reused=False)
    records=s.setdefault('affordance_sources',{}).setdefault(affordance,[])
    if proof not in records:records.append(proof)
    semantic['revision']+=':source-joint-goal'
    return dict(catalog=native,annotations=semantic,profile_ref=ref,qualified=False)
