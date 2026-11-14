"""Parse and validate the text a Player submits for PRE-A, PRE-B and POST.

A record is a markdown body with fixed `##` sections; the one section that holds a list (the
risks, the verdicts) carries a fenced ```json block. Validation checks that things exist, are
well formed and refer to real files. It does not judge whether the thinking is any good.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .journal import LedgerError, file_ref
from .versions import ROOT_CAUSES, VERDICTS

PRE_A_SECTIONS = ("What I know", "Approach", "Change from previous version")
PRE_B_SECTIONS = ("Code review", "Risks")
POST_SECTIONS = ("What the results show", "Verdicts", "Not predicted", "Root cause")
UNSEEN_POST_SECTIONS = ("What the results show", "Residual failure regime")
_LIST_SECTIONS = ("risks", "verdicts")

MAX_RISKS = 6
_ID = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
_LABEL = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_RISK_KEYS = {"id", "risk", "prediction", "checkpoint", "cost", "if_confirmed", "ticks", "fallback"}
_REQUIRED_KEYS = {"id", "risk", "prediction", "checkpoint", "cost", "if_confirmed"}


class RecordError(ValueError):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def sections(text: str) -> dict[str, str]:
    """Level-2 sections, keyed by lower-cased heading. Text before the first heading is ignored."""
    found: dict[str, list[str]] = {}
    current = None
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        match = None if fenced else re.match(r"^##\s+(?!#)(.+?)\s*$", line)
        if match:
            current = match.group(1).strip().lower()
            found.setdefault(current, [])
        elif current is not None:
            found[current].append(line)
    return {k: "\n".join(v).strip() for k, v in found.items()}


def blank(value, minimum: int = 10) -> bool:
    """True for missing, too-short or obviously unfilled template text."""
    if not isinstance(value, str):
        return True
    text = value.strip()
    if len(text) < minimum:
        return True
    if text.startswith("<") and text.endswith(">"):
        return True
    return bool(re.fullmatch(r"[\W_]*(todo|tbd|fill me in|\.\.\.)[\W_]*", text.lower()))


def _json_list(section: str, label: str, problems: list) -> list:
    match = re.search(r"```json\s*\n(.*?)\n\s*```", section, re.S)
    if not match:
        problems.append(f"section '{label}' needs a fenced ```json block holding a list")
        return []
    try:
        value = json.loads(match.group(1))
    except ValueError as exc:
        problems.append(f"section '{label}': the json block does not parse ({exc})")
        return []
    if not isinstance(value, list):
        problems.append(f"section '{label}': the json block must be a list")
        return []
    return value


def _check_sections(found: dict, required, problems: list, minimum: int = 3) -> None:
    for display in required:
        key = display.lower()
        if key not in found:
            problems.append(f"missing section '## {display}'")
        elif key not in _LIST_SECTIONS and blank(found[key], minimum):
            problems.append(f"section '## {display}' is empty")


def parse_pre_a(text: str) -> dict:
    problems: list[str] = []
    _check_sections(sections(text), PRE_A_SECTIONS, problems)
    if problems:
        raise RecordError(problems)
    return {"text": text.strip()}


def parse_pre_b(text: str, program_source: str) -> dict:
    problems: list[str] = []
    found = sections(text)
    _check_sections(found, PRE_B_SECTIONS, problems)
    before = len(problems)
    risks = _json_list(found.get("risks", ""), "Risks", problems) if "risks" in found else []
    seen: set = set()
    if "risks" in found and len(problems) == before and not 1 <= len(risks) <= MAX_RISKS:
        problems.append(f"list 1 to {MAX_RISKS} risks, the most consequential ones (got {len(risks)})")
    for position, risk in enumerate(risks, 1):
        where = f"risk #{position}"
        if not isinstance(risk, dict):
            problems.append(f"{where}: must be an object")
            continue
        missing, extra = _REQUIRED_KEYS - risk.keys(), set(risk) - _RISK_KEYS
        if missing:
            problems.append(f"{where}: missing {sorted(missing)}")
        if extra:
            problems.append(f"{where}: unknown keys {sorted(extra)}")
        if missing:
            continue
        rid = risk["id"]
        if not isinstance(rid, str) or not _ID.match(rid):
            problems.append(f"{where}: id must match {_ID.pattern}")
        elif rid in seen:
            problems.append(f"{where}: duplicate id {rid}")
        seen.add(rid)
        for key in ("risk", "prediction", "if_confirmed"):
            if blank(risk[key]):
                problems.append(f"{where} ({rid}): '{key}' must be a real sentence")
        label = risk["checkpoint"]
        if label is not None:
            if not isinstance(label, str) or not _LABEL.match(label):
                slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", label).strip("_")[:40] if isinstance(label, str) else ""
                example = f", for example '{slug}'" if slug else ""
                problems.append(f"{where} ({rid}): checkpoint must be null or one label of letters, digits, '_', '.' or '-' "
                                f"(no spaces, at most 40 characters){example}; the program prints "
                                f"'CHECKPOINT <that label> ...' with the same label")
            elif "CHECKPOINT" not in program_source or label not in program_source:
                problems.append(f"{where} ({rid}): checkpoint '{label}' does not appear in the program "
                                f"(print a line 'CHECKPOINT {label} ...')")
        if risk["cost"] not in ("free", "motion"):
            problems.append(f"{where} ({rid}): cost must be 'free' (queries only, no ticks) or 'motion'")
        elif risk["cost"] == "motion":
            ticks = risk.get("ticks")
            if not isinstance(ticks, int) or isinstance(ticks, bool) or ticks < 1:
                problems.append(f"{where} ({rid}): a motion check needs ticks, an integer estimate >= 1")
            if blank(risk.get("fallback")):
                problems.append(f"{where} ({rid}): a motion check needs a fallback for when ticks run short")
    if problems:
        raise RecordError(problems)
    normalised = [{**r, "ticks": r.get("ticks"), "fallback": r.get("fallback")} for r in risks]
    return {"risks": normalised, "text": text.strip()}


def parse_post(text: str, risk_ids, task_dir: Path, outcome: dict, root_cause: str, unseen: bool) -> dict:
    problems: list[str] = []
    found = sections(text)
    if root_cause not in ROOT_CAUSES:
        problems.append(f"root cause must be one of {list(ROOT_CAUSES)}")
    elif outcome["all_success"] and root_cause != "none":
        problems.append("every seed passed, so the root cause is 'none'")
    elif not outcome["all_success"] and root_cause == "none":
        problems.append("not every seed passed: name the dominant failure mode (not 'none')")
    if unseen:
        _check_sections(found, UNSEEN_POST_SECTIONS, problems)
        if problems:
            raise RecordError(problems)
        return {"root_cause": root_cause, "verdicts": [], "text": text.strip()}
    _check_sections(found, POST_SECTIONS, problems)
    entries = _json_list(found.get("verdicts", ""), "Verdicts", problems) if "verdicts" in found else []
    verdicts, seen = [], set()
    for position, entry in enumerate(entries, 1):
        where = f"verdict #{position}"
        if not isinstance(entry, dict) or not {"id", "verdict"} <= entry.keys():
            problems.append(f"{where}: needs 'id' and 'verdict'")
            continue
        unknown = set(entry) - {"id", "verdict", "evidence", "note"}
        if unknown:
            problems.append(f"{where}: unknown keys {sorted(unknown)}")
        rid = entry["id"]
        if rid in seen:
            problems.append(f"{where}: duplicate id {rid}")
        seen.add(rid)
        if entry["verdict"] not in VERDICTS:
            problems.append(f"{where} ({rid}): verdict must be one of {list(VERDICTS)}")
        refs = []
        evidence = entry.get("evidence", [])
        if not isinstance(evidence, list):
            problems.append(f"{where} ({rid}): evidence must be a list of task-relative file paths")
            evidence = []
        for item in evidence:
            try:
                refs.append(file_ref(task_dir, item))
            except LedgerError as exc:
                problems.append(f"{where} ({rid}): {exc}")
        if entry["verdict"] in ("hit", "miss") and not evidence:
            problems.append(f"{where} ({rid}): a {entry['verdict']} needs at least one evidence file")
        if entry["verdict"] == "inconclusive" and blank(entry.get("note")):
            problems.append(f"{where} ({rid}): an inconclusive verdict needs a note saying what was missing")
        verdicts.append({"id": rid, "verdict": entry["verdict"], "evidence": refs, "note": entry.get("note", "")})
    expected = set(risk_ids)
    if seen != expected:
        if expected - seen:
            problems.append(f"no verdict for prediction(s) {sorted(expected - seen)}")
        if seen - expected:
            problems.append(f"verdict(s) for unknown prediction(s) {sorted(seen - expected)}")
    if problems:
        raise RecordError(problems)
    return {"root_cause": root_cause, "verdicts": verdicts, "text": text.strip()}
