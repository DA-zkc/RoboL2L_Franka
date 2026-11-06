"""Coordinator-only LIBERO reset/reopen registration, never a Player program.

Run with ASPIRE's .venv-libero/bin/python. Native simulator state is used only
to attest the initial layouts of an already installed task. Keep the output
outside Player campaigns; neither these files nor this tool are Player inputs.
No policy, success evaluator, or robot action is executed by this tool. The
adapter's ordinary reset settling remains part of the initial-state protocol.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from acv import task_family


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_private(path, value):
    """Exclusive writes leave partial registration evidence available for audit."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest()}


def parse_seeds(text):
    values = []
    try:
        for part in text.split(","):
            if "-" in part:
                low, high = map(int, part.split("-"))
                if low > high:
                    raise ValueError
                values.extend(range(low, high + 1))
            else:
                values.append(int(part))
    except ValueError as exc:
        raise ValueError("seeds must be integers/ranges, for example 51-65") from exc
    if len(values) != 15 or len(set(values)) != 15 or min(values) < 0:
        raise ValueError("registration requires exactly 15 distinct nonnegative seeds")
    return values


def finite_vector(value, size=None):
    try:
        result = [float(x) for x in value]
    except TypeError:
        result = [float(value)]
    if (size is not None and len(result) != size) or not result or not all(map(math.isfinite, result)):
        raise ValueError("native state must contain finite vectors of the expected size")
    return result


def quaternion_rpy(value):
    """MuJoCo wxyz -> extrinsic xyz roll/pitch/yaw, in degrees."""
    q = finite_vector(value, 4)
    norm = math.sqrt(sum(x * x for x in q))
    if norm < 1e-12:
        raise ValueError("zero native quaternion")
    w, x, y, z = [n / norm for n in q]
    return [math.degrees(math.atan2(2 * (w*x + y*z), 1 - 2 * (x*x + y*y))),
            math.degrees(math.asin(max(-1, min(1, 2 * (w*y - z*x))))),
            math.degrees(math.atan2(2 * (w*z + x*y), 1 - 2 * (y*y + z*z)))]


def angle_distance(a, b):
    return math.sqrt(sum(((x-y+180) % 360-180)**2 for x, y in zip(a, b)))


def _asset_files(model):
    paths = set()
    if getattr(model, "file", None):
        paths.add(Path(model.file).resolve(strict=True))
    asset = getattr(model, "asset", None)
    if asset is not None:
        for element in asset.iter():
            name = element.get("file")
            if name:
                path = Path(name)
                if not path.is_absolute():
                    if not getattr(model, "folder", None):
                        raise ValueError("unresolved relative asset dependency: " + name)
                    path = Path(model.folder) / path
                paths.add(path.resolve(strict=True))
    return paths


def capture_snapshot(adapter, task_ref, seed):
    """Only this coordinator boundary may inspect native poses and joints."""
    adapter.reset(task_ref, seed)
    metadata = adapter.task_metadata
    if adapter.init_mode != "seeded" or adapter.selected_init_state_index is not None:
        raise ValueError("registration requires procedural seeded reset, not saved-state replay")
    inner = adapter.native_env.env
    objects = dict(inner.objects_dict)
    if set(objects) & set(inner.fixtures_dict):
        raise ValueError("object/fixture identities overlap")
    objects.update(inner.fixtures_dict)
    if not objects:
        raise ValueError("reset contains no objects or fixtures")
    identities, poses, joints = {}, {}, {}
    asset_files = _asset_files(inner.model)
    for name, obj in sorted(objects.items()):
        xml_path = Path(obj.file).resolve(strict=True)
        category = getattr(obj, "category_name", None)
        if not category:
            raise ValueError("object is missing its native asset/type identity: " + name)
        identities[name] = category + ":sha256:" + file_hash(xml_path)
        asset_files.update(_asset_files(obj))
        body_id = inner.obj_body_id[name]
        poses[name] = {"position_m": finite_vector(inner.sim.data.body_xpos[body_id], 3),
                       "rpy_deg": quaternion_rpy(inner.sim.data.body_xquat[body_id])}
        for joint in obj.joints:
            joint_id = inner.sim.model.joint_name2id(joint)
            joints[joint] = {"object": name, "type": int(inner.sim.model.jnt_type[joint_id]),
                             "qpos": finite_vector(inner.sim.data.get_joint_qpos(joint))}
    targets = sorted(inner.obj_of_interest)
    if not targets or not set(targets) <= set(objects):
        raise ValueError("target identities cannot be bound to fixed runtime objects")
    # Arena and robot XMLs plus merged dependencies bind background and robot assets.
    for model in [getattr(inner, "mujoco_arena", None),
                  *(getattr(robot, "robot_model", None) for robot in getattr(inner, "robots", []))]:
        if model is not None:
            asset_files.update(_asset_files(model))
    bddl = Path(metadata.bddl_path).resolve(strict=True)
    asset_files.add(bddl)
    return {"seed": seed, "task_type": metadata.task_name, "goal": metadata.language,
            "task": {"benchmark": "libero-pro", "suite": metadata.suite_name, "task_id": metadata.task_id},
            "objects": identities, "target_identity": targets, "poses": poses, "joints": joints,
            "init_mode": "seeded", "init_state_index": None, "frame": "world",
            "assets": {str(path): file_hash(path) for path in sorted(asset_files)},
            "model_xml_sha256": hashlib.sha256(inner.model.get_xml().encode("utf-8")).hexdigest()}


class LiberoRuntime:
    """Heavy simulation dependencies are imported only by the explicit CLI run."""
    def __init__(self, aspire_root, gpu, max_steps=1000, camera_width=800, camera_height=512):
        root = Path(aspire_root).resolve(strict=True)
        self.root = root
        os.environ.update(LIBERO_CONFIG_PATH=str(root / ".libero"), MUJOCO_GL="egl",
                          PYOPENGL_PLATFORM="egl", EGL_PLATFORM="device",
                          TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1", CUDA_VISIBLE_DEVICES=str(gpu),
                          MUJOCO_EGL_DEVICE_ID=str(gpu))
        sys.path.insert(0, str(root / "src"))
        import cap_harness
        import libero
        import robosuite
        from cap_harness.libero.adapter import LiberoAdapter
        if not Path(cap_harness.__file__).resolve().is_relative_to(root / "src"):
            raise ValueError("imported cap_harness does not belong to --aspire-root")
        self.adapter_class = LiberoAdapter
        self.options = {"init_mode": "seeded", "horizon": max_steps,
                        "camera_height": camera_height, "camera_width": camera_width,
                        "post_settle_steps": 10}
        self.source_roots = {"cap_harness": Path(cap_harness.__file__).resolve().parent,
                             "libero": Path(libero.__file__).resolve().parent,
                             "robosuite": Path(robosuite.__file__).resolve().parent}

    def provenance(self):
        files = {str(Path(__file__).resolve()): file_hash(__file__)}
        for root in self.source_roots.values():
            for path in sorted(root.rglob("*.py")):
                files[str(path)] = file_hash(path)
        return {"source_files": files, "runtime_options": self.options,
                "python": sys.version, "python_executable": sys.executable,
                "source_roots": {name: str(path) for name, path in self.source_roots.items()}}

    def collect(self, task_ref, seed):
        # A fresh adapter mirrors separate Player episodes, not an in-memory reset shortcut.
        adapter = self.adapter_class(**self.options)
        try:
            return capture_snapshot(adapter, task_ref, seed)
        finally:
            adapter.close()


def assert_same_scene(first, other):
    for key in ("task", "task_type", "goal", "objects", "target_identity", "assets",
                "model_xml_sha256", "init_mode", "init_state_index", "frame"):
        if first[key] != other[key]:
            raise ValueError("native scene identity changed: " + key)


def verify_reopen(first, reopened, position_tolerance=1e-7,
                  rotation_tolerance=1e-5, joint_tolerance=1e-7):
    assert_same_scene(first, reopened)
    if first["seed"] != reopened["seed"] or set(first["poses"]) != set(reopened["poses"]):
        raise ValueError("reopen seed/object set changed")
    maximum_position = maximum_rotation = maximum_joint = 0.0
    for name, pose in first["poses"].items():
        check = reopened["poses"][name]
        maximum_position = max(maximum_position, math.dist(pose["position_m"], check["position_m"]))
        maximum_rotation = max(maximum_rotation, angle_distance(pose["rpy_deg"], check["rpy_deg"]))
    if set(first["joints"]) != set(reopened["joints"]):
        raise ValueError("reopen joint set changed")
    for name, joint in first["joints"].items():
        check = reopened["joints"][name]
        if (joint["object"], joint["type"], len(joint["qpos"])) != (
                check["object"], check["type"], len(check["qpos"])):
            raise ValueError("reopen joint identity changed: " + name)
        maximum_joint = max(maximum_joint, *(abs(a-b) for a, b in zip(joint["qpos"], check["qpos"])))
    if (maximum_position > position_tolerance or maximum_rotation > rotation_tolerance
            or maximum_joint > joint_tolerance):
        raise ValueError("same-seed fresh reopen did not reproduce the native initial state")
    return {"seed": first["seed"], "max_position_error_m": maximum_position,
            "max_rotation_error_deg": maximum_rotation, "max_joint_error": maximum_joint}


def build_family(samples, family_id, max_translation=0.05, max_rotation=15):
    first = samples[0]
    for sample in samples:
        assert_same_scene(first, sample)
    base = {}
    for name in first["objects"]:
        positions = [sample["poses"][name]["position_m"] for sample in samples]
        angles = [sample["poses"][name]["rpy_deg"] for sample in samples]
        # Center the predeclared seeds without filtering or optimizing for policy outcomes.
        center = [sum(v[i] for v in positions) / len(positions) for i in range(3)]
        rpy = [math.degrees(math.atan2(sum(math.sin(math.radians(v[i])) for v in angles),
                                       sum(math.cos(math.radians(v[i])) for v in angles))) for i in range(3)]
        base[name] = {"position_m": center, "rpy_deg": rpy}
    value = {"schema_version": "task_family_v1", "id": family_id,
             "source_task_id": "libero-pro:" + first["task"]["suite"] + ":" + str(first["task"]["task_id"]),
             "task": first["task"], "task_type": first["task_type"], "goal": first["goal"],
             "objects": first["objects"], "target_identity": first["target_identity"],
             "base_poses": base, "variation_limits": {"max_translation_m": max_translation,
                                                       "max_rotation_deg": max_rotation},
             "init_mode": "seeded", "pose_frame": "world", "seed_variants": [
                 {key: sample[key] for key in ("seed", "task_type", "goal", "objects", "poses")}
                 for sample in samples]}
    task_family.validate(value, require_registration=False)
    return value


def register(runtime, output_root, suite, task_id, seeds, family_id,
             max_translation=0.05, max_rotation=15):
    """Runtime is injectable for offline tests; production uses LiberoRuntime only."""
    if len(seeds) != 15 or len(set(seeds)) != 15 or any(type(s) is not int or s < 0 for s in seeds):
        raise ValueError("registration requires exactly 15 distinct nonnegative seeds")
    # Validate all caller-controlled contract fields before opening a simulator.
    if not family_id.strip() or not re.fullmatch(r"[A-Za-z0-9_-]+", suite):
        raise ValueError("nonempty family ID and valid suite are required")
    if type(task_id) is not int or task_id < 0:
        raise ValueError("task ID must be a nonnegative integer")
    if not (0 < max_translation <= 0.05 and 0 < max_rotation <= 15):
        raise ValueError("variation bounds must not exceed 5 cm / 15 degrees")
    root = Path(output_root).resolve()
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        contract = {"audience": "coordinator-only; never supply to Player",
                    "purpose": "native reset/reopen registration, no policy execution",
                    "task": {"benchmark": "libero-pro", "suite": suite, "task_id": task_id},
                    "seeds": seeds, "reopen_tolerances": {"position_m": 1e-7, "rotation_deg": 1e-5,
                                                          "joint_qpos": 1e-7}}
        write_private(root / "registration-contract.json", contract)
        provenance = runtime.provenance()
        source_ref = write_private(root / "provenance.json", provenance)
        samples, initial_refs, reopen_refs, comparisons = [], [], [], []
        task_ref = f"{suite}:{task_id}"
        for seed in seeds:
            sample = runtime.collect(task_ref, seed)
            if sample["task"] != contract["task"] or sample["seed"] != seed:
                raise ValueError("runtime reset returned the wrong task or seed")
            initial_refs.append(write_private(root / "initial" / f"seed-{seed}.json", sample))
            samples.append(sample)
        family = build_family(samples, family_id, max_translation, max_rotation)
        for sample in samples:
            reopened = runtime.collect(task_ref, sample["seed"])
            reopen_refs.append(write_private(root / "reopen" / f"seed-{sample['seed']}.json", reopened))
            comparisons.append(verify_reopen(sample, reopened))
        if runtime.provenance() != provenance:
            raise ValueError("runtime source or configuration changed during registration")
        receipt = {"schema_version": "libero_reset_registration_v1", "status": "registered",
                   "audience": "coordinator-only", "family_sha256": task_family.identity(family),
                   "task": family["task"], "seed_variants": family["seed_variants"],
                   "source_provenance": source_ref, "initial_samples": initial_refs,
                   "reopened_samples": reopen_refs, "reopen_checks": comparisons,
                   "articulation_note": "All native joint qpos are recorded per seed. Same-seed reopen is checked; "
                                        "cross-seed joint equality is not asserted by task_family_v1.",
                   "validation_scope": "Initial scene identity, pose bounds and repeatability only; "
                                       "does not establish task solvability or policy success."}
        family["registration_evidence"] = [write_private(root / "registration.json", receipt)]
        task_family.validate(family, task=contract["task"], seeds=seeds)
        write_private(root / "family.json", family)
        return family
    except Exception as exc:
        write_private(root / "failure.json", {"status": "registration_failed", "type": type(exc).__name__,
                                               "message": str(exc)})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aspire-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True, help="new coordinator-private directory outside Player campaigns")
    parser.add_argument("--suite", required=True)
    parser.add_argument("--task-id", type=int, required=True)
    parser.add_argument("--seeds", default="51-65")
    parser.add_argument("--gpu", type=int, required=True)
    parser.add_argument("--family-id", required=True)
    parser.add_argument("--max-steps", type=int, default=1000)
    parser.add_argument("--camera-width", type=int, default=800)
    parser.add_argument("--camera-height", type=int, default=512)
    parser.add_argument("--max-translation-m", type=float, default=0.05)
    parser.add_argument("--max-rotation-deg", type=float, default=15)
    args = parser.parse_args(argv)
    try:
        root = args.aspire_root.resolve(strict=True)
        output = args.output_root.resolve()
        if output.is_relative_to(root) or root.is_relative_to(output):
            raise ValueError("registration outputs must be separate from the ASPIRE checkout")
        if output.exists():
            raise ValueError("output directory already exists; preserve it and use a new directory")
        if args.gpu < 0 or args.max_steps < 1 or args.camera_width < 1 or args.camera_height < 1:
            raise ValueError("GPU must be nonnegative; max steps and camera dimensions must be positive")
        seeds = parse_seeds(args.seeds)
        runtime = LiberoRuntime(root, args.gpu, max_steps=args.max_steps,
                               camera_width=args.camera_width, camera_height=args.camera_height)
        family = register(runtime, output, args.suite, args.task_id, seeds, args.family_id,
                          args.max_translation_m, args.max_rotation_deg)
        print(json.dumps({"family": str(output / "family.json"), "family_sha256": task_family.identity(family),
                          "seeds": seeds, "status": "registered", "audience": "coordinator-only"}))
        return 0
    except (ValueError, OSError, ImportError) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
