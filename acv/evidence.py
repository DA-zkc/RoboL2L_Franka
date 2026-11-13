"""Complete Player evidence discovery and the host's AC read-access contract."""
import hashlib
import os
from pathlib import Path
import stat
import tempfile

from .storage import sha256_file

FULL_TASK = "full-task-v1"
LEGACY = "indexed-references-v1"


def task_files(root):
    """Yield every durable regular file; never silently follow or omit links."""
    root = Path(root)
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise ValueError("Player evidence must not contain symlinks: " + str(path))
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError("Player evidence must be a regular file: " + str(path))
        if path == root / ".player.lock":
            continue
        yield path.relative_to(root).as_posix()


def access_contract(roots, *, scope, manifests=()):
    """Describe required host permissions, without claiming to set OS permissions."""
    return {
        "mode": "read-only",
        "scope": scope,
        "read_roots": list(dict.fromkeys(str(Path(root).resolve()) for root in roots)),
        "manifests": list(manifests),
        "capabilities": ["list", "search", "read-complete-files", "parse-structured-logs",
                         "view-images-and-depth", "review-video", "run-local-analysis"],
        "host_enforcement_required": True,
        "instructions": (
            "Give AC direct access to every file in the supplied evidence manifests, not summary-only "
            "retrieval. Relative paths inside logs resolve within that Player's read root. Allow "
            "read-only shell/Python analysis and image/video inspection; write derived analysis only "
            "to a separate AC scratch directory. Do not modify evidence or run robot experiments. "
            "Host conversation/tool transcripts stored elsewhere must be exported into the Player "
            "task directory before indexing to be included. Report missing or unviewable evidence."
        ),
    }


def copy_verified(source, destination, expected):
    """Seal large evidence files without holding videos or arrays in memory."""
    source, destination = Path(source), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ValueError("artifact cannot be a symlink")
    if destination.exists():
        if sha256_file(source) != expected:
            raise ValueError("Player evidence changed while archiving")
        if sha256_file(destination) != expected:
            raise ValueError("immutable artifact changed: " + str(destination))
    else:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".evidence-", delete=False) as out:
                temporary = Path(out.name)
                digest = hashlib.sha256()
                with source.open("rb") as inp:
                    for chunk in iter(lambda: inp.read(1024 * 1024), b""):
                        digest.update(chunk)
                        out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            if digest.hexdigest() != expected:
                raise ValueError("Player evidence changed while archiving")
            try:
                os.link(temporary, destination)
            except FileExistsError:
                if destination.is_symlink() or sha256_file(destination) != expected:
                    raise ValueError("immutable artifact changed: " + str(destination))
        finally:
            if temporary is not None:
                temporary.unlink()
    return {"path": str(destination.resolve()), "sha256": expected}
