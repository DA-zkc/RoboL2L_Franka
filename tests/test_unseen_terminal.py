"""Terminal launch checks: no simulator, no change to historical V semantics."""
import copy
import unittest

from acv.verifier import metrics
from player.gate import sequence_problems, unseen_terminal_problems
from player.versions import parse
from tests.test_naive_verifier import attempt


class UnseenTerminalTests(unittest.TestCase):
    seeds = tuple(range(51, 66))

    def records(self, successes):
        rows = [attempt(f"v{i:02d}", count, self.seeds) for i, count in enumerate(successes)]
        for row in rows:
            row.update(started=True, post={"root_cause": "fixture"})
        return {row["version"]: row for row in rows}

    def test_six_unsolved_is_nonterminal_eight_is_exhausted(self):
        six = self.records([0] * 6)
        self.assertIn("only 6 complete", "; ".join(unseen_terminal_problems(six, self.seeds)))
        with self.assertRaisesRegex(ValueError, "neither solved"):
            metrics(list(six.values()), self.seeds)
        eight = self.records([0] * 8)
        self.assertEqual(unseen_terminal_problems(eight, self.seeds), [])
        self.assertEqual(metrics(list(eight.values()), self.seeds)["status"], "budget_exhausted")

    def test_early_joint_success_and_later_failed_ablation_are_terminal(self):
        for successes in ([15], [15, 0], [0, 15, 3]):
            with self.subTest(successes=successes):
                rows = self.records(successes)
                self.assertEqual(unseen_terminal_problems(rows, self.seeds), [])
                self.assertEqual(metrics(list(rows.values()), self.seeds)["status"], "solved")

    def test_task_success_without_program_ok_does_not_solve(self):
        rows = self.records([15])
        outcome = rows["v00"]["runs"][0]["end"]["outcome"]
        outcome["all_success"] = True  # Existing summary field excludes program_ok.
        outcome["per_seed"][0]["program_ok"] = False
        self.assertTrue(unseen_terminal_problems(rows, self.seeds))
        with self.assertRaisesRegex(ValueError, "neither solved"):
            metrics(list(rows.values()), self.seeds)

    def test_incomplete_eighth_version_never_counts_as_exhausted(self):
        mutations = {
            "partial": lambda a: a["runs"][0]["end"]["outcome"].update(seeds_total=14),
            "missing": lambda a: a["runs"][0]["end"]["outcome"].update(missing_seeds=[65]),
            "duplicate": lambda a: a["runs"][0]["end"]["outcome"]["per_seed"][-1].update(seed=51),
            "wrong seeds": lambda a: a["runs"][0].update(seeds=list(range(52, 67))),
            "interrupted": lambda a: a["runs"][0]["end"].update(status="interrupted"),
            "nonzero exit": lambda a: a["runs"][0]["end"].update(exit_code=3),
            "pending run": lambda a: a["runs"][0].update(end=None),
            "missing POST": lambda a: a.update(post=None, status="awaiting-post"),
            "repeated execution": lambda a: a["runs"].append(copy.deepcopy(a["runs"][0])),
            "no results": lambda a: a["runs"][0]["end"]["outcome"].update(seeds_total=0),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                rows = self.records([0] * 8)
                mutate(rows["v07"])
                self.assertTrue(unseen_terminal_problems(rows, self.seeds))
                with self.assertRaises(ValueError):
                    metrics(list(rows.values()), self.seeds)

    def test_pending_attempt_blocks_unseen_even_after_earlier_success(self):
        for state in ("planned", "ready", "running-or-interrupted", "void-run", "blocked-by-lint"):
            with self.subTest(state=state):
                rows = self.records([15, 0])
                rows["v01"].update(status=state, post=None)
                self.assertIn("pending", "; ".join(unseen_terminal_problems(rows, self.seeds)))

    def test_seed_and_outcome_shapes_fail_closed(self):
        mutations = {
            "duplicate run seed": lambda run: run["seeds"].append(65),
            "float run seed": lambda run: run["seeds"].__setitem__(0, 51.0),
            "empty run seeds": lambda run: run.update(seeds=[]),
            "non-list run seeds": lambda run: run.update(seeds=51),
            "float result seed": lambda run: run["end"]["outcome"]["per_seed"][0].update(seed=51.0),
            "non-dict result": lambda run: run["end"]["outcome"]["per_seed"].__setitem__(0, None),
            "missing result fields": lambda run: run["end"]["outcome"]["per_seed"].__setitem__(0, {"seed": 51}),
            "non-list results": lambda run: run["end"]["outcome"].update(per_seed=None),
            "non-boolean success": lambda run: run["end"]["outcome"]["per_seed"][0].update(task_success=1),
            "unknown program_ok": lambda run: run["end"]["outcome"]["per_seed"][0].update(program_ok=None),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                rows = self.records([15])
                mutate(rows["v00"]["runs"][0])
                self.assertTrue(unseen_terminal_problems(rows, self.seeds))
        for seeds in ([], [51, 51], [51.0], [True], [None], 51):
            with self.subTest(dev_seeds=seeds):
                self.assertTrue(unseen_terminal_problems(self.records([15]), seeds))

    def test_zero_result_launch_can_be_retried_before_terminal_sweep(self):
        for status, code in (("completed", 0), ("launch-failed", 127)):
            with self.subTest(status=status):
                rows = self.records([15])
                rows["v00"]["runs"].insert(0, {"seeds": list(self.seeds), "end": {
                    "status": status, "exit_code": code, "outcome": {"seeds_total": 0}}})
                self.assertEqual(unseen_terminal_problems(rows, self.seeds), [])
                self.assertEqual(metrics(list(rows.values()), self.seeds)["solve_iterations"], 1)

    def test_interrupted_zero_result_launch_is_not_a_void_retry(self):
        rows = self.records([15])
        rows["v00"]["runs"].insert(0, {"seeds": list(self.seeds), "end": {
            "status": "interrupted", "exit_code": None, "outcome": {"seeds_total": 0}}})
        self.assertIn("interrupted", "; ".join(unseen_terminal_problems(rows, self.seeds)))
        with self.assertRaisesRegex(ValueError, "interrupted"):
            metrics(list(rows.values()), self.seeds)

    def test_even_no_result_unseen_launch_closes_development(self):
        rows = self.records([15])
        rows["unseen"] = {"kind": "unseen", "started": False, "post": None, "runs": [{"end": None}]}
        self.assertIn("development is closed", "; ".join(sequence_problems(rows, parse("v01"))))


if __name__ == "__main__":
    unittest.main()
