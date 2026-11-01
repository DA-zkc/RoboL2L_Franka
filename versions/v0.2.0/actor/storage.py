"""Small durable files and an append-only, hash-linked event journal."""
import hashlib
import json
import os
from pathlib import Path
import re
import time


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with tmp.open("wb") as f:
        f.write(encoded(value) + b"\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def immutable(path, value):
    path = Path(path)
    if path.exists():
        if read(path) != value:
            raise ValueError(f"immutable record already exists: {path.name}")
        return
    write(path, value)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value):
        raise ValueError("IDs must be 1-80 letters, numbers, underscores or hyphens")
    return value


def inside(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("path escapes the allowed workspace")
    return path


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.last = "0" * 64
        self.index = 0
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                row = json.loads(line)
                given = row.pop("hash")
                if row["previous"] != self.last or digest(encoded(row)) != given:
                    raise ValueError("event journal integrity failure")
                self.last = given
                self.index += 1

    def add(self, kind, **data):
        row = dict(index=self.index, timestamp=time.time(), kind=kind, previous=self.last, **data)
        row["hash"] = digest(encoded(row))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as f:
            f.write(encoded(row) + b"\n")
            f.flush()
            os.fsync(f.fileno())
        self.last = row["hash"]
        self.index += 1
        return row
