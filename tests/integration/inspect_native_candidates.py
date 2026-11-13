"""Read installed native factory assets without opening a scene.

Only source-grounded metadata is emitted. Asset status stays candidate_only;
no pose, cavity, grasp, threshold, or production task is invented here.
"""
import argparse
import hashlib
import importlib
import json
from pathlib import Path


def native_source_sites(obj):
    # SDK inventory may omit nested source sites (e.g. stove cook_region).
    # Bind actual retained XML names, never synthesize a site or its pose.
    return sorted(set(obj.sites)|{e.get('name') for e in obj.get_obj().iter('site') if e.get('name')})


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--category',action='append',default=[])
    p.add_argument('--fixture-category',action='append',default=[])
    p.add_argument('--source-ref',action='append',required=True)
    p.add_argument('--unit-source-ref',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    from runtime_plugins.tg_generated_env import native_benchmark
    package=native_benchmark().__name__.rsplit('.',1)[0]
    get_object_fn=importlib.import_module(package+'.envs.objects').get_object_fn
    from runtime_plugins.tg_generated_env.native_export import FILE_ATTRIBUTES
    from runtime_plugins.tg_generated_env.parts import source_part_bindings
    result={}
    if not a.category and not a.fixture_category:p.error('at least one category or fixture-category required')
    for category in a.category+a.fixture_category:
        entity='native_probe';is_fixture=category in a.fixture_category
        obj=get_object_fn(category)(name=entity,**({'joints':None} if is_fixture else {}))
        paths={Path(obj.file).resolve(strict=True)}
        for element in obj.asset.iter():
            for attribute in FILE_ATTRIBUTES:
                name=element.get(attribute)
                if name:
                    path=Path(name)
                    if not path.is_absolute():path=Path(obj.folder)/path
                    paths.add(path.resolve(strict=True))
        hashes={str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}
        def template(name):return name.replace(entity,'{entity}')
        binding=dict(body=template(obj.root_body),joints=[template(x) for x in obj.joints],sites=[template(x) for x in native_source_sites(obj)],geoms=[template(x) for x in obj.contact_geoms])
        asset_ref='asset:native/'+category+'@'+hashlib.sha256(Path(obj.file).read_bytes()).hexdigest()
        result['manifest:native/'+category]=dict(asset_ref=asset_ref,category=category,status='candidate_only',units='m_kg_s',unit_source_ref=a.unit_source_ref,source_refs=a.source_ref,source_hashes=hashes,collision_geometry=bool(obj.contact_geoms),runtime_compatible=True,runtime_compatibility_evidence='Installed native get_object_fn factory constructed the original XML object; full scene compilation and physics validation remain pending.',pending_calibration_reason='Native full-scene compilation, calibrated positive/bad cases and family Oracle pending',native_binding=binding,native_parts=source_part_bindings(binding),source_xml=str(Path(obj.file).resolve()),source_rotation=str(getattr(obj,'rotation',None)),source_rotation_axis=str(getattr(obj,'rotation_axis',None)),native_kind='fixture' if is_fixture else 'object',source_joint_xml=[dict(element.attrib) for element in obj.get_obj().iter('joint')],source_compiler=dict(obj.root.find('compiler').attrib) if obj.root.find('compiler') is not None else {})
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(dict(schema_version='native_candidate_inspection_v2',assets=result,production_enabled=False),indent=2,sort_keys=True)+'\n')
    print(json.dumps(dict(output=str(a.output),categories=a.category+a.fixture_category,production_enabled=False)))


if __name__=='__main__':main()
