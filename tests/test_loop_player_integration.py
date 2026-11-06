"""Exercise full-development Player gates and AC handoffs on Linux; no simulator."""
import copy
import json
from pathlib import Path

from acv.loop import BranchStore, load_ref
from acv.outer import MetaLoop
from player import context
from player.journal import Ledger
from tests.player_helpers import PlayerCase
from tests import test_acv_campaign
from tests import test_meta_loop as meta_fixtures
from tests.family_helpers import family


class LoopPlayerIntegration(PlayerCase):
    def setUp(self):
        super().setUp()
        (self.task / "task_analysis.md").unlink()
        self.store = BranchStore(self.tmp / "branch-store")
        ctx = {"aspire_root": str(self.aspire), "run_root": str(self.run_root),
               "benchmark": self.ctx.benchmark, "suite": self.ctx.suite, "task_id": self.ctx.task_id, "gpu": "0"}
        settings = json.loads((self.run_root / "campaign.json").read_text())
        settings["dev_seeds"] = list(range(51, 66))
        (self.run_root / "campaign.json").write_text(json.dumps(settings))
        self.ctx = context.build(**ctx)
        self.store.start("branch", family(self.tmp, task=self.ctx.meta), ctx, "test-model", "high",
                         fixed_rounds=getattr(self, "fixed_rounds", None))
        (self.task / "task_analysis.md").write_text("scene analysis")

    def program(self, name, marker=""):
        marker = marker.replace("# PASS: 51,52,53,66,67", "# PASS: "+",".join(str(n) for n in range(51, 68)))
        return PlayerCase.program(self, name, marker)

    def finish(self, extra_attempt=False):
        if not extra_attempt:
            test_acv_campaign.CoachCycleTests.finish(self)
            return
        failed = self.program("v00_initial.py", "# PASS: ")
        self.pre_a("v00"); self.pre_b("v00", failed)
        self.launch("v00", failed); self.post("v00", "perception", verdict="miss")
        # Both attempts are full 15-seed development sweeps, including v00.
        test_acv_campaign.CoachCycleTests.finish(self, version="v01", targets="perception")

    def point_to(self, description):
        self.ctx = context.build(**description)
        self.run_root, self.task = self.ctx.run_root, self.ctx.task_dir
        self.task.mkdir(parents=True, exist_ok=True)
        (self.task / "code").mkdir(exist_ok=True)
        (self.task / "task_analysis.md").write_text("scene analysis")
        self.ledger = Ledger(self.task, self.ctx.meta)

    def test_real_player_handoff_revision_and_same_task_verification(self):
        self.finish();state = self.store.baseline_ready("branch")
        request = load_ref(state["rounds"][-1]["ac_request"])
        candidate = {"guidance": {"strategic": "Check prerequisites before a trial.",
                                  "tactical": "Use competing outcomes to decide the next trial."},
                     "reconstruction": "fixture", "diagnosis": "fixture", "audit": "PRIVATE_AUDIT",
                     "predictions": [{"trigger": "uncertainty", "behavior": "observe", "evidence": "receipt"}]*2}
        response = {"request_id": request["request_id"], "candidate": candidate}
        state = self.store.submit_ac("branch", response, self.tmp / "guided-1")
        self.point_to(state["rounds"][-1]["guided_handoff"]["player"])
        self.finish();state = self.store.verify("branch")
        verdict = load_ref(state["rounds"][0]["verdict"])
        self.assertEqual(verdict["baseline"]["solve_iterations"], 1)
        self.assertEqual(verdict["guided"]["solve_iterations"], 1)
        self.assertEqual(state["phase"], "ac")
        self.assertEqual(state["round"], 2)
        self.assertEqual(state["rounds"][1]["baseline"], state["rounds"][0]["baseline"])
        request = load_ref(state["rounds"][-1]["ac_request"])
        candidate["revision"] = {"parent_candidate_sha256": request["parent_candidate_sha256"],
            "failure_analysis": "No iteration reduction", "changes": "Narrow the trigger",
            "task_adaptation": "Account for the current baseline", "evidence": request["required_revision_evidence"]}
        state = self.store.submit_ac("branch", {"request_id": request["request_id"], "candidate": candidate}, self.tmp / "guided-2")
        prompt = Path(state["rounds"][-1]["guided_handoff"]["package"]).read_text()
        self.assertIn(candidate["guidance"]["strategic"], prompt)
        self.assertNotIn("PRIVATE_AUDIT", prompt)
        self.assertNotIn("Narrow the trigger", prompt)
        self.assertNotIn("SOURCE_SOLUTION_MARKER", prompt)
        self.assertEqual(state["rounds"][-1]["task"]["task_id"], 3)
        self.point_to(state["rounds"][-1]["guided_handoff"]["player"])
        self.finish()
        self.assertEqual(self.store.verify("branch")["phase"], "ac")

        self.assertEqual(self.store.library(), [])

    def test_real_adapter_acceptance_meta_tg_and_next_family_baseline(self):
        self.finish(extra_attempt=True)
        state = self.store.baseline_ready("branch")
        req = load_ref(state["rounds"][0]["ac_request"])
        candidate = {"guidance": {"strategic": "Check prerequisites.", "tactical": "Compare observations."},
                     "reconstruction": "Synthetic log", "diagnosis": "Synthetic diagnosis", "audit": "PRIVATE_AUDIT",
                     "predictions": [{"trigger": "uncertainty", "behavior": "observe", "evidence": "receipt"}]*2}
        state = self.store.submit_ac("branch", {"request_id": req["request_id"], "candidate": candidate}, self.tmp / "guided")
        self.point_to(state["rounds"][0]["guided_handoff"]["player"]); self.finish()
        state = self.store.verify("branch")
        self.assertEqual(state["phase"], "accepted")
        verdict = load_ref(state["rounds"][0]["verdict"])
        self.assertEqual((verdict["baseline"]["solve_iterations"], verdict["guided"]["solve_iterations"]), (2, 1))
        outer = MetaLoop(self.tmp / "branch-store")
        job = outer.coach_ready("branch")
        outer.submit_coach("branch", {"request_id": load_ref(job["coach_request"])["request_id"],
            "documents": {"learning.md": "PRIVATE_META: source-scoped hypothesis"}, "source_entry_ids": ["branch"],
            "change_summary": "First method", "unresolved_conflicts": []})
        self.catalog = [{"id": "source-1", "original_goal": "Place bowl on tray 1"},
                        {"id": "source-2", "original_goal": "Place bowl on tray 2"}]
        job = outer.tg_ready("branch", self.catalog, ["learning.md"])
        for method in ("coverage", "proposal", "selection"):
            result = getattr(meta_fixtures.MetaLoopTests, method)(self)
            result = json.loads(json.dumps(result).replace("b1", "branch"))
            job = outer.submit_tg("branch", {"request_id": load_ref(job["request"])["request_id"], "result": result})
        task = {**self.ctx.meta, "task_id": 4}
        delivery = {"request_id": load_ref(job["build_request"])["request_id"], "family": family(self.tmp, 2, task=task)}
        job = outer.deliver_family("branch", delivery, self.tmp / "next-baseline")
        self.assertEqual(job["phase"], "launched")
        child = self.store.status("branch-next")
        self.assertEqual(child["round"], 1); self.assertEqual(child["rounds"][0]["task"], task)
        prompt = Path(child["rounds"][0]["baseline_handoff"]["package"]).read_text()
        for private in ("PRIVATE_META", "PRIVATE_AUDIT", candidate["guidance"]["strategic"]):
            self.assertNotIn(private, prompt)
        self.point_to(child["rounds"][0]["context"])
        self.assertEqual(len(self.ctx.dev_seeds), 15)
        self.finish()
        self.assertEqual(self.store.baseline_ready("branch-next")["phase"], "ac")

    def test_incomplete_experience_does_not_poison_real_adapter_round(self):
        self.finish()
        state = self.store.baseline_ready("branch")
        request = load_ref(state["rounds"][0]["ac_request"])
        complete = {"guidance": {"strategic": "Prioritize task-level learning dependencies.",
                                  "tactical": "Use contrasting observations to select the next attempt."},
                    "reconstruction": "Synthetic source trajectory", "diagnosis": "Synthetic evidence",
                    "audit": "Fixture limitations", "predictions": [
                        {"trigger": "task entry", "behavior": "prioritize", "evidence": "PRE-A"},
                        {"trigger": "uncertain observation", "behavior": "compare", "evidence": "POST"}]}
        guided = self.tmp / "guided-after-evidence"
        for missing in (("strategic",), ("tactical",), ("strategic", "tactical")):
            candidate = copy.deepcopy(complete)
            for key in missing:
                candidate["guidance"][key] = f"NO_SUPPORTED_{key.upper()}_SKILL"
            candidate["predictions"] = [prediction for key, prediction in
                                       zip(("strategic", "tactical"), complete["predictions"]) if key not in missing]
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "not ready"):
                self.store.submit_ac("branch", {"request_id": request["request_id"], "candidate": candidate}, guided)
            current = self.store.status("branch")
            self.assertEqual((current["phase"], current["round"]), ("ac", 1))
            self.assertNotIn("candidate", current["rounds"][0])
            self.assertFalse(guided.exists())
            self.assertFalse((self.store._folder("branch", 1) / "ac/candidate.json").exists())
        state = self.store.submit_ac("branch", {"request_id": request["request_id"], "candidate": complete}, guided)
        self.assertEqual((state["phase"], state["round"]), ("guided", 1))
        self.point_to(state["rounds"][0]["guided_handoff"]["player"])
        self.finish()
        self.assertEqual(self.store.verify("branch")["phase"], "ac")


class FixedLoopPlayerIntegration(PlayerCase):
    fixed_rounds = 3
    program = LoopPlayerIntegration.program
    finish = LoopPlayerIntegration.finish
    point_to = LoopPlayerIntegration.point_to

    def setUp(self):
        # Reuse setup behavior without inheriting the default early-stop test cases.
        super().setUp()
        (self.task / "task_analysis.md").unlink()
        self.store = BranchStore(self.tmp / "branch-store")
        ctx = {"aspire_root": str(self.aspire), "run_root": str(self.run_root),
               "benchmark": self.ctx.benchmark, "suite": self.ctx.suite, "task_id": self.ctx.task_id, "gpu": "0"}
        settings = json.loads((self.run_root / "campaign.json").read_text())
        settings["dev_seeds"] = list(range(51, 66))
        (self.run_root / "campaign.json").write_text(json.dumps(settings))
        self.ctx = context.build(**ctx)
        self.store.start("branch", family(self.tmp, task=self.ctx.meta), ctx, "test-model", "high", fixed_rounds=3)
        (self.task / "task_analysis.md").write_text("scene analysis")

    def test_fixed_three_real_handoffs_keep_best_first_round_and_empty_inputs(self):
        from player import skill_library
        self.finish(extra_attempt=True)
        state = self.store.baseline_ready("branch")
        frozen = skill_library.load(self.ctx)["skill_library_sha"]
        for number in range(1, 4):
            req = load_ref(state["rounds"][-1]["ac_request"])
            candidate = {"guidance": {"strategic": "Establish dependencies using current observations.",
                                      "tactical": "Compare observable outcomes before changing the program."},
                         "reconstruction": "Synthetic baseline evidence", "diagnosis": "Synthetic limits",
                         "audit": "PRIVATE_AUDIT", "predictions": [
                             {"trigger": "uncertainty", "behavior": "observe", "evidence": "fixture"}]*2}
            if number > 1:
                candidate["revision"] = {"parent_candidate_sha256": req["parent_candidate_sha256"],
                    "failure_analysis": "Earlier gain has limits", "changes": "Retain supported parts",
                    "evidence": req["required_revision_evidence"]}
            state = self.store.submit_ac("branch", {"request_id": req["request_id"], "candidate": candidate},
                                         self.tmp / f"guided-{number}")
            handoff = state["rounds"][-1]["guided_handoff"]
            task = Path(handoff["player"]["run_root"]) / "libero-pro/libero_goal_swap/task_3"
            self.assertEqual(list((task / "code").iterdir()), [])
            self.assertFalse((task / "task_analysis.md").exists())
            prompt = Path(handoff["package"]).read_text()
            self.assertIn("## Initial Learning Plan and Adaptive Exploration", prompt)
            self.assertNotIn("PRIVATE_AUDIT", prompt)
            self.point_to(handoff["player"])
            self.assertEqual(list(skill_library.snapshot_path(self.ctx).iterdir()), [])
            self.assertEqual(skill_library.load(self.ctx)["skill_library_sha"], frozen)
            self.finish(extra_attempt=number > 1)
            state = self.store.verify("branch")
            if number < 3:
                self.assertEqual(state["phase"], "ac")
                self.assertEqual(self.store.library(), [])
        self.assertEqual((state["phase"], state["round"], state["best_round"]), ("accepted", 3, 1))
        self.assertEqual(len(state["rounds"]), 3)
        entry = self.store.library()[0]
        self.assertEqual(entry["candidate"], state["rounds"][0]["candidate"])
        self.assertEqual(entry["verdict"], state["rounds"][0]["verdict"])
        self.assertEqual(load_ref(state["rounds"][-1]["verdict"])["decision"], "ADJUST")
        self.assertEqual(self.store.verify("branch"), state)
