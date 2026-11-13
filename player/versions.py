"""Version names and closed vocabularies.

Every learning version follows ASPIRE's v00_initial.py, v01_<slug>.py scheme and
runs all development seeds. Eight versions in total, including v00; once one version
solves every development seed, at most ABLATION_LIMIT more may follow, all ablations.
Decimal names are accepted only when reading historical schema-1 records.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# The seven failure modes of the official worker template (Stage 1, Step 1), kebab-cased the way
# its CHANGELOG grouping line writes them ("grasp-retention", "ik").
FAILURE_MODES = (
    "program",
    "provider",
    "perception",
    "ik-planning",
    "execution",
    "grasp-retention",
    "task-predicate",
)
PRE_A_TARGETS = ("initial", "ablation") + FAILURE_MODES
ROOT_CAUSES = FAILURE_MODES + ("none",)
VERDICTS = ("hit", "miss", "inconclusive")

FULL_VERSION_LIMIT = 8  # v00 .. v07
ABLATION_LIMIT = 2  # versions allowed after the earliest version (any number) that solves every seed, within the eight
LEARNING_PROTOCOL = "full-development-v2"
UNSEEN = "unseen"
UNSEEN_PROGRAM = "fix_code.py"

_GATE = re.compile(r"^v00\.([1-9][0-9]{0,2})$")
_FULL = re.compile(r"^v([0-9]{2})$")


@dataclass(frozen=True)
class Version:
    name: str
    kind: str  # "full" | "unseen"; "gate" only in historical records
    number: int

    @property
    def is_gate(self) -> bool:
        return self.kind == "gate"

    @property
    def is_full(self) -> bool:
        return self.kind == "full"

    @property
    def is_unseen(self) -> bool:
        return self.kind == "unseen"


def parse(name: str, *, legacy: bool = False) -> Version:
    if name == UNSEEN:
        return Version(name, "unseen", 0)
    match = _GATE.match(name)
    if match and legacy:
        return Version(name, "gate", int(match.group(1)))
    match = _FULL.match(name)
    if match:
        number = int(match.group(1))
        if number >= FULL_VERSION_LIMIT:
            raise ValueError(
                f"{name}: the budget is {FULL_VERSION_LIMIT} versions in total (v00..v{FULL_VERSION_LIMIT - 1:02d})"
            )
        return Version(name, "full", number)
    raise ValueError(
        f"invalid version {name!r}: start with v00, then v01, ... v{FULL_VERSION_LIMIT - 1:02d}, "
        "or 'unseen'; first-seed decimal versions are historical read-only records"
    )


def layout(task_dir: Path, version: Version) -> dict[str, Path]:
    """Where a version's sweep, logs and results live (the official output roots)."""
    debug = Path(task_dir) / "debug"
    if version.is_unseen:
        out, log = debug / "holdout", debug / "logs" / "holdout"
    elif version.name == "v00":
        out, log = debug / "initial", debug / "logs" / "v00"
    else:
        out, log = debug / "attempts" / version.name, debug / "logs" / version.name
    return {"output_root": out, "log_dir": log, "results": out / "results.jsonl"}


def program_problem(version: Version, rel: str) -> str | None:
    """None if ``rel`` is an acceptable program path for this version."""
    path = Path(rel)
    if version.is_unseen:
        return None if rel == UNSEEN_PROGRAM else f"the unseen check runs {UNSEEN_PROGRAM}, not {rel}"
    if path.parent.as_posix() != "code" or path.suffix != ".py":
        return f"{rel}: a version's program lives at code/{version.name}_<slug>.py"
    if not path.name.startswith(version.name + "_"):
        return f"{rel}: the file name must start with {version.name}_ (versions are never edited in place)"
    return None
