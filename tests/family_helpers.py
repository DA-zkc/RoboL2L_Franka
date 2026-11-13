"""Synthetic seed registration; never evidence of an actual simulator run."""
import copy
import hashlib
import json
from pathlib import Path
from acv.task_family import identity


def family(root, number=1, task=None, first_seed=51, goal=None):
    task = task or {"benchmark": "libero-pro", "suite": "family", "task_id": number}
    value = {"schema_version": "task_family_v1", "id": "family-"+str(number),
             "source_task_id": "source-"+str(number), "task": task, "task_type": "placement",
             "goal": goal if goal is not None else "Place bowl on tray "+str(number), "objects": {"bowl": "bowl_asset", "tray": "tray_asset"},
             "base_poses": {"bowl": {"position_m": [0, 0, 0.8], "rpy_deg": [0, 0, 0]},
                            "tray": {"position_m": [0.2, 0, 0.8], "rpy_deg": [0, 0, 0]}},
             "variation_limits": {"max_translation_m": 0.03, "max_rotation_deg": 10}, "seed_variants": []}
    for n in range(15):
        poses = copy.deepcopy(value["base_poses"])
        poses["bowl"]["position_m"][0] = n*0.001
        value["seed_variants"].append({"seed": first_seed+n, "task_type": value["task_type"],
                                     "goal": value["goal"], "objects": value["objects"], "poses": poses})
    receipt = Path(root) / (value["id"]+"-registration.json")
    receipt.write_text(json.dumps({"synthetic": True, "family_sha256": identity(value), "task": task,
                                   "status": "registered", "seed_variants": value["seed_variants"]}))
    value["registration_evidence"] = [{"path": str(receipt), "sha256": hashlib.sha256(receipt.read_bytes()).hexdigest()}]
    return value
