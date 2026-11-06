"""Offline registration tests: injected reset data, never import a simulator."""
from contextlib import redirect_stdout
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from acv.task_family import validate
from tools import register_libero_family as registration


def sample(seed):
    return {"seed": seed, "task": {"benchmark": "libero-pro", "suite": "libero_10_swap", "task_id": 3},
            "task_type": "put_bowl_in_drawer_and_close", "goal": "put bowl in drawer and close it",
            "objects": {"bowl": "black_bowl:sha256:fixed", "cabinet": "cabinet:sha256:fixed"},
            "target_identity": ["bowl", "cabinet"], "assets": {"/fake/model.xml": "fixed"},
            "model_xml_sha256": "fixed", "init_mode": "seeded", "init_state_index": None, "frame": "world",
            "poses": {"bowl": {"position_m": [(seed-58)*0.001, 0.2, 0.8],
                               "rpy_deg": [0, 0, 179 if seed % 2 else -179]},
                      "cabinet": {"position_m": [0.3, 0.1, 0.8], "rpy_deg": [0, 0, 0]}},
            "joints": {"bottom": {"object": "cabinet", "type": 2, "qpos": [-0.15]}}}


class FakeRuntime:
    def __init__(self, change=None, change_provenance=False):
        self.calls = []
        self.change = change
        self.change_provenance = change_provenance
        self.provenance_calls = 0

    def collect(self, task_ref, seed):
        self.calls.append((task_ref, seed))
        result = sample(seed)
        if self.change:
            self.change(result, len(self.calls))
        return result

    def provenance(self):
        self.provenance_calls += 1
        return {"source_files": {"/fake/source.py": "changed" if
                self.change_provenance and self.provenance_calls > 1 else "fixed"},
                "runtime_options": {"init_mode": "seeded", "post_settle_steps": 10}}


class FamilyRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "coordinator" / "registration"

    def run_registration(self, runtime=None, **kwargs):
        return registration.register(runtime or FakeRuntime(), self.output, "libero_10_swap", 3,
                                     list(range(51, 66)), "drawer-test", **kwargs)

    def test_fifteen_native_layouts_are_reopened_and_bound_to_receipt(self):
        runtime = FakeRuntime()
        family = self.run_registration(runtime)
        self.assertEqual(validate(family), family)
        self.assertEqual(runtime.calls, [("libero_10_swap:3", seed) for seed in list(range(51, 66))*2])
        self.assertEqual(len(list((self.output / "initial").glob("*.json"))), 15)
        self.assertEqual(len(list((self.output / "reopen").glob("*.json"))), 15)
        receipt = json.loads((self.output / "registration.json").read_text())
        self.assertEqual(receipt["status"], "registered")
        self.assertEqual(len(receipt["reopen_checks"]), 15)
        self.assertEqual(receipt["seed_variants"], family["seed_variants"])
        self.assertIn("cross-seed joint equality is not asserted", receipt["articulation_note"])
        self.assertEqual(receipt["audience"], "coordinator-only")
        self.assertAlmostEqual(abs(family["base_poses"]["bowl"]["rpy_deg"][2]), 179.93332659, places=5)
        ref = receipt["source_provenance"]
        self.assertEqual(registration.file_hash(ref["path"]), ref["sha256"])
        self.assertFalse((self.output / "failure.json").exists())

    def test_bad_seed_count_or_bounds_do_not_open_runtime(self):
        runtime = FakeRuntime()
        with self.assertRaisesRegex(ValueError, "15 distinct"):
            registration.register(runtime, self.output, "libero_10_swap", 3, [51]*15, "bad")
        with self.assertRaisesRegex(ValueError, "5 cm"):
            self.run_registration(runtime, max_translation=0.051)
        self.assertEqual(runtime.calls, [])
        self.assertFalse(self.output.exists())

    def test_existing_output_is_never_overwritten(self):
        self.output.mkdir(parents=True)
        (self.output / "marker").write_text("preserve")
        runtime = FakeRuntime()
        with self.assertRaises(FileExistsError):
            self.run_registration(runtime)
        self.assertEqual(runtime.calls, [])
        self.assertEqual((self.output / "marker").read_text(), "preserve")

    def test_out_of_bounds_preserves_raw_evidence_but_no_registration(self):
        def change(value, n):
            if n == 15:
                value["poses"]["bowl"]["position_m"][0] = 1
        runtime = FakeRuntime(change)
        with self.assertRaisesRegex(ValueError, "variation exceeds"):
            self.run_registration(runtime)
        self.assertEqual(len(runtime.calls), 15)
        self.assertTrue((self.output / "initial" / "seed-65.json").is_file())
        self.assertTrue((self.output / "failure.json").is_file())
        self.assertFalse((self.output / "registration.json").exists())
        self.assertFalse((self.output / "family.json").exists())

    def test_asset_and_target_changes_reject_even_with_unchanged_root_poses(self):
        for field, value in (("assets", {"/fake/model.xml": "different"}),
                             ("target_identity", ["other_bowl"]), ("goal", "different goal")):
            with self.subTest(field=field):
                first, second = sample(51), sample(52)
                second[field] = value
                with self.assertRaisesRegex(ValueError, field):
                    registration.build_family([first] + [second]*14, "bad")

    def test_fresh_reopen_detects_position_rotation_and_drawer_joint_changes(self):
        for field in ("position", "rotation", "joint"):
            with self.subTest(field=field):
                first, second = sample(51), sample(51)
                if field == "position":
                    second["poses"]["bowl"]["position_m"][0] += 0.001
                elif field == "rotation":
                    second["poses"]["bowl"]["rpy_deg"][2] += 0.1
                else:
                    second["joints"]["bottom"]["qpos"][0] += 0.001
                with self.assertRaisesRegex(ValueError, "did not reproduce"):
                    registration.verify_reopen(first, second)

    def test_reopen_failure_never_writes_registered_receipt(self):
        def change(value, n):
            if n == 16:
                value["joints"]["bottom"]["qpos"][0] = 0
        with self.assertRaisesRegex(ValueError, "did not reproduce"):
            self.run_registration(FakeRuntime(change))
        self.assertTrue((self.output / "reopen" / "seed-51.json").is_file())
        self.assertFalse((self.output / "registration.json").exists())

    def test_source_change_during_collection_prevents_registration(self):
        with self.assertRaisesRegex(ValueError, "source or configuration changed"):
            self.run_registration(FakeRuntime(change_provenance=True))
        self.assertFalse((self.output / "registration.json").exists())

    def test_parse_seeds_and_quaternion_conventions(self):
        self.assertEqual(registration.parse_seeds("51-60,61,62,63,64,65"), list(range(51, 66)))
        for text in ("1-14", "1-14,1", "-1,0-13", "65-51", "x"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                registration.parse_seeds(text)
        self.assertEqual(registration.quaternion_rpy([1, 0, 0, 0]), [0, 0, 0])
        self.assertAlmostEqual(registration.quaternion_rpy([math.sqrt(0.5), 0, 0, math.sqrt(0.5)])[2], 90)
        for q in ([0, 0, 0, 0], [float("nan"), 0, 0, 1]):
            with self.assertRaises(ValueError):
                registration.quaternion_rpy(q)

    def test_help_imports_no_simulator_or_gpu_modules(self):
        source = ("import sys; from tools import register_libero_family; "
                  "assert not any(x in sys.modules for x in ('cap_harness', 'libero', 'robosuite', 'numpy', 'torch'))")
        result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as raised:
            registration.main(["--help"])
        self.assertEqual(raised.exception.code, 0)

    def test_cli_matches_harness_camera_and_horizon_defaults(self):
        aspire = self.root / "aspire"
        aspire.mkdir()
        argv = ["--aspire-root", str(aspire), "--output-root", str(self.output),
                "--suite", "libero_10_swap", "--task-id", "3", "--gpu", "3",
                "--family-id", "drawer-test"]
        with patch.object(registration, "LiberoRuntime", return_value=FakeRuntime()) as runtime:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(registration.main(argv), 0)
        runtime.assert_called_once_with(aspire.resolve(), 3, max_steps=1000,
                                        camera_width=800, camera_height=512)

    def test_cli_forwards_explicit_harness_camera_and_horizon(self):
        aspire = self.root / "aspire"
        aspire.mkdir()
        argv = ["--aspire-root", str(aspire), "--output-root", str(self.output),
                "--suite", "libero_10_swap", "--task-id", "3", "--gpu", "3",
                "--family-id", "drawer-test", "--max-steps", "1200",
                "--camera-width", "640", "--camera-height", "480"]
        with patch.object(registration, "LiberoRuntime", return_value=FakeRuntime()) as runtime:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(registration.main(argv), 0)
        runtime.assert_called_once_with(aspire.resolve(), 3, max_steps=1200,
                                        camera_width=640, camera_height=480)


class NativeSnapshotBoundaryTests(unittest.TestCase):
    def test_capture_uses_realized_object_fixture_and_joint_state_after_reset(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            xml, mesh, bddl = root / "bowl.xml", root / "mesh.stl", root / "task.bddl"
            xml.write_text("<mujoco/>"); mesh.write_bytes(b"mesh"); bddl.write_text("goal")
            asset = ET.fromstring('<asset><mesh file="mesh.stl"/></asset>')
            obj = SimpleNamespace(file=str(xml), folder=str(root), asset=asset,
                                  category_name="bowl", joints=["free"])
            fixture = SimpleNamespace(file=str(xml), folder=str(root), asset=asset,
                                      category_name="cabinet", joints=["drawer"])
            model = SimpleNamespace(joint_name2id=lambda name: 0 if name == "free" else 1,
                                    jnt_type=[0, 2])
            data = SimpleNamespace(body_xpos=[[0.1, 0.2, 0.8], [0.3, 0.4, 0.8]],
                                   body_xquat=[[1, 0, 0, 0], [1, 0, 0, 0]],
                                   get_joint_qpos=lambda name: [0.1, 0.2, 0.8, 1, 0, 0, 0] if name == "free" else -0.15)
            inner = SimpleNamespace(objects_dict={"bowl": obj}, fixtures_dict={"cabinet": fixture},
                                    obj_of_interest=["bowl", "cabinet"], obj_body_id={"bowl": 0, "cabinet": 1},
                                    sim=SimpleNamespace(model=model, data=data),
                                    model=SimpleNamespace(asset=asset, folder=str(root), get_xml=lambda: "<combined/>"))
            metadata = SimpleNamespace(task_name="drawer_bowl", language="put bowl in drawer and close it",
                                       suite_name="libero_10_swap", task_id=3, bddl_path=bddl)
            adapter = SimpleNamespace(task_metadata=metadata, native_env=SimpleNamespace(env=inner),
                                      init_mode="seeded", selected_init_state_index=None)
            calls = []
            adapter.reset = lambda ref, seed: calls.append((ref, seed))
            snapshot = registration.capture_snapshot(adapter, "libero_10_swap:3", 51)
            self.assertEqual(calls, [("libero_10_swap:3", 51)])
            self.assertEqual(set(snapshot["objects"]), {"bowl", "cabinet"})
            self.assertEqual(snapshot["poses"]["bowl"]["position_m"], [0.1, 0.2, 0.8])
            self.assertEqual(snapshot["joints"]["drawer"]["qpos"], [-0.15])
            self.assertEqual(snapshot["joints"]["free"]["type"], 0)
            self.assertEqual(set(snapshot["assets"]), {str(xml.resolve()), str(mesh.resolve()), str(bddl.resolve())})
            self.assertIn(registration.file_hash(xml), snapshot["objects"]["bowl"])
            adapter.selected_init_state_index = 0
            with self.assertRaisesRegex(ValueError, "procedural seeded"):
                registration.capture_snapshot(adapter, "libero_10_swap:3", 51)

    def test_runtime_closes_fresh_adapter_on_capture_failure(self):
        runtime = registration.LiberoRuntime.__new__(registration.LiberoRuntime)
        runtime.options = {"init_mode": "seeded"}
        made = []

        def factory(**kwargs):
            value = SimpleNamespace(closed=False)
            value.close = lambda: setattr(value, "closed", True)
            made.append(value)
            return value

        runtime.adapter_class = factory
        with patch.object(registration, "capture_snapshot", side_effect=RuntimeError("bad reset")):
            with self.assertRaisesRegex(RuntimeError, "bad reset"):
                runtime.collect("libero_10_swap:3", 51)
        self.assertEqual(len(made), 1)
        self.assertTrue(made[0].closed)


if __name__ == "__main__":
    unittest.main()
