"""Version names and closed vocabularies.

Version names extend ASPIRE's own scheme (v00_initial.py, v01_<slug>.py, ...; eight in total,
v00 included). While the first development seed is unsolved, iterations are v00.1, v00.2, ...
The first of them that passes that seed is copied unchanged to v00 and run on every
development seed. After that: v01 ... v07, no decimals.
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
PRE_A_TARGETS = ("initial",) + FAILURE_MODES
ROOT_CAUSES = FAILURE_MODES + ("none",)
VERDICTS = ("hit", "miss", "inconclusive")

FULL_VERSION_LIMIT = 8  # v00 .. v07
UNSEEN = "unseen"
UNSEEN_PROGRAM = "fix_code.py"

_GATE = re.compile(r"^v00\.([1-9][0-9]{0,2})$")
_FULL = re.compile(r"^v([0-9]{2})$")


@dataclass(frozen=True)
class Version:
    name: str
    kind: str  # "gate" | "full" | "unseen"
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


def parse(name: str) -> Version:
    if name == UNSEEN:
        return Version(name, "unseen", 0)
    match = _GATE.match(name)
    if match:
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
        f"invalid version {name!r}: use v00.1, v00.2, ... while the first seed is unsolved, "
        f"then v00, v01, ... v{FULL_VERSION_LIMIT - 1:02d}, or 'unseen'"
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
