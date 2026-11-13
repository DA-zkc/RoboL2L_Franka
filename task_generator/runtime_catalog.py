"""Separate historical qualification receipts from a new source-derived scope.

Functional geometry, source construction files and immutable source hashes remain
runtime dependencies. They must be copied/locked by the normal artifact closure.
"""
import copy
from .catalog_projection import record_sha256


def pending_runtime_catalog(catalog,annotations):
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations);archived={}
    for group in ('assets','profiles','structures'):
        for key,row in native[group].items():
            archive={}
            for name in ('calibration_refs','verification_policy'):
                if name in row:archive[name]=row.pop(name)
            if group=='assets' and 'measured_source_envelope' in row:
                envelope=row['measured_source_envelope']
                if 'parent_model' in envelope:archive['envelope_measurement_parent_model']=envelope.pop('parent_model')
            if archive:archived[group+'/'+key]=archive
            row.update(enabled=False,calibration_status='pending',calibration_refs=[],pending_calibration_reason='New source-derived scene scope; historical qualification does not transfer.')
            if group in ('assets','structures'):row['status']='candidate_only'
    for key,row in semantic['assets'].items():row['native_sha256']=record_sha256(native['assets'][key])
    for row in semantic['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    semantic['revision']+=':pending-runtime-scope-v1'
    refs=[]
    def visit(value):
        if isinstance(value,dict):
            if set(value)>={'path','sha256'}:refs.append(copy.deepcopy(value))
            else:
                for v in value.values():visit(v)
        elif isinstance(value,list):
            for v in value:visit(v)
    visit(native)
    unique={r['path']:r for r in refs}
    return dict(native_catalog=native,annotations=semantic,
        historical_provenance=dict(source_catalog_sha256=record_sha256(catalog),records=archived),
        required_functional_source_refs=[unique[k] for k in sorted(unique)])


def stage_functional_source_closure(catalog,annotations,destination,*,source_roots):
    """Copy verified functional Ref graph and rebind annotations to exact output.

    Source roots must be explicitly authorized by the caller. Missing bytes,
    changed hashes, escaping references and recursive cycles fail globally.
    Historical qualification should first be separated with pending_runtime_catalog.
    """
    import hashlib
    import json
    from pathlib import Path
    from task_proposer.artifacts import read_ref,publish
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    roots=[Path(p).resolve(strict=True) for p in source_roots]
    require(roots,'functional source closure needs explicit source roots')
    out=Path(destination).resolve();out.mkdir(parents=True,exist_ok=True)
    seen={};visiting=set();mapping=[];xml_exports={}
    def walk(value):
        if isinstance(value,list):return [walk(v) for v in value]
        if not isinstance(value,dict):return value
        if set(value)>={'path','sha256'}:
            path=Path(value['path']);require(path.is_absolute() and any(path.resolve().is_relative_to(root) for root in roots),'functional source reference outside authorized roots')
            key=(str(path),value['sha256'])
            if key in seen:return dict(value,**seen[key])
            require(key not in visiting,'cyclic functional source reference');visiting.add(key)
            raw=read_ref(value,json_value=False)
            if path.suffix.lower()=='.xml':
                import tempfile
                from types import SimpleNamespace
                from runtime_plugins.tg_generated_env.native_export import export_native_model
                folder=out/('xml-'+hashlib.sha256(canonical(key).encode()).hexdigest())
                with tempfile.TemporaryDirectory(dir=out) as temp:
                    dependencies=[]
                    exported=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw.decode())),Path(temp)/'export',roots,source_base=path.parent,dependency_mapping=dependencies)
                    refs=[];published={}
                    for item in exported:
                        relative=Path(item['path']).relative_to(Path(temp)/'export')
                        target=publish(folder/relative,Path(item['path']).read_bytes())
                        refs.append(dict(path=str(target),sha256=item['sha256']))
                        published[item['path']]=refs[-1]
                    # Included XML fragments inherit their main document's
                    # compiler directories. Reuse that exact staged context
                    # when they also occur as explicit source evidence.
                    for dependency in dependencies:
                        original=dependency['source'];staged=published[dependency['staged']['path']]
                        seen.setdefault((original['path'],original['sha256']),staged)
                        mapping.append(dict(source=original,staged=staged,scope='resolved_in_native_main_document_context'))
                ref=refs[0];seen[key]=ref;xml_exports[ref['path']]=refs;visiting.remove(key)
                mapping.append(dict(source=copy.deepcopy(value),staged=ref,xml_closure=refs))
                return dict(value,**ref)
            if path.suffix=='.json':
                parsed=json.loads(raw);prime_workspaces(parsed);rewritten=walk(parsed)
                if rewritten!=parsed:raw=canonical(rewritten).encode()
            digest=hashlib.sha256(raw).hexdigest();suffix=path.suffix or '.bin'
            target=publish(out/(digest+suffix),raw);ref=dict(path=str(target),sha256=digest)
            seen[key]=ref;visiting.remove(key);mapping.append(dict(source=copy.deepcopy(value),staged=ref))
            return dict(value,**ref)
        return {k:walk(v) for k,v in value.items()}
    def prime_workspaces(value):
        if isinstance(value,list):
            for child in value:prime_workspaces(child)
        elif isinstance(value,dict):
            workspace=value.get('native_workspace')
            if isinstance(workspace,dict):
                # Register complete main-document contexts before arbitrary
                # dict/evidence ordering can present a standalone include.
                walk(workspace['arena']['scene_xml'])
                walk(workspace['robot_mount']['source_frame']['xml_ref'])
            if not set(value)>={'path','sha256'}:
                for child in value.values():prime_workspaces(child)
    original=copy.deepcopy(catalog);prime_workspaces(original)
    native=walk(original);semantic=walk(copy.deepcopy(annotations))
    for asset in native['assets'].values():
        xml=asset.get('procedural_xml',{}).get('path')
        if xml in xml_exports:asset['source_hashes'].update({ref['path']:ref['sha256'] for ref in xml_exports[xml]})
    for profile in native['profiles'].values():
        workspace=profile.get('native_workspace')
        if workspace is None:continue
        evidence={ref['path']:ref for ref in workspace['source_evidence']}
        for ref in (workspace['arena']['scene_xml'],workspace['robot_mount']['source_frame']['xml_ref']):
            for dependency in xml_exports.get(ref['path'],[]):evidence[dependency['path']]=dependency
        workspace['source_evidence']=[evidence[key] for key in sorted(evidence)]
    for key,row in semantic['assets'].items():row['native_sha256']=record_sha256(native['assets'][key])
    for row in semantic['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    for key,row in semantic['structures'].items():
        if key in native['structures']:row['native_sha256']=record_sha256(native['structures'][key])
    native['asset_roots']=sorted(set(native['asset_roots'])|{str(out)})
    semantic['revision']+=':closed-functional-sources-v1'
    return dict(native_catalog=native,annotations=semantic,source_mapping=mapping)
