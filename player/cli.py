"""The `player` command: the worker's PRE/POST records, the gated run, audits, and prompt staging.

Worker staging uses the neutral RoboL2L assignment and frozen prior-skill inputs.
Nothing here launches a model; `run` and `probe` launch only the official
cap-harness, after the gates.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from . import check, context, lint, session_scan, skill_library
from .gate import GateRefused, record_post, record_pre_a, record_pre_b, run_probe, run_version
from .journal import Ledger
from .versions import PRE_A_TARGETS, ROOT_CAUSES

PACKAGE = Path(__file__).resolve().parent
OFFICIAL_SCRIPTS = {"init": "init_run.py", "progress": "gen_progress.py", "validate": "run_validation.py"}


class CliError(Exception):
    pass


# ------------------------------------------------------------------ helpers

def workflow(root: Path) -> Path:
    path = root / ".claude/skills/iterative-debugging"
    if not (path / "scripts/dispatch.py").is_file():
        raise CliError(f"{root} is not an ASPIRE checkout with the iterative-debugging workflow")
    return path


def official(root: Path, script: str, args, capture: bool = False):
    return subprocess.run([sys.executable, str(workflow(root) / "scripts" / script), *map(str, args)],
                          cwd=root, check=True, text=True, capture_output=capture)


def write_new(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def player_python(root: Path, benchmark: str | None) -> str:
    """ASPIRE's own interpreter when present, so the lint can import the real sandbox rules."""
    venv = {"robosuite": ".venv-robosuite"}.get(benchmark or "", ".venv-libero")
    candidate = root / venv / "bin" / "python"
    return str(candidate) if candidate.is_file() else sys.executable


def player_command(root: Path, ctx: context.TaskContext | None = None) -> str:
    argv = [player_python(root, ctx.benchmark if ctx else None), str(PACKAGE / "entry.py"), "--aspire-root", str(root)]
    if ctx:
        argv += ["--run-root", str(ctx.run_root), "--benchmark", ctx.benchmark, "--suite", ctx.suite,
                 "--task-id", str(ctx.task_id), "--gpu", ctx.gpu]
    return shlex.join(argv)


def receipt(root: Path, package: Path, sources) -> None:
    rows = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    write_new(package.with_suffix(package.suffix + ".provenance.json"), json.dumps({
        "aspire_root": str(root), "package": str(package), "source_sha256": rows,
        "package_sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
        "note": "prompt staging only; no agent or episode was launched",
    }, indent=2) + "\n")


def stage_worker(ctx: context.TaskContext, role: str, note: Path | None = None) -> Path:
    root = workflow(ctx.aspire_root)
    out = ctx.run_root / "player-prompts"
    package = out / f"{role}_{ctx.suite}_{ctx.task_id}.txt"
    if package.exists():
        raise CliError(f"{package} exists; reuse it instead of staging again")
    args = [role, "--benchmark", ctx.benchmark, "--suite", ctx.suite, "--task-id", str(ctx.task_id),
            "--gpu", ctx.gpu, "--run-root", str(ctx.run_root), "--out-dir", str(out)]
    if note is not None and role != "worker":
        raise CliError("--note is for worker prompts; verifier prompts stay official")
    if role == "worker":
        library = skill_library.prepare(ctx)
        parts = [(PACKAGE / "prompts" / name) for name in
                 ("worker-base.md", "api-contract.md", "artifact-contract.md", "player.md", "reflection.md")]
        settings = context.read_campaign(ctx.run_root)
        values = {"BENCHMARK": ctx.benchmark, "SUITE": ctx.suite, "TASK_ID": ctx.task_id,
                  "GPU": ctx.gpu, "RUN_ROOT": ctx.run_root, "TASK_DIR": ctx.task_dir,
                  "ASPIRE_ROOT": ctx.aspire_root, "MAX_STEPS": settings.get("max_steps", 1000),
                  "SEED_WORKERS": ctx.seed_workers,
                  "DEV_SEEDS": json.dumps(list(ctx.dev_seeds)), "UNSEEN_SEEDS": json.dumps(list(ctx.unseen_seeds)),
                  "HELDOUT_COUNT": ctx.heldout_count, "SKILL_LIBRARY_DIR": skill_library.snapshot_path(ctx),
                  "SKILL_LIBRARY_SHA": library["skill_library_sha"],
                  "PLAYER_COMMAND": player_command(ctx.aspire_root, ctx)}
        text = "\n\n".join(p.read_text(encoding="utf-8") for p in parts)
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
        if note:
            text += "\n\n" + note.read_text(encoding="utf-8")
        write_new(package, text)
        sources = [*parts, skill_library.manifest_path(ctx), *sorted(skill_library.snapshot_path(ctx).rglob("*.md"))]
        if note:
            sources.append(note)
    else:
        sources = [root / "scripts/dispatch.py", root / "verifier-prompt.md"]
        result = official(ctx.aspire_root, "dispatch.py", args, capture=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
    receipt(ctx.aspire_root, package, sources)
    return package


def stage_coordinator(root: Path, run_root: Path) -> Path:
    if not (run_root / "campaign.json").is_file():
        raise CliError("an initialised campaign (campaign.json) is required")
    inputs = SimpleNamespace(run_root=run_root)
    skill_library.prepare(inputs)
    original = PACKAGE / "prompts/coordinator-base.md"
    overlay = PACKAGE / "prompts/coordinator.md"
    path = run_root / "player-prompts/coordinator.txt"
    command = player_command(root) + " --run-root " + shlex.quote(str(run_root))
    text = original.read_text(encoding="utf-8") + "\n\n" + overlay.read_text(encoding="utf-8").replace("{{PLAYER_COMMAND}}", command)
    write_new(path, text + f"\n\nASPIRE_ROOT: {root}\nRUN_ROOT: {run_root}\n")
    receipt(root, path, [original, overlay, skill_library.manifest_path(inputs)])
    return path


def read_body(source: str) -> str:
    return sys.stdin.read() if source == "-" else Path(source).read_text()


def need_context(args, gpu: bool = False) -> context.TaskContext:
    missing = [flag for flag, value in (("--run-root", args.run_root), ("--benchmark", args.benchmark),
                                        ("--suite", args.suite), ("--task-id", args.task_id)) if value is None]
    if missing:
        raise CliError("missing " + ", ".join(missing) + " (the staged prompt's player command already carries them)")
    ctx = context.build(aspire_root=args.aspire_root, run_root=args.run_root, benchmark=args.benchmark,
                        suite=args.suite, task_id=args.task_id, gpu=args.gpu or "", task_dir=args.task_dir)
    if not ctx.task_dir.is_dir():
        raise CliError(f"task directory does not exist yet: {ctx.task_dir}")
    return ctx


# ------------------------------------------------------------------ parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="player", description=__doc__)
    parser.add_argument("--aspire-root", type=Path, default=PACKAGE.parents[1] / "ASPIRE")
    parser.add_argument("--run-root", type=Path)
    parser.add_argument("--benchmark")
    parser.add_argument("--suite")
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--gpu")
    parser.add_argument("--task-dir", type=Path, help="override $RUN_ROOT/$BENCHMARK/$SUITE/task_$TASK_ID (tests)")
    sub = parser.add_subparsers(dest="command", required=True)

    a = sub.add_parser("pre-a", help="record the approach, before writing code")
    a.add_argument("--version", required=True)
    a.add_argument("--targets", required=True, choices=PRE_A_TARGETS)
    a.add_argument("--based-on", nargs="+", action="extend", required=True, metavar="FILE")
    a.add_argument("--file", default="-")

    b = sub.add_parser("pre-b", help="record the risk review of the finished program")
    b.add_argument("--version", required=True)
    b.add_argument("--program", required=True)
    b.add_argument("--file", default="-")

    r = sub.add_parser("run", help="pass both gates, then launch the official cap-harness run-batch")
    r.add_argument("--version", required=True)
    r.add_argument("--program")
    r.add_argument("--timeout-s", type=float)
    r.add_argument("--dry-run", action="store_true", help="check the gates and print the command; launch nothing")
    r.add_argument("extra", nargs=argparse.REMAINDER, help="after --: extra cap-harness arguments")

    p = sub.add_parser("post", help="record results against the predictions")
    p.add_argument("--version", required=True)
    p.add_argument("--root-cause", required=True, choices=ROOT_CAUSES)
    p.add_argument("--interrupted", action="store_true")
    p.add_argument("--file", default="-")

    pr = sub.add_parser("probe", help="run an observation-only program (not a version) and log its question")
    pr.add_argument("--program", required=True)
    pr.add_argument("--question", required=True)
    pr.add_argument("--seed", type=int)
    pr.add_argument("--timeout-s", type=float)
    pr.add_argument("extra", nargs=argparse.REMAINDER)

    c = sub.add_parser("check", help="audit the record against the official outputs; nonzero exit lists problems")
    c.add_argument("--final", action="store_true", help="also require the hand-off deliverables")
    c.add_argument("--session-dir", type=Path, help="worker session logs (Codex .jsonl); scanned for reads of scene files, simulator internals and harness source")
    sub.add_parser("summary", help="counts and per-attempt table, for writing the reflection")
    li = sub.add_parser("lint", help="static sandbox-contract check of one program")
    li.add_argument("--program", type=Path, required=True)

    d = sub.add_parser("dispatch", help="stage the official worker/verifier prompt (Player prompt appended to workers)")
    d.add_argument("role", choices=("worker", "verify"))
    d.add_argument("--note", type=Path, help="task-specific notes appended after the Player prompt (workers only)")
    sub.add_parser("coordinator", help="stage the official coordinator prompt plus the Player overlay")
    skills = sub.add_parser("skills-check", help="inspect and validate the frozen campaign skill library")
    choice = skills.add_mutually_exclusive_group(required=True)
    choice.add_argument("--skill-library-sha", action="store_true")
    choice.add_argument("--validate-skill-report", type=Path)
    for name in OFFICIAL_SCRIPTS:
        sub.add_parser(name, help="forward the arguments after -- to the official ASPIRE script").add_argument(
            "args", nargs=argparse.REMAINDER)
    return parser


def strip_dashes(extra):
    return extra[1:] if extra[:1] == ["--"] else extra


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return dispatch_command(args)
    except GateRefused as exc:
        print("player: refused", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2
    except (CliError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"player: {exc}", file=sys.stderr)
        return 2


def dispatch_command(args) -> int:
    root = Path(args.aspire_root).expanduser().resolve()
    if args.command == "lint":
        result = lint.lint_file(args.program, root, args.benchmark)
        print(f"rules: {result.rules_source}")
        for problem in result.problems:
            print(f"  - {problem}")
        print("OK" if result.ok else f"{len(result.problems)} problem(s)")
        return 0 if result.ok else 1
    if args.command in OFFICIAL_SCRIPTS:
        official(root, OFFICIAL_SCRIPTS[args.command], strip_dashes(args.args))
        return 0
    if args.command == "coordinator":
        if args.run_root is None:
            raise CliError("--run-root is required")
        print(stage_coordinator(root, args.run_root.resolve()))
        return 0
    ctx = need_context(args) if args.command != "dispatch" else context.build(
        aspire_root=root, run_root=args.run_root or ".", benchmark=args.benchmark or "", suite=args.suite or "",
        task_id=args.task_id if args.task_id is not None else -1, gpu=args.gpu or "")
    if args.command == "dispatch":
        if not args.gpu:
            raise CliError("--gpu is required")
        print(stage_worker(ctx, args.role, args.note))
        return 0
    ledger = Ledger(ctx.task_dir, ctx.meta)
    if args.command == "skills-check":
        library = skill_library.load(ctx)
        if args.skill_library_sha:
            print(library["skill_library_sha"])
            return 0
        problems = skill_library.validate_report(ctx, args.validate_skill_report)
        for problem in problems:
            print(problem, file=sys.stderr)
        print("OK" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    if args.command == "pre-a":
        event = record_pre_a(ctx, ledger, args.version, args.targets, args.based_on, read_body(args.file))
        print(json.dumps({"recorded": "PRE-A", "version": args.version, "relation": event["data"]["relation"],
                          "next": f"write the code, then `pre-b --version {args.version} --program code/{args.version}_<slug>.py`"}))
    elif args.command == "pre-b":
        event = record_pre_b(ctx, ledger, args.version, args.program, read_body(args.file))
        print(json.dumps({"recorded": "PRE-B", "version": args.version, "program_sha256": event["data"]["program"]["sha256"],
                          "risks": [r["id"] for r in event["data"]["risks"]],
                          "next": f"`run --version {args.version} --program {args.program}`"}))
    elif args.command == "run":
        return run_version(ctx, ledger, args.version, args.program, strip_dashes(args.extra), args.timeout_s, args.dry_run)
    elif args.command == "post":
        event = record_post(ctx, ledger, args.version, args.root_cause, read_body(args.file), args.interrupted)
        print(json.dumps({"recorded": "POST", "version": args.version, "root_cause": args.root_cause,
                          "verdicts": len(event["data"]["verdicts"])}))
    elif args.command == "probe":
        return run_probe(ctx, ledger, args.program, args.question, args.seed, strip_dashes(args.extra), args.timeout_s)
    elif args.command == "check":
        problems, warnings = check.audit(ctx, ledger, args.final, args.session_dir)
        for warning in warnings:
            print(f"warning: {warning}")
        for problem in problems:
            print(f"  - {problem}")
        if (ctx.task_dir / ".archive-retention.json").exists():
            print("note: complete compact archive checked; raw evidence was retired, not re-audited")
        elif args.session_dir is not None:
            for note in session_scan.audit_messages(args.session_dir)[1]:
                print(f"note: {note}")
        elif args.final:
            print("note: session scan not run; pass --session-dir with the worker's session logs")
        print("OK" if not problems else f"{len(problems)} problem(s)")
        return 0 if not problems else 1
    elif args.command == "summary":
        print(json.dumps(check.summary(ledger.read()), indent=2, ensure_ascii=False))
    return 0
