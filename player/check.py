"""`player check` and `player summary`: read-only audits of a task directory.

check exits nonzero and names each problem, like the official `campaign.py --validate-skill-report`.
It compares the ledger with the official outputs to find runs that bypassed `player run`, and (with
--final) confirms the deliverables exist. It cannot tell whether the analysis is correct.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import batch_contract, records, session_scan, skill_library
from .context import TaskContext
from .journal import SCHEMA_VERSION, Ledger, LedgerError, assemble, latest_refs, probes, sha256_file
from .versions import FULL_VERSION_LIMIT

REFLECTION_SECTIONS = (
    "Path through the attempts",
    "Judgments that mattered",
    "Mistakes",
    "Information that came too late",
    "Analysis that would work without having seen this task",
)


def stats(events: list[dict]) -> dict:
    attempts = assemble(events)
    verdicts = Counter(v["verdict"] for a in attempts.values() if a["post"] for v in a["post"].get("verdicts", []))
    started = [a for a in attempts.values() if a["started"]]
    totals = {
        "full_versions": sum(a["kind"] == "full" for a in started),
        "full_version_budget": FULL_VERSION_LIMIT,
        "launches": sum(len(a["runs"]) for a in attempts.values()),
        "probes": len(probes(events)),
        "lint_blocks": sum(len(a["lint_blocks"]) for a in attempts.values())
        + sum(1 for e in events if e["kind"] == "lint_block" and e["version"] is None),
        "predictions": {"hit": verdicts["hit"], "miss": verdicts["miss"], "inconclusive": verdicts["inconclusive"]},
        "relations": dict(Counter(a["pre_a"]["relation"] for a in started if a["pre_a"])),
        "unseen_measured": bool(attempts.get("unseen", {}).get("started")),
    }
    if events and events[0]["schema_version"] == 1:
        totals["gate_iterations"] = sum(a["kind"] == "gate" for a in started)
    return totals


def summary(events: list[dict]) -> dict:
    rows = []
    for a in assemble(events).values():
        end = a["runs"][-1]["end"] if a["runs"] else None
        outcome = end["outcome"] if end else None
        rows.append({
            "version": a["version"], "status": a["status"],
            "targets": a["pre_a"]["targets"] if a["pre_a"] else None,
            "relation": a["pre_a"]["relation"] if a["pre_a"] else None,
            "task_success": f"{outcome['task_success']}/{outcome['seeds_expected']}" if outcome else None,
            "root_cause": a["post"]["root_cause"] if a["post"] else None,
            "predictions": dict(Counter(v["verdict"] for v in (a["post"] or {}).get("verdicts", []))),
        })
    return {"totals": stats(events), "attempts": rows}


def _run_dirs(root: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    if root.is_dir():
        for seed_dir in sorted(p for p in root.iterdir() if p.is_dir() and p.name.isdigit()):
            found[seed_dir.name] = sorted(p.name for p in seed_dir.iterdir() if p.is_dir())
    return found


def audit(ctx: TaskContext, ledger: Ledger, final: bool = False,
          session_dir=None) -> tuple[list[str], list[str]]:
    """(problems, warnings). ``session_dir``: the worker's session logs, scanned for forbidden reads."""
    if (ctx.task_dir / ".archive-retention.json").exists():
        from acv.retention import task_projection
        try:
            task_projection(ctx.task_dir)
        except (OSError, ValueError, KeyError) as exc:
            return [f"compact archive: {exc}"], []
        return [], []
    problems: list[str] = []
    warnings: list[str] = []
    try:
        events = ledger.read()
    except LedgerError as exc:
        return [f"ledger: {exc}"], warnings
    if not events:
        return ["no Player records yet (player_events.jsonl is empty or missing)"], warnings
    problems += ledger.view_problems(events)
    attempts = assemble(events)
    task = ctx.task_dir

    for name, a in attempts.items():
        if a["status"] == "running-or-interrupted":
            problems.append(f"{name}: a run started and never finished; if it was cut off, "
                            f"`player post --version {name} --interrupted ...`")
        elif a["started"] and a["post"] is None:
            problems.append(f"{name}: ran but has no POST")
        if a["started"] and name != "unseen":
            if not a["pre_a"]:
                problems.append(f"{name}: ran without a PRE-A")
            if not a["pre_b"]:
                problems.append(f"{name}: ran without a PRE-B")
        for run in a["runs"]:
            problems.extend(f"{name}: {p}" for p in batch_contract.audit(ctx, run))
            program = task / run["program"]["path"]
            if not program.is_file():
                problems.append(f"{name}: program {run['program']['path']} is gone")
            elif sha256_file(program) != run["program"]["sha256"]:
                problems.append(f"{name}: {run['program']['path']} was edited after it ran; versions are never edited in place")
            if a["pre_b"] and name != "unseen" and a["pre_b"]["program"]["sha256"] != run["program"]["sha256"]:
                problems.append(f"{name}: the PRE-B on record describes a different program than the one that ran")

    # A file must still be what its latest citation says (a probe changed and run again is cited again, so only
    # the latest citation counts). The handoff to AC re-checks this and rejects the whole run otherwise, so say it
    # here, while the cause is known. Versions' programs are reported above. Historical (schema-1) runs keep their
    # original read-only audit.
    if events[0]["schema_version"] == SCHEMA_VERSION:
        ran = {run["program"]["path"] for a in attempts.values() for run in a["runs"]}
        for path, sha in sorted(latest_refs(events).items()):
            if path not in ran and (task / path).is_file() and sha256_file(task / path) != sha:
                problems.append(f"{path} was edited after the last record that cites it; to change a probe, run it "
                                "again (that cites it again) or save the change under a new file name")

    names = [n for n, a in attempts.items() if a["started"]]
    fulls = [n for n in names if attempts[n]["kind"] == "full"]
    if fulls != [f"v{i:02d}" for i in range(len(fulls))]:
        problems.append(f"full versions out of order or with a gap: {fulls}")
    if fulls and any(attempts[n]["kind"] == "gate" for n in names[names.index(fulls[0]):]):
        problems.append("a v00.n iteration ran after v00 was frozen")

    # Bypass audit: official outputs with no matching ledger run.
    logged_roots = {r["output_root"] for a in attempts.values() for r in a["runs"]}
    debug = task / "debug"
    candidates = [debug / "initial", debug / "holdout"] + (
        sorted(p for p in (debug / "attempts").iterdir() if p.is_dir()) if (debug / "attempts").is_dir() else [])
    for root in candidates:
        rel = root.relative_to(task).as_posix()
        has_output = (root / "results.jsonl").is_file() or any(_run_dirs(root).values())
        if has_output and rel not in logged_roots:
            problems.append(f"{rel} holds run output that `player run` never launched (bypass)")
        for seed, runs in _run_dirs(root).items():
            if len(runs) > 1 and rel in logged_roots:
                launches = sum(1 for a in attempts.values() for r in a["runs"] if r["output_root"] == rel)
                if launches < 2:
                    problems.append(f"{rel}/{seed} has {len(runs)} run directories but one logged launch (unlogged re-run)")
    explore = len([p for runs in _run_dirs(debug / "explore").values() for p in runs])
    logged_probes = sum(len(p["run_dirs"]) for p in probes(events))
    if explore > logged_probes:
        warnings.append(f"{explore - logged_probes} run(s) under debug/explore were not launched with `player probe` "
                        "(no declared question)")

    if final:
        problems += _final_problems(ctx, attempts)
    if session_dir is not None:
        problems += session_scan.audit_messages(session_dir)[0]
    # A missing manifest on an older ledger remains a read-only historical audit.
    # New mutation entrypoints refuse to resume it; new AC handoffs require a
    # manifest explicitly. Never create one during inspection.
    if skill_library.manifest_path(ctx).exists() or skill_library.manifest_path(ctx).is_symlink():
        try:
            skill_library.load(ctx)
            if final and (task / "skill_report.json").is_file():
                problems += skill_library.validate_report(ctx, task / "skill_report.json")
        except (ValueError, OSError) as exc:
            problems.append("skill inputs: " + str(exc))
    return problems, warnings


def _final_problems(ctx: TaskContext, attempts) -> list[str]:
    task, problems = ctx.task_dir, []
    for name in ("findings.md", "skill_report.json", "fix_code.py", "task_reflection.md"):
        if not (task / name).is_file():
            problems.append(f"{name} is missing")
    if "v00" not in attempts or not attempts["v00"]["started"]:
        problems.append("no v00 sweep on the development seeds")
    if not attempts.get("unseen", {}).get("started"):
        problems.append("the unseen check was never run through `player run --version unseen`")
    reflection = task / "task_reflection.md"
    if reflection.is_file():
        found = records.sections(reflection.read_text())
        for display in REFLECTION_SECTIONS:
            if display.lower() not in found:
                problems.append(f"task_reflection.md: missing section '## {display}'")
            elif records.blank(found[display.lower()], 40):
                problems.append(f"task_reflection.md: section '## {display}' is too thin to be a reflection")
    return problems
