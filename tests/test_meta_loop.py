import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from acv.outer import MetaLoop
from acv.loop import load_ref
from tests import test_branch_loop as fixtures
from tests.family_helpers import family


class MetaLoopTests(unittest.TestCase):
    response = fixtures.BranchLoopTests.response
    submit = fixtures.BranchLoopTests.submit

    def setUp(self):
        auto = patch("acv.loop.BranchStore._auto_coach")
        auto.start(); self.addCleanup(auto.stop)
        fixtures.BranchLoopTests.setUp(self)
        self.submit()
        cycle = str(self.store._folder("b1", 1) / "cycle")
        self.player.guided_results[cycle] = fixtures.result(2)
        self.accepted = self.store.verify("b1")
        self.outer = MetaLoop(self.root / "store", player=self.player)
        self.catalog = [{"id": "source-1", "original_goal": self.family["goal"]},
                        {"id": "source-2", "original_goal": "Place bowl on tray 2"}]

    def coach_response(self):
        state = self.outer.coach_ready("b1")
        return {"request_id": load_ref(state["coach_request"])["request_id"],
                "documents": {"learning.md": "# Source-scoped methods\nBased on b1; transfer unverified."},
                "source_entry_ids": ["b1"], "change_summary": "Add first accepted method", "unresolved_conflicts": []}

    def ready_tg(self):
        self.outer.submit_coach("b1", self.coach_response())
        return self.outer.tg_ready("b1", self.catalog, ["learning.md"])

    def answer(self, result):
        state = self.outer.status("b1")
        return self.outer.submit_tg("b1", {"request_id": load_ref(state["request"])["request_id"], "result": result})

    def coverage(self, questions=True):
        return {"status": "analysis", "coverage": {"strategic": [], "tactical": []}, "missing_information": [],
                "learning_questions": [{"issue_id": "Q1", "meta_type": "strategic", "learning_question": "Does prerequisite checking transfer?",
                    "evidence_status": "scope_boundary", "supporting_refs": ["ac:b1:1"], "counterevidence_or_alternatives": [],
                    "potential_experience_value": "Test scope", "relevant_task_conditions": ["A distinct prerequisite"],
                    "overlap_with_active_loops": {"summary": "None", "supporting_refs": []}, "uncertainty": "Unverified transfer"}] if questions else []}

    def proposal(self, candidates=True):
        return {"status": "proposed" if candidates else "no_grounded_candidates", "limitations": [], "candidates": [{
            "candidate_id": "C1", "source_task_id": "source-2", "task_goal": self.catalog[1]["original_goal"],
            "linked_issue_ids": ["Q1"], "meta_type": "strategic", "learning_opportunity": "Check prerequisite boundary",
            "potential_experience_value": "Possible extension", "required_conditions": ["Same complete goal"],
            "difference_from_prior_and_active_work": "New prerequisite", "supporting_refs": ["ac:b1:1", "meta:1:learning.md"],
            "uncertainty": "Only hypothesis"}] if candidates else []}

    def selection(self, selected=True):
        return {"status": "selected" if selected else "no_selection", "selected": [{"candidate_id": "C1",
            "source_task_id": "source-2", "linked_issue_ids": ["Q1"], "why_now": "Grounded extra scope",
            "supporting_refs": ["Q1"], "uncertainty": "Hypothesis"}] if selected else [],
            "candidate_reviews": [{"candidate_id": "C1", "disposition": "selected", "reason": "Opportunity",
                                    "supporting_refs": ["Q1"]}] if selected else [],
            "set_rationale": "One sequential slot", "unfilled_reason": "" if selected else "No grounded additional task",
            "missing_information": []}

    def to_build(self):
        self.ready_tg(); self.answer(self.coverage()); self.answer(self.proposal())
        return self.answer(self.selection())

    def delivery(self):
        job = self.to_build()
        return {"request_id": load_ref(job["build_request"])["request_id"], "family": family(self.root, 2)}

    def test_acceptance_atomically_queues_one_coach_job(self):
        self.store.verify("b1")
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM admissions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM meta_jobs").fetchone()[0], 1)
        self.assertEqual(self.outer.status("b1")["phase"], "coach_pending")

    def test_coach_failure_keeps_admission_and_pending_request(self):
        response = self.coach_response(); response["source_entry_ids"] = []
        with self.assertRaises(ValueError): self.outer.submit_coach("b1", response)
        self.assertEqual(len(self.store.library()), 1)
        self.assertEqual(self.outer.status("b1")["phase"], "coach")
        with self.assertRaises(ValueError): self.outer.tg_index("b1")

    def test_coach_replay_and_meta_provenance(self):
        response = self.coach_response()
        job = self.outer.submit_coach("b1", response)
        self.assertEqual(self.outer.submit_coach("b1", response), job)
        meta = load_ref(job["meta"])
        self.assertEqual(meta["version"], 1); self.assertEqual(meta["source_entries"]["b1"], self.accepted["admission"])
        bad = copy.deepcopy(response); bad["documents"]["learning.md"] = "Different"
        with self.assertRaises(ValueError): self.outer.submit_coach("b1", bad)

    def test_selected_meta_and_original_tg_input_names_are_rendered(self):
        job = self.ready_tg(); snapshot = load_ref(job["snapshot"])
        prompt = Path(load_ref(job["request"])["prompt"]["path"]).read_text(encoding="utf-8")
        self.assertIn("Source-scoped methods", prompt)
        self.assertEqual(snapshot["family_contract"]["seed_count"], 15)
        self.assertIn("A2A never changes", Path("acv/outer_prompts/propose.md").read_text())
        for key in ("research_contract", "task_space", "ac_experiences", "feedback_summaries", "task_history"):
            self.assertIn(key, snapshot); self.assertNotIn("{"+key+"}", prompt)
        self.assertIn("meta:1:learning.md", snapshot["registry"])
        self.assertEqual(self.outer.tg_index("b1")["meta_documents"], ["learning.md"])

    def test_unknown_meta_and_unbound_stage_response_reject(self):
        self.outer.submit_coach("b1", self.coach_response())
        with self.assertRaises(ValueError): self.outer.tg_ready("b1", self.catalog, ["unknown.md"])
        self.outer.tg_ready("b1", self.catalog, [])
        with self.assertRaises(ValueError): self.outer.submit_tg("b1", {"request_id": "wrong", "result": self.coverage()})

    def test_upstream_reference_goal_and_eligibility_checks_apply(self):
        self.ready_tg(); self.answer(self.coverage())
        for field, value in (("source_task_id", "source-1"), ("task_goal", "Weakened goal"), ("supporting_refs", ["invented"])):
            proposal = self.proposal(); proposal["candidates"][0][field] = value
            with self.assertRaises(ValueError): self.answer(proposal)
        self.assertEqual(self.outer.status("b1")["phase"], "propose")

    def test_three_stages_stop_with_reason_without_build_or_new_p(self):
        self.ready_tg(); self.answer(self.coverage(False)); self.answer(self.proposal(False))
        job = self.answer(self.selection(False))
        self.assertEqual(job["phase"], "stopped")
        self.assertEqual(job["stop_reason"], "No grounded additional task")
        self.assertNotIn("build_request", job); self.assertEqual(self.player.prepare_calls, 1)

    def test_insufficient_information_waits_and_explicit_retry_retains_history(self):
        first = self.ready_tg()
        response = self.coverage(False); response.update(status="insufficient_information", missing_information=["Missing support details"])
        job = self.answer(response); self.assertEqual(job["phase"], "waiting")
        second = self.outer.tg_ready("b1", self.catalog, [])
        self.assertEqual(second["attempt"], 2)
        self.assertTrue(Path(first["snapshot"]["path"]).exists())
        self.assertEqual(self.player.prepare_calls, 1)

    def test_selected_registered_family_starts_new_a2a_baseline_once(self):
        response = self.delivery()
        job = self.outer.deliver_family("b1", response, self.root / "next-baseline")
        self.assertEqual(job["phase"], "launched")
        child = self.store.status("b1-next")
        self.assertEqual(child["phase"], "baseline"); self.assertEqual(child["round"], 1)
        self.assertEqual(child["source_task_id"], "source-2")
        self.assertEqual(self.player.prepare_calls, 2)
        self.assertEqual(self.outer.deliver_family("b1", response, self.root / "next-baseline"), job)
        self.assertEqual(self.player.prepare_calls, 2)
        # The baseline handoff exposes only Player inputs, not TG/C private text.
        self.assertNotIn("learning.md", json.dumps(child["rounds"][0]["baseline_handoff"]))

    def test_generation_mismatch_stays_pending_without_new_branch(self):
        response = self.delivery(); response["family"]["source_task_id"] = "source-99"
        with self.assertRaises(ValueError): self.outer.deliver_family("b1", response, self.root / "next")
        self.assertEqual(self.outer.status("b1")["phase"], "build")
        self.assertEqual(self.player.prepare_calls, 1)

    def test_invalid_seed_delivery_does_not_seal_unrecoverable_intent(self):
        response = self.delivery(); response["family"] = family(self.root, 2, first_seed=66)
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.outer.deliver_family("b1", response, self.root / "next")
        self.assertEqual(self.outer.status("b1")["phase"], "build")
        response["family"] = family(self.root, 2)
        self.assertEqual(self.outer.deliver_family("b1", response, self.root / "next")["phase"], "launched")

    def test_existing_baseline_directory_is_preserved(self):
        response = self.delivery(); dest = self.root / "existing"; dest.mkdir()
        (dest / "manual.txt").write_text("user data")
        with self.assertRaisesRegex(ValueError, "must be new"):
            self.outer.deliver_family("b1", response, dest)
        self.assertEqual((dest / "manual.txt").read_text(), "user data")
        self.assertEqual(list(dest.iterdir()), [dest / "manual.txt"])
        self.assertEqual(self.outer.status("b1")["phase"], "build")

    def test_crash_after_delivery_intent_recovers_without_new_decision(self):
        response = self.delivery()
        with patch.object(self.outer.store, "start", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError): self.outer.deliver_family("b1", response, self.root / "next")
        self.assertEqual(self.outer.status("b1")["phase"], "launch_pending")
        reopened = MetaLoop(self.root / "store", player=self.player)
        self.assertEqual(reopened.deliver_family("b1", response, self.root / "next")["phase"], "launched")

    def test_second_admission_reads_previous_meta_and_requires_explained_removal(self):
        response = self.delivery(); self.outer.deliver_family("b1", response, self.root / "next")
        state = self.store.baseline_ready("b1-next")
        req = load_ref(state["rounds"][0]["ac_request"])
        candidate = load_ref(self.accepted["rounds"][0]["candidate"])
        self.store.submit_ac("b1-next", {"request_id": req["request_id"], "candidate": candidate}, self.root / "next-guided")
        self.player.guided_results[str(self.store._folder("b1-next", 1) / "cycle")] = fixtures.result(1)
        from tests.test_v_review import measurement
        def measured(manifest, *_):
            return {**manifest["metrics"], **measurement(manifest["metrics"]["solve_iterations"]), "costs": {}}
        with patch("acv.loop.v_metrics.collect", side_effect=measured):
            state = self.store.verify("b1-next")
        review = load_ref(state["rounds"][0]["v_request"])
        self.store.submit_verdict("b1-next", {
            "request_id": review["request_id"], "decision": "ACCEPT", "benefit_types": ["learning_behavior"],
            "reason": "Synthetic process benefit; no outcome claim.",
            "evidence": [review["current_guided_evidence"][0]], "feedback": "Retain supported evidence handling."})
        job = self.outer.coach_ready("b1-next"); req = load_ref(job["coach_request"])
        self.assertEqual(req["previous_meta"]["version"], 1)
        result = {"request_id": req["request_id"], "documents": {"new.md": "New method"}, "source_entry_ids": ["b1-next"],
                  "change_summary": "Replace", "unresolved_conflicts": []}
        with self.assertRaisesRegex(ValueError, "removed"): self.outer.submit_coach("b1-next", result)
        result.update(removed_documents={"learning.md": "Merged into new.md"}, removed_sources={"b1": "Superseded scope; old revision retains source"})
        job = self.outer.submit_coach("b1-next", result)
        self.assertEqual(load_ref(job["meta"])["version"], 2)

    def test_export_contains_meta_and_tg_artifacts(self):
        self.ready_tg(); dest = self.root / "export"
        self.store.export("b1", dest)
        self.assertTrue((dest / "artifacts/outer/meta/revision.json").is_file())
        self.assertTrue((dest / "artifacts/outer/tg-01/coverage/request.json").is_file())
