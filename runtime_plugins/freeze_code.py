"""Freeze executable outer packages before any production task can use them."""
import hashlib
import json
from pathlib import Path
import shutil
import uuid
from task_proposer.contracts import parse_json,require
from task_proposer.identity import canonical

PACKAGES=('task_generator','task_proposer','runtime_plugins')
SUFFIXES={'.py','.json','.md','.toml'}


def _files(root):
    result={}
    for package in PACKAGES:
        origin=root/package
        require(origin.is_dir() and not origin.is_symlink(),'missing regular outer package')
        for path in sorted(origin.rglob('*')):
            if '__pycache__' in path.relative_to(origin).parts:continue
            require(not path.is_symlink(),'outer package dependency is a symlink')
            if path.is_file() and path.suffix in SUFFIXES:result[path.relative_to(root).as_posix()]=path.read_bytes()
    if (root/'pyproject.toml').is_file():result['pyproject.toml']=(root/'pyproject.toml').read_bytes()
    return result


def verify_code(root):
    root=Path(root).resolve(strict=True)
    manifest=parse_json((root/'runtime-code-manifest.json').read_bytes())
    require(manifest['schema_version']=='frozen_outer_code_v1','unknown frozen code manifest')
    expected=manifest['files'];actual=_files(root)
    require(set(expected)==set(actual),'frozen source dependency closure changed')
    require(all(hashlib.sha256(actual[p]).hexdigest()==h for p,h in expected.items()),'frozen source hash changed')
    digest=hashlib.sha256(canonical(expected).encode()).hexdigest()
    require(manifest['code_sha256']==digest and root.name=='outer-code-'+digest,'frozen code identity mismatch')
    return dict(manifest,root=str(root))


def freeze_code(source,cache_root):
    source=Path(source).resolve(strict=True);cache=Path(cache_root).resolve()
    require(not any(cache.is_relative_to(source/p) for p in PACKAGES),'code cache cannot be inside a source package')
    raw=_files(source);hashes={p:hashlib.sha256(v).hexdigest() for p,v in raw.items()}
    digest=hashlib.sha256(canonical(hashes).encode()).hexdigest()
    cache.mkdir(parents=True,exist_ok=True,mode=0o700);destination=cache/('outer-code-'+digest)
    if destination.exists():return verify_code(destination)
    temporary=cache/('.building-'+uuid.uuid4().hex);temporary.mkdir(mode=0o700)
    try:
        for relative,value in raw.items():
            target=temporary/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(value)
        manifest=dict(schema_version='frozen_outer_code_v1',code_sha256=digest,files=hashes)
        (temporary/'runtime-code-manifest.json').write_text(canonical(manifest)+'\n')
        try:temporary.rename(destination)
        except OSError:
            if not destination.exists():raise
            verify_code(destination)
        return verify_code(destination)
    finally:
        if temporary.exists():shutil.rmtree(temporary)
