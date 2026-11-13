"""Measurements use archived receipts, never mutable source task directories."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from acv.v_metrics import collect, paired_execution
from acv.verifier import metrics
from player.journal import LEDGER, assemble, canonical, digest


class Archive:
    dev = [51, 52]
    unseen = [66, 67, 68]

    def __init__(self, root):
        self.root = root
        self.events = []
        self.task = {"benchmark": "fixture", "suite": "fixture", "task_id": 0}

    def event(self, kind, version, data):
        value = {"schema_version": 2, "index": len(self.events), "kind": kind,
                 "version": version, "data": data, "time": "2026-01-01T00:00:00Z",
                 "previous": self.events[-1]["hash"] if self.events else ""}
        self.events.append({**value, "hash": digest(canonical(value))})

    def outcome(self, name, steps, success=False, program_ok=True):
        path = self.root / name / "outcome.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        value = {"task_success": success, "program_ok": program_ok}
        if steps is not None:
            value["steps_executed"] = steps
        path.write_text(json.dumps(value))

    def run(self, version, successes=0, steps=10, selected="v00", program_ok=True):
        seeds = self.unseen if version == "unseen" else self.dev
        sha = selected if version == "unseen" else version
        self.event("run", version, {"seeds": list(seeds), "selected_version": selected,
                                   "program": {"path": "program.py", "sha256": sha}})
        rows = []
        for index, seed in enumerate(seeds):
            directory = f"debug/{version}/{seed}"
            success = index < successes
            ticks = steps[index] if isinstance(steps, list) else steps
            self.outcome(directory, ticks, success, program_ok)
            rows.append({"seed": seed, "task_success": success, "program_ok": program_ok,
                         "run_dir": directory, "termination_reason": "fixture"})
        self.event("run_end", version, {"status": "completed", "exit_code": 0,
            "outcome": {"seeds_total": len(rows), "missing_seeds": [], "per_seed": rows}})
        self.event("post", version, {"text": "fixture"})

    def probe(self, steps=5, status="completed", empty=False):
        directory = f"debug/probe/{len(self.events)}"
        if not empty:
            self.outcome(directory, steps)
        self.event("probe", None, {"status": status, "exit_code": 0,
                                   "run_dirs": [] if empty else [directory]})

    def manifest(self):
        path = self.root / LEDGER
        path.write_bytes(b"".join(canonical(event) + b"\n" for event in self.events))
        return {"task": self.task, "ledger_head": self.events[-1]["hash"],
                "original_task_dir": "/does-not-exist/do-not-read",
                "metrics": metrics(list(assemble(self.events).values()), self.dev),
                "files": {p.relative_to(self.root).as_posix(): {
                    "path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                    for p in self.root.rglob("*") if p.is_file()}}

    def collect(self):
        return collect(self.manifest(), self.dev, self.unseen)


class VMetricsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = Archive(self.root)

    def test_first_solve_includes_full_batch_and_probes_but_not_ablation_or_unseen(self):
        a = self.archive
        a.probe(5)
        a.run("v00", 1, 10)
        a.probe(4)
        a.run("v01", 2, [20, 30])
        a.probe(6)
        a.run("v02", 0, 90)
        a.run("unseen", 2, [100, 110, 120], selected="v01")
        a.probe(999)  # Clearly excluded from the pre-unseen learning window.
        result = a.collect()
        self.assertEqual(result["solve_iterations"], 2)
        self.assertTrue(result["solve_iterations_ok"])
        self.assertEqual(result["costs"]["to_first_solve"]["episodes"], 6)
        self.assertEqual(result["costs"]["to_first_solve"]["control_steps"], 79)
        self.assertEqual(result["costs"]["learning_total"]["episodes"], 9)
        self.assertEqual(result["costs"]["learning_total"]["control_steps"], 265)
        self.assertEqual(result["selected_development"]["successes"], 2)
        self.assertEqual(result["final_successes"], 0)
        self.assertEqual(result["unseen"]["successes"], 2)

    def test_missing_steps_do_not_become_zero(self):
        a = self.archive
        a.run("v00", 2, [None, 10])
        a.run("unseen", 3, [None, 20, 30])
        result = a.collect()
        cost = result["costs"]["to_first_solve"]
        self.assertEqual(cost["episodes"], 2)
        self.assertIsNone(cost["control_steps"])
        self.assertFalse(cost["complete"])
        self.assertEqual(cost["recorded_control_steps"], 10)
        pair = paired_execution(result, result)
        self.assertEqual(pair["count"], 3)
        self.assertIsNone(pair["mean_delta"])

    def test_void_probe_leaves_unknown_work(self):
        a = self.archive
        a.probe(empty=True)
        a.run("v00", 2)
        a.run("unseen", 3)
        cost = a.collect()["costs"]["learning_total"]
        self.assertIsNone(cost["episodes"])
        self.assertIsNone(cost["control_steps"])
        self.assertEqual(cost["recorded_episodes"], 2)

    def test_interrupted_probe_does_not_claim_complete_accounting(self):
        a = self.archive
        a.probe(status="timeout")
        a.run("v00", 2)
        a.run("unseen", 3)
        self.assertFalse(a.collect()["costs"]["to_first_solve"]["complete"])

    def test_exhaustion_has_no_invented_solve_cost(self):
        a = self.archive
        for n in range(8):
            a.run(f"v{n:02d}", 1)
        a.run("unseen", 1, selected="v07")
        result = a.collect()
        self.assertEqual(result["status"], "budget_exhausted")
        self.assertIsNone(result["solve_iterations_ok"])
        self.assertIsNone(result["costs"]["to_first_solve"])
        self.assertEqual(result["costs"]["learning_total"]["episodes"], 16)

    def test_three_round_band_is_not_a_hard_budget(self):
        a = self.archive
        for n in range(4):
            a.run(f"v{n:02d}", 2 if n == 3 else 0)
        a.run("unseen", 3, selected="v03")
        result = a.collect()
        self.assertFalse(result["solve_iterations_ok"])
        self.assertEqual(result["full_version_limit"], 8)

    def test_unseen_requires_both_success_flags_and_exact_seeds(self):
        a = self.archive
        a.run("v00", 2)
        a.run("unseen", 3, program_ok=False)
        manifest = a.manifest()
        self.assertEqual(collect(manifest, a.dev, a.unseen)["unseen"]["successes"], 0)
        with self.assertRaisesRegex(ValueError, "unseen seed"):
            collect(manifest, a.dev, [66, 67, 69])
        with self.assertRaisesRegex(ValueError, "unique integer"):
            collect(manifest, a.dev, [66, 66])

    def test_archive_and_legacy_metric_tampering_is_rejected(self):
        a = self.archive
        a.run("v00", 2)
        a.run("unseen", 3)
        manifest = a.manifest()
        bad = copy.deepcopy(manifest)
        bad["metrics"]["solve_iterations"] = 2
        with self.assertRaisesRegex(ValueError, "legacy metrics"):
            collect(bad, a.dev, a.unseen)
        (self.root / "debug/v00/51/outcome.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            collect(manifest, a.dev, a.unseen)

    def test_raw_outcomes_must_be_objects_with_boolean_success_flags(self):
        a = self.archive
        a.run("v00", 2)
        a.run("unseen", 3)
        path = self.root / "debug/v00/51/outcome.json"
        for value in ([], {"task_success": 1, "program_ok": True, "steps_executed": 10},
                      {"task_success": True, "program_ok": 1, "steps_executed": 10}):
            with self.subTest(outcome=value):
                path.write_text(json.dumps(value))
                with self.assertRaisesRegex(ValueError, "raw outcome"):
                    a.collect()

    def test_probe_outcome_must_also_be_an_object(self):
        a = self.archive
        a.probe()
        a.run("v00", 2)
        a.run("unseen", 3)
        (self.root / "debug/probe/0/outcome.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "raw outcome must be an object"):
            a.collect()

    def test_cannot_read_reference_outside_archive(self):
        a = self.archive
        a.run("v00", 2)
        a.run("unseen", 3)
        manifest = a.manifest()
        key = "debug/v00/51/outcome.json"
        manifest["files"][key]["path"] = str(self.root / "other.json")
        with self.assertRaisesRegex(ValueError, "outside its archive"):
            collect(manifest, a.dev, a.unseen)

    def test_selected_program_hash_must_match(self):
        a = self.archive
        a.run("v00", 2)
        a.run("unseen", 3, selected="v01")
        with self.assertRaisesRegex(ValueError, "selected version"):
            a.collect()

    def test_paired_costs_use_only_common_successes(self):
        baseline = {"unseen": {"per_seed": [
            {"seed": 1, "success": True, "steps_executed": 100},
            {"seed": 2, "success": True, "steps_executed": 200},
            {"seed": 3, "success": False, "steps_executed": 1}]}}
        guided = {"unseen": {"per_seed": [
            {"seed": 1, "success": True, "steps_executed": 80},
            {"seed": 2, "success": False, "steps_executed": 1},
            {"seed": 3, "success": True, "steps_executed": 20}]}}
        result = paired_execution(baseline, guided)
        self.assertEqual(result["seeds"], [1])
        self.assertEqual(result["mean_delta"], -20)
        guided["unseen"]["per_seed"][0]["success"] = False
        result = paired_execution(baseline, guided)
        self.assertEqual(result["count"], 0)
        self.assertIsNone(result["guided_mean_steps"])


if __name__ == "__main__":
    unittest.main()
