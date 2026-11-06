"""Frozen worker configuration and immutable receipts from the real batch runner."""
from __future__ import annotations

import json
from pathlib import Path

from .journal import file_ref, sha256_file


def validate(batch: dict, run: dict) -> list[str]:
    expected = run["worker_contract"]
    problems = []
    if batch.get("workers") != expected["effective"]:
        problems.append("batch workers differ from the frozen worker configuration")
    if batch.get("seeds") != len(run["seeds"]):
        problems.append("batch seed count differs from the assigned seeds")
    rows = batch.get("results", [])
    if not isinstance(rows, list) or sorted(r.get("seed", -1) for r in rows) != sorted(run["seeds"]):
        problems.append("batch results do not contain exactly the assigned seeds")
    if batch.get("missing"):
        problems.append("batch reports missing seeds")
    return problems


def capture(task: Path, run: dict) -> dict:
    """Snapshot once per launch, including retries that reuse an output directory."""
    receipt = task / run["worker_contract"]["receipt"]
    try:
        if not receipt.exists():
            raw = (task / run["output_root"] / "batch.json").read_bytes()
            receipt.parent.mkdir(parents=True, exist_ok=True)
            with receipt.open("xb") as handle:
                handle.write(raw)
        batch = json.loads(receipt.read_bytes())
        return {"receipt": file_ref(task, receipt), "problems": validate(batch, run)}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {"receipt": None, "problems": ["unreadable batch worker receipt: " + str(exc)]}


def audit(ctx, run: dict) -> list[str]:
    # Historical runs did not record this contract. Do not reinterpret them.
    contract = run.get("worker_contract")
    if contract is None:
        return []
    problems = []
    if (contract["configured"] != ctx.seed_workers or
            contract["effective"] != min(ctx.seed_workers, len(run["seeds"]))):
        problems.append("campaign worker configuration changed after launch")
    end = run.get("end")
    if not end or not end["outcome"]["seeds_total"]:
        return problems
    report = end.get("batch_validation", {})
    problems.extend(report.get("problems", []))
    ref = report.get("receipt")
    if not ref:
        return problems + ["missing batch worker receipt"]
    try:
        path = ctx.task_dir / ref["path"]
        if ref["path"] != contract["receipt"] or sha256_file(path) != ref["sha256"]:
            problems.append("batch worker receipt changed")
        else:
            problems.extend(validate(json.loads(path.read_bytes()), run))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        problems.append("unreadable batch worker receipt: " + str(exc))
    return problems
