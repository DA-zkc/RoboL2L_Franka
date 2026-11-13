"""Bind legacy actual compiler comparison to its immutable exported XML.

This adds provenance only. Original numeric comparisons, files and native
measurements remain unchanged. A standalone status-only report cannot bind.
"""
import json
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref,seal
from task_proposer.contracts import require
from .importers.native_check import FIELDS


def _expected_binding(build_ref,root):
    from .native_worker import NativeCompileCallback,verify_runtime
    build=read_ref(build_ref,root);models=[r for r in build['native_files'] if r['path'].endswith('/native-model/model.xml')]
    require(len(models)==1,'unique actual native XML required for comparison binding')
    model=models[0];bundle=Path(model['path']).parent.parent
    runtime=read_ref(build['runtime_lock'],root);proof=runtime.get('proof_native_compile_runtime')
    require(proof is not None,'actual compiler execution proof required for legacy comparison binding')
    lock=verify_runtime(proof,root);request_ref=file_ref(bundle.parent/'request.json');request=read_ref(request_ref,root)
    require(Path(request['output']).resolve()==bundle and request['runtime_lock']==proof and request['helper_sha256']==lock['helper_script']['sha256'] and request['mode']==lock['mode'],'comparison source request differs from locked compilation')
    NativeCompileCallback(proof,root)._output(request,expected=build_ref)
    status_ref=file_ref(bundle/'native-build-status.json');status=read_ref(status_ref,root)
    comparison_ref=status['model_fidelity_evidence'];original=read_ref(comparison_ref,root)
    require(model in status['native_files'] and comparison_ref in status['native_files'] and comparison_ref in build['native_files'],'exported XML and actual comparison not paired in compiler status/build')
    require(status['model_fidelity']=='pass' and original.get('status')=='pass' and original.get('scope')=='actual_live_native_model_vs_exported_recompiled_model','actual live-versus-exported comparison proof required')
    checks=original.get('checks',[])
    require(len(checks)==len(FIELDS) and {c['field'] for c in checks}==set(FIELDS) and all(c.get('pass') is True for c in checks),'complete actual native model comparison required')
    child_ref=file_ref(bundle/'child-receipt.json');child=read_ref(child_ref,root)
    require(child_ref in build['native_files'] and child['runtime_lock']==proof and child['build_manifest']==file_ref(bundle/'build-manifest.json'),'native execution receipt does not bind original compiler output')
    implementation=file_ref(Path(lock['code_manifest']['path']).parent/'runtime_plugins/tg_generated_env/native_export.py')
    require(read_ref(lock['code_manifest'],root)['files'].get('runtime_plugins/tg_generated_env/native_export.py')==implementation['sha256'],'executed native exporter differs from frozen code inventory')
    if 'exported_mjcf' in original:
        require(original['exported_mjcf']==model,'original comparison names another XML')
        return None,comparison_ref
    value=dict(original,schema_version='bound_native_model_comparison_v1',exported_mjcf=model,
               source_comparison=comparison_ref,source_build_manifest=build_ref,
               source_native_status=status_ref,source_child_receipt=child_ref,
               source_native_request=request_ref,
               source_export_implementation=implementation,
               binding_scope='provenance_only_from_verified_actual_compiler_no_new_numeric_comparison_or_simulation')
    return value,comparison_ref


def bind_native_comparison(build_ref,root):
    value,original=_expected_binding(build_ref,root)
    return original if value is None else seal(Path(root)/'native-comparison-bindings',value)


def validate_bound_comparison(ref,build_ref,root):
    actual=read_ref(ref,root);expected,original=_expected_binding(build_ref,root)
    require(expected is not None and actual==expected,'derived native comparison differs from actual compiler/XML pairing')
    return original
