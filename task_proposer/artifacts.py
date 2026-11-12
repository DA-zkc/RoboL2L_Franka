"""Content-addressed immutable artifacts for the outer coordinator."""
import hashlib
import os
from pathlib import Path
import uuid
from .contracts import parse_json, require
from .identity import canonical


def file_ref(path):
    path=Path(path).resolve(strict=True)
    return dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def read_ref(ref,root=None,*,json_value=True):
    path=Path(ref['path'])
    require(path.is_absolute() and not path.is_symlink(),'artifact path must be absolute and not a symlink')
    if root is not None:require(path.resolve().is_relative_to(Path(root).resolve()),'artifact escapes root')
    raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==ref['sha256'],'artifact hash mismatch')
    return parse_json(raw) if json_value else raw


def publish(path,raw):
    """Publish only fully written/fsynced bytes; exclusive link never clobbers."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary=path.parent/('.pending-'+uuid.uuid4().hex)
    try:
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as out:
            out.write(raw);out.flush();os.fsync(out.fileno())
        try:os.link(temporary,path)
        except FileExistsError:
            require(not path.is_symlink() and path.read_bytes()==raw,'immutable artifact conflict')
    finally:temporary.unlink(missing_ok=True)
    return path


def seal(root,value,*,suffix='.json'):
    raw=canonical(value).encode() if suffix=='.json' else value.encode()
    root=Path(root);root.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=publish(root/(hashlib.sha256(raw).hexdigest()+suffix),raw)
    return file_ref(path)
