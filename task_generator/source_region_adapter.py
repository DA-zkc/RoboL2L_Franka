"""Source-backed measurement sites as versioned, public catalog assets.

A site is not collision geometry or a certificate of support/reachability.
The original asset stays present, and this explicit derivative stays pending.
No task/family names are used to discover a region, frame, or capability.
"""
import copy
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from task_proposer.contracts import require
from task_proposer.artifacts import read_ref, file_ref, seal
from .catalog_projection import record_sha256


def measurement_region_xml(destination_xml, region_xml, *, source_site,
                           destination_body, site_name):
    """Copy one fully explicit source site; change no existing XML element."""
    root=ET.fromstring(destination_xml);reference=ET.fromstring(region_xml)
    sites=[s for s in reference.iter('site') if s.get('name')==source_site]
    bodies=[b for b in root.iter('body') if b.get('name')==destination_body]
    require(len(sites)==1 and len(bodies)==1,'unique source site and destination body required')
    require(site_name and not any(s.get('name')==site_name for s in root.iter('site')),'derived measurement site already exists')
    source=sites[0]
    # Copying attributes must not accidentally inherit another asset's defaults.
    # Source regions needing default materialization are explicitly unsupported.
    require(not source.get('class') and all(k in source.attrib for k in ('type','size','pos','quat')),'explicit source site geometry/frame required')
    require(source.get('type') in ('box','ellipsoid','sphere','cylinder','capsule'),'unsupported source measurement site shape')
    require(not any(k in source.attrib for k in ('fromto','euler','axisangle','xyaxes','zaxis','material')),'source site needs explicit independent quaternion/appearance')
    for key,count in (('pos',3),('quat',4)):
        values=[float(v) for v in source.get(key).split()]
        require(len(values)==count and all(math.isfinite(v) for v in values),'invalid source site frame')
    size=[float(v) for v in source.get('size').split()]
    require(size and all(math.isfinite(v) and v>0 for v in size),'invalid source site size')
    site=copy.deepcopy(source);site.set('name',site_name);bodies[0].append(site)
    return ET.tostring(root,encoding='utf-8'),dict(change='add_one_nonphysical_measurement_site',source_site=source_site,destination_body=destination_body,site_name=site_name,site_attributes=dict(site.attrib),all_original_xml_elements_unchanged=True,task_validity_validated=False)


def register_region_records(catalog,annotations,manifest_id,*,xml_ref,source_files,
                            source_region_ref,source_site,destination_body,alias,
                            support_geoms,fidelity_ref):
    """Bind a verified derived XML into the normal proposer projection path."""
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    parent=native['assets'][manifest_id];old=semantic['assets'][manifest_id]
    require(old['native_sha256']==record_sha256(parent),'source asset annotation digest mismatch')
    require(alias and '.' not in alias and '{' not in alias,'one explicit region alias required')
    require(support_geoms and set(support_geoms)<=set(parent['native_binding']['geoms']),'region requires declared physical support geometry')
    require(alias not in parent.get('native_parts',{}),'source region alias already exists')
    site='{entity}_'+alias
    proof=dict(schema_version='source_measurement_site_adapter_v1',parent_manifest_id=manifest_id,
        parent_asset_sha256=record_sha256(parent),parent_xml=copy.deepcopy(parent['procedural_xml']),
        source_region_xml=copy.deepcopy(source_region_ref),source_site=source_site,
        destination_body=destination_body,derived_site=site,support_geoms=list(support_geoms),
        native_fidelity=copy.deepcopy(fidelity_ref),scope='measurement_site_only_no_collision_or_task_validity_change',
        qualification_reused=False)
    asset=copy.deepcopy(parent)
    asset.update(procedural_xml=copy.deepcopy(xml_ref),status='candidate_only',enabled=False,
        calibration_status='pending',calibration_refs=[],pending_calibration_reason='Source-backed measurement site variant requires fresh task and calibration checks.')
    asset['source_refs']=sorted(set(parent['source_refs'])|{source_region_ref['path']})
    asset['source_hashes'].update({r['path']:r['sha256'] for r in source_files+[source_region_ref,fidelity_ref]})
    asset['native_binding']['sites'].append(site)
    asset.setdefault('native_parts',{})[alias]=dict(kind='site',name=site)
    asset['adapter_modifications']=copy.deepcopy(parent.get('adapter_modifications',[]))+[proof]
    digest=record_sha256(dict(parent_manifest=manifest_id,xml=xml_ref,proof=proof))
    mid='manifest:source_region/'+digest;asset['asset_ref']='asset:source_region/'+digest
    asset['category']='tg_region_'+''.join(chr(ord('a')+int(c,16)) for c in digest[:32])
    native['assets'][mid]=asset;native['asset_roots']=sorted(set(native['asset_roots'])|{str(Path(xml_ref['path']).parent)})
    physical='physical:source_region/'+digest
    parts=copy.deepcopy(old['semantics']['parts'])
    for part in parts:part['profile_ref']=physical
    parts.append(dict(name=alias,kind='site',affordances=[],profile_ref=physical,native_kind='site',native_ref=site))
    new_semantics=copy.deepcopy(old['semantics']);new_semantics.update(parts=parts,physical_definition_ref=physical)
    semantic['assets'][mid]=dict(native_sha256=record_sha256(asset),semantics=new_semantics)
    semantic['profiles'][physical]=dict(native_kind='asset',native_ref=mid,native_sha256=record_sha256(asset),
        profile=dict(id=physical,kind='physical',summary='Complete source asset with a source-backed nonphysical measurement site; fresh calibration required.',source_refs=asset['source_refs']),parameter_domains=[],locked_constraints=['Preserve all source geometry, joints, constraints and the exact copied source region.'])
    semantic['revision']='source-region-adapter:'+digest
    semantic['source_refs']=sorted(set(semantic['source_refs'])|set(asset['source_refs']))
    return dict(catalog=native,annotations=semantic,manifest_id=mid,asset_ref=asset['asset_ref'],
        physical_profile_ref=physical,adapter=proof,qualified=False)


def add_source_region_adapter(catalog,annotations,manifest_id,*,source_region_ref,
                             source_site,destination_body,alias,support_geoms,destination):
    """Materialize and measure a derivative, then return public catalog records.

    This is a catalog preparation API, not a test-only registry or goal override.
    It uses the ordinary source-root exporter and actual native MuJoCo models.
    """
    import mujoco
    from runtime_plugins.tg_generated_env.native_export import export_native_model
    from .importers.native_check import compare_models,FIELDS
    parent=catalog['assets'][manifest_id]
    require(parent['factory']=='serialized_mjcf','region adapter requires a serialized source asset')
    original=read_ref(parent['procedural_xml'],json_value=False)
    region=read_ref(source_region_ref,json_value=False)
    raw,xml_proof=measurement_region_xml(original,region,source_site=source_site,destination_body=destination_body,site_name=alias)
    source=mujoco.MjModel.from_xml_path(parent['procedural_xml']['path'])
    for name in support_geoms:
        raw_name=name.removeprefix('{entity}_');gid=mujoco.mj_name2id(source,mujoco.mjtObj.mjOBJ_GEOM,raw_name)
        require(gid>=0 and bool(source.geom_contype[gid] or source.geom_conaffinity[gid]),'region requires actual physical support geometry')
    refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw.decode())),destination,catalog['asset_roots'],source_base=Path(parent['procedural_xml']['path']).parent)
    derived=mujoco.MjModel.from_xml_path(refs[0]['path'])
    fields=FIELDS+('neq','qpos0','eq_type','eq_obj1id','eq_obj2id','eq_data','eq_active0','eq_solref','eq_solimp','jnt_margin','jnt_solref','jnt_solimp')
    comparison=compare_models(source,derived,fields=fields)
    require(comparison['status']=='pass','measurement site adapter changed source physics')
    require(derived.nsite==source.nsite+1,'measurement site adapter must add exactly one site')
    sid=mujoco.mj_name2id(derived,mujoco.mjtObj.mjOBJ_SITE,alias)
    bid=mujoco.mj_name2id(derived,mujoco.mjtObj.mjOBJ_BODY,destination_body)
    require(sid>=0 and bid>=0 and int(derived.site_bodyid[sid])==bid,'measurement site frame changed')
    comparison.update(xml_proof=xml_proof,source_xml=parent['procedural_xml'],derived_xml=refs[0],
        actual_support_geoms=list(support_geoms),mujoco_version=mujoco.__version__,qualified=False)
    fidelity=seal(Path(destination).parent/'source-region-evidence',comparison)
    return register_region_records(catalog,annotations,manifest_id,xml_ref=refs[0],source_files=refs,
        source_region_ref=source_region_ref,source_site=source_site,destination_body=destination_body,
        alias=alias,support_geoms=support_geoms,fidelity_ref=fidelity)
