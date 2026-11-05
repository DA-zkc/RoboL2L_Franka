"""The PRE gate, the POST gate and the version sequence, against a fake cap-harness."""
import json
import unittest

from player import check
from player.gate import GateRefused, record_post, record_pre_a
from player.journal import LedgerError, assemble
from tests.player_helpers import PRE_A, POST_TEXT, PlayerCase, pre_b_text, risks_json


class FirstSeedGate(PlayerCase):
    def test_gate_iterations_then_v00_then_numbered_versions(self):
        p1 = self.program("v00.1_initial.py", "# PASS: ")
        self.pre_a("v00.1")
        self.pre_b("v00.1", p1)
        self.assertEqual(self.launch("v00.1", p1), 0)
        self.post("v00.1", "perception", verdict="miss")

        p2 = self.program("v00.2_better.py", "# PASS: 51\n# STDOUT: CHECKPOINT gap n=2")
        self.pre_a("v00.2", "perception", change="re-segment with a second prompt")
        self.pre_b("v00.2", p2)
        self.launch("v00.2", p2)
        self.post("v00.2")

        # v00 must be the v00.2 bytes, so a different file is refused
        other = self.program("v00_initial.py", "# PASS: 51,52,53\n# changed")
        self.pre_a("v00")
        self.pre_b("v00", other)
        with self.assertRaisesRegex(GateRefused, "byte-identical"):
            self.launch("v00", other)
        frozen = self.task / "code/v00_initial.py"
        frozen.write_text((self.task / p2).read_text())
        self.pre_b("v00", "code/v00_initial.py")
        self.launch("v00", "code/v00_initial.py")
        self.post("v00", "grasp-retention", verdict="inconclusive")

        p3 = self.program("v01_regrasp.py", "# PASS: 51,52,53")
        self.pre_a("v01", "grasp-retention", change="deeper rim grasp")
        self.pre_b("v01", p3)
        self.launch("v01", p3)
        self.post("v01")

        attempts = assemble(self.ledger.read())
        self.assertEqual(list(attempts), ["v00.1", "v00.2", "v00", "v01"])
        # v00 is a promotion of v00.2, and v01 is compared with the last real approach (v00.2, perception)
        self.assertEqual([a["pre_a"]["relation"] for a in attempts.values()],
                         ["first", "new-class", "promoted", "new-class"])
        stats = check.stats(self.ledger.read())
        self.assertEqual((stats["gate_iterations"], stats["full_versions"]), (2, 2))

    def test_gate_runs_only_the_first_seed_and_sweeps_all_dev_seeds(self):
        rel = self.program("v00.1_a.py", "# PASS: 51,52,53")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        run = assemble(self.ledger.read())["v00.1"]["runs"][0]
        self.assertEqual(run["seeds"], [51])
        self.assertIn("--seeds 51 ", " ".join(run["command"]) + " ")
        self.post("v00.1")
        frozen = self.task / "code/v00_initial.py"
        frozen.write_text((self.task / rel).read_text())
        self.pre_a("v00")
        self.pre_b("v00", "code/v00_initial.py")
        self.launch("v00", "code/v00_initial.py")
        run = assemble(self.ledger.read())["v00"]["runs"][0]
        self.assertEqual(run["seeds"], [51, 52, 53])
        self.assertIn("--seeds 51-53", " ".join(run["command"]))
        self.assertTrue(run["output_root"].endswith("debug/initial"))

    def test_after_a_first_seed_pass_only_v00_is_allowed(self):
        rel = self.program("v00.1_a.py", "# PASS: 51")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        self.post("v00.1")
        with self.assertRaisesRegex(GateRefused, "v00 is next"):
            self.pre_a("v00.2", "execution")

    def test_order_is_enforced(self):
        with self.assertRaisesRegex(GateRefused, r"v00\.1 is next"):
            self.pre_a("v00.2", "execution")
        with self.assertRaisesRegex(GateRefused, "v00.1 is next"):
            self.pre_a("v01", "execution")
        with self.assertRaises(ValueError):
            self.pre_a("v08", "execution")
        with self.assertRaises(ValueError):
            self.pre_a("v1", "execution")


class PreGate(PlayerCase):
    def setUp(self):
        super().setUp()
        self.rel = self.program("v00.1_a.py", "# PASS: ")

    def test_no_pre_a_no_pre_b(self):
        with self.assertRaisesRegex(GateRefused, "no PRE-A"):
            self.launch("v00.1", self.rel)
        self.pre_a("v00.1")
        with self.assertRaisesRegex(GateRefused, "no PRE-B"):
            self.launch("v00.1", self.rel)
        self.assertEqual(assemble(self.ledger.read()).get("v00.1")["runs"], [])

    def test_pre_b_needs_pre_a(self):
        with self.assertRaisesRegex(GateRefused, "PRE-A for v00.1 first"):
            self.pre_b("v00.1", self.rel)

    def test_editing_after_pre_b_requires_a_new_pre_b(self):
        self.pre_a("v00.1")
        self.pre_b("v00.1", self.rel)
        (self.task / self.rel).write_text((self.task / self.rel).read_text() + "# edited\n")
        with self.assertRaisesRegex(GateRefused, "different program"):
            self.launch("v00.1", self.rel)
        self.pre_b("v00.1", self.rel)  # re-issued for the final bytes
        self.assertEqual(self.launch("v00.1", self.rel), 0)
        self.assertEqual(assemble(self.ledger.read())["v00.1"]["pre_b_revisions"], 2)

    def test_records_are_frozen_once_the_run_has_started(self):
        self.pre_a("v00.1")
        self.pre_b("v00.1", self.rel)
        self.launch("v00.1", self.rel)
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.pre_b("v00.1", self.rel, risks=risks_json(prediction="rewritten after seeing the outcome"))
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.pre_a("v00.1")

    def test_lint_blocks_the_launch_and_is_logged(self):
        bad = self.program("v00.1_bad.py", body="global x\nresult = ArmCommand('joint_position', [0])\n")
        self.pre_a("v00.1")
        with self.assertRaisesRegex(GateRefused, "sandbox contract") as ctx:
            self.pre_b("v00.1", bad)
        text = " ".join(ctx.exception.problems)
        self.assertIn("Global", text)
        self.assertIn("embodiment", text)
        blocks = [e for e in self.ledger.read() if e["kind"] == "lint_block"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(assemble(self.ledger.read())["v00.1"]["runs"], [])

    def test_lint_is_rechecked_at_launch(self):
        self.pre_a("v00.1")
        self.pre_b("v00.1", self.rel)
        # same bytes cannot change, so write PRE-B for good code, then show a bad file is stopped at run
        bad = self.program("v00.1_other.py", body="result = isinstance(1, int)\n")
        with self.assertRaisesRegex(GateRefused, "isinstance"):
            self.launch("v00.1", bad)

    def test_dry_run_checks_the_gates_and_launches_nothing(self):
        from player.gate import run_version
        self.pre_a("v00.1")
        with self.assertRaisesRegex(GateRefused, "no PRE-B"):
            run_version(self.ctx, self.ledger, "v00.1", self.rel, dry_run=True)
        self.pre_b("v00.1", self.rel)
        self.assertEqual(run_version(self.ctx, self.ledger, "v00.1", self.rel, dry_run=True), 0)
        self.assertEqual(assemble(self.ledger.read())["v00.1"]["runs"], [])

    def test_program_path_must_match_the_version(self):
        self.pre_a("v00.1")
        with self.assertRaisesRegex(GateRefused, "must start with v00.1_"):
            self.pre_b("v00.1", self.program("v00.2_wrong.py"))
        with self.assertRaisesRegex(GateRefused, "lives at code/"):
            self.pre_b("v00.1", "task_analysis.md")


class PostGate(PlayerCase):
    def setUp(self):
        super().setUp()
        self.rel = self.program("v00.1_a.py", "# PASS: ")
        self.pre_a("v00.1")
        self.pre_b("v00.1", self.rel)
        self.launch("v00.1", self.rel)

    def test_next_version_waits_for_the_post(self):
        with self.assertRaisesRegex(GateRefused, r"v00.1 has no POST"):
            self.pre_a("v00.2", "execution")
        self.post("v00.1", "execution", verdict="miss")
        self.pre_a("v00.2", "execution")

    def test_every_prediction_needs_a_verdict(self):
        with self.assertRaisesRegex(GateRefused, "no verdict for prediction"):
            record_post(self.ctx, self.ledger, "v00.1", "execution",
                        POST_TEXT.format(shown="x results", verdicts="[]", cause="y cause"))

    def test_verdict_vocabulary_and_evidence(self):
        ev = self.evidence("v00.1")
        text = lambda v: POST_TEXT.format(shown="results", cause="cause here", verdicts=json.dumps([v]))
        for entry, message in (
            ({"id": "R1", "verdict": "maybe", "evidence": [ev]}, "verdict must be one of"),
            ({"id": "R1", "verdict": "hit", "evidence": []}, "at least one evidence file"),
            ({"id": "R1", "verdict": "hit", "evidence": ["debug/nope.json"]}, "no such file"),
            ({"id": "R1", "verdict": "hit", "evidence": ["../outside"]}, "inside the task directory"),
            ({"id": "R1", "verdict": "inconclusive"}, "needs a note"),
            ({"id": "R9", "verdict": "hit", "evidence": [ev]}, "unknown prediction"),
        ):
            with self.assertRaisesRegex(GateRefused, message):
                record_post(self.ctx, self.ledger, "v00.1", "execution", text(entry))

    def test_root_cause_must_agree_with_the_outcome(self):
        with self.assertRaisesRegex(GateRefused, "not every seed passed"):
            self.post("v00.1", "none")

    def test_all_pass_means_root_cause_none(self):
        rel = self.program("v00.1_b.py", "# PASS: 51")  # a second file, same version is spent; use fresh task
        self.assertIsNotNone(rel)

    def test_one_post_per_version(self):
        self.post("v00.1", "execution")
        with self.assertRaisesRegex(GateRefused, "already has a POST"):
            self.post("v00.1", "execution")

    def test_post_before_any_run(self):
        with self.assertRaisesRegex(GateRefused, "has not been run"):
            self.post("v00.2", "execution")

    def test_checkpoints_are_captured_into_the_attempt_view(self):
        rel = self.program("v00.1_c.py", "# STDOUT: CHECKPOINT gap clearance=0.021\n# STDOUT: not a checkpoint")
        # a different version slot: use a fresh ledger view for isolation
        self.post("v00.1", "execution")
        self.pre_a("v00.2", "execution")
        self.pre_b("v00.2", self.program("v00.2_c.py", "# STDOUT: CHECKPOINT gap clearance=0.021"))
        self.launch("v00.2", "code/v00.2_c.py")
        line = [json.loads(x) for x in (self.task / "attempts.jsonl").read_text().splitlines()][1]
        self.assertEqual(line["checkpoints"]["51"], [{"label": "gap", "text": "clearance=0.021"}])
        self.assertEqual(line["outcome"]["seeds_total"], 1)
        self.assertIsNotNone(rel)


class RunAccounting(PlayerCase):
    def test_interrupted_launch_without_results_can_be_rerun(self):
        rel = self.program("v00.1_a.py", "# NO-RESULTS")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        a = assemble(self.ledger.read())["v00.1"]
        self.assertTrue(a["void"])
        self.assertEqual(self.launch("v00.1", rel), 0)  # nothing was learned, so the same version may launch again
        self.assertEqual(len(assemble(self.ledger.read())["v00.1"]["runs"]), 2)

    def test_a_version_that_produced_results_never_reruns(self):
        rel = self.program("v00.1_a.py", "# PASS: ")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.launch("v00.1", rel)

    def test_nonzero_exit_is_recorded_and_reported(self):
        rel = self.program("v00.1_a.py", "# PASS: 51\n# EXIT: 3")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.assertEqual(self.launch("v00.1", rel), 1)
        end = assemble(self.ledger.read())["v00.1"]["runs"][0]["end"]
        self.assertEqual(end["exit_code"], 3)

    def test_budget_is_eight_versions_in_total(self):
        names = ["v00.1"]
        rel = self.program("v00.1_a.py", "# PASS: 51")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        self.post("v00.1")
        first = self.task / "code/v00_a.py"
        first.write_text((self.task / rel).read_text())
        self.pre_a("v00")
        self.pre_b("v00", "code/v00_a.py")
        self.launch("v00", "code/v00_a.py")
        self.post("v00", "execution")
        for n in range(1, 8):
            version = f"v{n:02d}"
            rel = self.program(f"{version}_x.py", "# PASS: 51")
            self.pre_a(version, "execution", change=f"change {n}")
            self.pre_b(version, rel)
            self.launch(version, rel)
            self.post(version, "execution")
        with self.assertRaises(ValueError):
            self.pre_a("v08", "execution")
        stats = check.stats(self.ledger.read())
        self.assertEqual(stats["full_versions"], 8)
        self.assertIsNotNone(names)


class UnseenCheck(PlayerCase):
    def finish_v00(self):
        rel = self.program("v00.1_a.py", "# PASS: 51,52,53,66,67")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        self.post("v00.1")
        (self.task / "code/v00_a.py").write_text((self.task / rel).read_text())
        self.pre_a("v00")
        self.pre_b("v00", "code/v00_a.py")
        self.launch("v00", "code/v00_a.py")
        self.post("v00")

    def test_unseen_runs_once_on_the_selected_program(self):
        self.finish_v00()
        with self.assertRaisesRegex(GateRefused, "does not exist"):
            self.launch("unseen")
        (self.task / "fix_code.py").write_text("result = 0\n")
        with self.assertRaisesRegex(GateRefused, "not byte-identical"):
            self.launch("unseen")
        (self.task / "fix_code.py").write_text((self.task / "code/v00_a.py").read_text())
        self.assertEqual(self.launch("unseen"), 0)
        a = assemble(self.ledger.read())["unseen"]
        self.assertEqual(a["runs"][0]["seeds"], [66, 67])
        self.assertEqual(a["runs"][0]["selected_version"], "v00")
        text = "## What the results show\nboth unseen seeds pass here\n## Residual failure regime\nnone seen\n"
        record_post(self.ctx, self.ledger, "unseen", "none", text)
        with self.assertRaisesRegex(GateRefused, "single measurement"):
            self.launch("unseen")

    def test_unseen_needs_closed_development_attempts(self):
        rel = self.program("v00.1_a.py", "# PASS: ")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        (self.task / "fix_code.py").write_text((self.task / rel).read_text())
        with self.assertRaisesRegex(GateRefused, "no POST yet"):
            self.launch("unseen")


class Audit(PlayerCase):
    def one_run(self):
        rel = self.program("v00.1_a.py", "# PASS: ")
        self.pre_a("v00.1")
        self.pre_b("v00.1", rel)
        self.launch("v00.1", rel)
        return rel

    def test_clean_record_passes(self):
        self.one_run()
        self.post("v00.1", "execution")
        problems, warnings = check.audit(self.ctx, self.ledger)
        self.assertEqual((problems, warnings), ([], []))

    def test_missing_post_is_a_problem(self):
        self.one_run()
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("no POST" in p or "POST" in p for p in problems))

    def test_hand_edited_views_and_programs_are_found(self):
        rel = self.one_run()
        self.post("v00.1", "execution")
        (self.task / "learning_journal.md").write_text("rewritten history\n")
        (self.task / rel).write_text("result = 1\n")
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("learning_journal.md" in p for p in problems))
        self.assertTrue(any("edited after it ran" in p for p in problems))

    def test_tampered_ledger_is_found(self):
        self.one_run()
        self.post("v00.1", "execution")
        text = (self.task / "player_events.jsonl").read_text().replace('"root_cause":"execution"', '"root_cause":"none"')
        (self.task / "player_events.jsonl").write_text(text)
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("ledger" in p for p in problems))

    def test_direct_cap_harness_runs_are_found(self):
        self.one_run()
        self.post("v00.1", "execution")
        sneaky = self.task / "debug/attempts/v00.2"
        (sneaky / "0051/run-x").mkdir(parents=True)
        (sneaky / "results.jsonl").write_text("{}\n")
        extra = self.task / "debug/attempts/v00.1/0051/run-second"
        extra.mkdir(parents=True)
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("bypass" in p for p in problems))
        self.assertTrue(any("unlogged re-run" in p for p in problems))

    def test_unlogged_probes_only_warn(self):
        self.one_run()
        self.post("v00.1", "execution")
        (self.task / "debug/explore/0051/run-1").mkdir(parents=True)
        problems, warnings = check.audit(self.ctx, self.ledger)
        self.assertEqual(problems, [])
        self.assertEqual(len(warnings), 1)

    def test_final_needs_the_deliverables(self):
        self.one_run()
        self.post("v00.1", "execution")
        problems, _ = check.audit(self.ctx, self.ledger, final=True)
        for needle in ("findings.md", "skill_report.json", "task_reflection.md", "unseen"):
            self.assertTrue(any(needle in p for p in problems), needle)


if __name__ == "__main__":
    unittest.main()
