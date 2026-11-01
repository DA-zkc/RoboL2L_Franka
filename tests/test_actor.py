"""Offline fixtures test contracts, never claim robot exploration works."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from actor.budget import Budget, BudgetStop
from actor.cli import prepare, environment
from actor.runner import Runner
from actor.storage import read, write, Journal

ROOT = Path(__file__).resolve().parents[1]
CONFIG = read(ROOT / "configs/smoke.json")
environment(CONFIG)


class FakeBackend:
    """Explicit software fixture with a one-tick reset and two-tick attempt."""
    def __init__(self, config, budget):
        self.budget = budget
        self.good = False

    def start_recording(self, directory, seed):
        pass

    def reset(self, seed):
        self.budget.before_tick(settling=True)
        self.budget.after_tick()
        self.budget.reset_done()
        return {"fixture": True, "seed": seed}

    def observe(self):
        return {"fixture": True, "sensor": 2}

    def execute(self, program, evidence, scratch):
        for _ in range(2):
            self.budget.before_tick(); self.budget.after_tick()
        self.good = "GOOD" in Path(program).read_text()
        return {"program_ok": self.good, "result": {"fixture": True, "measurement": 2},
                "error": None if self.good else "fixture program failure", "calls": []}

    def success(self):
        return self.good

    def finalize(self, result, status):
        pass

    def close(self):
        pass


class ActorTests(unittest.TestCase):
    def test_metering_preserves_nested_environment_contract(self):
        from types import SimpleNamespace
        from actor.aspire import MeteredEnv
        inner = SimpleNamespace(action_spec=([-1], [1]))
        native = SimpleNamespace(env=inner)
        wrapped = MeteredEnv(native, None, None)
        self.assertIs(wrapped.env, inner)
        self.assertEqual(wrapped.env.action_spec, ([-1], [1]))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "run"
        c = json.loads(json.dumps(CONFIG))
        c["budget"].update(max_episodes=6, max_control_ticks=60, max_ticks_per_episode=10,
                           reserve_episodes=2, reserve_ticks=20, max_probe_episodes=1, max_probe_ticks=3)
        config = Path(self.temp.name) / "config.json"; write(config, c)
        prepare(config, self.root)
        self.runner = Runner(self.root, FakeBackend)
        self.runner.handle({"op": "learn", "plan": "Try the task when evidence is sufficient; inspect any failure.", "next": "execute"})
        (self.root / "workspace/code/fail.py").write_text("result = 'FAIL'\n")
        (self.root / "workspace/code/good.py").write_text("result = 'GOOD'\n")

    def tearDown(self):
        self.temp.cleanup()

    def request(self, id="a", **kwargs):
        return {"op": "run", "id": id, "program": "code/good.py", "seed": 51,
                "start": "reset", "max_ticks": 3, "billing": "normal", "label": "execute", "purpose": "fixture", **kwargs}

    def feedback(self, id, **kwargs):
        return self.runner.handle({"op": "learn", "after": id, "observed": "Measured fixture response; physical cause unknown.",
                                   "next": "Use the measured result.", "evidence_refs": [f"receipts/{id}.json"], **kwargs})

    def test_direct_execution_requires_no_probe(self):
        r = self.runner.handle(self.request())
        self.assertTrue(r["task_success"])
        self.assertEqual(r["cost"]["probe_ticks"], 0)

    def test_failure_feedback_repair_and_continue(self):
        r = self.runner.handle(self.request(program="code/fail.py"))
        self.assertFalse(r["program_ok"])
        with self.assertRaises(ValueError): self.runner.handle(self.request("b", start="continue"))
        self.feedback("a", program_change="Repair the observed program error.")
        r = self.runner.handle(self.request("b", start="continue", max_ticks=2))
        self.assertTrue(r["program_ok"])
        self.assertEqual(r["cost"]["episodes"], 1)
        self.assertEqual(r["cost"]["ticks"], 5)
        self.assertEqual(r["cost"]["attempts"], 2)

    def test_probe_information_without_success_and_ambiguous_cause(self):
        r = self.runner.handle(self.request(billing="extra_probe", label="probe", question="What response?",
                  decision_relevance="Change the next command based on the measurement.", program="code/fail.py"))
        self.assertFalse(r["task_success"])
        self.feedback("a", knowledge=[{"id": "uncertain", "kind": "unknown", "scope": "conditional", "assessment": "inconclusive", "reason": "Ambiguous fixture", "claim": "Cause remains unknown",
                                       "conditions": "Same geometry", "evidence_refs": ["receipts/a.json"]}])
        self.assertEqual(self.runner.state["learning"]["knowledge"][0]["kind"], "unknown")

    def test_probe_exhaustion_does_not_block_normal_mixed_execution(self):
        self.runner.handle(self.request(billing="extra_probe", label="probe", question="Unknown", decision_relevance="Decision"))
        self.feedback("a")
        with self.assertRaises(BudgetStop):
            self.runner.handle(self.request("b", start="continue", max_ticks=1, billing="extra_probe", question="Unknown", decision_relevance="Decision"))
        r = self.runner.handle(self.request("c", start="continue", max_ticks=2, label="mixed"))
        self.assertEqual(r["cost"]["probe_ticks"], 3)
        self.assertEqual(r["cost"]["ticks"], 5)

    def test_episode_limit_cannot_be_reset_by_new_attempt(self):
        self.runner.handle(self.request()); self.feedback("a")
        self.runner.handle(self.request("b", start="continue", max_ticks=7)); self.feedback("b")
        with self.assertRaises(BudgetStop):
            self.runner.handle(self.request("c", start="continue", max_ticks=6))

    def test_same_request_is_idempotent(self):
        request = self.request()
        first = self.runner.handle(request)
        second = self.runner.handle(request)
        self.assertEqual(first, second)
        self.assertEqual(self.runner.budget.state["ticks"], 3)
        with self.assertRaises(ValueError): self.runner.handle({**request, "purpose": "changed"})

    def test_reset_invalidates_state_not_experience(self):
        self.runner.handle(self.request())
        self.feedback("a", knowledge=[
            {"id": "position", "kind": "estimate", "scope": "scene", "assessment": "supported", "reason": "Measured fixture", "claim": "Current position estimate", "evidence_refs": ["receipts/a.json"]},
            {"id": "method", "kind": "hypothesis", "scope": "task", "assessment": "untested", "reason": "Not tested", "claim": "A useful visual prompt", "evidence_refs": ["receipts/a.json"]}])
        self.runner.handle(self.request("b"))
        items = self.runner.state["learning"]["knowledge"]
        self.assertEqual(items[0]["validity"], "needs_revalidation")
        self.assertEqual(items[1]["validity"], "actor_assessed")
        self.assertTrue(items[0]["evidence_refs"])
        self.assertEqual(self.runner.budget.state["resets_completed"], 2)

    def test_submission_freezes_dependencies_and_validates_two_seeds(self):
        self.runner.handle(self.request()); self.feedback("a")
        self.runner.handle({"op": "submit", "program": "code/good.py", "reason": "Supported fixture", "evidence_refs": ["receipts/a.json"]})
        (self.root / "workspace/code/good.py").write_text("result = 'FAIL'")
        with self.assertRaises(ValueError): self.runner.handle(self.request("b"))
        result = self.runner.handle({"op": "validate"})
        self.assertTrue(result["passed"])
        self.assertEqual([r["seed"] for r in result["receipts"]], [51, 52])
        self.assertEqual(result, self.runner.handle({"op": "validate"}))

    def test_validation_reserve_is_not_learning_budget(self):
        for i in range(4):
            self.runner.handle(self.request(f"a{i}")); self.feedback(f"a{i}")
        with self.assertRaises(BudgetStop): self.runner.handle(self.request("extra"))
        self.runner.handle({"op": "submit", "program": "code/good.py", "reason": "fixture"})
        self.assertTrue(self.runner.handle({"op": "validate"})["passed"])
        self.assertEqual(self.runner.budget.state["episodes"], 6)

    def test_recovery_preserves_uncertain_cost_without_replay(self):
        b = self.runner.budget
        b.begin("interrupted", billing="normal", phase="learning", max_ticks=3, new_episode=True)
        b.before_tick(settling=True)
        runner = Runner(self.root, FakeBackend)
        self.assertEqual(runner.budget.state["ticks"], 1)
        self.assertEqual(runner.budget.state["uncertain_ticks"], 1)
        self.assertFalse(runner.budget.state["episode"]["valid"])
        runner2 = Runner(self.root, FakeBackend)
        self.assertEqual(runner2.budget.state["uncertain_ticks"], 1)

    def test_service_failure_is_environment_blocked(self):
        class Down(FakeBackend):
            def reset(self, seed): raise ConnectionError("fixture provider unavailable")
        self.runner.backend_factory = Down
        r = self.runner.handle(self.request())
        self.assertEqual(r["status"], "environment_blocked")
        with self.assertRaises(ValueError): self.runner.handle(self.request("again"))

    def test_evidence_and_config_cannot_be_silently_changed(self):
        r = self.runner.handle(self.request())
        manifest = Path(r["evidence_dir"]) / "manifest.json"
        manifest.write_text('{}')
        with self.assertRaises(ValueError): self.runner.handle({"op": "status"})

    def test_analysis_does_not_need_an_episode(self):
        # Process isolation itself is exercised by the separate integration test.
        self.assertEqual(self.runner.budget.state["episodes"], 0)
        self.assertEqual(self.runner.budget.state["ticks"], 0)


class RuntimeTests(unittest.TestCase):
    def test_cap_branch_return_and_new_namespace(self):
        from cap_harness.runtime import ProgramExecutor
        from cap_harness.registry import ToolRegistry
        runtime = ProgramExecutor(ToolRegistry())
        first = runtime.execute_program("def main():\n    value = 7\n    if value > 2:\n        return {'stage':'checked','value':value}\nmarker=11\nresult=main()")
        self.assertTrue(first.ok)
        self.assertEqual(first.result['stage'], 'checked')
        second = runtime.execute_program("result=marker")
        self.assertFalse(second.ok)

    def test_typed_array_contract_roundtrip(self):
        import numpy as np
        from cap_harness.contracts import Pose
        from actor.wire import encode, decode
        v = Pose(position=np.array([1.,2.,3.]), quaternion_wxyz=np.array([1.,0.,0.,0.]), frame="robot_base")
        restored = decode(encode(v))
        np.testing.assert_array_equal(restored.position, v.position)
        self.assertEqual(restored.frame, v.frame)
        with self.assertRaises(ValueError): decode({"type":"subprocess.Popen","fields":{}})


if __name__ == "__main__":
    unittest.main()
