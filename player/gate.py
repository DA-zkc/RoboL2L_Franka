"""The PRE gate, the POST gate, and the wrapper that launches the official cap-harness.

PRE gate  - a program is launched only if its PRE-A and PRE-B exist, PRE-B was written for these
            exact program bytes, and the static contract lint passes.
POST gate - the next version is accepted (PRE-A, PRE-B, run) only if every earlier attempt has a
            POST that gives a verdict on every prediction, cites real result files and names a
            root cause.

The gates check that records exist and bind to the right program and results. They do not judge
the quality of the thinking. A run started by calling cap-harness directly bypasses them;
`player check` finds such runs by comparing the official outputs with this ledger.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

from . import batch_contract, lint, records, skill_library
from .context import TaskContext, seeds_arg, seeds_argv
from .journal import Ledger, LedgerError, assemble, file_ref, sha256_file, task_relative
from .versions import (ABLATION_LIMIT, FAILURE_MODES, FULL_VERSION_LIMIT, PRE_A_TARGETS, UNSEEN, UNSEEN_PROGRAM,
                       Version, layout, parse, program_problem)

# Launch profiles, copied from the "Benchmark Profiles" table of the official worker template.
PROFILES = {
    "libero-pro": {
        "cap_harness": ".venv-libero/bin/cap-harness",
        "init_mode": "seeded",
        "env": ("LIBERO_CONFIG_PATH={root}/.libero", "MUJOCO_GL=egl", "PYOPENGL_PLATFORM=egl",
                "EGL_PLATFORM=device", "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1", "MUJOCO_EGL_DEVICE_ID={gpu}"),
    },
    "robosuite": {
        "cap_harness": ".venv-robosuite/bin/cap-harness",
        "init_mode": "saved",
        "env": ("MUJOCO_GL=egl", "PYOPENGL_PLATFORM=egl", "EGL_PLATFORM=device", "MUJOCO_EGL_DEVICE_ID={gpu}"),
    },
}
CHECKPOINT_PREFIX = "CHECKPOINT "
MAX_CHECKPOINT_LINES = 200


class GateRefused(Exception):
    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


# ------------------------------------------------------------------ sequence rules

def next_expected(attempts) -> str | None:
    """The one version that may start next. None once v00..v07 are used up."""
    fulls = [a for a in attempts.values() if a["kind"] == "full" and a["started"]]
    return None if len(fulls) >= FULL_VERSION_LIMIT else f"v{len(fulls):02d}"


def _attempt_solved(attempt) -> bool:
    """True when a completed run of this version solved every development seed (both flags)."""
    for run in attempt["runs"]:
        end = run.get("end")
        if not end or end.get("status") != "completed" or end.get("exit_code") != 0:
            continue
        outcome = end.get("outcome") or {}
        rows = outcome.get("per_seed")
        if (isinstance(rows, list) and rows and not outcome.get("missing_seeds")
                and outcome.get("seeds_total") == len(rows)
                and all(isinstance(r, dict) and r.get("task_success") is True and r.get("program_ok") is True
                        for r in rows)):
            return True
    return False


def first_solved(attempts):
    """The earliest full version, whatever its number, that solved every development seed (or None)."""
    for attempt in attempts.values():
        if attempt["kind"] == "full" and attempt["started"] and _attempt_solved(attempt):
            return attempt
    return None


def post_solve_versions(attempts) -> int | None:
    """Full versions started after the earliest version, whatever its number, that solved every development seed.

    None while no version has solved. After a solve, the remaining budget is an
    ablation allowance of at most ABLATION_LIMIT versions."""
    fulls = [a for a in attempts.values() if a["kind"] == "full" and a["started"]]
    solved = first_solved(attempts)
    return None if solved is None else len(fulls) - fulls.index(solved) - 1


def ablation_decision(attempt) -> str | None:
    """'ablate' or 'skip', read from the '## Ablation decision' section of the solving version's POST."""
    text = ((attempt or {}).get("post") or {}).get("text") or ""
    body = records.sections(text).get("ablation decision", "")
    word = re.match(r"[\W_]*(ablate|skip)\b", body.lower())
    return word.group(1) if word else None


def ablation_problems(attempts) -> list[str]:
    """Before unseen: a solved task either ran an ablation version or recorded, at the solve, why it needs none."""
    solved = first_solved(attempts)
    if solved is None or (post_solve_versions(attempts) or 0) >= 1:
        return []
    if ablation_decision(solved) == "skip":
        return []
    return [f"{solved['version']} solved every development seed but no ablation version ran and its POST does not "
            "record 'Skip: ...' under '## Ablation decision': run one ablation (`--targets ablation`) or, if every "
            "main choice was already isolated by an earlier pair of versions, record that and proceed"]


def sequence_problems(attempts, version: Version) -> list[str]:
    problems = []
    for name, a in attempts.items():
        if name != version.name and a["started"] and a["post"] is None:
            problems.append(f"{name} has no POST yet; record it with `player post --version {name}` first")
    if version.is_unseen:
        if attempts.get(UNSEEN, {}).get("started"):
            problems.append("the unseen check already ran; it is a single measurement")
        return problems
    if attempts.get(UNSEEN, {}).get("runs"):
        problems.append("development is closed after unseen has been launched; do not train on unseen feedback")
        return problems
    if attempts.get(version.name, {}).get("started"):
        problems.append(f"{version.name} already ran; a version is never re-run or edited in place, write the next one")
        return problems
    expected = next_expected(attempts)
    if expected is None:
        problems.append(f"the budget of {FULL_VERSION_LIMIT} versions (v00..v{FULL_VERSION_LIMIT - 1:02d}) is used up")
    elif version.name != expected:
        problems.append(f"{expected} is next, not {version.name} (versions follow in order)")
    after = post_solve_versions(attempts)
    if after is not None and after >= ABLATION_LIMIT:
        problems.append(f"a development version already solved every seed and the ablation allowance "
                        f"({ABLATION_LIMIT} versions after it) is used; run the unseen check on fix_code.py")
    return problems


def _program_sha(attempt) -> str | None:
    runs = [r for r in attempt["runs"] if r["end"]]
    return runs[-1]["program"]["sha256"] if runs else None


def unseen_terminal_problems(attempts, dev_seeds) -> list[str]:
    """Require a complete development terminal state before spending unseen seeds.

    Match V's full-sweep/solve criteria without coupling Player execution to ACV.
    Also refuse pending attempts: finish or report an incomplete run, never use
    unseen results to decide how to continue development. Historical audit does
    not call this new-launch gate.
    """
    def valid_seeds(seeds):
        return (isinstance(seeds, (list, tuple)) and bool(seeds)
                and all(type(seed) is int for seed in seeds) and len(set(seeds)) == len(seeds))

    if not valid_seeds(dev_seeds):
        return ["unseen requires nonempty, unique integer development seeds"]
    fulls = [a for a in attempts.values() if a["kind"] == "full"]
    expected, solved = set(dev_seeds), False
    for index, attempt in enumerate(fulls):
        name = attempt["version"]
        if name != f"v{index:02d}" or index >= FULL_VERSION_LIMIT:
            return ["unseen requires consecutive development versions within the eight-version budget"]
        if attempt["status"] != "closed" or not attempt["post"]:
            return [f"unseen requires complete development records; {name} is pending or has no POST"]
        executed = []
        for run in attempt["runs"]:
            if not valid_seeds(run.get("seeds")) or set(run["seeds"]) != expected:
                return [f"unseen refused: {name} must use the exact unique integer development seeds"]
            end = run["end"]
            if end is None:
                return [f"unseen refused: {name} has an unfinished execution; report incomplete"]
            outcome = end["outcome"]
            # Preserve the existing retry of a launch with no result at all.
            if outcome.get("seeds_total", 0) == 0 and end["status"] in {"completed", "launch-failed"}:
                continue
            if end["status"] != "completed" or end["exit_code"] != 0:
                return [f"unseen refused: {name} has a failed or interrupted execution; report incomplete"]
            rows = outcome.get("per_seed")
            if not isinstance(rows, list) or any(
                    not isinstance(row, dict) or type(row.get("seed")) is not int
                    or type(row.get("task_success")) is not bool or type(row.get("program_ok")) is not bool
                    for row in rows):
                return [f"unseen refused: {name} requires per-seed records with integer seeds and boolean outcomes"]
            if (outcome.get("missing_seeds")
                    or outcome["seeds_total"] != len(expected) or len(rows) != len(expected)
                    or {row["seed"] for row in rows} != expected):
                return [f"unseen refused: {name} has incomplete or duplicate development seed results"]
            executed.append(all(row["task_success"] is True and row["program_ok"] is True for row in rows))
        if len(executed) != 1:
            return [f"unseen requires one complete execution per development version; {name} has {len(executed)}"]
        solved = solved or executed[0]
    if not solved and len(fulls) != FULL_VERSION_LIMIT:
        return ["unseen requires a solved full development sweep (task_success and program_ok on every seed) "
                f"or all {FULL_VERSION_LIMIT} complete development versions with POST; "
                f"only {len(fulls)} complete version(s), none solved"]
    return []


def pre_gate(ctx: TaskContext, events, version: Version, program: dict) -> list[str]:
    """Everything that must be true before this program may be launched."""
    attempts = assemble(events)
    problems = sequence_problems(attempts, version)
    if version.is_unseen:
        fulls = [a for a in attempts.values() if a["kind"] == "full" and a["started"]]
        if not fulls:
            problems.append("no version has run on the development seeds yet (v00 first)")
        elif not any(_program_sha(a) == program["sha256"] for a in fulls):
            problems.append(f"{UNSEEN_PROGRAM} is not byte-identical to any version that ran on the development "
                            "seeds; copy the selected version unchanged")
        problems += unseen_terminal_problems(attempts, ctx.dev_seeds)
        problems += ablation_problems(attempts)
        return problems
    a = attempts.get(version.name)
    if not a or not a["pre_a"]:
        problems.append(f"no PRE-A for {version.name}: `player pre-a --version {version.name} ...`")
    if not a or not a["pre_b"]:
        problems.append(f"no PRE-B for {version.name}: `player pre-b --version {version.name} --program ...`")
    elif a["pre_b"]["program"]["sha256"] != program["sha256"]:
        problems.append(f"PRE-B describes a different program than {program['path']} now contains; "
                        "re-issue `player pre-b` for the final code")
    return problems


# ------------------------------------------------------------------ PRE-A / PRE-B / POST

def record_pre_a(ctx: TaskContext, ledger: Ledger, version_name: str, targets: str, based_on, text: str) -> dict:
    ledger.require_writable()
    skill_library.require_writable(ctx)
    version = parse(version_name)
    if version.is_unseen:
        raise GateRefused("the unseen check takes no PRE-A")
    problems = []
    if targets not in PRE_A_TARGETS:
        problems.append(f"--targets must be one of {list(PRE_A_TARGETS)}")
    elif (targets == "initial") != (version.name == "v00"):
        problems.append("targets is 'initial' for v00 only; every other version targets a failure mode "
                        "or, after a version solved every development seed, 'ablation'")
    refs = []
    for item in based_on or []:
        try:
            refs.append(file_ref(ctx.task_dir, item))
        except LedgerError as exc:
            problems.append(str(exc))
    if not refs:
        problems.append("--based-on needs at least one file: task_analysis.md or the results this version responds to")
    try:
        parsed = records.parse_pre_a(text)
    except records.RecordError as exc:
        problems += exc.problems
    if problems:
        raise GateRefused(problems)
    data = {"targets": targets, "relation": None, "based_on": refs, **parsed}

    def guard(events):
        attempts = assemble(events)
        found = sequence_problems(attempts, version)
        solved = post_solve_versions(attempts) is not None
        if targets == "ablation" and not solved:
            found.append("targets 'ablation' is allowed only after a version solved every development seed")
        elif solved and targets != "ablation":
            found.append("a version already solved every development seed; the remaining versions are "
                         "one-variable ablations: use --targets ablation")
        if found:
            raise GateRefused(found)
        earlier = [x for x in attempts.values() if x["started"] and x["pre_a"]
                   and x["version"] != version.name]
        previous = earlier[-1]["pre_a"]["targets"] if earlier else None
        data["relation"] = "first" if previous is None else ("same-class" if previous == targets else "new-class")

    return ledger.append("pre_a", version.name, data, guard=guard)


def record_pre_b(ctx: TaskContext, ledger: Ledger, version_name: str, program_rel: str, text: str) -> dict:
    ledger.require_writable()
    skill_library.require_writable(ctx)
    version = parse(version_name)
    if version.is_unseen:
        raise GateRefused("the unseen check takes no PRE-B")
    rel = task_relative(ctx.task_dir, program_rel)
    problem = program_problem(version, rel)
    if problem:
        raise GateRefused(problem)
    try:
        program = file_ref(ctx.task_dir, rel)
    except LedgerError as exc:
        raise GateRefused(str(exc)) from None
    result = lint.lint_file(ctx.task_dir / rel, ctx.aspire_root, ctx.benchmark)
    if not result.ok:
        ledger.append("lint_block", version.name, {
            "program": rel, "sha256": result.sha256, "problems": list(result.problems),
            "rules": result.rules_source, "stage": "pre-b"})
        raise GateRefused(["the program breaks the sandbox contract (lint, rules: %s):" % result.rules_source,
                           *["  " + p for p in result.problems]])
    try:
        parsed = records.parse_pre_b(text, (ctx.task_dir / rel).read_text())
    except records.RecordError as exc:
        raise GateRefused(exc.problems) from None
    data = {"program": program, "lint_rules": result.rules_source, **parsed}

    def guard(events):
        attempts = assemble(events)
        found = sequence_problems(attempts, version)
        if not attempts.get(version.name) or not attempts[version.name]["pre_a"]:
            found.append(f"write PRE-A for {version.name} first (`player pre-a`)")
        if found:
            raise GateRefused(found)

    return ledger.append("pre_b", version.name, data, guard=guard)


def record_post(ctx: TaskContext, ledger: Ledger, version_name: str, root_cause: str, text: str,
                interrupted: bool = False) -> dict:
    ledger.require_writable()
    skill_library.require_writable(ctx)
    version = parse(version_name)
    events = ledger.read()
    attempt = assemble(events).get(version.name)
    if not attempt or not attempt["runs"]:
        raise GateRefused(f"{version.name} has not been run through `player run`; there is nothing to record results for")
    if attempt["post"]:
        raise GateRefused(f"{version.name} already has a POST")
    run = attempt["runs"][-1]
    if run["end"] is None:
        if not interrupted:
            raise GateRefused(f"the last run of {version.name} never finished; if it was cut off, "
                              "use --interrupted to record what the results directory holds")
        recovered = _finish(ctx, run, "interrupted", None, 0.0)
        ledger.append("run_end", version.name, recovered)
        events = ledger.read()
        attempt = assemble(events)[version.name]
        run = attempt["runs"][-1]
    outcome = run["end"]["outcome"]
    risk_ids = [] if version.is_unseen else [r["id"] for r in (attempt["pre_b"] or {}).get("risks", [])]
    try:
        data = records.parse_post(text, risk_ids, ctx.task_dir, outcome, root_cause, version.is_unseen)
    except records.RecordError as exc:
        raise GateRefused(exc.problems) from None
    if not version.is_unseen and outcome["all_success"]:
        first = first_solved(assemble(ledger.read()))
        if first is not None and first["version"] == version.name:
            body = records.sections(data["text"]).get("ablation decision", "")
            if ablation_decision({"post": data}) is None or records.blank(body, 30):
                raise GateRefused(["this version solved every development seed: add an '## Ablation decision' section "
                                   "that starts with 'Ablate:' (name the choice and the failure you predict) or "
                                   "'Skip:' (name the earlier version pairs that already isolated each main choice)"])
    return ledger.append("post", version.name, data)


# ------------------------------------------------------------------ results and checkpoints

def read_rows(results: Path) -> list[dict]:
    rows = []
    if results.is_file():
        for line in results.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def _display_dir(task_dir: Path, run_dir) -> str:
    if not run_dir:
        return ""
    path = Path(run_dir)
    try:
        return path.resolve().relative_to(task_dir.resolve()).as_posix()
    except (ValueError, OSError):
        return str(run_dir)


def summarize(task_dir: Path, results: Path, expected) -> dict:
    by_seed = {}
    for row in read_rows(results):
        try:
            by_seed[int(row["seed"])] = row
        except (KeyError, TypeError, ValueError):
            continue
    per_seed, reasons = [], Counter()
    for seed in expected:
        row = by_seed.get(seed)
        if row is None:
            continue
        reason = row.get("termination_reason") or ("no-artifact" if not row.get("run_dir") else "unknown")
        reasons[reason] += 1
        per_seed.append({
            "seed": seed, "task_success": bool(row.get("task_success")), "program_ok": bool(row.get("program_ok")),
            "termination_reason": reason, "error": (str(row["error"])[:300] if row.get("error") else None),
            "run_dir": _display_dir(task_dir, row.get("run_dir")), "wall_s": row.get("wall_s"),
        })
    missing = [s for s in expected if s not in by_seed]
    success = sum(p["task_success"] for p in per_seed)
    return {
        "seeds_expected": len(expected), "seeds_total": len(per_seed), "task_success": success,
        "program_ok": sum(p["program_ok"] for p in per_seed), "missing_seeds": missing,
        "all_success": not missing and success == len(expected), "termination_reasons": dict(reasons),
        "per_seed": per_seed,
    }


def collect_checkpoints(task_dir: Path, per_seed) -> dict:
    """CHECKPOINT lines each seed's program printed (stdout survives a crash; `result` does not)."""
    by_seed, total = {}, 0
    for item in per_seed:
        if not item["run_dir"]:
            continue
        base = Path(item["run_dir"])
        base = base if base.is_absolute() else task_dir / base
        try:
            stdout = json.loads((base / "source" / "program-result.json").read_text()).get("stdout") or ""
        except (OSError, ValueError):
            continue
        lines = []
        for line in stdout.splitlines():
            if line.startswith(CHECKPOINT_PREFIX):
                parts = line.split(" ", 2)
                lines.append({"label": parts[1] if len(parts) > 1 else "", "text": (parts[2] if len(parts) > 2 else "")[:1000]})
        if lines:
            by_seed[str(item["seed"])] = lines[:MAX_CHECKPOINT_LINES]
            total += len(lines)
    return {"lines": total, "by_seed": by_seed}


def _finish(ctx: TaskContext, run: dict, status: str, exit_code, seconds: float) -> dict:
    results = ctx.task_dir / run["results_jsonl"]
    seeds = [int(s) for s in run["seeds"]]
    outcome = summarize(ctx.task_dir, results, seeds)
    end = {"status": status, "exit_code": exit_code, "seconds": round(seconds, 1), "outcome": outcome,
           "checkpoints": collect_checkpoints(ctx.task_dir, outcome["per_seed"])}
    if run.get("worker_contract") and outcome["seeds_total"]:
        end["batch_validation"] = batch_contract.capture(ctx.task_dir, run)
        if end["batch_validation"]["problems"] and status == "completed" and exit_code == 0:
            end.update(status="batch-contract-error", exit_code=1)
    return end


# ------------------------------------------------------------------ launching

def _environment(ctx: TaskContext, profile: dict) -> dict:
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = ctx.gpu
    for item in profile["env"]:
        key, _, value = item.partition("=")
        env[key] = value.format(root=ctx.aspire_root, gpu=ctx.gpu)
    return env


def _profile(ctx: TaskContext) -> dict:
    if ctx.benchmark not in PROFILES:
        raise GateRefused(f"no launch profile for benchmark {ctx.benchmark!r}; known: {sorted(PROFILES)}")
    if not ctx.gpu:
        raise GateRefused("a GPU is required (the worker's assigned GPU)")
    return PROFILES[ctx.benchmark]


def _execute(argv, env, cwd, timeout) -> tuple[str, int | None, float]:
    started = time.monotonic()
    try:
        process = subprocess.Popen(argv, cwd=cwd, env=env, start_new_session=True)
    except OSError as exc:
        print(f"player: could not start {argv[0]}: {exc}", file=sys.stderr)
        return "launch-failed", 127, 0.0
    flags = {"interrupted": False, "timeout": False}

    def stop(signum, frame):  # the agent's tool killed the wrapper: take the simulator down with it
        flags["interrupted"] = True
        _signal_group(process, signal.SIGTERM)

    previous = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    term_sent = None
    try:
        while process.poll() is None:
            now = time.monotonic()
            if flags["interrupted"] and term_sent is None:
                term_sent = now
            if timeout is not None and now - started > timeout and not flags["timeout"]:
                flags["timeout"] = True
                term_sent = now
                _signal_group(process, signal.SIGTERM)
            if term_sent is not None and now - term_sent > 20:
                _signal_group(process, signal.SIGKILL)
            time.sleep(0.25)
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
    status = "interrupted" if flags["interrupted"] else "timeout" if flags["timeout"] else "completed"
    return status, process.returncode, time.monotonic() - started


def _signal_group(process, number) -> None:
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):
        pass


def _lint_or_block(ctx: TaskContext, ledger: Ledger, version: Version | None, rel: str, stage: str) -> dict:
    result = lint.lint_file(ctx.task_dir / rel, ctx.aspire_root, ctx.benchmark)
    if not result.ok:
        ledger.append("lint_block", version.name if version else None, {
            "program": rel, "sha256": result.sha256, "problems": list(result.problems),
            "rules": result.rules_source, "stage": stage})
        raise GateRefused(["the program breaks the sandbox contract (lint, rules: %s):" % result.rules_source,
                           *["  " + p for p in result.problems]])
    return {"path": rel, "sha256": result.sha256, "rules": result.rules_source}


def run_version(ctx: TaskContext, ledger: Ledger, version_name: str, program_rel: str | None = None,
                extra_args=(), timeout: float | None = None, dry_run: bool = False) -> int:
    """Pass both gates, then launch the official `cap-harness run-batch` and record what happened."""
    ledger.require_writable()
    skill_library.require_writable(ctx)
    # argparse accepts abbreviated long options and --name=value. Neither may
    # override the frozen launch contract through the harness passthrough.
    owned = ("--workers", "--seeds", "--program", "--output-root", "--log-dir", "--results-jsonl")
    for arg in extra_args:
        option = arg.split("=", 1)[0]
        if option.startswith("--") and len(option) > 2 and any(name.startswith(option) for name in owned):
            raise GateRefused("extra arguments cannot override frozen launch settings: " + option)
    for attempt in assemble(ledger.read()).values():
        for run in attempt["runs"]:
            problems = batch_contract.audit(ctx, run)
            if problems:
                raise GateRefused(problems)
    version = parse(version_name)
    profile = _profile(ctx)
    rel = UNSEEN_PROGRAM if version.is_unseen else task_relative(ctx.task_dir, program_rel or "")
    problem = program_problem(version, rel)
    if problem:
        raise GateRefused(problem)
    try:
        program = file_ref(ctx.task_dir, rel)
    except LedgerError as exc:
        if version.is_unseen and not (ctx.task_dir / rel).exists():
            raise GateRefused(f"{UNSEEN_PROGRAM} does not exist: copy the selected version to it unchanged") from None
        raise GateRefused(str(exc)) from None
    seeds = list(ctx.unseen_seeds if version.is_unseen else ctx.dev_seeds)
    where = layout(ctx.task_dir, version)
    argv = [str(ctx.aspire_root / profile["cap_harness"]), "run-batch",
            "--benchmark", ctx.benchmark, "--suite", ctx.suite, "--task-id", str(ctx.task_id),
            "--seeds", *seeds_argv(seeds), "--program", str(ctx.task_dir / rel),
            "--output-root", str(where["output_root"]), "--flat-run-dir", "--init-mode", profile["init_mode"],
            "--workers", str(min(ctx.seed_workers, len(seeds))), "--log-dir", str(where["log_dir"]),
            "--results-jsonl", str(where["results"]), *extra_args]

    program["lint"] = _lint_or_block(ctx, ledger, version, rel, "run")
    if dry_run:
        found = pre_gate(ctx, ledger.read(), version, program)
        if found:
            raise GateRefused(found)
        print(" ".join(argv))
        return 0

    data = {
        "phase": "unseen" if version.is_unseen else "sweep",
        "program": {"path": rel, "sha256": program["sha256"]}, "seeds": seeds, "seeds_arg": seeds_arg(seeds),
        "command": argv, "output_root": where["output_root"].relative_to(ctx.task_dir).as_posix(),
        "log_dir": where["log_dir"].relative_to(ctx.task_dir).as_posix(),
        "results_jsonl": where["results"].relative_to(ctx.task_dir).as_posix(),
        "lint_rules": program["lint"]["rules"], "selected_version": None,
        "worker_contract": {"configured": ctx.seed_workers, "effective": min(ctx.seed_workers, len(seeds)),
                            "receipt": "debug/worker-receipts/" + uuid.uuid4().hex + ".json"},
    }

    def guard(events):
        found = pre_gate(ctx, events, version, {"path": rel, "sha256": program["sha256"]})
        if found:
            raise GateRefused(found)
        if version.is_unseen:
            for a in assemble(events).values():
                if a["kind"] == "full" and a["started"] and _program_sha(a) == program["sha256"]:
                    data["selected_version"] = a["version"]

    ledger.append("run", version.name, data, guard=guard)
    where["output_root"].mkdir(parents=True, exist_ok=True)
    where["log_dir"].mkdir(parents=True, exist_ok=True)
    status, code, seconds = _execute(argv, _environment(ctx, profile), ctx.aspire_root, timeout)
    end = _finish(ctx, data, status, code, seconds)
    ledger.append("run_end", version.name, end)
    status, code = end["status"], end["exit_code"]
    outcome = end["outcome"]
    print(f"player: {version.name} {status} (exit {code}) in {end['seconds']}s: "
          f"{outcome['task_success']}/{outcome['seeds_expected']} seeds task_success, "
          f"{end['checkpoints']['lines']} CHECKPOINT line(s). Write the POST next.", file=sys.stderr)
    return 0 if status == "completed" and code == 0 else 1


def run_probe(ctx: TaskContext, ledger: Ledger, program_rel: str, question: str, seed: int | None,
              extra_args=(), timeout: float | None = None) -> int:
    """An observation-only run: not a version, unlimited, but it declares its question and is logged."""
    ledger.require_writable()
    skill_library.require_writable(ctx)
    profile = _profile(ctx)
    rel = task_relative(ctx.task_dir, program_rel)
    path = Path(rel)
    if path.parent.as_posix() != "code" or not path.name.startswith("probe_") or path.suffix != ".py":
        raise GateRefused("a probe program lives at code/probe_<slug>.py")
    if records.blank(question, 15):
        raise GateRefused("--question: say what this probe is meant to find out (a sentence)")
    seed = ctx.first_seed if seed is None else seed
    if seed not in ctx.dev_seeds:
        raise GateRefused(f"probes use development seeds only ({list(ctx.dev_seeds)}); {seed} is not one")
    try:
        program = file_ref(ctx.task_dir, rel)
    except LedgerError as exc:
        raise GateRefused(str(exc)) from None
    # Keep the probe as it was when it ran: the same path may be changed and run again, and the earlier record
    # still has to be able to show what it ran.
    snapshot = ctx.task_dir / "debug" / "explore" / "programs" / f"{program['sha256'][:12]}_{path.name}"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    if not snapshot.exists():
        shutil.copyfile(ctx.task_dir / rel, snapshot)
    # A probe costs seconds, not a version, so lint problems are reported and recorded but do not block it.
    result = lint.lint_file(ctx.task_dir / rel, ctx.aspire_root, ctx.benchmark)
    for problem in result.problems:
        print(f"player: lint warning ({rel}): {problem}", file=sys.stderr)
    ref = {"rules": result.rules_source}
    out = ctx.task_dir / "debug" / "explore"
    out.mkdir(parents=True, exist_ok=True)
    before = {p for p in (out / f"{seed:04d}").glob("*")} if (out / f"{seed:04d}").is_dir() else set()
    argv = [str(ctx.aspire_root / profile["cap_harness"]), "run",
            "--benchmark", ctx.benchmark, "--suite", ctx.suite, "--task-id", str(ctx.task_id),
            "--seed", str(seed), "--program", str(ctx.task_dir / rel), "--output-root", str(out),
            "--flat-run-dir", "--no-videos", "--init-mode", profile["init_mode"], *extra_args]
    status, code, seconds = _execute(argv, _environment(ctx, profile), ctx.aspire_root, timeout)
    after = {p for p in (out / f"{seed:04d}").glob("*")} if (out / f"{seed:04d}").is_dir() else set()
    ledger.append("probe", None, {
        "question": question.strip(), "program": program, "program_snapshot": snapshot.relative_to(ctx.task_dir).as_posix(),
        "seed": seed, "command": argv, "status": status,
        "exit_code": code, "seconds": round(seconds, 1), "lint_rules": ref["rules"],
        "lint_warnings": list(result.problems),
        "run_dirs": sorted(p.relative_to(ctx.task_dir).as_posix() for p in after - before)})
    return 0 if code == 0 else 1
