import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from acv.loop import BranchStore, load_ref
from tests.test_naive_verifier import result as metric_result
from tests.family_helpers import family

def result(solved=3, successes=10):
    return metric_result(solved, successes, trials=15)


class FakePlayer:
    """Artificial port fixture; deliberately does not launch a model/simulator."""
    def __init__(self):
        self.cycles = {};self.baselines = {};self.guided_results = {};self.stage_calls = 0;self.prepare_calls = 0

    def prepare(self, cycle, ctx, model, effort, campaign_settings=None):
        self.prepare_calls += 1
        ctx = dict(ctx);ctx["run_root"] = str(Path(ctx["run_root"]).resolve())
        task = {k: ctx[k] for k in ("benchmark", "suite", "task_id")}
        self.cycles[str(cycle)] = {"context": ctx, "task": task, "settings": campaign_settings or {"dev_seeds": list(range(51, 66)), "unseen_seeds": [66, 67], "heldout_count": 50},
                                   "handoff": {"fresh_agent_session_required": True}}
        return self.cycles[str(cycle)]

    def _result(self, cycle, role, value):
        data = self.cycles[str(cycle)];p = Path(data["context"]["run_root"]) / role
        p.mkdir(parents=True, exist_ok=True)
        log = p / "log.txt"
        if not log.exists(): log.write_text("Artificial " + role + " evidence for " + str(data["task"]))
        return {"metrics": value, "history": {"task": data["task"], "task_dir": str(p),
            "files": {"log.txt": hashlib.sha256(log.read_bytes()).hexdigest()}, "ledger_head": "fixture", "summary": {}}}

    def reuse_baseline(self, original, cycle):
        self.cycles[str(cycle)] = self.cycles[str(original)]
        self.baselines[str(cycle)] = self.baselines.get(str(original), result(3))

    def baseline(self, cycle): return self._result(cycle, "baseline", self.baselines.get(str(cycle), result(3)))
    def guided(self, cycle): return self._result(cycle, "guided", self.guided_results.get(str(cycle), result(3)))
    def validate_candidate(self, candidate):
        if set(candidate["guidance"]) != {"strategic", "tactical"}: raise ValueError("guidance contract")
    def stage(self, cycle, candidate, run_root):
        self.stage_calls += 1
        return {"fresh_agent_session_required": True, "run_root": str(run_root)}


class BranchLoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name);self.player = FakePlayer()
        self.store = BranchStore(self.root / "store", player=self.player)
        self.ctx = {"aspire_root": str(self.root / "ASPIRE"), "run_root": str(self.root / "baseline-1"),
                    "benchmark": "libero-pro", "suite": "family", "task_id": 1, "gpu": "0"}
        self.family = family(self.root)
        self.store.start("b1", self.family, self.ctx, "test-model", "high")

    def response(self):
        state = self.store.baseline_ready("b1");r = state["rounds"][-1];req = load_ref(r["ac_request"])
        candidate = {"guidance": {"strategic": "Check assumptions", "tactical": "Discriminate outcomes"},
                     "reconstruction": "fixture", "diagnosis": "fixture", "audit": "fixture", "predictions": []}
        if state["round"] > 1:
            candidate["revision"] = {"parent_candidate_sha256": req["parent_candidate_sha256"],
                "failure_analysis": "Earlier skill did not change the useful decision", "changes": "Revise trigger",
                "task_adaptation": "New baseline exposed a different ambiguity", "evidence": req["required_revision_evidence"]}
        return {"request_id": req["request_id"], "candidate": candidate}

    def submit(self, response=None):
        response = response or self.response();n = self.store.status("b1")["round"]
        return self.store.submit_ac("b1", response, self.root / f"guided-{n}")

    def test_first_round_gain_admits_exact_candidate_once(self):
        state = self.submit();cycle = self.store._folder("b1", 1) / "cycle"
        self.player.guided_results[str(cycle)] = result(2)
        accepted = self.store.verify("b1")
        self.assertEqual(accepted["phase"], "accepted")
        self.assertEqual(self.store.verify("b1"), accepted)
        entries = self.store.library();self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["candidate"], state["rounds"][0]["candidate"])
        self.assertEqual(self.player.prepare_calls, 1)

    def test_tie_revises_same_family_reusing_original_baseline(self):
        self.submit();state = self.store.verify("b1")
        self.assertEqual(state["phase"], "ac");self.assertEqual(state["round"], 2)
        self.assertEqual(self.store.verify("b1"), state)
        self.assertEqual(self.player.prepare_calls, 1)
        self.assertEqual(state["rounds"][1]["task"], state["rounds"][0]["task"])
        self.assertEqual(state["rounds"][1]["baseline"], state["rounds"][0]["baseline"])
        req = load_ref(state["rounds"][-1]["ac_request"])
        self.assertEqual(req["previous_guided"], state["rounds"][0]["guided"])
        self.assertEqual(req["previous_candidate"], state["rounds"][0]["candidate"])
        self.assertIsNone(state["tg_request"])
        self.submit()

    def test_ac_revision_must_bind_parent_and_three_inputs(self):
        self.submit();self.store.verify("b1");response = self.response()
        for field in ("parent_candidate_sha256", "failure_analysis", "changes", "evidence"):
            bad = copy.deepcopy(response);bad["candidate"]["revision"].pop(field)
            with self.assertRaises(ValueError): self.submit(bad)
        self.assertEqual(self.store.status("b1")["phase"], "ac")

    def test_five_total_rounds_discard_without_library_entry(self):
        for n in range(1, 6):
            self.submit();state = self.store.verify("b1")
            self.assertEqual(state["round"], min(n+1, 5))
            if n < 5:
                self.assertEqual(state["phase"], "ac")
        self.assertEqual(state["phase"], "discarded")
        self.assertEqual(load_ref(state["rounds"][-1]["verdict"])["decision"], "REFUSED")
        self.assertEqual(len(state["rounds"]), 5);self.assertEqual(self.store.library(), [])
        self.assertEqual(self.player.prepare_calls, 1)

    def test_fifth_round_gain_still_admits(self):
        for n in range(1, 6):
            self.submit()
            if n == 5: self.player.guided_results[str(self.store._folder("b1", n) / "cycle")] = result(1)
            state = self.store.verify("b1")

        self.assertEqual(state["phase"], "accepted")
        self.assertEqual(self.store.library()[0]["round"], 5)

    def test_mutated_original_baseline_cannot_be_used_for_later_v(self):
        self.submit();self.store.verify("b1")
        cycle = str(self.store._folder("b1", 2) / "cycle")
        self.submit();self.player.baselines[cycle] = result(6)
        with self.assertRaisesRegex(ValueError, "immutable artifact changed"):
            self.store.verify("b1")

    def test_both_budget_exhausted_can_admit_rate_gain(self):
        cycle = str(self.store._folder("b1", 1) / "cycle")
        self.player.baselines[cycle] = result(None, 1);self.player.guided_results[cycle] = result(None, 2)
        self.submit();self.assertEqual(self.store.verify("b1")["phase"], "accepted")

    def test_no_meta_job_before_acceptance(self):
        self.submit();self.store.verify("b1")
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM meta_jobs").fetchone()[0], 0)

    def test_changed_ac_request_rejected_and_stage_idempotent(self):
        response = self.response();bad = copy.deepcopy(response);bad["request_id"] = "old"
        with self.assertRaises(ValueError): self.submit(bad)
        self.submit(response);self.submit(response);self.assertEqual(self.player.stage_calls, 1)

    def test_incomplete_guided_keeps_current_round_pending(self):
        self.submit();cycle = str(self.store._folder("b1", 1) / "cycle")
        value = result();value["status"] = "interrupted";self.player.guided_results[cycle] = value
        with self.assertRaises(ValueError): self.store.verify("b1")
        self.assertEqual(self.store.status("b1")["phase"], "guided")
        self.assertEqual(self.store.library(), [])

    def test_archive_tampering_rejected(self):
        self.response();state = self.store.status("b1");manifest = load_ref(state["rounds"][0]["baseline"])
        Path(manifest["files"]["log.txt"]["path"]).write_text("tampered")
        with self.assertRaisesRegex(ValueError, "changed"): self.store.status("b1")

    def test_database_reopen_preserves_pending_work(self):
        self.submit();state = self.store.verify("b1")
        reopened = BranchStore(self.root / "store", player=self.player)
        self.assertEqual(reopened.status("b1"), state)

    def test_export_preserves_history_and_refuses_overwrite(self):
        self.submit();self.store.verify("b1")
        dest = self.root / "export";self.store.export("b1", dest)
        self.assertTrue((dest / "artifacts/round-01/verdict.json").exists())
        self.assertTrue((dest / "path-map.json").exists())
        with self.assertRaises(ValueError): self.store.export("b1", dest)
