"""Terminal, receipt-bound compact archives. No model or simulator is executed.

Immutable original manifests are retained. A sealed plan grants deletion of exact,
hashed output files; archive readers project the retained complete contract.
"""
import ast
import json
from pathlib import Path

from .evidence import task_files
from .storage import sha256_file

POLICY = "replay-minimal-v1"
TERMINAL = {"accepted", "discarded"}
MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".avi", ".mkv", ".gif",
         ".npy", ".npz", ".pcd", ".ply", ".exr"}
CODE = {".py", ".sh", ".js", ".ts", ".lua"}
CONFIG = {".yaml", ".yml", ".toml", ".xml", ".urdf", ".mjcf", ".bddl"}
INPUT_DIRS = {"code", "inputs", "assets", "configs", "config", "scene", "scenes",
              "replay", "player-inputs"}
KEEP_NAMES = {"player_events.jsonl", "attempts.jsonl", "learning_journal.md",
              "task_analysis.md", "task_reflection.md", "findings.md", "skill_report.json",
              "meta_guidance.md", "outcome.json", "results.jsonl", "batch.json",
              "batch-meta.json", "replay-inputs.json"}
DROP_NAMES = {"program-result.json", "trace.json", "trace.jsonl", "payload.json",
              "events.jsonl", "stdout.txt", "stderr.txt", "stdout.log", "stderr.log"}


def raw(ref):
    from .loop import read_ref_bytes
    return json.loads(read_ref_bytes(ref))


def safe_file(root, name):
    root = Path(root)
    if root.is_symlink() or root.resolve() != root:
        raise ValueError("retention root is a symlink")
    root = root.resolve()
    rel = Path(name)
    if rel.is_absolute() or not rel.parts or ".." in rel.parts:
        raise ValueError("retention path escapes root")
    target = root / rel
    if target.resolve() != target or not target.is_relative_to(root):
        raise ValueError("retention cannot follow symlinks")
    return target


def protected_inputs(manifest):
    """Keep complete input/code directories and literal dependencies.
    Dynamic dependencies must be declared in replay-inputs.json before indexing.
    Unclassified files are kept, never guessed to be expendable.
    """
    files = manifest["files"]
    protected = set()
    for name, ref in files.items():
        path = Path(name)
        if INPUT_DIRS.intersection(path.parts) or path.suffix.lower() in CODE | CONFIG:
            protected.add(name)
    declared = files.get("replay-inputs.json")
    complete_declaration = False
    if declared:
        values = raw(declared)
        if not isinstance(values, dict) or not isinstance(values.get("files"), list):
            raise ValueError("replay-inputs.json requires a files list")
        complete_declaration = values.get("complete") is True
        for name in values["files"]:
            if not isinstance(name, str) or name not in files:
                raise ValueError("declared replay input missing from sealed evidence")
            protected.add(name)
    # Protect file references in Python literals, even media under output directories.
    basenames = {}
    for name in files:
        basenames.setdefault(Path(name).name, set()).add(name)
    for name in list(protected):
        if Path(name).suffix != ".py":
            continue
        try:
            tree = ast.parse(Path(files[name]["path"]).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeError):
            # An opaque program cannot establish that its output inputs are disposable.
            protected.update(files)
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                fname = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
                if fname in {"open", "load", "loadtxt", "read_csv", "imread", "fromfile"}:
                    if not node.args or not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                        if not complete_declaration:
                            protected.update(files)
                if fname in {"read_bytes", "read_text"} and not complete_declaration:
                    protected.update(files)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                literal = node.value
                protected.update(basenames.get(Path(literal).name, ()))
                if literal in files:
                    protected.add(literal)
    return protected


def disposable(name):
    p = Path(name)
    if p.name in KEEP_NAMES or p.suffix.lower() in CODE | CONFIG or INPUT_DIRS.intersection(p.parts):
        return False
    return (p.suffix.lower() in MEDIA or p.name in DROP_NAMES
            or "__pycache__" in p.parts or p.suffix in {".pyc", ".tmp"}
            or any(part in {"traces", "payloads", "session-logs"} for part in p.parts))


def prepare(store, db, state):
    """Prepare before the terminal DB commit; delete nothing here."""
    from .loop import _put, verify_manifest
    if state["phase"] not in TERMINAL or state.get("retention_policy") != POLICY or state.get("retention"):
        return
    own = store.root / "branches" / state["branch"]
    if own.resolve() != own:
        raise ValueError("branch storage must not be symlinked")
    entries, seen = [], set()
    other_roots = []
    for branch, payload in db.execute("SELECT id,state FROM branches WHERE id != ?", (state["branch"],)):
        other = json.loads(payload)
        for row in other["rounds"]:
            for role in ("baseline", "guided"):
                if role in row:
                    other_roots.append(Path(raw(row[role])["original_task_dir"]).resolve())
        for context in [other.get("template", {})] + [r.get("context", {}) for r in other["rounds"]]:
            if context.get("run_root"):
                other_roots.append(Path(context["run_root"]).resolve())
        other_roots.extend(Path(r["guided_run_root"]).resolve() for r in other["rounds"] if r.get("guided_run_root"))
    allowed = [Path(state["template"]["run_root"]).resolve()]
    allowed += [Path(r["guided_run_root"]).resolve() for r in state["rounds"] if r.get("guided_run_root")]
    for row in state["rounds"]:
        for role in ("baseline", "guided"):
            ref = row.get(role)
            if not ref or ref["path"] in seen:
                continue
            seen.add(ref["path"])
            manifest = verify_manifest(ref)
            archive = Path(ref["path"]).parent / "files"
            if not archive.resolve().is_relative_to(own):
                raise ValueError("archive is outside this branch")
            source = Path(manifest["original_task_dir"])
            if source.resolve() != source or not any(source.is_relative_to(root) and source != root for root in allowed):
                raise ValueError("source task is not an isolated branch task directory")
            if any(source == root or source.is_relative_to(root) or root.is_relative_to(source) for root in other_roots):
                raise ValueError("source task is shared with another branch")
            if (source / ".archive-retention.json").exists():
                raise ValueError("source task was already retired by another archive")
            protected = protected_inputs(manifest)
            kept = {name: item for name, item in manifest["files"].items()
                    if name in protected or not disposable(name)}
            omitted = {name: item for name, item in manifest["files"].items() if name not in kept}
            # Nothing outside the sealed inventory is eligible for deletion.
            for name, item in omitted.items():
                target = safe_file(source, name)
                if target.exists() and sha256_file(target) != item["sha256"]:
                    raise ValueError("source output changed before retention")
            sizes = {name: Path(item["path"]).stat().st_size for name, item in manifest["files"].items()}
            entries.append({"manifest": ref, "source": str(source), "archive": str(archive),
                            "retained": kept, "omitted": omitted,
                            "retained_bytes": sum(sizes[name] for name in kept),
                            "omitted_archive_bytes": sum(sizes[name] for name in omitted),
                            "unclassified_retained": [name for name in kept if name not in protected
                                                     and Path(name).name not in KEEP_NAMES],
                            "sizes": sizes})
    host = store.root / "original-host-sessions" / state["branch"]
    host_drop = {}
    if host.exists():
        for name in task_files(host):
            if Path(name).name in {"events.jsonl", "stdout.txt", "stderr.txt", "stdout.log", "stderr.log"}:
                target = safe_file(host, name)
                host_drop[name] = {"path": str(target), "sha256": sha256_file(target)}
    scratch = []
    for row in state["rounds"]:
        roots = [own / f"round-{row['number']:02d}" / "verifier/scratch",
                 host / f"round-{row['number']:02d}" / "ac-work"]
        for root in roots:
            if root.exists():
                files = {}
                for name in task_files(root):
                    target = safe_file(root, name)
                    files[name] = {"path": str(target), "sha256": sha256_file(target)}
                scratch.append({"root": str(root), "files": files})
    plan = {"schema_version": POLICY, "branch": state["branch"], "phase": state["phase"],
            "archives": entries, "host_root": str(host), "host_omitted": host_drop,
            "analysis_scratch": scratch,
            "campaign": state["campaign"], "template": state["template"],
            "rounds": [{"number": row["number"], **{key: row[key] for key in
                       ("candidate", "verdict", "v_metrics", "baseline", "guided") if key in row}}
                       for row in state["rounds"]],
            "family": state.get("family_ref"),
            "complete": True, "raw_evidence_complete": False,
            "replay_scope": "Saved programs and configuration; shared runtime/assets required. New execution is not historical footage.",
            "unclassified_files": "retained; dynamic dependencies must be declared before indexing"}
    state["retention"] = {"policy": POLICY, "plan": _put(own / "retention/plan.json", plan)}


def projection(ref, manifest):
    """Expose available files, not dangling raw-file references, after publication."""
    marker = Path(ref["path"]).with_name("retention.json")
    if not marker.exists():
        return manifest
    if marker.resolve() != marker:
        raise ValueError("retention marker is a symlink")
    pointer = json.loads(marker.read_text())
    plan = raw(pointer["plan"])
    if plan.get("schema_version") != POLICY or plan.get("phase") not in TERMINAL:
        raise ValueError("invalid terminal retention receipt")
    entries = [entry for entry in plan["archives"] if entry["manifest"] == ref]
    if len(entries) != 1:
        raise ValueError("retention receipt does not bind this manifest")
    entry = entries[0]
    if {**entry["retained"], **entry["omitted"]} != manifest["files"] or set(entry["retained"]) & set(entry["omitted"]):
        raise ValueError("retention inventory differs from original")
    return {**manifest, "files": entry["retained"], "omitted_files": entry["omitted"],
            "retention": {"policy": POLICY, "complete": True, "raw_evidence_complete": False,
                          "plan": pointer["plan"], "replay_scope": plan["replay_scope"]}}


def validate_state(state):
    """Anchor projections to the receipt saved in the terminal database state."""
    if not state.get("retention"):
        return
    plan = raw(state["retention"]["plan"])
    if plan["branch"] != state["branch"] or plan["phase"] != state["phase"] or state["phase"] not in TERMINAL:
        raise ValueError("retention state differs from final decision")
    refs = {r[role]["path"]: r[role] for r in state["rounds"] for role in ("baseline", "guided") if role in r}
    if {e["manifest"]["path"]: e["manifest"] for e in plan["archives"]} != refs:
        raise ValueError("retention receipt must cover every Player archive")
    for entry in plan["archives"]:
        marker = Path(entry["manifest"]["path"]).with_name("retention.json")
        if marker.exists() and json.loads(marker.read_text()) != {"plan": state["retention"]["plan"]}:
            raise ValueError("retention pointer differs from database")


def finish(store, state):
    """After terminal commit, publish all projections then unlink exact hashed files.
    Idempotent after interruption. A modified/foreign file is never silently deleted.
    """
    from .loop import _put
    if not state.get("retention"):
        return
    validate_state(state)
    ref = state["retention"]["plan"]
    plan = raw(ref)
    completed = Path(ref["path"]).with_name("completed.json")
    if completed.exists():
        if completed.is_symlink() or json.loads(completed.read_text()) != {"plan": ref}:
            raise ValueError("invalid retention completion receipt")
        return
    # Recheck retained payload before any deletion, including recovery after a crash.
    for entry in plan["archives"]:
        for name, item in entry["retained"].items():
            target = safe_file(entry["archive"], name)
            if not target.is_file() or sha256_file(target) != item["sha256"]:
                raise ValueError("retained replay input changed before deletion")
    for entry in plan["archives"]:
        _put(Path(entry["manifest"]["path"]).with_name("retention.json"), {"plan": ref})
        available_reference(entry["manifest"])
    sources = {entry["source"]: entry["manifest"] for entry in plan["archives"]}
    for source, manifest in sources.items():
        if Path(source).exists():
            _put(Path(source) / ".archive-retention.json", {"manifest": manifest})
    for row in state["rounds"]:
        cycle = store._folder(state["branch"], row["number"]) / "cycle"
        _put(cycle / ".terminal-archive.json", {
            "plan": ref, "baseline": row["baseline"], "guided": row["guided"],
            "metrics": row.get("v_metrics"), "verdict": row["verdict"]})
    for entry in plan["archives"]:
        for root in (entry["archive"], entry["source"]):
            for name, item in entry["omitted"].items():
                target = safe_file(root, name)
                if target.exists():
                    if sha256_file(target) != item["sha256"]:
                        raise ValueError("refusing to delete changed terminal output: " + str(target))
                    target.unlink()
    for name, item in plan["host_omitted"].items():
        target = safe_file(plan["host_root"], name)
        if target.exists():
            if sha256_file(target) != item["sha256"]:
                raise ValueError("refusing to delete changed host log")
            target.unlink()
    for scratch in plan.get("analysis_scratch", []):
        for name, item in scratch["files"].items():
            target = safe_file(scratch["root"], name)
            if target.exists():
                if sha256_file(target) != item["sha256"]:
                    raise ValueError("refusing to delete changed analysis scratch")
                target.unlink()
    _put(completed, {"plan": ref})


def cycle_projection(root):
    pointer = Path(root) / ".terminal-archive.json"
    if not pointer.exists():
        return None
    if pointer.is_symlink():
        raise ValueError("cycle retention pointer is a symlink")
    from .loop import verify_manifest, load_ref
    value = json.loads(pointer.read_text())
    plan = raw(value["plan"])
    if plan.get("schema_version") != POLICY or plan.get("phase") not in TERMINAL:
        raise ValueError("cycle has no terminal retention contract")
    matches = [row for row in plan["rounds"] if row["baseline"] == value["baseline"]
               and row["guided"] == value["guided"] and row["verdict"] == value["verdict"]
               and row.get("v_metrics") == value.get("metrics")]
    if len(matches) != 1:
        raise ValueError("cycle references differ from retained Player archives")
    return {"flow": ["P", "AC", "P", "V"], "complete": True, "retention_policy": POLICY,
            "baseline": verify_manifest(value["baseline"]),
            "guided": verify_manifest(value["guided"]),
            "metrics": load_ref(value["metrics"]) if value.get("metrics") else None,
            "verdict": load_ref(value["verdict"])}


def available_reference(ref):
    """A file-tool-readable view for external C/other archive consumers."""
    from .loop import _put, load_ref
    value = load_ref(ref)
    if not value.get("retention"):
        return ref
    return _put(Path(ref["path"]).with_name("available-manifest.json"), value)


def task_projection(task_dir):
    marker = Path(task_dir) / ".archive-retention.json"
    if not marker.exists():
        return None
    if marker.is_symlink():
        raise ValueError("task retention marker is a symlink")
    from .loop import verify_manifest
    manifest = verify_manifest(json.loads(marker.read_text())["manifest"])
    if Path(manifest["original_task_dir"]) != Path(task_dir).resolve():
        raise ValueError("task retention pointer refers to another task")
    for name, ref in manifest["files"].items():
        target = safe_file(task_dir, name)
        if not target.is_file() or sha256_file(target) != ref["sha256"]:
            raise ValueError("retained source task input changed: " + str(target))
    return manifest
