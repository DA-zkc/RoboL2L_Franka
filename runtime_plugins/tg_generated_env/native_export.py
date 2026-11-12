"""Export the actual assembled native MJCF and its declared file closure."""
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
from task_proposer.contracts import require
from task_proposer.identity import canonical


from .native_file_dependencies import FILE_ATTRIBUTES,NativeFileDependencies,DIRECTORY_ATTRIBUTES


def _ref(path):return dict(path=str(path.resolve()),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def export_native_model(inner,destination,source_roots,*,source_base=None,dependency_mapping=None):
    """Source roots are explicit SDK/generated asset directories, never '/'.

    Export is derived from the constructed native model, preserving all assembled
    names and physics. Only file locations are rebased into the frozen closure.
    """
    roots=[Path(p).resolve(strict=True) for p in source_roots]
    require(roots and all(p.is_dir() and p!=Path('/') for p in roots),'declared source roots required')
    destination=Path(destination).resolve();require(not destination.exists(),'native export destination exists')
    xml=ET.fromstring(inner.model.get_xml());files={};visiting=set();source_refs={}
    if hasattr(inner,'sim'):
        # LIBERO resets fixed fixtures by mutating live MjModel body poses.
        # Serialize those exact local native parameters, not stale XML poses.
        native=inner.sim.model._model
        for body in xml.findall('.//worldbody//body'):
            name=body.get('name')
            # Generated fixtures require named roots. Preserve untouched unnamed
            # source frames; final actual-model comparison still guards fidelity.
            if not name:continue
            bid=inner.sim.model.body_name2id(name)
            body.set('pos',' '.join(format(float(x),'.17g') for x in native.body_pos[bid]))
            for attribute in ('euler','axisangle','xyaxes','zaxis'):body.attrib.pop(attribute,None)
            body.set('quat',' '.join(format(float(x),'.17g') for x in native.body_quat[bid]))
            # A placed massless fixed frame has no inferred inertial element.
            # Recompilation otherwise derives its inertial frame from the new
            # body pose, unlike the already-mutated live MjModel. Preserve the
            # actual frame and exact mass/inertia, including legitimate zeros.
            inertial=body.find('inertial')
            if inertial is None:inertial=ET.SubElement(body,'inertial')
            inertial.attrib.clear()
            for attribute,field in (('pos','body_ipos'),('quat','body_iquat'),('diaginertia','body_inertia')):
                inertial.set(attribute,' '.join(format(float(x),'.17g') for x in getattr(native,field)[bid]))
            inertial.set('mass',format(float(native.body_mass[bid]),'.17g'))
    dependencies=NativeFileDependencies(xml,source_base,roots)
    def dependency(path,context):
        path=Path(path).resolve(strict=True)
        require(path not in visiting,'cyclic native XML dependency')
        if path in files:return files[path][0]
        visiting.add(path);raw=context.raw.get(path)
        if raw is None:raw=context.read(path)
        source_refs[path]=dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest())
        relative='assets/'+hashlib.sha256(str(path).encode()+b'\0'+raw).hexdigest()+path.suffix
        if path.suffix.lower()=='.xml':
            if path in context.documents:tree=context.documents[path]
            else:
                tree=ET.fromstring(raw);context=NativeFileDependencies(tree,path.parent,roots)
            rewrite(tree,context,in_dependency=True)
            raw=ET.tostring(tree,encoding='utf-8')
        visiting.remove(path);files[path]=(relative,raw)
        return relative
    def rewrite(tree,context,*,in_dependency):
        for element in tree.iter():
            if element.tag=='compiler':
                for key in DIRECTORY_ATTRIBUTES:element.attrib.pop(key,None)
                if 'strippath' in element.attrib:element.set('strippath','false')
                continue
            if element.tag=='include':
                relative=dependency(context.includes[element],context)
                element.set('file',Path(relative).name if in_dependency else relative)
            else:
                for attribute in FILE_ATTRIBUTES:
                    path=context.assets.get((element,attribute))
                    if path is not None:
                        relative=dependency(path,context)
                        element.set(attribute,Path(relative).name if in_dependency else relative)
    rewrite(xml,dependencies,in_dependency=False)
    destination.mkdir(parents=True)
    path=destination/'model.xml';path.write_bytes(ET.tostring(xml,encoding='utf-8'))
    refs=[_ref(path)]
    for source,(relative,raw) in files.items():
        target=destination/relative;target.parent.mkdir(exist_ok=True);target.write_bytes(raw);refs.append(_ref(target))
        require(_ref(source)==source_refs[source],'native source changed during export')
        if dependency_mapping is not None:dependency_mapping.append(dict(source=source_refs[source],staged=refs[-1]))
    return refs


def finalize_native_build(manifest,inner,*,source_roots):
    """Return a manifest with genuine export; no verifier PASS is manufactured."""
    import copy
    root=Path(manifest['config']['path']).resolve().parent
    for binding in manifest['binding_map']:
        obj=inner.get_object(binding['entity'])
        require(obj.root_body==binding['body'] and list(obj.joints)==binding['joints'],'native binding fidelity failed')
        for key,method in [('sites','site_name2id'),('geoms','geom_name2id')]:
            for name in binding[key]:getattr(inner.sim.model,method)(name)
    refs=export_native_model(inner,root/'native-model',source_roots)
    # Recompile the copied native tree and compare to the ACTUAL live MjModel.
    # Source get_xml() may be stale after fixture model mutations: reject that
    # unsupported export rather than accepting only tree-to-tree equality.
    import mujoco
    from task_generator.importers.native_check import compare_models
    comparison=compare_models(inner.sim.model._model,mujoco.MjModel.from_xml_path(refs[0]['path']))
    comparison['scope']='actual_live_native_model_vs_exported_recompiled_model'
    comparison['mujoco_version']=mujoco.__version__
    comparison['exported_mjcf']=refs[0]
    evidence=root/'native-model-fidelity.json';evidence.write_text(canonical(comparison)+'\n')
    refs.append(_ref(evidence))
    result=copy.deepcopy(manifest);result['native_files']+=refs
    (root/'build-manifest.json').write_text(canonical(result)+'\n')
    (root/'native-build-status.json').write_text(canonical(dict(status='native_exported_verification_pending',calibration_only=__import__('json').loads((root/'native-task.json').read_text())['calibration_only'],native_files=refs,model_fidelity=comparison['status'],model_fidelity_evidence=_ref(evidence)))+'\n')
    require(comparison['status']=='pass','actual native model differs from exported XML; stateful model export unsupported')
    if getattr(inner,'_tg_workspace_receipt',None) is not None:
        from task_generator.native_serial_compile import publish_workspace_receipt
        result=publish_workspace_receipt(result,inner._tg_workspace_receipt)
    return result
