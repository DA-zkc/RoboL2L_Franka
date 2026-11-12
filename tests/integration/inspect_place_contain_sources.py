"""Read exact installed source BDDL/XML factories; never constructs MjModel/env."""
import argparse,hashlib,importlib,inspect,json,os
from pathlib import Path
import xml.etree.ElementTree as ET


def main():
    p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    from runtime_plugins.tg_generated_env import native_benchmark
    package=native_benchmark().__name__.rsplit('.',1)[0]
    factory=importlib.import_module(package+'.envs.objects').get_object_fn
    def ref(path):
        path=Path(path).resolve(strict=True);return dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    sdk=a.source_root/'third_party/LIBERO-PRO/libero/libero';tasks={}
    for family,relative in [('F02','libero_spatial/pick_up_the_black_bowl_from_table_center_and_place_it_on_the_plate.bddl'),('F03','libero_object/pick_up_the_alphabet_soup_and_place_it_in_the_basket.bddl')]:
        path=sdk/'bddl_files'/relative;tasks[family]=dict(source=ref(path),text=path.read_text())
    rows={}
    for category in ('akita_black_bowl','plate','alphabet_soup','basket'):
        obj=factory(category)(name='source_probe');folder=Path(obj.folder)
        files={str(Path(obj.file).resolve()):ref(obj.file)}
        for element in obj.asset.iter():
            for attribute in ('file','fileleft','fileright','fileup','filedown','filefront','fileback'):
                if not element.get(attribute):continue
                path=Path(element.get(attribute));path=path if path.is_absolute() else folder/path
                files[str(path.resolve())]=ref(path)
        template=lambda x:x.replace('source_probe','{entity}')
        rows[category]=dict(source_xml=ref(obj.file),factory=ref(inspect.getfile(type(obj))),source_xml_text=Path(obj.file).read_text(),assembled_object_xml=ET.tostring(obj.get_obj(),encoding='unicode'),assembled_asset_xml=ET.tostring(obj.asset,encoding='unicode'),source_hashes={path:r['sha256'] for path,r in files.items()},native_binding=dict(body=template(obj.root_body),joints=[template(x) for x in obj.joints],geoms=[template(x) for x in obj.contact_geoms],sites=[template(x) for x in sorted(set(obj.sites)|{s.get('name') for s in obj.get_obj().iter('site') if s.get('name')})]),bottom_offset=list(map(float,obj.bottom_offset)),top_offset=list(map(float,obj.top_offset)),horizontal_radius=float(obj.horizontal_radius))
    out=dict(schema_version='place_contain_source_audit_v1',tasks=tasks,assets=rows,helper=ref(__file__),scope='XML_factory_metadata_only_no_native_model_environment_or_calibration',qualified=False)
    a.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with os.fdopen(os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(out,stream,indent=2,allow_nan=False)
    print(json.dumps(dict(output=ref(a.output),source_tasks=list(tasks),source_assets=list(rows),scenes=0,qualified=False)))


if __name__=='__main__':main()
