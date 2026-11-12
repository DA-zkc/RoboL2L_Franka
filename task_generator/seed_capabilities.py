"""Source-backed seed setter capabilities, separate from historical controls.

Permissions describe implemented reset operations, not stable placements or
physical feasibility. Numeric registration/profile domains remain authoritative.
Missing source evidence is unknown and never proves an asset physically fixed.
"""
import copy
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from task_proposer.artifacts import file_ref, read_ref
from task_proposer.contracts import require

HISTORICAL_SCOPE='historical_source_control_initialization_reference_not_a_hard_domain'


def source_seed_capability(asset,*,source_roots=()):
    """Inspect the exact serialized source root consumed by the real importer.

    Includes are resolved by the existing native dependency reader. No scene,
    simulator, source factory or optimizer is started. Every consumed XML must
    be hash-locked; a missing source is unknown, a changed source is rejected.
    """
    result=dict(schema_version='source_seed_capability_v1',allowed_vary=[],pose_status='unknown',
                pose_reason='source_importer_or_xml_evidence_unavailable',articulation_status='unknown',
                articulation_reason='complete_scalar_evidence_unavailable',source_refs=[],
                scope='implemented_seed_setter_capability_not_physical_feasibility_or_registration_domain')
    if asset.get('factory')!='serialized_mjcf' or not asset.get('procedural_xml'):
        return result
    source=asset['procedural_xml'];hashes=dict(asset.get('source_hashes',{}))
    require(hashes.get(source['path'])==source['sha256'],'seed capability source XML is not hash-locked')
    consumed={}
    roots=[Path(path).resolve() for path in source_roots]
    def read_locked(path):
        path=Path(path).resolve()
        require(not roots or any(path.is_relative_to(root) for root in roots),'seed capability source escapes declared roots')
        require(str(path) in hashes,'seed capability XML dependency is not hash-locked')
        ref=dict(path=str(path),sha256=hashes[str(path)])
        raw=read_ref(ref,json_value=False);consumed[str(path)]=ref
        return raw
    try:
        from runtime_plugins.tg_generated_env.native_file_dependencies import NativeFileDependencies
        path=Path(source['path']).resolve();tree=ET.fromstring(read_locked(path))
        dependencies=NativeFileDependencies(tree,path.parent,roots,include_assets=False,read_file=read_locked)
        expanded=dependencies.expanded_root()
    except OSError:
        result['pose_reason']='source_xml_bytes_unavailable'
        return result
    result['source_refs']=[consumed[key] for key in sorted(consumed)]
    code=Path(__file__).resolve().parents[1]/'runtime_plugins/tg_generated_env'
    result['importer_source']=file_ref(code/'procedural_asset.py')
    result['setter_source']=file_ref(code/'native_domain.py')
    binding=asset.get('native_binding',{});template=binding.get('body','')
    if not template.startswith('{entity}_'):
        result['pose_reason']='explicit_source_root_binding_unavailable'
        return result
    name=template.removeprefix('{entity}_')
    imported=tree.find('worldbody/body/body')
    if imported is None or imported.get('name')!=name:
        result['pose_reason']='bound_root_does_not_match_serialized_importer_subtree'
        return result
    matches=[body for body in expanded.findall('.//worldbody//body') if body.get('name')==name]
    if len(matches)!=1:
        result['pose_reason']='source_root_binding_missing_or_ambiguous'
        return result
    body=matches[0];parents={child:parent for parent in expanded.iter() for child in parent}
    chain=[];current=body
    while current.tag=='body':
        chain.append(current);current=parents[current]
    root_joints=[joint for joint in body if joint.tag in ('joint','freejoint')]
    free=[joint for joint in root_joints if joint.tag=='freejoint' or joint.get('type')=='free']
    result['root_joint_names']=[joint.get('name') for joint in root_joints]
    ancestry_fixed=all(not list(parent.findall('joint')) and not list(parent.findall('freejoint'))
                       and parent.get('mocap','false')!='true' for parent in chain[1:])
    free_names={joint.get('name') for joint in free}
    registered={value.removeprefix('{entity}_') for value in binding.get('joints',[]) if value.startswith('{entity}_')}
    if asset.get('native_kind')=='fixture' or asset.get('preassembled_evidence'):
        result['pose_reason']='fixed_or_preassembled_source_needs_explicit_installation_variation_evidence'
    elif body.get('mocap','false')=='true' or not ancestry_fixed:
        result['pose_reason']='source_root_has_moving_or_mocap_ancestry'
    elif len(root_joints)!=1 or len(free)!=1:
        result['pose_status']='unsupported'
        result['pose_reason']='source_root_incompatible_with_unique_freejoint_setter'
    elif not any(joint.tag=='freejoint' or joint.get('type')=='free'
                 for joint in imported if joint.tag in ('joint','freejoint')):
        result['pose_reason']='importer_root_freejoint_not_explicit_in_source_subtree'
    elif None in free_names or not free_names<=registered:
        result['pose_reason']='unique_registered_root_freejoint_not_established'
    elif any(element.tag!='joint' and element.get('active','true')!='false'
             for group in expanded.findall('equality') for element in group):
        result['pose_reason']='source_body_attachment_requires_explicit_pose_evidence'
    else:
        result.update(pose_status='supported',pose_reason='serialized_bound_freejoint_and_original_xy_yaw_setter')
        result['allowed_vary']+=['object_xy','object_yaw']

    scalar=asset.get('scalar_joints',[]);evidence=asset.get('evidence_source_joint_constraints',{})
    if not scalar:
        result.update(articulation_status='not_applicable',articulation_reason='no_declared_scalar_coordinates')
        return result
    if evidence.get('schema_version')!='source_joint_constraints_v1' or evidence.get('source_xml')!=source:
        return result
    declared={joint['joint_ref']:joint for joint in scalar};measured={joint['joint_ref']:joint for joint in evidence['joints']}
    actual={joint.get('name') for joint in body.iter('joint') if joint.get('type','hinge')!='free'}
    complete=(len(declared)==len(scalar) and set(declared)==set(measured)
              and {ref.removeprefix('{entity}_') for ref in declared}==actual)
    def xml_matches(ref,joint):
        elements=[element for element in body.iter('joint') if element.get('name')==ref.removeprefix('{entity}_')]
        if len(elements)!=1:return False
        element=elements[0]
        if not {'type','axis','range','limited'}<=set(element.attrib) or element.get('limited')!='true':return False
        try:
            axis=list(map(float,element.get('axis').split()));limits=list(map(float,element.get('range').split()))
            norm=math.sqrt(sum(value*value for value in axis))
            if len(axis)!=3 or len(limits)!=2 or norm<=0 or not all(math.isfinite(value) for value in [*axis,*limits]):return False
            axis=[value/norm for value in axis]
            angle=dependencies.settings.get('angle','degree')
            if element.get('type')=='hinge':
                if angle not in ('radian','degree'):return False
                if angle=='degree':limits=list(map(math.radians,limits))
            return (element.get('type')==joint['joint_type'] and limits[0]<limits[1]
                    and len(joint['axis'])==3 and len(joint['limits'])==2
                    and all(math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12) for a,b in zip(axis+limits,joint['axis']+joint['limits'])))
        except (ValueError,TypeError,KeyError):return False
    if not complete or any(joint.get('joint_type') not in ('slide','hinge')
                           or any(joint.get(key)!=measured[ref].get(key) for key in ('joint_type','axis','limits'))
                           for ref,joint in declared.items()):
        result['articulation_reason']='scalar_declaration_and_measured_source_mismatch'
    elif any(element.get('active','true')!='false' for group in expanded.findall('equality') for element in group if element.tag=='joint'):
        result['articulation_status']='unsupported'
        result['articulation_reason']='active_source_coupling_not_supported_by_independent_joint_sampler'
    elif any(row.get('active') is True for row in evidence.get('equalities',[])):
        result['articulation_reason']='scalar_coupling_metadata_and_source_xml_disagree'
    elif not all(xml_matches(ref,joint) for ref,joint in declared.items()):
        result['articulation_reason']='explicit_xml_scalar_axis_limits_or_defaults_not_established'
    else:
        result.update(articulation_status='supported',articulation_reason='complete_measured_scalar_coordinates_without_active_coupling')
        result['allowed_vary'].append('articulation_qpos')
    return result


def migrate_source_seed_capabilities(catalog,annotations):
    """Return a new annotation revision; never write or mutate an old catalog.

    Only historical source-record annotations are migrated. Other published
    capabilities remain untouched. If source bytes cannot be reopened, retain
    existing permissions and expose an unknown diagnostic instead of clearing
    capabilities or inventing a physical restriction.
    """
    from .catalog_projection import record_sha256
    updated=copy.deepcopy(annotations);diagnostics=[]
    for mid,row in updated['assets'].items():
        semantics=row['semantics']
        if semantics.get('orientation_scope')!=HISTORICAL_SCOPE:
            continue
        asset=catalog['assets'][mid]
        require(row['native_sha256']==record_sha256(asset),'seed capability asset annotation digest mismatch')
        capability=source_seed_capability(asset,source_roots=catalog.get('asset_roots',()))
        old=copy.deepcopy(semantics['allowed_vary'])
        incompatible=[]
        if capability['pose_status']=='unsupported':incompatible.extend(flag for flag in ('object_xy','object_yaw') if flag in old)
        if capability['articulation_status']=='unsupported' and 'articulation_qpos' in old:incompatible.append('articulation_qpos')
        if incompatible:
            diagnostics.append(dict(manifest_id=mid,status='capability_conflict',conflicting_allowed_vary=incompatible,
                                    reason='published_permissions_conflict_with_confirmed_setter_evidence',capability=capability))
            continue
        semantics.setdefault('historical_control_allowed_vary',old)
        # Unknown source availability must not revoke an already published
        # permission. New proven reset operations can be added independently.
        semantics['allowed_vary']=list(dict.fromkeys([*old,*capability['allowed_vary']]))
        published=semantics.get('seed_capability')
        retain_proof=published is not None and 'unknown' in (capability['pose_status'],capability['articulation_status'])
        if not retain_proof:semantics['seed_capability']=capability
        physical=semantics['physical_definition_ref']
        if not retain_proof and physical in updated.get('profiles',{}):
            updated['profiles'][physical]['profile'].setdefault('parameters',{})['seed_capability']=copy.deepcopy(capability)
        diagnostics.append(dict(manifest_id=mid,status=capability['pose_status'],reason=capability['pose_reason'],
                                previous_allowed_vary=old,allowed_vary=semantics['allowed_vary']))
    conflict=any(row['status']=='capability_conflict' for row in diagnostics)
    if not conflict:updated['revision']=annotations['revision']+':seed-capabilities-v1:'+record_sha256(updated)[:16]
    return dict(status='capability_conflict' if conflict else 'prepared',annotations=None if conflict else updated,diagnostics=diagnostics,native_catalog_sha256=record_sha256(catalog),
                scope='new_public_annotation_revision_only_existing_tasks_and_physics_unchanged')
