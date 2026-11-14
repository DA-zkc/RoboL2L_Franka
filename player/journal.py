"""The Player's record of a task: one append-only ledger, two views generated from it.

    player_events.jsonl   the ledger; hash-chained, so a record cannot be rewritten or
                          inserted retroactively without the chain breaking
    learning_journal.md   the view people read, in time order
    attempts.jsonl        the view AC / Coach read: one JSON object per attempt (version)

Only the ledger is ever appended to; both views are re-rendered from it after each append, and
`player check` verifies they still match. Records are public analysis, not hidden reasoning.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import SCHEMA_VERSION
from .versions import parse

LEDGER = "player_events.jsonl"
JOURNAL = "learning_journal.md"
ATTEMPTS = "attempts.jsonl"

KINDS = ("pre_a", "pre_b", "run", "run_end", "post", "lint_block", "probe")


class LedgerError(ValueError):
    pass


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_refs(value):
    """Every ``(path, sha256)`` evidence reference nested anywhere in a record's data."""
    if isinstance(value, dict):
        if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
            yield value["path"], value["sha256"]
        for item in value.values():
            yield from iter_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_refs(item)


def latest_refs(events) -> dict[str, str]:
    """``{path: sha256}`` as of each path's most recent citation.

    A path may be cited again with new contents (a PRE-B revised after an edit, a probe changed and run again);
    only the latest citation describes the file as it should be now. Earlier ones are superseded history.
    """
    latest: dict[str, str] = {}
    for event in events:
        for path, sha in iter_refs(event.get("data", {})):
            latest[path] = sha
    return latest


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def task_relative(task_dir: Path, value) -> str:
    """A task-relative POSIX path for ``value`` (relative, or absolute inside the task dir)."""
    raw = Path(value)
    if raw.is_absolute():
        try:
            raw = raw.resolve().relative_to(Path(task_dir).resolve())
        except ValueError:
            raise LedgerError(f"{value}: must be inside the task directory") from None
    if ".." in raw.parts or not raw.parts:
        raise LedgerError(f"{value}: use a path inside the task directory")
    return raw.as_posix()


def file_ref(task_dir: Path, value) -> dict:
    """{'path', 'sha256'} for a real, non-symlink file inside the task directory."""
    rel = task_relative(task_dir, value)
    current = Path(task_dir).resolve()
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            raise LedgerError(f"{rel}: symlinks are not accepted as evidence")
    if not current.is_file():
        raise LedgerError(f"{rel}: no such file (cite a file, not a directory)")
    return {"path": rel, "sha256": sha256_file(current)}


class Ledger:
    def __init__(self, task_dir, meta: dict):
        self.task_dir = Path(task_dir).resolve()
        self.meta = dict(meta)

    @property
    def path(self) -> Path:
        return self.task_dir / LEDGER

    @contextmanager
    def _lock(self):
        if not self.task_dir.is_dir():
            raise LedgerError(f"task directory does not exist: {self.task_dir}")
        with (self.task_dir / ".player.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def read(self) -> list[dict]:
        if self.path.is_symlink():
            raise LedgerError("the ledger must not be a symlink")
        if not self.path.exists():
            return []
        events, previous = [], ""
        for number, line in enumerate(self.path.read_text().splitlines()):
            try:
                event = json.loads(line)
            except ValueError as exc:
                raise LedgerError(f"ledger line {number + 1} is not JSON: {exc}") from None
            schema = event.get("schema_version") if isinstance(event, dict) else None
            if type(schema) is not int or schema not in (1, SCHEMA_VERSION):
                raise LedgerError(f"unsupported ledger schema at record {number}: {schema!r}")
            if events and schema != events[0]["schema_version"]:
                raise LedgerError("mixed ledger schemas are not supported; preserve the original run")
            body = {k: v for k, v in event.items() if k != "hash"}
            if event.get("index") != number or event.get("previous") != previous:
                raise LedgerError(f"ledger chain broken at record {number}")
            if event.get("hash") != digest(canonical(body)):
                raise LedgerError(f"ledger record {number} was modified")
            previous = event["hash"]
            events.append(event)
        return events

    def require_writable(self, events=None) -> None:
        """Historical records can be inspected, never resumed by the new protocol."""
        if (self.path.parent / ".archive-retention.json").exists():
            raise LedgerError("terminal compact archives are read-only; replay in a new workspace")
        events = self.read() if events is None else events
        if events and events[0]["schema_version"] != SCHEMA_VERSION:
            raise LedgerError(
                "schema-1 Player runs are read-only; start a new run for the full-development "
                "protocol or use the original frozen code to work with this historical run"
            )

    def append(self, kind: str, version: str | None, data: dict, guard=None) -> dict:
        """Append one record. ``guard(events)`` runs under the same lock and may raise to refuse."""
        if kind not in KINDS:
            raise LedgerError(f"unknown record kind {kind!r}")
        self.require_writable()
        with self._lock():
            events = self.read()
            self.require_writable(events)
            if version is not None:
                parse(version)
            if guard is not None:
                guard(events)
            event = {
                "schema_version": SCHEMA_VERSION,
                "index": len(events),
                "previous": events[-1]["hash"] if events else "",
                "time": now(),
                "kind": kind,
                "version": version,
                "data": data,
            }
            event["hash"] = digest(canonical(event))
            with self.path.open("ab") as handle:
                handle.write(canonical(event) + b"\n")
                handle.flush()
                os.fsync(handle.fileno())
            events.append(event)
            self.write_views(events)
            return event

    def write_views(self, events: list[dict]) -> None:
        self.require_writable(events)
        self._atomic(JOURNAL, render_journal(events, self.meta))
        self._atomic(ATTEMPTS, render_attempts(events, self.meta))

    def _atomic(self, name: str, text: str) -> None:
        fd, temp = tempfile.mkstemp(prefix=f".{name}.", dir=self.task_dir)
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.task_dir / name)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def view_problems(self, events: list[dict]) -> list[str]:
        problems = []
        for name, text in ((JOURNAL, render_journal(events, self.meta)),
                           (ATTEMPTS, render_attempts(events, self.meta))):
            path = self.task_dir / name
            if not path.is_file():
                problems.append(f"{name} is missing; it is generated from {LEDGER}")
            elif path.read_text() != text:
                problems.append(f"{name} was edited by hand or is stale; it is generated from {LEDGER}")
        return problems


# ---------------------------------------------------------------- assembling attempts

def assemble(events: list[dict]) -> "OrderedDict[str, dict]":
    """One dict per version, in order of first appearance, built from the ledger."""
    attempts: "OrderedDict[str, dict]" = OrderedDict()
    for event in events:
        name = event["version"]
        if name is None:
            continue
        a = attempts.setdefault(name, {
            "schema_version": event["schema_version"],
            "version": name, "kind": parse(name, legacy=event["schema_version"] == 1).kind,
            "pre_a": None, "pre_a_revisions": 0,
            "pre_b": None, "pre_b_revisions": 0, "runs": [], "post": None, "lint_blocks": [],
        })
        data, kind = event["data"], event["kind"]
        if kind == "pre_a":
            a["pre_a"], a["pre_a_revisions"] = {**data, "index": event["index"], "time": event["time"]}, a["pre_a_revisions"] + 1
        elif kind == "pre_b":
            a["pre_b"], a["pre_b_revisions"] = {**data, "index": event["index"], "time": event["time"]}, a["pre_b_revisions"] + 1
        elif kind == "lint_block":
            a["lint_blocks"].append({**data, "index": event["index"], "time": event["time"]})
        elif kind == "run":
            a["runs"].append({**data, "index": event["index"], "time": event["time"], "end": None})
        elif kind == "run_end":
            for run in reversed(a["runs"]):
                if run["end"] is None:
                    run["end"] = {**data, "index": event["index"], "time": event["time"]}
                    break
        elif kind == "post":
            a["post"] = {**data, "index": event["index"], "time": event["time"]}
    for a in attempts.values():
        a["void"] = bool(a["runs"]) and a["post"] is None and all(
            r["end"] is not None and r["end"]["outcome"]["seeds_total"] == 0 for r in a["runs"])
        a["started"] = (bool(a["runs"]) and not a["void"]) or a["post"] is not None
        a["status"] = _status(a)
    return attempts


def _status(a: dict) -> str:
    if a["post"]:
        return "closed"
    if a["runs"]:
        if a["void"]:
            return "void-run"
        return "awaiting-post" if a["runs"][-1]["end"] else "running-or-interrupted"
    if a["pre_b"]:
        return "ready"
    if a["pre_a"]:
        return "planned"
    return "blocked-by-lint"


def probes(events: list[dict]) -> list[dict]:
    return [{**e["data"], "index": e["index"], "time": e["time"]} for e in events if e["kind"] == "probe"]


# ---------------------------------------------------------------- views

def _cell(value) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def _demote(text: str, by: int = 3) -> str:
    out, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        match = re.match(r"^(#{1,6})\s", line)
        out.append(("#" * by + line) if match and not fenced and len(match.group(1)) + by <= 6 else line)
    return "\n".join(out)


def _outcome_line(outcome: dict) -> str:
    reasons = ", ".join(f"{k} x{v}" for k, v in sorted(outcome.get("termination_reasons", {}).items()))
    line = (f"{outcome['task_success']}/{outcome['seeds_expected']} seeds task_success, "
            f"{outcome['program_ok']}/{outcome['seeds_expected']} program_ok")
    if outcome.get("missing_seeds"):
        line += f", no result for seeds {outcome['missing_seeds']}"
    return line + (f" · {reasons}" if reasons else "")


def render_journal(events: list[dict], meta: dict) -> str:
    title = f"{meta.get('benchmark', '?')}/{meta.get('suite', '?')}/task_{meta.get('task_id', '?')}"
    out = [f"# Learning journal: {title}\n",
           f"Generated from `{LEDGER}` in time order; do not edit. Public analysis, not hidden reasoning. "
           "PRE-A = approach, PRE-B = risk review of the finished code, POST = results against the predictions.\n"]
    for e in events:
        d, kind = e["data"], e["kind"]
        v = e["version"] or "-"
        head = f"\n## {e['index']:04d} · {v} · {{}} · {e['time']}\n"
        if kind == "pre_a":
            out.append(head.format("PRE-A approach"))
            based = ", ".join(f"`{r['path']}`" for r in d["based_on"])
            out.append(f"Targets: `{d['targets']}` · relation to previous version: `{d['relation']}` · based on: {based}\n")
            out.append(_demote(d["text"]) + "\n")
        elif kind == "pre_b":
            out.append(head.format("PRE-B risk review"))
            out.append(f"Program: `{d['program']['path']}` · sha256 `{d['program']['sha256']}` · lint: {d['lint_rules']}\n")
            out.append(_demote(d["text"]) + "\n")
            out.append("| id | risk | prediction | checkpoint | cost | if confirmed |\n|---|---|---|---|---|---|")
            for r in d["risks"]:
                cost = r["cost"] + (f" ({r['ticks']} ticks; fallback: {r['fallback']})" if r["cost"] == "motion" else "")
                out.append(f"| {_cell(r['id'])} | {_cell(r['risk'])} | {_cell(r['prediction'])} | "
                           f"{_cell(r['checkpoint'] or 'none')} | {_cell(cost)} | {_cell(r['if_confirmed'])} |")
            out.append("")
        elif kind == "run":
            out.append(head.format("run started"))
            out.append(f"Phase `{d['phase']}` · seeds `{d['seeds_arg']}` · output `{d['output_root']}` · "
                       f"program sha256 `{d['program']['sha256']}`\n\n`{' '.join(d['command'])}`\n")
        elif kind == "run_end":
            out.append(head.format("run finished"))
            out.append(f"Status `{d['status']}` (exit {d['exit_code']}) after {d['seconds']}s · {_outcome_line(d['outcome'])}\n")
            if d["checkpoints"]["lines"]:
                out.append(f"{d['checkpoints']['lines']} CHECKPOINT line(s) captured in `attempts.jsonl`.\n")
        elif kind == "post":
            out.append(head.format("POST results vs predictions"))
            out.append(f"Root cause: `{d['root_cause']}`\n")
            if d.get("verdicts"):
                out.append("| id | verdict | evidence | note |\n|---|---|---|---|")
                for x in d["verdicts"]:
                    ev = ", ".join(f"`{r['path']}`" for r in x["evidence"])
                    out.append(f"| {_cell(x['id'])} | {x['verdict']} | {ev} | {_cell(x.get('note'))} |")
                out.append("")
            out.append(_demote(d["text"]) + "\n")
        elif kind == "lint_block":
            out.append(head.format("launch blocked by lint"))
            out.append("\n".join(f"- {p}" for p in d["problems"]) + f"\n\n`{d['program']}` (rules: {d['rules']})\n")
        elif kind == "probe":
            out.append(head.format("probe"))
            out.append(f"Question: {d['question']}\n\nProgram `{d['program']['path']}` · seed {d['seed']} · "
                       f"exit {d['exit_code']} · {d['seconds']}s · runs: {', '.join(d['run_dirs']) or 'none found'}\n")
            if d.get("lint_warnings"):
                out.append("Lint warnings (not blocking for a probe):\n" + "\n".join(f"- {w}" for w in d["lint_warnings"]) + "\n")
    return "\n".join(out) + "\n"


def attempt_record(a: dict, meta: dict) -> dict:
    run = a["runs"][-1] if a["runs"] else None
    end = run["end"] if run else None
    pre_a, pre_b, post = a["pre_a"], a["pre_b"], a["post"]
    return {
        "schema_version": a["schema_version"],
        "task": meta,
        "version": a["version"],
        "kind": a["kind"],
        "status": a["status"],
        "approach": None if not pre_a else {
            "targets": pre_a["targets"], "relation": pre_a["relation"],
            "based_on": pre_a["based_on"], "text": pre_a["text"], "revisions": a["pre_a_revisions"]},
        "risk_review": None if not pre_b else {
            "program": pre_b["program"], "risks": pre_b["risks"], "text": pre_b["text"],
            "lint_rules": pre_b["lint_rules"], "revisions": a["pre_b_revisions"]},
        "run": None if not run else {
            "phase": run["phase"], "seeds": run["seeds"], "command": run["command"],
            "output_root": run["output_root"], "program": run["program"], "started": run["time"],
            "finished": end["time"] if end else None, "status": end["status"] if end else None,
            "exit_code": end["exit_code"] if end else None, "launches": len(a["runs"]),
            "selected_version": run.get("selected_version")},
        "outcome": end["outcome"] if end else None,
        "checkpoints": end["checkpoints"]["by_seed"] if end else {},
        "post": None if not post else {
            "root_cause": post["root_cause"], "verdicts": post.get("verdicts", []),
            "text": post["text"], "time": post["time"]},
        "lint_blocks": len(a["lint_blocks"]),
    }


def render_attempts(events: list[dict], meta: dict) -> str:
    lines = [json.dumps(attempt_record(a, meta), ensure_ascii=False, sort_keys=True)
             for a in assemble(events).values()]
    return "\n".join(lines) + ("\n" if lines else "")
