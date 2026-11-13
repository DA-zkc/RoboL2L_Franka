"""Stage one P -> AC -> fresh P cycle using the Player's public interfaces.

These commands prepare prompts and read records. They never launch agents,
simulation, held-out validation, skill verification, or automatic retries.
"""
import argparse
from pathlib import Path

from player import check, context, skill_library
from player.cli import stage_worker, workflow
from player.journal import Ledger, assemble, file_ref, probes
from player.versions import LEARNING_PROTOCOL

from .storage import canonical, digest, read, seal, seal_bytes, sha256_file
from .candidate import validate_candidate, require_dispatchable_candidate
from .evidence import FULL_TASK, LEGACY, task_files, access_contract

PACKAGE = Path(__file__).resolve().parent
DEFAULT_PROMPT_ID = "06-purposeful-interaction-revised"
DEFAULT_PROMPT = PACKAGE / "prompts" / (DEFAULT_PROMPT_ID + ".md")


def describe(ctx):
    return {"aspire_root": str(ctx.aspire_root), "run_root": str(ctx.run_root),
            **ctx.meta, "gpu": ctx.gpu}


def sources(ctx):
    """Freeze code and selected inputs, never an unselected historical skill library."""
    player_root = Path(check.__file__).parent
    result = {}
    for label, root, suffixes in [("player", player_root, {".py", ".md"}),
                                  ("aspire_workflow", workflow(ctx.aspire_root), {".py", ".md"}),
                                  ("aspire_runtime", ctx.aspire_root / "src/cap_harness", {".py"})]:
        for p in sorted(root.rglob("*")):
            if label == "aspire_workflow" and "skills" in p.relative_to(root).parts:
                continue
            if p.is_file() and p.suffix in suffixes:
                result[label + "/" + p.relative_to(root).as_posix()] = sha256_file(p)
    result["prior_skills/manifest"] = skill_library.fingerprint(ctx)
    return result


def fresh_task(ctx):
    """An initialised campaign may exist, but this task must have no prior files."""
    if ctx.task_dir.exists() and any(p.is_file() or p.is_symlink() for p in ctx.task_dir.rglob("*")):
        raise ValueError("Player task is not fresh; use a new campaign/task directory")


def freeze(root, ctx, model, effort):
    root = Path(root).resolve()
    if not model.strip() or effort not in {"none", "minimal", "low", "medium", "high", "xhigh"}:
        raise ValueError("explicit model and reasoning effort are required")
    if root.is_relative_to(ctx.run_root) or ctx.run_root.is_relative_to(root):
        raise ValueError("keep the private AC directory outside the Player campaign")
    if (root / "protocol.json").exists() and (root / "baseline-handoff.json").exists():
        frozen, _ = contract(root)
        if frozen["player"] != describe(ctx) or frozen["model_contract"] != {"id": model, "reasoning_effort": effort}:
            raise ValueError("cycle already frozen with different inputs")
        return {"baseline_task": str(ctx.task_dir), **read(root / "baseline-handoff.json"),
                "next": "Launch a fresh agent with this package and model contract through your existing host."}
    task_list = ctx.run_root / "tasks.json"
    tasks = [t for t in read(task_list) if all(t.get(k) == v for k, v in ctx.meta.items())] if task_list.exists() else [ctx.meta]
    if len(tasks) != 1:
        raise ValueError("campaign task list must identify this task exactly once")
    if not (root / "protocol.json").exists():
        fresh_task(ctx)
    skill_library.prepare(ctx)
    value = {"schema_version": 1, "learning_protocol": LEARNING_PROTOCOL,
             "flow": ["P", "AC", "P"], "player": describe(ctx),
             "campaign": context.read_campaign(ctx.run_root), "tasks": tasks,
             "model_contract": {"id": model, "reasoning_effort": effort},
             "sources": sources(ctx), "prompt": DEFAULT_PROMPT_ID, "history_policy": FULL_TASK,
             "skill_library_sha256": skill_library.fingerprint(ctx),
             "prompt_sha256": sha256_file(DEFAULT_PROMPT), "automatic_execution": False}
    seal(root / "protocol.json", value)
    seal_bytes(root / "coach/prompt.md", DEFAULT_PROMPT.read_bytes())
    receipt = root / "baseline-handoff.json"
    if not receipt.exists():
        package = stage_worker(ctx, "worker")
        seal(receipt, {"package": str(package), "package_sha256": sha256_file(package),
                       "model_contract": value["model_contract"], "learning_protocol": LEARNING_PROTOCOL,
                       "skill_library_sha256": value["skill_library_sha256"],
                       "fresh_agent_session_required": True})
    handoff = read(receipt)
    if sha256_file(handoff["package"]) != handoff["package_sha256"]:
        raise ValueError("baseline staged prompt changed")
    return {"baseline_task": str(ctx.task_dir), **handoff,
            "next": "Launch a fresh agent with this package and model contract through your existing host."}


def contract(root):
    root = Path(root).resolve()
    data = read(root / "protocol.json")
    if data.get("learning_protocol") != LEARNING_PROTOCOL:
        raise ValueError("incompatible Player learning protocol: preserve the old cycle and create a fresh cycle")
    ctx = context.build(**data["player"])
    baseline_handoff = read(root / "baseline-handoff.json")
    if baseline_handoff.get("learning_protocol") != data["learning_protocol"]:
        raise ValueError("baseline handoff learning protocol differs from the frozen cycle")
    if (data.get("skill_library_sha256") != skill_library.fingerprint(ctx) or
            baseline_handoff.get("skill_library_sha256") != data["skill_library_sha256"]):
        raise ValueError("baseline frozen skill inputs differ from the cycle")
    if sha256_file(baseline_handoff["package"]) != baseline_handoff["package_sha256"]:
        raise ValueError("baseline staged prompt changed")
    if sha256_file(root / "coach/prompt.md") != data["prompt_sha256"]:
        raise ValueError("AC prompt changed")
    if context.read_campaign(ctx.run_root) != data["campaign"]:
        raise ValueError("baseline campaign settings changed")
    if sources(ctx) != data["sources"]:
        raise ValueError("Player, ASPIRE runtime or shared skills changed during the cycle")
    return data, ctx


def summary(ctx):
    events = Ledger(ctx.task_dir, ctx.meta).read()
    counts = {"learning_episode_results": 0, "unseen_episode_results": 0,
              "requested_version_episodes": 0, "missing_episode_results": 0,
              "probe_episode_directories": sum(len(p["run_dirs"]) for p in probes(events))}
    for a in assemble(events).values():
        for run in a["runs"]:
            counts["requested_version_episodes"] += len(run["seeds"])
            end = run["end"]
            outcome = end["outcome"] if end else {}
            key = "unseen_episode_results" if a["version"] == "unseen" else "learning_episode_results"
            counts[key] += outcome.get("seeds_total", 0)
            counts["missing_episode_results"] += len(run["seeds"]) - outcome.get("seeds_total", 0)
    counts["learning_episode_results"] += counts["probe_episode_directories"]
    return {**check.summary(events), **counts,
            "note": "Result counts are not a physical cost ledger; missing results may still have consumed work. Coordinator held-out validation is not counted here."}


def collect_history(ctx, policy=FULL_TASK):
    """Audit and index either Player, without writing or launching anything."""
    from .retention import task_projection, POLICY
    compact = task_projection(ctx.task_dir)
    if compact is not None:
        return {"task": compact["task"], "task_dir": compact["original_task_dir"],
                "files": {k: v["sha256"] for k, v in compact["files"].items()},
                "summary": compact["summary"], "ledger_head": compact["ledger_head"],
                "history_policy": POLICY, "retention": compact["retention"]}
    if policy not in {FULL_TASK, LEGACY}:
        raise ValueError("unsupported Player history policy: " + str(policy))
    ledger = Ledger(ctx.task_dir, ctx.meta)
    problems, warnings = check.audit(ctx, ledger, final=True)
    if problems or warnings:
        raise ValueError("baseline Player audit is incomplete: " + "; ".join(problems + warnings))
    events = ledger.read()
    if any(a["status"] not in {"closed", "void-run", "blocked-by-lint"} for a in assemble(events).values()):
        raise ValueError("baseline has unfinished Player records")
    files = {}

    def add(name, expected=None):
        ref = file_ref(ctx.task_dir, name)
        if expected is not None and ref["sha256"] != expected:
            raise ValueError("recorded source evidence changed: " + ref["path"])
        files[ref["path"]] = ref["sha256"]

    def references(value):
        if isinstance(value, dict):
            if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
                add(value["path"], value["sha256"])
            for item in value.values():
                references(item)
        elif isinstance(value, list):
            for item in value:
                references(item)

    for name in ("player_events.jsonl", "learning_journal.md", "attempts.jsonl", "task_reflection.md",
                 "findings.md", "skill_report.json", "fix_code.py"):
        add(name)
    references(events)
    for attempt in assemble(events).values():
        for run in attempt["runs"]:
            if (ctx.task_dir / run["results_jsonl"]).exists():
                add(run["results_jsonl"])
            end = run["end"]
            if end:
                for row in end["outcome"]["per_seed"]:
                    if row["run_dir"]:
                        directory = Path(row["run_dir"])
                        add(directory / "outcome.json")
                        add(directory / "source/program-result.json")
    history = {"task": ctx.meta, "task_dir": str(ctx.task_dir), "files": files,
               "ledger_head": events[-1]["hash"], "summary": summary(ctx)}
    if policy == FULL_TASK:
        for name in task_files(ctx.task_dir):
            if name not in files:
                add(name)
        history["history_policy"] = policy
    return history


def index(root, verify_only=False):
    """Read the Player's final audit and index public learning records for AC."""
    root = Path(root).resolve()
    from .retention import cycle_projection
    retired = cycle_projection(root)
    if retired is not None:
        compact = retired["baseline"]
        return {"task": compact["task"], "task_dir": compact["original_task_dir"],
                "files": {k: v["sha256"] for k, v in compact["files"].items()},
                "summary": compact["summary"], "retention": compact["retention"]}
    data, ctx = contract(root)
    from .retention import task_projection
    compact = task_projection(ctx.task_dir)
    if compact is not None:
        return {"task": compact["task"], "task_dir": compact["original_task_dir"],
                "files": {k: v["sha256"] for k, v in compact["files"].items()},
                "summary": compact["summary"], "retention": compact["retention"]}
    history = collect_history(ctx, policy=data.get("history_policy", LEGACY))
    if verify_only:
        if read(root / "history.json") != history:
            raise ValueError("sealed baseline history changed")
        return history
    seal(root / "history.json", history)
    assignment = {
        "task": ctx.meta, "history_index": str(root / "history.json"),
        "allowed_inputs": "coach/prompt.md and files listed by history_index only",
        "output": "candidate.json", "robot_execution": False,
        "handoff": "Only guidance.strategic and guidance.tactical reach the fresh Player."}
    if history.get("history_policy") == FULL_TASK:
        assignment["evidence_access"] = access_contract(
            [ctx.task_dir], scope="complete-player-task-artifacts")
    seal(root / "coach/assignment.json", assignment)
    return history


def stage(root, candidate_path, run_root, gpu=None):
    """Create a new campaign and append just the two skills via Player --note."""
    root, run_root = Path(root).resolve(), Path(run_root).resolve()
    if (root / ".terminal-archive.json").exists():
        raise ValueError("archived cycles are read-only; replay in a new workspace")
    data, baseline = contract(root)
    history = index(root)
    candidate = read(candidate_path)
    require_dispatchable_candidate(candidate)
    if any(run_root.is_relative_to(p) or p.is_relative_to(run_root) for p in (root, baseline.run_root)):
        raise ValueError("guided campaign must be separate from baseline and private AC records")
    if run_root.exists():
        raise ValueError("guided campaign must be new; existing campaigns are never overwritten or relaunched")
    text = ("# Assistant Coach guidance\n\nRead both skills before your first PRE-A. "
            "Apply them conditionally using your own observations; the Player gates remain authoritative. "
            "These two skills are the authorised additional input for this cycle. Do not read the source "
            "Player's task directory, programs, Coach audit, or sibling runs. Develop your own task program.\n\n"
            "## Strategic meta-skill\n\n" + candidate["guidance"]["strategic"] +
            "\n\n## Tactical meta-skill\n\n" + candidate["guidance"]["tactical"] + "\n")
    seal(root / "coach/candidate.json", candidate)
    seal_bytes(root / "guidance.md", text.encode())
    seal(root / "lineage.json", {"history_sha256": digest(canonical(history)),
          "candidate_sha256": digest(canonical(candidate)), "guidance_sha256": digest(text.encode()),
          "prompt_sha256": data["prompt_sha256"], "guided_run_root": str(run_root),
          "skill_library_sha256": data["skill_library_sha256"],
          "model_contract": data["model_contract"], "source_programs_copied": False})
    run_root.mkdir(parents=True, exist_ok=False)
    seal(run_root / "campaign.json", data["campaign"])
    seal(run_root / "tasks.json", data["tasks"])
    ctx = context.build(**{**data["player"], "run_root": run_root,
                           "gpu": baseline.gpu if gpu is None else gpu})
    skill_library.prepare(ctx, inherit_from=baseline)
    ctx.task_dir.mkdir(parents=True)
    (ctx.task_dir / "code").mkdir()
    note = ctx.task_dir / "meta_guidance.md"
    seal_bytes(note, text.encode())
    # Uses the collaborator's staging code as-is; no model or simulation launch.
    package = stage_worker(ctx, "worker", note)
    result = {"player": describe(ctx), "package": str(package), "package_sha256": sha256_file(package),
              "model_contract": data["model_contract"], "learning_protocol": data["learning_protocol"],
              "skill_library_sha256": data["skill_library_sha256"],
              "fresh_agent_session_required": True,
              "actual_agent_session_verified": False}
    seal(root / "handoff.json", result)
    return result


def report(root):
    """Read existing records; never invoke an additional verification experiment."""
    root = Path(root).resolve()
    from .retention import cycle_projection
    retired = cycle_projection(root)
    if retired is not None:
        return {**retired, "baseline": retired["baseline"]["summary"],
                "guided": retired["guided"]["summary"]}
    data, baseline = contract(root)
    result = {"flow": data["flow"], "baseline": summary(baseline), "guided": None}
    if (root / "history.json").exists():
        index(root, verify_only=True)
    if (root / "handoff.json").exists():
        handoff = read(root / "handoff.json")
        if handoff.get("learning_protocol") != data["learning_protocol"]:
            raise ValueError("guided handoff learning protocol differs from the frozen cycle")
        ctx = context.build(**handoff["player"])
        lineage = read(root / "lineage.json")
        if (skill_library.fingerprint(ctx) != data["skill_library_sha256"] or
                handoff.get("skill_library_sha256") != data["skill_library_sha256"] or
                lineage.get("skill_library_sha256") != data["skill_library_sha256"]):
            raise ValueError("guided frozen skill inputs differ from the baseline")
        if (sha256_file(handoff["package"]) != handoff["package_sha256"] or
                sha256_file(ctx.task_dir / "meta_guidance.md") != lineage["guidance_sha256"] or
                context.read_campaign(ctx.run_root) != data["campaign"]):
            raise ValueError("guided Player handoff changed")
        result["guided"] = summary(ctx)
        result["agent_session_audit"] = "Caller must provide separate fresh sessions and enforce the frozen model contract."
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="private AC cycle directory, outside both Player campaigns")
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_parser = commands.add_parser("freeze")
    for name in ("aspire-root", "run-root", "benchmark", "suite", "gpu", "model", "reasoning-effort"):
        freeze_parser.add_argument("--" + name, required=True)
    freeze_parser.add_argument("--task-id", type=int, required=True)
    commands.add_parser("index")
    stage_parser = commands.add_parser("stage")
    stage_parser.add_argument("--candidate", type=Path, required=True)
    stage_parser.add_argument("--run-root", type=Path, required=True)
    stage_parser.add_argument("--gpu")
    commands.add_parser("report")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            ctx = context.build(aspire_root=args.aspire_root, run_root=args.run_root, benchmark=args.benchmark,
                                suite=args.suite, task_id=args.task_id, gpu=args.gpu)
            result = freeze(args.root, ctx, args.model, args.reasoning_effort)
        elif args.command == "stage":
            result = stage(args.root, args.candidate, args.run_root, args.gpu)
        else:
            result = {"index": index, "report": report}[args.command](args.root)
        print(canonical(result).decode())
        return 0
    except (ValueError, OSError) as exc:
        parser.exit(2, str(exc) + "\n")
