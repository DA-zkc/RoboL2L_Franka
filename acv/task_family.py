"""One T = 15 seeded layouts of one task, never 15 different task types."""
import hashlib
import math
import re
from pathlib import Path

from .tg1 import fingerprint

FAMILY_CONTRACT = {
    "seed_count": 15, "fixed": ["task_type", "goal", "objects", "assets", "target_identity"],
    "variable": ["object_position", "object_orientation"],
    "max_translation_m": 0.05, "max_rotation_deg": 15,
    "iteration": "A2A: one baseline; frozen family and seeds for every round of the configured AC protocol",
}


def identity(value):
    return fingerprint({k: v for k, v in value.items() if k != "registration_evidence"})


def _pose(value):
    if not isinstance(value, dict) or set(value) != {"position_m", "rpy_deg"}:
        raise ValueError("pose requires position_m and rpy_deg")
    for vector in value.values():
        if not isinstance(vector, list) or len(vector) != 3 or any(
                type(x) not in (int, float) or not math.isfinite(x) for x in vector):
            raise ValueError("pose requires finite xyz/rpy triples")


def validate(value, task=None, seeds=None, require_registration=True):
    if not isinstance(value, dict) or value.get("schema_version") != "task_family_v1":
        raise ValueError("explicit task_family_v1 required")
    for key in ("id", "source_task_id", "task_type", "goal"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError("task family requires " + key)
    t = value.get("task", {})
    if set(t) != {"benchmark", "suite", "task_id"} or any(
            not isinstance(t.get(k), str) or not re.fullmatch(r"[A-Za-z0-9_-]+", t[k])
            for k in ("benchmark", "suite")) or type(t.get("task_id")) is not int or t["task_id"] < 0:
        raise ValueError("invalid registered Player task identity")
    if task is not None and t != task:
        raise ValueError("family/Player task mismatch")
    objects = value.get("objects")
    if not isinstance(objects, dict) or not objects or any(
            not isinstance(k, str) or not k or not isinstance(v, str) or not v for k, v in objects.items()):
        raise ValueError("objects must map fixed instance IDs to asset/type identities")
    base = value.get("base_poses", {})
    if set(base) != set(objects):
        raise ValueError("all fixed objects require base poses")
    for pose in base.values():
        _pose(pose)
    limits = value.get("variation_limits", {})
    for key in ("max_translation_m", "max_rotation_deg"):
        n = limits.get(key)
        if type(n) not in (int, float) or not math.isfinite(n) or not 0 < n <= FAMILY_CONTRACT[key]:
            raise ValueError("small-pose variation bound exceeded: " + key)
    rows = value.get("seed_variants", [])
    if not isinstance(rows, list) or len(rows) != 15:
        raise ValueError("a task family must contain exactly 15 seeds")
    numbers = [r.get("seed") for r in rows]
    if any(type(s) is not int or s < 0 for s in numbers) or len(set(numbers)) != 15:
        raise ValueError("15 distinct nonnegative integer seeds required")
    if seeds is not None and list(seeds) != numbers:
        raise ValueError("Player development seeds must match the frozen family in order")
    for row in rows:
        if any(row.get(k) != value[k] for k in ("task_type", "goal", "objects")):
            raise ValueError("seeds cannot change task type, goal, object identity or assets")
        poses = row.get("poses", {})
        if set(poses) != set(base):
            raise ValueError("seed object set changed")
        for name, pose in poses.items():
            _pose(pose)
            displacement = math.dist(pose["position_m"], base[name]["position_m"])
            # Euclidean angle-vector bound is conservative; use wrapped Euler deltas.
            angle = math.sqrt(sum(((a-b+180) % 360-180)**2 for a, b in
                                 zip(pose["rpy_deg"], base[name]["rpy_deg"])))
            if displacement > limits["max_translation_m"] + 1e-9 or angle > limits["max_rotation_deg"] + 1e-9:
                raise ValueError("seed pose variation exceeds declared small bounds")
    if require_registration:
        import json
        refs = value.get("registration_evidence", [])
        if not refs:
            raise ValueError("family needs runtime registration evidence for all 15 seeds")
        receipts = []
        for ref in refs:
            path = Path(ref["path"])
            data = path.read_bytes()
            if path.is_symlink() or hashlib.sha256(data).hexdigest() != ref["sha256"]:
                raise ValueError("family registration evidence changed")
            receipts.append(json.loads(data))
        if not any(r.get("family_sha256") == identity(value) and r.get("task") == t
                   and r.get("status") == "registered" and r.get("seed_variants") == rows for r in receipts):
            raise ValueError("runtime receipt must bind the exact 15 realized seed layouts")
    return value
