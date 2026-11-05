"""Small immutable handoff records for the Player and Assistant Coach."""
import json
import os
from pathlib import Path

from player.journal import canonical, digest, sha256_file


def read(path):
    return json.loads(Path(path).read_text())


def seal_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("sealed files must not be symlinks")
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("sealed content changed: " + str(path))
        return
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def seal(path, value):
    seal_bytes(path, canonical(value) + b"\n")
