"""Freeze the explicitly selected prior experience; new campaigns start empty.

The snapshot is an input, never a destination for a Player's skill proposals.
Importing this module and auditing a historical campaign do not create files.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import tempfile

from .context import read_campaign

POLICY = "explicit-prior-skills-v1"


class SkillLibraryError(ValueError):
    pass


def snapshot_path(ctx) -> Path:
    return ctx.run_root / "player-inputs" / "skills"


def manifest_path(ctx) -> Path:
    return ctx.run_root / "player-inputs" / "skills-manifest.json"


def _canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _name(value) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts and path.as_posix() == value and path.suffix == ".md"


def _no_symlink(path: Path) -> None:
    for part in (path, *path.parents):
        if part.is_symlink():
            raise SkillLibraryError("skill inputs must not be symlinks: " + str(part))


def _documents(directory: Path, *, snapshot=False) -> dict[str, bytes]:
    _no_symlink(directory)
    if not directory.is_dir():
        raise SkillLibraryError("skill library directory does not exist: " + str(directory))
    result = {}
    for path in sorted(directory.rglob("*")):
        _no_symlink(path)
        if path.is_dir():
            continue
        if not path.is_file() or (snapshot and path.suffix != ".md"):
            raise SkillLibraryError("unexpected file in skill snapshot: " + str(path))
        if path.suffix == ".md":
            result[path.relative_to(directory).as_posix()] = path.read_bytes()
    return result


def _library_sha(documents: dict[str, bytes]) -> str:
    """The existing ASPIRE report hash, including paths but excluding README.md."""
    digest = hashlib.sha256()
    for name, data in sorted(documents.items()):
        if PurePosixPath(name).name != "README.md":
            digest.update(name.encode("utf-8") + b"\0" + data + b"\0")
    return digest.hexdigest()[:16]


def _manifest(config, documents) -> dict:
    return {"schema_version": 1, "policy": POLICY,
            "prior_skill_library": config, "mode": "empty" if config is None else "explicit",
            "files": {name: _sha(data) for name, data in sorted(documents.items())},
            "skill_library_sha": _library_sha(documents)}


def load(ctx) -> dict:
    """Read and verify a frozen snapshot, never consult its original source."""
    path = manifest_path(ctx)
    _no_symlink(path)
    if not path.is_file():
        raise SkillLibraryError("no frozen skill inputs; historical runs are read-only with this version")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SkillLibraryError("unreadable skill manifest: " + str(exc)) from exc
    config = read_campaign(ctx.run_root)["prior_skill_library"]
    actual = _manifest(config, _documents(snapshot_path(ctx), snapshot=True))
    if value != actual:
        raise SkillLibraryError("frozen skill library or configured prior_skill_library changed")
    return value


def fingerprint(ctx) -> str:
    return _sha(_canonical(load(ctx)))


def _has_history(ctx) -> bool:
    # Do not retrofit the new policy onto either schema of an existing run.
    return any(p.is_file() and p.stat().st_size for p in ctx.run_root.rglob("player_events.jsonl")) or any(
        (ctx.run_root / "player-prompts").glob("*.txt"))


def prepare(ctx, inherit_from=None) -> dict:
    """Freeze once, or copy the baseline snapshot into a fresh guided campaign."""
    target = manifest_path(ctx).parent
    if target.exists() or target.is_symlink():
        value = load(ctx)
        if inherit_from is not None and value != load(inherit_from):
            raise SkillLibraryError("guided skill inputs differ from the frozen baseline")
        return value
    if _has_history(ctx):
        raise SkillLibraryError("historical Player runs without frozen skill inputs are read-only; use their frozen code")
    config = read_campaign(ctx.run_root)["prior_skill_library"]
    if inherit_from is not None:
        expected = load(inherit_from)
        documents = _documents(snapshot_path(inherit_from), snapshot=True)
        value = _manifest(config, documents)
        if value != expected:
            raise SkillLibraryError("guided prior_skill_library differs from the frozen baseline")
    else:
        documents = {} if config is None else _documents(Path(config))
        value = _manifest(config, documents)
    ctx.run_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".player-inputs-", dir=ctx.run_root))
    (staging / "skills").mkdir()
    for name, data in documents.items():
        destination = staging / "skills" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    (staging / "skills-manifest.json").write_bytes(_canonical(value))
    try:
        os.rename(staging, target)
    except OSError:
        # A concurrently prepared campaign may win. Never replace its inputs.
        if not target.exists() or load(ctx) != value:
            raise
    return load(ctx)


def require_writable(ctx) -> dict:
    """Call before any record mutation or simulator launch, including direct CLI use."""
    return prepare(ctx)


def _upstream_report_problems(ctx, report) -> list[str]:
    path = ctx.aspire_root / ".claude/skills/iterative-debugging/scripts/campaign.py"
    spec = importlib.util.spec_from_file_location("_player_skill_report_validator", path)
    if spec is None or spec.loader is None or not path.is_file():
        return ["ASPIRE skill report validator is unavailable: " + str(path)]
    module = importlib.util.module_from_spec(spec)
    try:
        # Audits are read-only, including with bytecode caching enabled.
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
        # The upstream validator treats proposals as references to existing files;
        # we validate those references below and permit genuinely new filenames.
        return module.validate_skill_report(report, skills_dir=snapshot_path(ctx), check_skill_files=False)
    except (AttributeError, ImportError, OSError, TypeError, ValueError) as exc:
        return ["ASPIRE skill report validator failed: " + str(exc)]


def report_problems(ctx, report) -> list[str]:
    """Validate the report against the actual immutable input, including empty inputs."""
    manifest = load(ctx)
    if not isinstance(report, dict):
        return ["skill_report.json must be a JSON object"]
    problems = []
    if report.get("schema_version") != 1:
        problems.append("skill report requires schema_version 1")
    if any(report.get(key) != value for key, value in ctx.meta.items()):
        problems.append("skill report task identity differs from the Player task")
    if report.get("skill_library_sha") != manifest["skill_library_sha"]:
        problems.append("skill_library_sha differs from the frozen skill snapshot")
    for field in ("consulted", "proposed_edits", "proposed_new"):
        entries = report.get(field)
        if not isinstance(entries, list):
            problems.append(field + " must be a list")
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                problems.append(f"{field}[{index}] must be an object")
                continue
            name = entry.get("skill")
            if not _name(name):
                problems.append(f"{field}[{index}] requires a safe relative .md filename")
            elif field != "proposed_new" and name not in manifest["files"]:
                problems.append(f"{field}[{index}] references a skill absent from the frozen snapshot: {name}")
    # Only structurally valid containers are passed to the upstream snippet checker.
    if all(isinstance(report.get(field), list) for field in ("consulted", "proposed_edits", "proposed_new")):
        problems += _upstream_report_problems(ctx, report)
    return problems


def validate_report(ctx, report_path) -> list[str]:
    path = Path(report_path)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ["unreadable skill report: " + str(exc)]
    return report_problems(ctx, report)
