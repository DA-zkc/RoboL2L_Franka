"""Scoped Lift catalog promotion and geometry-backed configuration domains."""
import copy
import hashlib
import math
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .catalog_projection import project_catalog,record_sha256


def geometry_domains(binding,source_ref,*,support_gap_m):
    """Conservative upright-box domains, independent of any resolved sample.

    The original registration accepts <=5cm /15deg per-object pose deviation.
    Half these limits bound a disk/yaw distribution's full diameter. The table
    is inset by the object's yaw-invariant circumscribed radius plus that disk.
    Every seed still needs actual support/physics/Oracle and registration checks.
    """
    def finite_vector(value,n):return isinstance(value,list) and len(value)==n and all(type(x) in (float,int) and math.isfinite(x) for x in value)
    identity=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]
    support=binding['support'];geoms=binding['target']['collision_geometry']
    require(support['rotation']==identity and support['normal']==[0.,0.,1.],'only measured horizontal axis-aligned table supported')
    require(all(finite_vector(support[k],3) for k in ('center_m','half_size_m','point_m')) and all(x>0 for x in support['half_size_m']),'finite native table geometry required')
    center=support['center_m'];half=support['half_size_m'];plane=center[2]+half[2]
    require(support['point_m']==[center[0],center[1],plane],'native table support plane mismatch')
    require(len(geoms)==1,'only one measured centered source box supported')
    box=geoms[0];size=box['half_size_m']
    require(box['type']=='box' and box['center_local_m']==[0.,0.,0.] and box['rotation_local']==identity and finite_vector(size,3) and all(x>0 for x in size),'upright centered native box required')
    require(type(support_gap_m) in (int,float) and math.isfinite(support_gap_m) and 0<=support_gap_m<=.005,'existing support gap cap cannot be widened')
    radius=.05/2;yaw_radius=math.radians(15)/2;margin=math.hypot(size[0],size[1])+radius
    require(all(margin<half[i] for i in (0,1)),'source object plus legal seed disk does not fit table')
    rows=[('position_m',[center[0]-half[0]+margin,center[1]-half[1]+margin,plane+size[2]],[center[0]+half[0]-margin,center[1]+half[1]-margin,plane+size[2]+support_gap_m],'m'),
          ('rpy_rad',[0.,0.,-math.pi+yaw_radius],[0.,0.,math.pi-yaw_radius],'rad'),
          ('position_radius_m',[0.],[radius],'m'),('rotation_radius_rad',[0.],[yaw_radius],'rad')]
    return [dict(role='object',field=field,lower=lo,upper=hi,unit=unit,source_ref=source_ref) for field,lo,hi,unit in rows]


def promote_lift_catalog(native_catalog,annotations,activation_ref,native_binding_ref,artifact_root):
    """Consume an explicitly reviewed activation; no automatic evidence fitting.

    Inputs are coordinator-owned private policy artifacts, never model output.
    Only the one source box/structure and profiles actually used by its measured
    calibration are promoted. Other families remain at their existing status.
    """
    activation=read_ref(activation_ref,artifact_root)
    require(activation.get('schema_version')=='lift_profile_activation_receipt_v1' and activation.get('status')=='pass' and activation.get('profile_enabled') is True and activation.get('qualified') is False,'explicit scoped policy activation required')
    profile=read_ref(activation['profile'],artifact_root);calibration=read_ref(activation['calibration'],artifact_root)
    require(profile.get('enabled') is True and calibration['status']=='pass' and calibration['profile_sha256']==activation['profile']['sha256'] and calibration['required_checks']==profile['required_checks'],'activated profile/calibration hash mismatch')
    binding=read_ref(native_binding_ref,artifact_root)
    from .importers.native_check import FIELDS
    require(set(binding['model_fields'])==set(FIELDS),'complete measured41-field native geometry required')
    require(binding.get('schema_version')=='lift_native_binding_v1' and binding['model_fields_sha256']==profile['native_model_fields_sha256'] and hashlib.sha256(canonical(binding['model_fields']).encode()).hexdigest()==binding['model_fields_sha256'],'measured native model differs from reviewed source geometry')
    require(native_binding_ref in calibration['evidence_registry'].values(),'geometry is absent from verified calibration evidence')
    config=read_ref(binding['config'],artifact_root);require(config['definition']['family']=='F01' and len(config['asset_bindings'])==1,'single-source-box calibration only')
    require(any(case['config']==binding['config'] for case in calibration['good_cases']),'geometry config not part of actual calibration')
    n=copy.deepcopy(native_catalog);a=copy.deepcopy(annotations)
    # Reject drifting annotations before using their semantic owners.
    candidate=project_catalog(n,a)
    require(candidate['catalog']['assets'] and candidate['catalog']['structures'],'source semantic catalog did not project')
    source=config['asset_bindings'][0];mid=source['manifest_id'];asset=n['assets'][mid]
    require(asset['asset_ref']==source['asset_ref'],'source asset binding differs')
    measured=asset['measured_source_geometry'];box=binding['target']['collision_geometry'][0]
    require(all(math.isclose(a,2*b,rel_tol=1e-12,abs_tol=1e-12) for a,b in zip(measured['size_m'],box['half_size_m'])) and len(measured['size_m'])==3,'source asset dimensions differ from measured scene')
    sid=config['definition']['references'][0]['structure_id'];require(n['structures'][sid]['family']=='F01' and n['structures'][sid]['max_conditions']==1,'uncalibrated source multiplicity')
    matching_case=next(case for case in calibration['good_cases'] if case['config']==binding['config'])
    build=read_ref(matching_case['build_manifest'],artifact_root)
    runtime=read_ref(build['runtime_lock'],artifact_root)
    proof=read_ref(runtime['proof_native_compile_runtime'],artifact_root)
    original=read_ref(proof['catalog'],artifact_root)
    require(original['assets'][mid]==asset and original['structures'][sid]==n['structures'][sid],'native source record differs from actual calibration compile catalog')
    refs=[activation_ref,activation['calibration']]
    def enable(row):row.update(status='enabled',enabled=True,calibration_status='calibrated',calibration_refs=copy.deepcopy(refs))
    enable(asset);enable(n['structures'][sid])
    ids={config[key] for key in ('runtime_profile','checker_profile','verification_profile')}
    ids|={config['definition']['scene']['workspace_profile'],config['definition']['initialization']['profile_ref']}
    ids|={condition['profile_ref'] for condition in config['definition']['goal']['conditions']}
    for ref in ids:
        require(n['profiles'][ref]==original['profiles'][ref],'native profile differs from actual calibration compile catalog')
        enable(n['profiles'][ref])
    require(config['verification_profile']==profile['id'],'verification policy identity differs')
    n['profiles'][profile['id']].update(verification_policy=activation['profile'],native_model_fields_sha256=profile['native_model_fields_sha256'])
    init=config['definition']['initialization']['profile_ref']
    a['profiles'][init]['parameter_domains']=geometry_domains(binding,init,support_gap_m=profile['stability_caps']['support_gap_m'])
    a['profiles'][init]['locked_constraints']+=['Upright centered source box on measured horizontal table; seed variation diameter <= original registration 5cm /15deg; each task still requires fresh verification.']
    a['assets'][mid]['native_sha256']=record_sha256(asset)
    for row in a['profiles'].values():
        source_rows=n['assets' if row['native_kind']=='asset' else 'profiles']
        if row['native_ref'] in source_rows:row['native_sha256']=record_sha256(source_rows[row['native_ref']])
    a['structures'][sid]['native_sha256']=record_sha256(n['structures'][sid])
    a['revision']+=':reviewed-lift-geometry-v1'
    projected=project_catalog(n,a);require(projected['capability_status']['F01']=='ready','reviewed F01 catalog still missing a required binding')
    return dict(native_catalog=n,annotations=a,projection=projected,activation=activation_ref,geometry=native_binding_ref,qualified=False)
