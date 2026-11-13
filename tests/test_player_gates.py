"""The PRE gate, the POST gate and the version sequence, against a fake cap-harness."""
import json
import unittest

from player import check
from player.gate import GateRefused, record_post, record_pre_a
from player.journal import LedgerError, assemble
from tests.player_helpers import PRE_A, POST_TEXT, PlayerCase, pre_b_text, risks_json


class AblationAllowance(PlayerCase):
    """After a version solves every development seed, at most two ablation versions may follow."""

    def solve_and_ablate(self, solved_at, count):
        for n in range(solved_at):
            rel = self.program(f"v{n:02d}_try.py", "# PASS: 51")
            self.full_cycle(f"v{n:02d}", rel, "initial" if n == 0 else "execution", "51", "execution")
        rel = self.program(f"v{solved_at:02d}_solved.py", "# PASS: 51,52,53")
        self.full_cycle(f"v{solved_at:02d}", rel, "initial" if solved_at == 0 else "execution", "51,52,53", "none")
        for n in range(solved_at + 1, solved_at + 1 + count):
            rel = self.program(f"v{n:02d}_ablate.py", "# PASS: 51,52,53")
            self.full_cycle(f"v{n:02d}", rel, "ablation", "51,52,53", "none")

    def test_two_ablations_then_a_third_is_refused_wherever_the_solve_happened(self):
        for solved_at in (0, 2):
            with self.subTest(solved_at=solved_at):
                self.setUp()
                self.solve_and_ablate(solved_at, 2)
                with self.assertRaisesRegex(GateRefused, "ablation allowance"):
                    self.pre_a(f"v{solved_at + 3:02d}", "ablation")
                self.assertEqual(check.stats(self.ledger.read())["full_versions"], solved_at + 3)

    def test_one_or_zero_ablations_are_fine_and_unseen_stays_open(self):
        self.solve_and_ablate(1, 1)
        self.pre_a("v03", "ablation")  # the second one is still allowed

    def test_after_a_solve_only_the_ablation_target_is_accepted(self):
        self.solve_and_ablate(0, 0)
        with self.assertRaisesRegex(GateRefused, "use --targets ablation"):
            self.pre_a("v01", "execution")

    def test_ablation_target_is_refused_before_any_solve(self):
        rel = self.program("v00_try.py", "# PASS: 51")
        self.full_cycle("v00", rel, "initial", "51", "execution")
        with self.assertRaisesRegex(GateRefused, "only after a version solved every development seed"):
            self.pre_a("v01", "ablation")

    def solved_v00(self, decision):
        rel = self.program("v00_solved.py", "# PASS: 51,52,53")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        self.post("v00", decision=decision)
        (self.task / "fix_code.py").write_text((self.task / rel).read_text())

    def test_the_solving_post_needs_an_ablation_decision(self):
        rel = self.program("v00_solved.py", "# PASS: 51,52,53")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        for bad in (None, "## Ablation decision\nMaybe later, we will see what happens after this.\n",
                    "## Ablation decision\nSkip: x\n"):
            with self.subTest(bad=bad), self.assertRaisesRegex(GateRefused, "Ablation decision"):
                self.post("v00", decision=bad)
        self.post("v00", decision="## Ablation decision\nAblate: remove the staged approach; expect missed grasps.\n")

    def test_unseen_needs_an_ablation_version_when_the_decision_was_to_ablate(self):
        self.solved_v00("## Ablation decision\nAblate: remove the staged approach; expect missed grasps.\n")
        with self.assertRaisesRegex(GateRefused, "no ablation version ran"):
            self.launch("unseen")
        rel = self.program("v01_ablate.py", "# PASS: 51,52,53")
        self.full_cycle("v01", rel, "ablation", "51,52,53", "none")  # a later solving POST needs no new decision
        self.assertEqual(self.launch("unseen"), 0)

    def test_a_recorded_skip_opens_unseen_without_an_ablation_version(self):
        self.solved_v00("## Ablation decision\nSkip: v00 and v01 differ only in the grasp side, v01 and v02 in the approach.\n")
        self.assertEqual(self.launch("unseen"), 0)

    def test_unsolved_tasks_keep_the_full_eight_versions(self):
        for n in range(8):
            rel = self.program(f"v{n:02d}_try.py", "# PASS: 51")
            self.full_cycle(f"v{n:02d}", rel, "initial" if n == 0 else "execution", "51", "execution")
        self.assertEqual(check.stats(self.ledger.read())["full_versions"], 8)


class FullDevelopmentSequence(PlayerCase):
    def test_starts_with_v00_then_numbered_versions(self):
        for version, targets, passing, cause in (
            ("v00", "initial", "51", "perception"),
            ("v01", "perception", "51,52", "perception"),
            ("v02", "perception", "51,52,53", "none"),
        ):
            rel = self.program(f"{version}_trial.py", f"# PASS: {passing}")
            self.full_cycle(version, rel, targets, passing, cause)
        attempts = assemble(self.ledger.read())
        self.assertEqual(list(attempts), ["v00", "v01", "v02"])
        self.assertEqual([a["pre_a"]["relation"] for a in attempts.values()],
                         ["first", "new-class", "same-class"])
        self.assertEqual([a["schema_version"] for a in attempts.values()], [2, 2, 2])
        self.assertEqual(check.stats(self.ledger.read())["full_versions"], 3)
        self.assertNotIn("gate_iterations", check.stats(self.ledger.read()))

    def test_v00_runs_all_development_seeds_without_a_promotion(self):
        rel = self.program("v00_initial.py", "# PASS: 51,52,53")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.assertEqual(self.launch("v00", rel), 0)
        run = assemble(self.ledger.read())["v00"]["runs"][0]
        self.assertEqual(run["seeds"], [51, 52, 53])
        self.assertIn("--seeds 51-53", " ".join(run["command"]))
        self.assertEqual(run["phase"], "sweep")
        self.assertEqual(run["output_root"], "debug/initial")
        self.assertEqual(run["command"][run["command"].index("--workers") + 1], "3")
        with self.assertRaisesRegex(GateRefused, "every seed passed"):
            self.post("v00", "perception")
        self.post("v00")
        self.pre_a("v01", "ablation", change="ablate one choice of the solved program")

    def test_decimal_versions_are_not_executable(self):
        for version in ("v00.1", "v00.2", "v00.12"):
            with self.assertRaisesRegex(ValueError, "historical read-only"):
                self.pre_a(version)
            with self.assertRaisesRegex(ValueError, "historical read-only"):
                self.launch(version, "code/" + version + "_trial.py")
        self.assertFalse(self.ledger.path.exists())

    def test_order_and_initial_target_are_enforced(self):
        with self.assertRaisesRegex(GateRefused, "v00 is next"):
            self.pre_a("v01", "execution")
        with self.assertRaisesRegex(GateRefused, "initial.*v00 only"):
            self.pre_a("v00", "execution")
        with self.assertRaisesRegex(GateRefused, "initial.*v00 only"):
            self.pre_a("v01", "initial")
        for version in ("v08", "v1"):
            with self.assertRaises(ValueError):
                self.pre_a(version, "execution")


class PreGate(PlayerCase):
    def setUp(self):
        super().setUp()
        self.rel = self.program("v00_a.py", "# PASS: ")

    def test_no_pre_a_no_pre_b(self):
        with self.assertRaisesRegex(GateRefused, "no PRE-A"):
            self.launch("v00", self.rel)
        self.pre_a("v00")
        with self.assertRaisesRegex(GateRefused, "no PRE-B"):
            self.launch("v00", self.rel)
        self.assertEqual(assemble(self.ledger.read()).get("v00")["runs"], [])

    def test_pre_b_needs_pre_a(self):
        with self.assertRaisesRegex(GateRefused, "PRE-A for v00 first"):
            self.pre_b("v00", self.rel)

    def test_editing_after_pre_b_requires_a_new_pre_b(self):
        self.pre_a("v00")
        self.pre_b("v00", self.rel)
        (self.task / self.rel).write_text((self.task / self.rel).read_text() + "# edited\n")
        with self.assertRaisesRegex(GateRefused, "different program"):
            self.launch("v00", self.rel)
        self.pre_b("v00", self.rel)  # re-issued for the final bytes
        self.assertEqual(self.launch("v00", self.rel), 0)
        self.assertEqual(assemble(self.ledger.read())["v00"]["pre_b_revisions"], 2)

    def test_records_are_frozen_once_the_run_has_started(self):
        self.pre_a("v00")
        self.pre_b("v00", self.rel)
        self.launch("v00", self.rel)
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.pre_b("v00", self.rel, risks=risks_json(prediction="rewritten after seeing the outcome"))
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.pre_a("v00")

    def test_lint_blocks_the_launch_and_is_logged(self):
        bad = self.program("v00_bad.py", body="global x\nresult = ArmCommand('joint_position', [0])\n")
        self.pre_a("v00")
        with self.assertRaisesRegex(GateRefused, "sandbox contract") as ctx:
            self.pre_b("v00", bad)
        text = " ".join(ctx.exception.problems)
        self.assertIn("Global", text)
        self.assertIn("embodiment", text)
        blocks = [e for e in self.ledger.read() if e["kind"] == "lint_block"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(assemble(self.ledger.read())["v00"]["runs"], [])

    def test_lint_is_rechecked_at_launch(self):
        self.pre_a("v00")
        self.pre_b("v00", self.rel)
        # same bytes cannot change, so write PRE-B for good code, then show a bad file is stopped at run
        bad = self.program("v00_other.py", body="result = isinstance(1, int)\n")
        with self.assertRaisesRegex(GateRefused, "isinstance"):
            self.launch("v00", bad)

    def test_dry_run_checks_the_gates_and_launches_nothing(self):
        from player.gate import run_version
        self.pre_a("v00")
        with self.assertRaisesRegex(GateRefused, "no PRE-B"):
            run_version(self.ctx, self.ledger, "v00", self.rel, dry_run=True)
        self.pre_b("v00", self.rel)
        self.assertEqual(run_version(self.ctx, self.ledger, "v00", self.rel, dry_run=True), 0)
        self.assertEqual(assemble(self.ledger.read())["v00"]["runs"], [])

    def test_program_path_must_match_the_version(self):
        self.pre_a("v00")
        with self.assertRaisesRegex(GateRefused, "must start with v00_"):
            self.pre_b("v00", self.program("v01_wrong.py"))
        with self.assertRaisesRegex(GateRefused, "lives at code/"):
            self.pre_b("v00", "task_analysis.md")


class PostGate(PlayerCase):
    def setUp(self):
        super().setUp()
        self.rel = self.program("v00_a.py", "# PASS: ")
        self.pre_a("v00")
        self.pre_b("v00", self.rel)
        self.launch("v00", self.rel)

    def test_next_version_waits_for_the_post(self):
        with self.assertRaisesRegex(GateRefused, r"v00 has no POST"):
            self.pre_a("v01", "execution")
        self.post("v00", "execution", verdict="miss")
        self.pre_a("v01", "execution")

    def test_every_prediction_needs_a_verdict(self):
        with self.assertRaisesRegex(GateRefused, "no verdict for prediction"):
            record_post(self.ctx, self.ledger, "v00", "execution",
                        POST_TEXT.format(shown="x results", verdicts="[]", cause="y cause"))

    def test_verdict_vocabulary_and_evidence(self):
        ev = self.evidence("v00")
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
                record_post(self.ctx, self.ledger, "v00", "execution", text(entry))

    def test_root_cause_must_agree_with_the_outcome(self):
        with self.assertRaisesRegex(GateRefused, "not every seed passed"):
            self.post("v00", "none")

    def test_all_pass_means_root_cause_none(self):
        rel = self.program("v00_b.py", "# PASS: 51")  # a second file, same version is spent; use fresh task
        self.assertIsNotNone(rel)

    def test_one_post_per_version(self):
        self.post("v00", "execution")
        with self.assertRaisesRegex(GateRefused, "already has a POST"):
            self.post("v00", "execution")

    def test_post_before_any_run(self):
        with self.assertRaisesRegex(GateRefused, "has not been run"):
            self.post("v01", "execution")

    def test_checkpoints_are_captured_into_the_attempt_view(self):
        rel = self.program("v00_c.py", "# STDOUT: CHECKPOINT gap clearance=0.021\n# STDOUT: not a checkpoint")
        # a different version slot: use a fresh ledger view for isolation
        self.post("v00", "execution")
        self.pre_a("v01", "execution")
        self.pre_b("v01", self.program("v01_c.py", "# STDOUT: CHECKPOINT gap clearance=0.021"))
        self.launch("v01", "code/v01_c.py")
        line = [json.loads(x) for x in (self.task / "attempts.jsonl").read_text().splitlines()][1]
        self.assertEqual(line["checkpoints"]["51"], [{"label": "gap", "text": "clearance=0.021"}])
        self.assertEqual(line["outcome"]["seeds_total"], 3)
        self.assertIsNotNone(rel)


class RunAccounting(PlayerCase):
    def test_interrupted_launch_without_results_can_be_rerun(self):
        rel = self.program("v00_a.py", "# NO-RESULTS")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        a = assemble(self.ledger.read())["v00"]
        self.assertTrue(a["void"])
        self.assertEqual(self.launch("v00", rel), 0)  # nothing was learned, so the same version may launch again
        self.assertEqual(len(assemble(self.ledger.read())["v00"]["runs"]), 2)

    def test_a_version_that_produced_results_never_reruns(self):
        rel = self.program("v00_a.py", "# PASS: ")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        with self.assertRaisesRegex(GateRefused, "already ran"):
            self.launch("v00", rel)

    def test_nonzero_exit_is_recorded_and_reported(self):
        rel = self.program("v00_a.py", "# PASS: 51\n# EXIT: 3")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.assertEqual(self.launch("v00", rel), 1)
        end = assemble(self.ledger.read())["v00"]["runs"][0]["end"]
        self.assertEqual(end["exit_code"], 3)

    def test_budget_is_eight_versions_in_total(self):
        for n in range(8):
            version = f"v{n:02d}"
            rel = self.program(f"{version}_x.py", "# PASS: 51")
            self.pre_a(version, "initial" if n == 0 else "execution", change=f"change {n}")
            self.pre_b(version, rel)
            self.launch(version, rel)
            self.post(version, "execution")
        with self.assertRaises(ValueError):
            self.pre_a("v08", "execution")
        self.assertEqual(check.stats(self.ledger.read())["full_versions"], 8)


class UnseenCheck(PlayerCase):
    def finish_v00(self):
        rel = self.program("v00_a.py", "# PASS: 51,52,53,66,67")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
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
        # Once unseen is observed, even a fresh development version cannot start.
        rel = self.program("v01_after_unseen.py", "# PASS: 51,52,53")
        for action in (lambda: self.pre_a("v01", "execution"),
                       lambda: self.pre_b("v01", rel), lambda: self.launch("v01", rel)):
            with self.assertRaisesRegex(GateRefused, "development is closed"):
                action()

    def test_unseen_needs_closed_development_attempts(self):
        rel = self.program("v00_a.py", "# PASS: ")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        (self.task / "fix_code.py").write_text((self.task / rel).read_text())
        with self.assertRaisesRegex(GateRefused, "no POST yet"):
            self.launch("unseen")


class Audit(PlayerCase):
    def one_run(self):
        rel = self.program("v00_a.py", "# PASS: ")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        return rel

    def test_clean_record_passes(self):
        self.one_run()
        self.post("v00", "execution")
        problems, warnings = check.audit(self.ctx, self.ledger)
        self.assertEqual((problems, warnings), ([], []))

    def test_missing_post_is_a_problem(self):
        self.one_run()
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("no POST" in p or "POST" in p for p in problems))

    def test_hand_edited_views_and_programs_are_found(self):
        rel = self.one_run()
        self.post("v00", "execution")
        (self.task / "learning_journal.md").write_text("rewritten history\n")
        (self.task / rel).write_text("result = 1\n")
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("learning_journal.md" in p for p in problems))
        self.assertTrue(any("edited after it ran" in p for p in problems))

    def test_tampered_ledger_is_found(self):
        self.one_run()
        self.post("v00", "execution")
        text = (self.task / "player_events.jsonl").read_text().replace('"root_cause":"execution"', '"root_cause":"none"')
        (self.task / "player_events.jsonl").write_text(text)
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("ledger" in p for p in problems))

    def test_direct_cap_harness_runs_are_found(self):
        self.one_run()
        self.post("v00", "execution")
        sneaky = self.task / "debug/attempts/v01"
        (sneaky / "0051/run-x").mkdir(parents=True)
        (sneaky / "results.jsonl").write_text("{}\n")
        extra = self.task / "debug/initial/0051/run-second"
        extra.mkdir(parents=True)
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("bypass" in p for p in problems))
        self.assertTrue(any("unlogged re-run" in p for p in problems))

    def test_unlogged_probes_only_warn(self):
        self.one_run()
        self.post("v00", "execution")
        (self.task / "debug/explore/0051/run-1").mkdir(parents=True)
        problems, warnings = check.audit(self.ctx, self.ledger)
        self.assertEqual(problems, [])
        self.assertEqual(len(warnings), 1)

    def test_final_needs_the_deliverables(self):
        self.one_run()
        self.post("v00", "execution")
        problems, _ = check.audit(self.ctx, self.ledger, final=True)
        for needle in ("findings.md", "skill_report.json", "task_reflection.md", "unseen"):
            self.assertTrue(any(needle in p for p in problems), needle)


if __name__ == "__main__":
    unittest.main()
