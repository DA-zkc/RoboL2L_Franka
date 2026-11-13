"""Agent V lifecycle tests; review responses and robot outcomes are fixtures."""
import copy
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from acv.cli import main
from acv.loop import BranchStore, load_ref
from player import context
from tests import test_branch_loop as branch_fixtures
from tests import test_loop_player_integration as player_fixtures
from tests.family_helpers import family
from tests.player_helpers import PlayerCase


def review_response(request, decision="ACCEPT"):
    return {"request_id": request["request_id"], "decision": decision,
            "benefit_types": ["learning_behavior"] if decision == "ACCEPT" else [],
            "reason": "Fixture trace supports useful evidence handling; no outcome or transfer gain is claimed.",
            "evidence": [request["current_guided_evidence"][0]],
            "feedback": "Evidence handling was useful. Missing cost measurements remain unknown."}


class AgentVerifierLoopTests(unittest.TestCase):
    verifier_version = "agent-v1"
    response = branch_fixtures.BranchLoopTests.response
    submit = branch_fixtures.BranchLoopTests.submit

    def setUp(self):
        branch_fixtures.BranchLoopTests.setUp(self)
        collector = patch("acv.loop.v_metrics.collect", side_effect=self.measure)
        self.addCleanup(collector.stop)
        collector.start()

    @staticmethod
    def measure(manifest, dev_seeds, unseen_seeds):
        # Lifecycle tests isolate orchestration from separately tested raw-file accounting.
        core = copy.deepcopy(manifest["metrics"])
        solved = core["solve_iterations"]
        successes = core.pop("fixture_unseen_successes", len(unseen_seeds))
        cost = {"episodes": (solved or 8) * len(dev_seeds), "control_steps": 1000,
                "recorded_episodes": (solved or 8) * len(dev_seeds),
                "recorded_control_steps": 1000, "complete": True, "missing": []}
        return {**core, "solve_iterations_ok": solved <= 3 if solved is not None else None,
                "unseen": {"successes": successes, "trials": len(unseen_seeds), "per_seed": [
                    {"seed": seed, "success": index < successes, "steps_executed": 100}
                    for index, seed in enumerate(unseen_seeds)]},
                "costs": {"to_first_solve": cost if solved is not None else None,
                          "learning_total": cost}}

    def prepare_review(self, baseline=3, guided=3):
        number = self.store.status("b1")["round"]
        cycle = str(self.store._folder("b1", number) / "cycle")
        if number == 1:
            self.player.baselines[cycle] = branch_fixtures.result(baseline)
        self.player.guided_results[cycle] = branch_fixtures.result(guided)
        self.submit()
        state = self.store.verify("b1")
        return state, load_ref(state["rounds"][-1]["v_request"])

    def test_verify_waits_for_read_only_review_and_does_not_admit(self):
        state, request = self.prepare_review()
        self.assertEqual(state["phase"], "verifier")
        self.assertNotIn("verdict", state["rounds"][0])
        self.assertEqual(self.store.library(), [])
        self.assertEqual(self.store.verify("b1"), state)
        self.assertEqual(request["evidence_access"]["mode"], "read-only")
        self.assertTrue(request["evidence_access"]["host_enforcement_required"])
        self.assertEqual(request["evidence_access"]["write_paths"], [
            request["response_path"], str(Path(request["response_path"]).parent / "scratch")])
        self.assertTrue(request["model_contract"]["fresh_agent_session_required"])
        self.assertTrue(all(key.startswith("round-1/guided/") for key in request["current_guided_evidence"]))

    def assert_round_regression_rejected(self, baseline, guided):
        state, request = self.prepare_review(baseline, guided)
        measurements = load_ref(state["rounds"][0]["v_metrics"])
        self.assertIn("guided first-solve iterations exceed baseline", measurements["acceptance_blockers"])
        with self.assertRaisesRegex(ValueError, "first-solve iterations exceed"):
            self.store.submit_verdict("b1", review_response(request))
        self.assertEqual(self.store.status("b1"), state)
        self.assertEqual(self.store.library(), [])
        self.assertFalse((self.store._folder("b1", 1) / "verdict.json").exists())

    def test_two_to_three_is_rejected_despite_good_enough_band(self):
        self.assert_round_regression_rejected(2, 3)

    def test_four_to_five_is_rejected(self):
        self.assert_round_regression_rejected(4, 5)

    def test_unseen_regression_cannot_accept_but_review_can_inform_next_ac(self):
        cycle = str(self.store._folder("b1", 1) / "cycle")
        self.player.guided_results[cycle] = {**branch_fixtures.result(2), "fixture_unseen_successes": 1}
        self.submit()
        state = self.store.verify("b1")
        request = load_ref(state["rounds"][0]["v_request"])
        with self.assertRaisesRegex(ValueError, "unseen success rate is lower"):
            self.store.submit_verdict("b1", review_response(request))
        adjustment = review_response(request, "ADJUST")
        adjustment["feedback"] = "The guided run lost an unseen seed despite reaching development success sooner."
        revised = self.store.submit_verdict("b1", adjustment)
        self.assertEqual((revised["phase"], revised["round"]), ("ac", 2))
        next_request = load_ref(revised["rounds"][1]["ac_request"])
        self.assertEqual(load_ref(next_request["previous_verdict"])["feedback"], adjustment["feedback"])
        self.assertEqual(self.store.library(), [])

    def test_process_gain_on_ties_admits_original_guidance_once(self):
        state, request = self.prepare_review()
        candidate = state["rounds"][0]["candidate"]
        original = Path(candidate["path"]).read_bytes()
        response = review_response(request)
        accepted = self.store.submit_verdict("b1", response)
        self.assertEqual(accepted["phase"], "accepted")
        self.assertEqual(self.store.submit_verdict("b1", response), accepted)
        self.assertEqual(self.store.verify("b1"), accepted)
        entries = self.store.library()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["candidate"], candidate)
        self.assertEqual(entries[0]["guidance"], json.loads(original)["guidance"])
        self.assertEqual(entries[0]["benefit_types"], ["learning_behavior"])
        self.assertEqual(Path(candidate["path"]).read_bytes(), original)
        verdict = load_ref(accepted["rounds"][0]["verdict"])
        self.assertEqual(verdict["criterion"], "agent_review")
        self.assertEqual(verdict["baseline"]["solve_iterations"], verdict["guided"]["solve_iterations"])
        changed = {**response, "reason": "A different judgment."}
        with self.assertRaisesRegex(ValueError, "not waiting for V"):
            self.store.submit_verdict("b1", changed)

    def test_insufficient_preserves_pending_round_then_accepts(self):
        state, request = self.prepare_review()
        insufficient = review_response(request, "INSUFFICIENT")
        pending = self.store.submit_verdict("b1", insufficient)
        self.assertEqual((pending["phase"], pending["round"]), ("verifier", 1))
        self.assertNotIn("verdict", pending["rounds"][0])
        self.assertEqual(len(pending["rounds"][0]["v_responses"]), 1)
        self.assertEqual(self.store.submit_verdict("b1", insufficient), pending)
        self.assertEqual(self.store.library(), [])
        accepted = self.store.submit_verdict("b1", review_response(request))
        self.assertEqual(accepted["phase"], "accepted")
        self.assertEqual(len(accepted["rounds"][0]["v_responses"]), 2)
        self.assertEqual(self.store.submit_verdict("b1", insufficient), accepted)
        self.assertEqual(self.player.stage_calls, 1)

    def test_wrong_request_or_guidance_edit_cannot_submit(self):
        state, request = self.prepare_review()
        response = review_response(request)
        for bad in ({**response, "request_id": "wrong"},
                    {**response, "guidance": {"strategic": "Replace", "tactical": "Replace"}},
                    {**response, "guided": {"solve_iterations": 1}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.submit_verdict("b1", bad)
            self.assertEqual(self.store.status("b1"), state)
        self.assertEqual(self.store.library(), [])

    def test_tampered_candidate_metrics_prompt_and_raw_records_block_submission(self):
        state, request = self.prepare_review()
        round_ = state["rounds"][0]
        raw = next(iter(load_ref(round_["guided"])["files"].values()))
        for ref in (round_["candidate"], round_["v_metrics"], state["verifier_prompt"], raw):
            path = Path(ref["path"]); original = path.read_bytes()
            try:
                path.write_bytes(original + b"\nchanged")
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "changed"):
                    self.store.submit_verdict("b1", review_response(request))
            finally:
                path.write_bytes(original)
        self.assertEqual(self.store.status("b1"), state)
        self.assertEqual(self.store.submit_verdict("b1", review_response(request))["phase"], "accepted")

    def test_fixed_final_review_selects_better_behavior_over_fewer_iterations(self):
        self.store = BranchStore(self.root / "fixed-store", player=self.player)
        self.store.start("b1", self.family, self.ctx, "test-model", "high", fixed_rounds=2)
        state, first_request = self.prepare_review(baseline=3, guided=1)
        self.assertFalse(first_request["selection_required"])
        first_response = review_response(first_request)
        state = self.store.submit_verdict("b1", first_response)
        self.assertEqual((state["phase"], state["round"]), ("ac", 2))
        self.assertEqual(self.store.library(), [])
        self.assertEqual(self.store.submit_verdict("b1", first_response), state)
        state, final_request = self.prepare_review(guided=3)
        self.assertTrue(final_request["selection_required"])
        self.assertEqual(final_request["accepted_rounds"], [1])
        final_response = {**review_response(final_request), "best_round": 2,
                          "selection_reason": "The second candidate has stronger observed reasoning; both solve within three rounds."}
        accepted = self.store.submit_verdict("b1", final_response)
        self.assertEqual((accepted["phase"], accepted["best_round"]), ("accepted", 2))
        self.assertEqual(self.store.library()[0]["round"], 2)
        self.assertEqual(load_ref(accepted["selection"])["reason"], final_response["selection_reason"])

    def test_new_default_and_versionless_legacy_retry(self):
        fresh = self.store.start("default", self.family, self.ctx, "test-model", "high")
        self.assertEqual(fresh["verifier_version"], "agent-v1")
        self.assertEqual(self.store.start("default", self.family, self.ctx, "test-model", "high"), fresh)
        legacy = self.store.start("legacy", self.family, self.ctx, "test-model", "high", verifier_version="naive-v1")
        with self.store.transaction() as db:
            config, state = map(json.loads, db.execute("SELECT config,state FROM branches WHERE id='legacy'").fetchone())
            config.pop("verifier_version"); state.pop("verifier_version")
            db.execute("UPDATE branches SET config=?,state=? WHERE id='legacy'", (json.dumps(config), json.dumps(state)))
        retried = self.store.start("legacy", self.family, self.ctx, "test-model", "high")
        self.assertNotIn("verifier_version", retried)
        self.assertEqual(retried, {key: value for key, value in legacy.items() if key != "verifier_version"})
        with self.assertRaisesRegex(ValueError, "different frozen verifier"):
            self.store.start("legacy", self.family, self.ctx, "test-model", "high", verifier_version="agent-v1")

    def test_submit_verdict_cli_uses_the_same_frozen_review(self):
        _, request = self.prepare_review()
        response_path = self.root / "review.json"
        response_path.write_text(json.dumps(review_response(request)))
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["loop", "--root", str(self.store.root), "submit-verdict", "--branch", "b1",
                         "--response", str(response_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["phase"], "accepted")


class AgentVerifierPlayerIntegration(PlayerCase):
    program = player_fixtures.LoopPlayerIntegration.program
    finish = player_fixtures.LoopPlayerIntegration.finish
    point_to = player_fixtures.LoopPlayerIntegration.point_to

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
        self.store.start("branch", family(self.tmp, task=self.ctx.meta), ctx, "test-model", "high")
        (self.task / "task_analysis.md").write_text("scene analysis")

    def test_real_archive_measurement_and_process_review_without_simulation(self):
        self.finish()
        state = self.store.baseline_ready("branch")
        ac_request = load_ref(state["rounds"][0]["ac_request"])
        candidate = {"guidance": {"strategic": "Use existing evidence before selecting a trial.",
                                  "tactical": "Compare competing observable outcomes."},
                     "reconstruction": "Artificial fixture", "diagnosis": "Artificial fixture",
                     "audit": "Artificial fixture", "predictions": [
                         {"trigger": "uncertainty", "behavior": "observe", "evidence": "receipt"}] * 2}
        state = self.store.submit_ac("branch", {"request_id": ac_request["request_id"], "candidate": candidate},
                                     self.tmp / "guided-player")
        self.point_to(state["rounds"][0]["guided_handoff"]["player"])
        self.finish()
        state = self.store.verify("branch")
        self.assertEqual(state["phase"], "verifier")
        request = load_ref(state["rounds"][0]["v_request"])
        measurements = load_ref(request["metrics"])
        for player in ("baseline", "guided"):
            value = measurements[player]
            self.assertEqual(value["solve_iterations"], 1)
            self.assertTrue(value["solve_iterations_ok"])
            self.assertEqual(value["unseen"]["successes"], 2)
            self.assertEqual(value["costs"]["to_first_solve"]["episodes"], 15)
            self.assertIsNone(value["costs"]["to_first_solve"]["control_steps"])
            self.assertFalse(value["costs"]["to_first_solve"]["complete"])
        self.assertIsNone(measurements["paired_execution"]["mean_delta"])
        self.assertEqual(measurements["acceptance_blockers"], [])
        response = review_response(request)
        response["evidence"] = ["round-1/guided/player_events.jsonl"]
        accepted = self.store.submit_verdict("branch", response)
        self.assertEqual(accepted["phase"], "accepted")
        self.assertEqual(self.store.library()[0]["guidance"], candidate["guidance"])


if __name__ == "__main__":
    unittest.main()
