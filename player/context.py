"""The task a Player works on: the same facts the official dispatch step fills into the worker prompt."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
# Defaults the official campaign.py uses when a run root has no campaign.json.
_DEV = tuple(range(51, 66))
_UNSEEN = tuple(range(66, 81))


class ContextError(ValueError):
    pass


@dataclass(frozen=True)
class TaskContext:
    aspire_root: Path
    run_root: Path
    benchmark: str
    suite: str
    task_id: int
    gpu: str
    dev_seeds: tuple[int, ...]
    unseen_seeds: tuple[int, ...]
    heldout_count: int
    task_dir: Path
    seed_workers: int = 4

    @property
    def meta(self) -> dict:
        return {"benchmark": self.benchmark, "suite": self.suite, "task_id": self.task_id}

    @property
    def first_seed(self) -> int:
        return self.dev_seeds[0]


def read_campaign(run_root: Path) -> dict:
    settings = {"heldout_count": 50, "dev_seeds": list(_DEV), "unseen_seeds": list(_UNSEEN),
                "prior_skill_library": None, "seed_workers": 4}
    path = Path(run_root) / "campaign.json"
    if path.is_file():
        try:
            settings.update(json.loads(path.read_text()))
        except (OSError, ValueError) as exc:
            raise ContextError(f"unreadable {path}: {exc}") from exc
    prior = settings["prior_skill_library"]
    if type(settings["seed_workers"]) is not int or settings["seed_workers"] < 1:
        raise ContextError("seed_workers must be a positive integer")
    if prior is not None and (not isinstance(prior, str) or not prior.strip() or not Path(prior).is_absolute()):
        raise ContextError("prior_skill_library must be null or an explicit absolute directory path")
    return settings


def build(
    *,
    aspire_root,
    run_root,
    benchmark: str,
    suite: str,
    task_id: int,
    gpu: str = "",
    task_dir=None,
) -> TaskContext:
    for label, value in (("benchmark", benchmark), ("suite", suite)):
        if not isinstance(value, str) or not _NAME.match(value):
            raise ContextError(f"invalid {label}: {value!r}")
    if not isinstance(task_id, int) or task_id < 0:
        raise ContextError(f"invalid task id: {task_id!r}")
    run_root = Path(run_root).expanduser().resolve()
    campaign = read_campaign(run_root)
    dev = tuple(int(s) for s in campaign["dev_seeds"])
    unseen = tuple(int(s) for s in campaign["unseen_seeds"])
    if not dev or not unseen or set(dev) & set(unseen):
        raise ContextError("campaign.json must hold disjoint, non-empty dev_seeds and unseen_seeds")
    directory = Path(task_dir).resolve() if task_dir else run_root / benchmark / suite / f"task_{task_id}"
    return TaskContext(
        aspire_root=Path(aspire_root).expanduser().resolve(),
        run_root=run_root,
        benchmark=benchmark,
        suite=suite,
        task_id=task_id,
        gpu=str(gpu),
        dev_seeds=dev,
        unseen_seeds=unseen,
        heldout_count=int(campaign["heldout_count"]),
        task_dir=directory,
        seed_workers=campaign["seed_workers"],
    )


def seeds_arg(seeds) -> str:
    """Historical ledger/display format; comma lists are not harness argv tokens."""
    ordered = sorted(seeds)
    if len(ordered) > 1 and ordered == list(range(ordered[0], ordered[-1] + 1)):
        return f"{ordered[0]}-{ordered[-1]}"
    return ",".join(str(s) for s in ordered)


def seeds_argv(seeds) -> list[str]:
    """Tokens for cap-harness --seeds (nargs='+'): integers or inclusive ranges."""
    ordered = sorted(seeds)
    tokens = []
    if not ordered:
        return tokens
    start = end = ordered[0]
    for seed in ordered[1:]:
        if seed == end + 1:
            end = seed
        else:
            tokens.append(str(start) if start == end else f"{start}-{end}")
            start = end = seed
    tokens.append(str(start) if start == end else f"{start}-{end}")
    return tokens
