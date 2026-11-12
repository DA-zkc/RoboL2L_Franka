"""Export realized procedural objects and register isolated native categories.

The caller supplies the actual source environment object. Constructor constants,
randomized dimensions, density, inertia, friction and visuals are never guessed.
"""
import copy
import hashlib
import importlib
import inspect
from pathlib import Path
import re
from types import SimpleNamespace
import xml.etree.ElementTree as ET
from task_proposer.contracts import require
from task_proposer.identity import canonical
from task_generator.importers.mjcf import REFERENCES
from .native_export import export_native_model


def _renamed_identifier(element,attribute,value,rename):
    # MJCF names and scalar references are complete strings, including spaces.
    # flex.body is an explicit list of body names; do not infer list semantics
    # from whitespace in an ordinary name/body1/joint1/class attribute.
    if element.tag=='flex' and attribute=='body':
        return ' '.join(rename.get(token,token) for token in value.split())
    return rename.get(value,value)


def procedural_content_digest(path,*,source_roots=None):
    """Hash native XML/asset bytes independent of source/export file locations."""
    path=Path(path).resolve(strict=True)
    from .native_export import FILE_ATTRIBUTES
    roots=[Path(root).resolve(strict=True) for root in source_roots] if source_roots is not None else [path.parent]
    require(roots and all(root.is_dir() and root!=Path('/') for root in roots),'declared procedural source roots required')
    def allowed(file):
        require(any(file.is_relative_to(root) for root in roots),'procedural dependency outside declared source roots')
        return file
    active=set()
    def tree_digest(file):
        allowed(file)
        require(file not in active,'cyclic procedural XML dependency')
        active.add(file);tree=ET.fromstring(file.read_bytes())
        compiler=tree.find('compiler');dirs=compiler.attrib if compiler is not None else {}
        for element in tree.iter():
            for attribute in FILE_ATTRIBUTES:
                if not element.get(attribute):continue
                folder=dirs.get('meshdir' if element.tag in ('mesh','hfield') else 'texturedir',dirs.get('assetdir',''))
                dependency=Path(element.get(attribute))
                if not dependency.is_absolute():dependency=file.parent/folder/dependency
                dependency=allowed(dependency.resolve(strict=True))
                digest=tree_digest(dependency) if element.tag=='include' else hashlib.sha256(dependency.read_bytes()).hexdigest()
                element.set(attribute,'sha256:'+digest)
        if compiler is not None:
            for key in ('meshdir','texturedir','assetdir'):compiler.attrib.pop(key,None)
        # Attributes and whitespace carry no physical ordering semantics.
        def node(element):return dict(tag=element.tag,attributes=dict(element.attrib),children=[node(child) for child in element])
        active.remove(file)
        return hashlib.sha256(canonical(node(tree)).encode()).hexdigest()
    return tree_digest(path)


def _source_export_constraints(obj,body):
    """Resolve source equalities in a private tree before any export changes.

    The standalone export is compiled and checked below. Tendon dependencies
    need their own effective mechanical-parameter contract; reject them until
    that is available rather than dropping or claiming to preserve them.
    """
    original=getattr(obj,'root',None)
    if original is None:return [],[]
    require(not any(len(section) for section in original.findall('tendon')),
            'procedural export source tendon dependencies are not validated')
    elements=[e for section in original.findall('equality') for e in section]
    if not elements:return [],[]
    require(getattr(obj,'file',None) is not None,
            'source equalities require their immutable source/default context')
    from .source_constraints import restore_source_equality_defaults,_capture,_materialized_element
    root=copy.deepcopy(original)
    proxy=SimpleNamespace(root=root,file=obj.file,naming_prefix=obj.naming_prefix,get_obj=lambda:body)
    restore_source_equality_defaults(proxy,namespaced=True)
    records=_capture(root,ET.tostring(root,encoding='unicode'))
    # Retain the compiler unit/default context; materialized equality values
    # include source solver defaults and native-derived weld reference poses.
    headers=[copy.deepcopy(e) for e in root if e.tag in ('compiler','default')]
    equality=ET.Element('equality')
    for row in records:equality.append(_materialized_element(row))
    return headers+[equality],records


def export_procedural_asset(obj,destination,*,source_refs,unit_source_ref,source_roots,native_model=None,fixed_base=False):
    require(source_refs and unit_source_ref,'procedural source/unit provenance required')
    prefix=obj.naming_prefix
    require(prefix,'procedural source namespace required')
    body=copy.deepcopy(obj.get_obj());asset=copy.deepcopy(obj.asset)
    constraint_trees,constraint_records=_source_export_constraints(obj,body)
    realized=hashlib.sha256(b''.join(ET.tostring(tree) for tree in (body,asset,*constraint_trees))).hexdigest()
    require(type(fixed_base) is bool,'fixed source base adapter must be explicit boolean')
    modifications=[]
    if fixed_base:
        removed=[]
        for joint in list(body.findall('joint')):
            if joint.get('type')=='free':removed.append(joint.get('name'));body.remove(joint)
        if removed:modifications.append(dict(kind='fixed_source_root_base',removed_root_free_joints=removed,scope='Explicit ready-fixture variant; source geometry/mass/inertia/scalar joints preserved. Not unchanged source dynamics.'))
    trees=(body,asset,*constraint_trees)
    names={element.get('name') for root in trees for element in root.iter() if element.get('name')}
    names|={element.get('class') for root in trees for element in root.iter('default') if element.get('class')}
    rename={name:name[len(prefix):] if name.startswith(prefix) else name for name in names}
    for root in trees:
        for element in root.iter():
            for key,value in list(element.attrib.items()):
                if key=='name' or key in REFERENCES or key in ('class','childclass'):
                    element.set(key,_renamed_identifier(element,key,value,rename))
    xml=ET.Element('mujoco')
    for tree in constraint_trees:xml.append(tree)
    xml.append(asset);world=ET.SubElement(xml,'worldbody')
    envelope=ET.SubElement(world,'body',name='asset_envelope');envelope.append(body)
    # Source geometry metadata is retained for native source APIs, never used
    # as measured collision extent/cavity proof.
    for attribute in ('bottom_offset','top_offset','horizontal_radius'):
        if not hasattr(obj,attribute):continue
        value=getattr(obj,attribute)
        values=[float(value),0.,0.] if attribute=='horizontal_radius' else list(map(float,value))
        name={'bottom_offset':'bottom_site','top_offset':'top_site','horizontal_radius':'horizontal_radius_site'}[attribute]
        ET.SubElement(envelope,'site',name=name,pos=' '.join(map(str,values)),size='0.001',rgba='0 0 0 0')
    refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:ET.tostring(xml,encoding='unicode'))),destination,source_roots)
    file=Path(refs[0]['path'])
    if constraint_records:
        import mujoco
        from .source_constraints import verify_source_equalities
        expected=copy.deepcopy(constraint_records)
        for index,row in enumerate(expected):
            row['target_index']=index
            for endpoint in row['objects']:
                if endpoint is not None:endpoint['name']=rename.get(endpoint['name'],endpoint['name'])
            row['references']={rename.get(name,name):value for name,value in row['references'].items()}
        verify_source_equalities(mujoco.MjModel.from_xml_path(str(file)),dict(task_equality_count=len(expected),source_rows=expected))
    manifest=dict(schema_version='native_procedural_asset_v2',status='candidate_only',exported_xml=str(file),realized_source_sha256=realized,source_refs=list(source_refs),units='m_kg_s',unit_source_ref=unit_source_ref,source_factory=type(obj).__module__+'.'+type(obj).__qualname__,source_hashes={r['path']:r['sha256'] for r in refs},native_binding=dict(body='{entity}_'+body.get('name'),joints=['{entity}_'+e.get('name') for e in body.iter('joint')],sites=['{entity}_'+e.get('name') for e in body.iter('site')],geoms=['{entity}_'+e.get('name') for e in body.iter('geom') if e.get('group','0')=='0']),calibration_status='pending',pending_calibration_reason='Procedural source instance exported; native reload fidelity, physical checks and family calibration pending')
    if native_model is not None:
        from .native_domain import native_physical_geoms
        bid=int(native_model.body(obj.root_body).id)
        physical=native_physical_geoms(native_model,bid)
        manifest['native_binding']['geoms']=['{entity}_'+rename[native_model.geom(g).name] for g in physical]
        manifest['collision_geometry']=bool(physical)
        manifest['physical_geom_binding_source']='actual_source_MjModel_collision_masks_independent_of_visual_group'
    from .parts import source_part_bindings
    manifest['native_parts']=source_part_bindings(manifest['native_binding'])
    manifest['adapter_modifications']=modifications
    if constraint_records:manifest['source_constraint_export']=dict(schema_version='source_equality_export_v1',source_equality_count=len(constraint_records),native_recompiled_parameters_verified=True,scope='source equality semantics only; task qualification remains pending')
    try:
        source=Path(inspect.getfile(type(obj))).resolve(strict=True)
        target=file.parent/'source-definition.py';target.write_bytes(source.read_bytes())
        manifest['source_definition']=dict(path=str(target),sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    except (TypeError,OSError):
        manifest['source_definition']=None
    manifest['physical_content_sha256']=procedural_content_digest(file)
    (file.parent/'procedural-asset.json').write_text(canonical(manifest)+'\n')
    return manifest


def bind_physical_geom_metadata(obj,physical_geoms):
    """Register each actual collider once without changing XML or rendering.

    SDK Task maps visual_geoms+contact_geoms into unique IDs. A source group1
    geom may still physically collide; retain its contact classification and
    remove only the duplicate inventory entry. Its XML visual group is intact.
    """
    names=[g.format(entity=obj.name).removeprefix(obj.naming_prefix) for g in physical_geoms]
    require(len(names)==len(set(names)),'duplicate physical source geom binding')
    obj._contact_geoms=names
    obj._visual_geoms=[g for g in obj._visual_geoms if g not in set(names)]


def namespace_serialized_identifiers(trees,prefix):
    """Namespace raw serialized identifiers exactly once, even prefix matches.

    The SDK's add_prefix deliberately skips names starting with prefix, which
    confuses a local needle_vis/ring_0 with instances named needle/ring. These
    trees are raw source data; no identifier is already an instance namespace.
    """
    names={e.get('name') for tree in trees for e in tree.iter() if e.get('name')}
    names|={e.get('class') for tree in trees for e in tree.iter('default') if e.get('class')}
    rename={name:prefix+name for name in names}
    for tree in trees:
        for element in tree.iter():
            for key,value in list(element.attrib.items()):
                if key=='name' or key in REFERENCES or key in ('class','childclass'):
                    element.set(key,_renamed_identifier(element,key,value,rename))


def register_procedural_asset(category,xml_path,*,physical_geoms=None):
    """Official object registration; the serialized body retains its joints/sites."""
    require(re.fullmatch(r'tg_[a-z]+(?:_[a-z]+)*',category),'procedural category must use tg_ namespace')
    try:base=importlib.import_module('libero.envs.base_object')
    except ModuleNotFoundError:base=importlib.import_module('libero.libero.envs.base_object')
    from robosuite.models.objects import MujocoXMLObject
    xml_path=Path(xml_path).resolve(strict=True)
    signature=hashlib.sha256(xml_path.read_bytes()).hexdigest()
    if category in base.OBJECTS_DICT:
        require(getattr(base.OBJECTS_DICT[category],'_tg_asset_sha256',None)==signature,'procedural asset category collision')
        return base.OBJECTS_DICT[category]

    class SerializedNativeObject(MujocoXMLObject):
        _tg_asset_sha256=signature
        def __init__(self,name,**kwargs):
            # The realized serialized subtree owns all original joints/sites.
            super().__init__(str(xml_path),name=name,joints=None,obj_type='all',duplicate_collision_geoms=False)
            if physical_geoms is not None:
                bind_physical_geom_metadata(self,physical_geoms)
            self.object_properties={'vis_site_names':{}}
            self.rotation=(0.,0.);self.rotation_axis='z'
            self.category_name=category
        def _get_object_subtree(self):
            return copy.deepcopy(self.worldbody.find('body/body'))
        def _get_object_properties(self):
            # Use the SDK's own element classification, but namespace our raw
            # trees atomically rather than its idempotent string-prefix guess.
            from .source_constraints import restore_source_equality_defaults
            restore_source_equality_defaults(self)
            from robosuite.utils.mjcf_utils import sort_elements
            elements=sort_elements(root=self.get_obj())
            require(len(elements.get('root_body',[]))==1,'serialized asset requires one source root body')
            root=elements['root_body'][0]
            self._root_body=root.get('name');self._bodies=[root.get('name')]+[e.get('name') for e in elements.get('bodies',[])]
            for attribute,key in (('_joints','joints'),('_actuators','actuators'),('_sites','sites'),('_sensors','sensors'),('_contact_geoms','contact_geoms'),('_visual_geoms','visual_geoms')):
                setattr(self,attribute,[e.get('name') for e in elements.get(key,[])])
            namespace_serialized_identifiers((self.root,self.get_obj()),self.naming_prefix)
    SerializedNativeObject.__name__=''.join(word.capitalize() for word in category.split('_'))
    base.register_object(SerializedNativeObject)
    require(base.OBJECTS_DICT.get(category) is SerializedNativeObject,'native procedural object registration failed')
    return SerializedNativeObject
