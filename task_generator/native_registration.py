"""Byte-identical original registration closure, no rewritten source/globals."""
import importlib
import importlib.util
from pathlib import Path
import sys
from threading import RLock
from task_proposer.artifacts import read_ref,file_ref,publish
from task_proposer.contracts import require
from task_proposer.identity import canonical

ORIGINAL_SOURCES={
 'acv/__init__.py':'f2bdf412b9ba59cbcad30ab1ebf3757e6cba0c124bb87839b470b5ba127508fb',
 'tools/register_libero_family.py':'072e66dd1cb04a0e8b8f66ba4c091a3cf7b7f910a8fdbb92bf4d3e786465db57',
 'acv/task_family.py':'1192eae64f37862b69ba7c134d6c2707a256be3ced6c026322f21a3d7d4c7b1d',
 'acv/tg1.py':'d9efc9e3f515b067943162a18a45cffda32310b3f2a5977bc59841a8f1ef064f',
}

_IMPORT_LOCK=RLock()


def materialize_registration(source_root,output):
    source_root=Path(source_root).resolve();output=Path(output).resolve()
    require(not output.exists(),'original registration closure output must be new')
    raw={}
    for name,sha in ORIGINAL_SOURCES.items():
        ref=file_ref(source_root/name);require(ref['sha256']==sha,'original registration source changed: '+name)
        raw[name]=read_ref(ref,json_value=False)
    output.mkdir(parents=True,mode=0o700)
    refs={name:file_ref(publish(output/name,value)) for name,value in raw.items()}
    return file_ref(publish(output/'source-manifest.json',canonical(dict(schema_version='native_original_registration_closure_v1',sources=refs,tool=refs['tools/register_libero_family.py'],adaptation='none_original_source_bytes_and_normal_python_imports')).encode()))


def load_registration(closure_ref):
    closure=read_ref(closure_ref);require(closure.get('schema_version')=='native_original_registration_closure_v1','locked original registration closure required')
    require(set(closure['sources'])==set(ORIGINAL_SOURCES),'complete original registration closure required')
    base=Path(closure['tool']['path']).parent.parent.resolve()
    for name,sha in ORIGINAL_SOURCES.items():
        ref=closure['sources'][name];read_ref(ref,json_value=False)
        require(ref['sha256']==sha and Path(ref['path']).resolve()==base/name,'locked original registration source changed')
    require(closure['tool']==closure['sources']['tools/register_libero_family.py'],'original tool reference changed')
    # Original tool loading temporarily changes process-global import paths.
    # Keep only that short section serialized across all outer callers; source
    # hashing and later registration/native verification remain independent.
    with _IMPORT_LOCK:
        old_path=list(sys.path)
        try:
            sys.path.insert(0,str(base))
            # In a fresh native child these resolve from the copied closure. Existing
            # host imports are accepted only if their actual bytes are identical.
            for name,path in [('acv','acv/__init__.py'),('acv.tg1','acv/tg1.py'),('acv.task_family','acv/task_family.py')]:
                module=importlib.import_module(name);require(file_ref(module.__file__)['sha256']==ORIGINAL_SOURCES[path],'imported original dependency changed')
            spec=importlib.util.spec_from_file_location('_tg_original_registration',closure['tool']['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        finally:sys.path[:]=old_path
    require(file_ref(module.__file__)==closure['tool'],'executed original registration tool differs')
    return module
