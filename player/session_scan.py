"""After-the-fact scan of a worker's session log for reads of privileged or forbidden sources.

The robot program cannot reach simulator internals (the sandbox and the public API see to that),
but the agent that writes the program runs a shell and could read scene files, simulator
internals or harness source. The worker prompt forbids that. This scan checks the record: it
reads the tool calls (shell commands) in the session log and reports those that touch such
sources.

What it can and cannot show: a clean scan means no matching command was found; it is not a
guarantee, because a command can be written in a form the patterns miss, and only commands are
read, not what the agent saw or thought. A match on a path is a problem; a bare mention of a
simulator-internal name is only a warning, because audit scripts list such names as forbidden.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# Paths the worker prompt forbids reading. A command that names one is a problem.
PATH_RULES = (
    ("scene-asset", re.compile(r"\.bddl\b|bddl_files|\.xml\b|\.urdf\b|init_files|libero/libero/|site-packages/libero", re.I)),
    ("harness-source", re.compile(r"src/cap_harness")),
    ("upstream-skills-docs", re.compile(r"\.claude/skills/iterative-debugging/skills|docs/api-reference|(?<![\w/])examples/")),
)
# Simulator-internal names. Listing them in an audit script is normal, so these only warn.
TOKEN_RULES = (
    ("sim-internal", re.compile(
        r"_eval_predicate|obj_body_id|parsed_problem|sim\.(data|model|forward)|env\.handle|native_env"
        r"|\bqpos\b|\bqvel\b|mujoco(?!_(gl|egl))", re.I)),
)
TOOL_CALL_TYPES = ("function_call", "custom_tool_call", "local_shell_call")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    category: str
    token: str
    snippet: str
    severity: str  # "problem" | "warning"


@dataclass
class ScanResult:
    files: int = 0
    tool_calls: int = 0
    findings: list[Finding] = field(default_factory=list)

    @property
    def problems(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "problem"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]


def _command_text(entry) -> str | None:
    payload = entry.get("payload") if isinstance(entry, dict) else None
    if not isinstance(payload, dict) or payload.get("type") not in TOOL_CALL_TYPES:
        return None
    if payload["type"] == "local_shell_call":
        action = payload.get("action") or {}
        command = action.get("command") if isinstance(action, dict) else action
        return " ".join(map(str, command)) if isinstance(command, list) else str(command or "")
    raw = payload.get("arguments") or payload.get("input") or ""
    return raw if isinstance(raw, str) else json.dumps(raw)


def _snippet(text: str, match: re.Match) -> str:
    start = max(0, match.start() - 70)
    return re.sub(r"\s+", " ", text[start:match.end() + 90]).strip()


def scan_text(text: str):
    """(category, token, snippet, severity) for each rule that matches a command's text."""
    for category, pattern in PATH_RULES:
        match = pattern.search(text)
        if match:
            yield category, match.group(0), _snippet(text, match), "problem"
    for category, pattern in TOKEN_RULES:
        match = pattern.search(text)
        if match:
            yield category, match.group(0), _snippet(text, match), "warning"


def scan_sessions(session_dir) -> ScanResult:
    root = Path(session_dir)
    result = ScanResult()
    for path in sorted(root.rglob("*.jsonl")) if root.is_dir() else []:
        result.files += 1
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            text = _command_text(entry)
            if text is None:
                continue
            result.tool_calls += 1
            for category, token, snippet, severity in scan_text(text):
                result.findings.append(Finding(path.name, number, category, token, snippet, severity))
    return result


def audit_messages(session_dir) -> tuple[list[str], list[str]]:
    """(problems, notes). Problems fail a check; notes (name mentions, coverage) are for the reader."""
    root = Path(session_dir)
    if not root.is_dir():
        return [f"session scan: {root} is not a directory"], []
    result = scan_sessions(root)
    if result.tool_calls == 0:
        return [f"session scan: no tool calls found under {root} ({result.files} .jsonl file(s)); "
                "the log format was not recognised, so nothing could be verified"], []
    def show(f: Finding) -> str:
        return f"session scan [{f.category}] {f.file}:{f.line}: {f.snippet}"
    problems = [show(f) for f in result.problems]
    notes = [show(f) for f in result.warnings]
    notes.append(f"session scan covered {result.tool_calls} tool call(s) in {result.files} file(s): "
                    f"{len(result.problems)} problem(s), {len(result.warnings)} mention(s); "
                    "shell commands only, a clean scan is not a guarantee")
    return problems, notes
