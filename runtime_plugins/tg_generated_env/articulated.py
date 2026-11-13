"""Named scalar joint goals with source-specific mechanism evidence."""
import math
from task_proposer.contracts import require

MECHANISMS={'F09':('prismatic_drawer','slide'),'F10':('hinged_door','hinge'),
            'F11a':('rotary_knob','hinge'),'F11b':('pivot_lever','hinge')}


def bind_articulation_profile(profile,entity):
    import copy
    from task_proposer.bindings import joint_part_name
    result=copy.deepcopy(profile)
    result['joint_ref']=joint_part_name(result['joint_ref'],entity)
    if 'benchmark_goal' in result:result['benchmark_goal']['joint_refs']=[joint_part_name(n,entity) for n in result['benchmark_goal']['joint_refs']]
    for row in result.get('source_joint_couplings',[]):
        for key in ('joint1','joint2'):row[key]=joint_part_name(row[key],entity)
    return result


def validate_articulation(family,profile):
    require(family in MECHANISMS,'unsupported articulated family')
    mechanism,kind=MECHANISMS[family]
    require(profile.get('mechanism')==mechanism and profile.get('joint_type')==kind,'source mechanism/family mismatch')
    require(profile.get('source_refs') and profile.get('geometry_refs'),'source mechanism geometry evidence missing')
    require(isinstance(profile.get('joint_ref'),str) and profile['joint_ref'],'named scalar joint required')
    def finite(x):return type(x) in (int,float) and math.isfinite(x)
    axis=profile.get('axis',[])
    require(len(axis)==3 and all(finite(x) for x in axis) and abs(sum(x*x for x in axis)-1)<1e-9,'invalid source joint axis')
    limits=profile.get('limits',[]);target=profile.get('target_interval',[])
    require(len(limits)==len(target)==2 and all(finite(x) for x in limits+target) and limits[0]<limits[1] and limits[0]<=target[0]<=target[1]<=limits[1],'target interval outside source joint limits')
    require(type(profile.get('require_released')) is bool,'release semantics must be explicit')
    require(profile.get('state_label') in ('open','closed','on','off','position'),'joint state label required')
    benchmark=profile.get('benchmark_goal')
    if benchmark is not None:
        require(benchmark.get('source_refs') and isinstance(benchmark.get('joint_refs'),list) and profile['joint_ref'] in benchmark['joint_refs'],'source benchmark joint goal binding required')
        require(len(set(benchmark['joint_refs']))==len(benchmark['joint_refs'])==len(benchmark.get('target',[])) and all(finite(x) for x in benchmark['target']),'finite complete source benchmark joint goal required')
        require(finite(benchmark.get('threshold_l2')) and benchmark['threshold_l2']>0,'positive source benchmark L2 threshold required')
    for coupling in profile.get('source_joint_couplings',[]):
        require(coupling.get('source_refs') and coupling.get('joint1') and coupling.get('joint2') and coupling['joint1']!=coupling['joint2'],'named source joint coupling required')
        coeff=coupling.get('polycoef',[])
        require(len(coeff)==5 and all(finite(x) for x in coeff) and coeff[1]!=0 and coeff[2:]==[0,0,0],'source affine equality coefficients required')
    return profile


def evaluate_joint_state(value,profile,*,grasped,gripper_contact,joint_values=None):
    require(type(value) in (int,float) and math.isfinite(value),'finite scalar joint state required')
    lo,hi=profile['target_interval'];limit_lo,limit_hi=profile['limits']
    released=not grasped and not gripper_contact
    valid=limit_lo<=value<=limit_hi and lo<=value<=hi and (not profile['require_released'] or released)
    benchmark=profile.get('benchmark_goal')
    if benchmark is not None:
        require(isinstance(joint_values,dict) and all(name in joint_values and type(joint_values[name]) in (int,float) and math.isfinite(joint_values[name]) for name in benchmark['joint_refs']),'actual source benchmark joint coordinates required')
        require(joint_values[profile['joint_ref']]==value,'primary source benchmark joint coordinate mismatch')
        valid=valid and math.sqrt(sum((joint_values[name]-target)**2 for name,target in zip(benchmark['joint_refs'],benchmark['target'])))<benchmark['threshold_l2']
    return bool(valid)


def articulation_joint_values(profile,value,*,reference_values=None):
    """Construct the main coordinate and source-coupled passive coordinates.

    MuJoCo joint equality operates relative to model qpos0. Source roots without
    an explicit reference use zero; native callers supply the actual qpos0.
    No secondary coordinate becomes another task operation.
    """
    refs={} if reference_values is None else reference_values
    values={profile['joint_ref']:float(value)};remaining=list(profile.get('source_joint_couplings',[]))
    while remaining:
        progress=False
        for row in list(remaining):
            a=row['joint1'];b=row['joint2'];coeff=row['polycoef']
            require(len(coeff)==5 and coeff[1]!=0 and coeff[2:]==[0,0,0],'source affine equality coefficients required')
            if a in values:
                values[b]=refs.get(b,0.)+(values[a]-refs.get(a,0.)-coeff[0])/coeff[1]
            elif b in values:
                values[a]=refs.get(a,0.)+coeff[0]+coeff[1]*(values[b]-refs.get(b,0.))
            else:continue
            remaining.remove(row);progress=True
        if not progress:break
    return {name:[v] for name,v in values.items()}


def verify_native_couplings(model,joint_lookup,profile):
    """Require the named source equalities to exist in the generated model."""
    for row in profile.get('source_joint_couplings',[]):
        a=int(joint_lookup(row['joint1']));b=int(joint_lookup(row['joint2']))
        found=[i for i in range(model.neq) if int(model.eq_type[i])==2 and int(model.eq_obj1id[i])==a and int(model.eq_obj2id[i])==b]
        require(len(found)==1 and bool(model.eq_active0[found[0]]) and all(math.isclose(float(x),float(y),rel_tol=0.,abs_tol=1e-12) for x,y in zip(model.eq_data[found[0]][:5],row['polycoef'])),'generated model lost or changed source joint equality')
    return True


def verify_native_joint(model,joint_id,profile):
    """Actual MuJoCo axes/types/limits must equal the source declaration."""
    expected={'slide':2,'hinge':3}[profile['joint_type']]
    require(int(model.jnt_type[joint_id])==expected and bool(model.jnt_limited[joint_id]),'native scalar joint type/limited binding mismatch')
    require(all(math.isclose(float(a),float(b),abs_tol=1e-10,rel_tol=1e-10) for a,b in zip(model.jnt_axis[joint_id],profile['axis'])),'native joint axis mismatch')
    require(all(math.isclose(float(a),float(b),abs_tol=1e-10,rel_tol=1e-10) for a,b in zip(model.jnt_range[joint_id],profile['limits'])),'native joint limits mismatch')
