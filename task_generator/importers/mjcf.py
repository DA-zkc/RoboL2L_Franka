"""Copy a closed MJCF dependency package with namespaced identifiers.

No physical constants are invented. Native compilation, affordance annotation and
calibration are separate gates; this importer never marks an asset buildable.
"""
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

REFERENCES = frozenset(('body','body1','body2','joint','joint1','joint2','site','site1','site2',
                        'geom','geom1','geom2','mesh','material','texture','tendon','actuator',
                        'target','objname','refsite','cranksite','slidersite'))


def import_asset(source, destination, *, asset_ref, source_root, source_commit, license_ref, scale_to_m):
    source=Path(source).resolve(strict=True)
    allowed=Path(source_root).resolve(strict=True)
    destination=Path(destination).resolve()
    if type(scale_to_m) not in (int,float) or scale_to_m != 1:
        raise ValueError('native MJCF must declare SI units; unknown/scaled meshes require a separate physical adapter')
    if destination.exists() or destination.is_relative_to(allowed):
        raise ValueError('new adapter directory must be outside readonly source root')
    trees={};raw={};dependencies={}
    main_tree=ET.fromstring(source.read_bytes())
    main_compiler=main_tree.find('compiler')
    options=main_compiler.attrib if main_compiler is not None else {}
    meshdir=options.get('meshdir',options.get('assetdir',''))
    texturedir=options.get('texturedir',options.get('assetdir',''))
    strippath=options.get('strippath','false') == 'true'

    def safe(path):
        path=path.resolve(strict=True)
        if not path.is_relative_to(allowed) or not path.is_file():
            raise ValueError('asset dependency escapes source root')
        return path

    def visit(path, parents=()):
        path=safe(path)
        if path in parents:
            raise ValueError('cyclic MJCF includes')
        if path in raw:
            return
        raw[path]=path.read_bytes()
        tree=ET.fromstring(raw[path]);trees[path]=tree
        if path != source and tree.find('compiler') is not None:
            raise ValueError('included compiler settings require native flattening before import')
        for element in tree.iter():
            for key in ('mass','density','diaginertia','fullinertia'):
                if key in element.attrib:
                    values=[float(x) for x in element.attrib[key].split()]
                    if not all(math.isfinite(x) for x in values):
                        raise ValueError('nonfinite physical parameter')
                    if key in ('mass','density') and any(x < 0 for x in values):
                        raise ValueError('negative mass or density')
                    if key == 'diaginertia' and any(x <= 0 for x in values):
                        raise ValueError('invalid principal inertia')
            for attr in ('file','fileleft','fileright','fileup','filedown','filefront','fileback'):
                if attr not in element.attrib:
                    continue
                directory=meshdir if element.tag in ('mesh','hfield') else texturedir if element.tag=='texture' else ''
                name=element.attrib[attr]
                if strippath and element.tag != 'include':
                    name=Path(name).name
                # Pinned MuJoCo3.3.0 resolves includes/assets relative to the main model.
                dep=safe(source.parent/directory/name)
                dependencies[(path,id(element),attr)]=dep
                if element.tag=='include':
                    visit(dep,parents+(path,))
                elif dep not in raw:
                    raw[dep]=dep.read_bytes()
    visit(source)
    prefix='a_'+hashlib.sha256(asset_ref.encode()).hexdigest()[:12]+'_'
    names={element.attrib['name']:prefix+element.attrib['name'] for tree in trees.values()
           for element in tree.iter() if 'name' in element.attrib}
    classes={element.attrib['class']:prefix+element.attrib['class'] for tree in trees.values()
             for element in tree.iter('default') if 'class' in element.attrib}
    output_names={p:hashlib.sha256(data).hexdigest()+p.suffix.lower() for p,data in raw.items()}
    for path in trees:
        # Equal XML bytes can resolve different relative dependencies in two folders.
        output_names[path]=hashlib.sha256(raw[path]+str(path.relative_to(allowed)).encode()).hexdigest()+path.suffix.lower()
    output_names[source]='model.xml'
    bindings=[]
    for path,tree in trees.items():
        for element in tree.iter():
            if 'name' in element.attrib:
                original=element.attrib['name'];element.set('name',names[original])
                bindings.append({'kind':element.tag,'source_name':original,'name':names[original]})
            for key in REFERENCES:
                if element.get(key) in names:
                    element.set(key,names[element.get(key)])
            for key in ('class','childclass'):
                if element.get(key) in classes:
                    element.set(key,classes[element.get(key)])
            for attr in ('file','fileleft','fileright','fileup','filedown','filefront','fileback'):
                if (path,id(element),attr) in dependencies:
                    element.set(attr,output_names[dependencies[(path,id(element),attr)]])
        compiler=tree.find('compiler')
        if compiler is not None:
            compiler.set('meshdir','.');compiler.set('texturedir','.');compiler.set('strippath','false')
    destination.mkdir(parents=True)
    for path,data in raw.items():
        if path in trees:
            data=ET.tostring(trees[path],encoding='utf-8',xml_declaration=True)
        (destination/output_names[path]).write_bytes(data)
    manifest={
        'schema_version':'asset_import_v1','asset_ref':asset_ref,'status':'candidate_only',
        'source_commit':source_commit,'license_ref':license_ref,'adapter_version':'mjcf-namespace-v2',
        'path_semantics':'mujoco-3.3.0/main-xml-relative',
        'scale_to_m':1,'model_path':str(destination/'model.xml'),'bindings':bindings,
        'source_hashes':{str(p.relative_to(allowed)):hashlib.sha256(v).hexdigest() for p,v in raw.items()},
        'artifact_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.iterdir()},
        'pending_checks':['native_compile','physics_calibration','affordance_binding','runtime_compatibility']}
    (destination/'manifest.json').write_text(json.dumps(manifest,indent=2))
    return manifest
