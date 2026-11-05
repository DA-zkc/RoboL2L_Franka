import copy
import unittest

from acv.verifier import compare, metrics


def result(solved=2, successes=2, trials=3):
    return {"status": "solved" if solved is not None else "budget_exhausted",
            "solve_iterations": solved, "learning_iterations": solved or 9,
            "full_version_limit": 8, "final_successes": successes, "final_trials": trials}


def attempt(name, successes, seeds=(51, 52, 53)):
    kind = "gate" if "." in name else "full"
    if kind == "gate":
        seeds = (51,)
    per_seed = [{"seed": s, "task_success": i < successes, "program_ok": True} for i, s in enumerate(seeds)]
    return {"version": name, "kind": kind, "status": "closed", "runs": [{"seeds": list(seeds),
        "end": {"status": "completed", "exit_code": 0, "outcome": {
            "seeds_total": len(seeds), "missing_seeds": [], "per_seed": per_seed}}}]}


class NaiveVerifierTests(unittest.TestCase):
    def test_fewer_iterations_accepts(self):
        self.assertEqual(compare(result(5), result(3))["decision"], "ACCEPT")

    def test_equal_and_worse_iterations_adjust(self):
        for n in (3, 4):
            self.assertEqual(compare(result(3), result(n))["decision"], "ADJUST")

    def test_both_exhausted_use_final_rate_not_iteration_count(self):
        baseline, guided = result(None, 1), result(None, 2)
        baseline["learning_iterations"], guided["learning_iterations"] = 8, 30
        self.assertEqual(compare(baseline, guided)["decision"], "ACCEPT")

    def test_equal_and_lower_final_rate_adjust(self):
        for successes in (1, 2):
            self.assertEqual(compare(result(None, 2), result(None, successes))["decision"], "ADJUST")

    def test_only_guided_solves_accepts(self):
        self.assertEqual(compare(result(None), result(7))["decision"], "ACCEPT")

    def test_only_baseline_solves_adjusts(self):
        self.assertEqual(compare(result(7), result(None))["decision"], "ADJUST")

    def test_missing_terminal_and_budget_mismatch_refuse_comparison(self):
        for key, value in (("status", "interrupted"), ("full_version_limit", 7), ("solve_iterations", None)):
            guided = result(); guided[key] = value
            with self.assertRaises(ValueError): compare(result(), guided)

    def test_bad_rate_and_sample_sizes_reject(self):
        for successes, trials in ((4, 3), (0, 0), (1, 4)):
            with self.assertRaises(ValueError): compare(result(None), result(None, successes, trials))

    def test_counts_gate_iterations_but_not_unchanged_v00_promotion(self):
        rows = [attempt("v00.1", 0), attempt("v00.2", 1), attempt("v00", 2), attempt("v01", 3)]
        value = metrics(rows, [51, 52, 53])
        self.assertEqual(value["solve_iterations"], 3)

    def test_uses_first_solve_and_ignores_unseen(self):
        rows = [attempt("v00.1", 1), attempt("v00", 3), attempt("v01", 1), {"version": "unseen"}]
        self.assertEqual(metrics(rows, [51, 52, 53])["solve_iterations"], 1)

    def test_eight_full_versions_exhaust_budget(self):
        rows = [attempt("v00.1", 1)] + [attempt(f"v{i:02d}", 1 + (i % 2)) for i in range(8)]
        value = metrics(rows, [51, 52, 53])
        self.assertEqual(value["status"], "budget_exhausted")
        self.assertEqual(value["final_successes"], 2)
        self.assertEqual(value["learning_iterations"], 8)

    def test_partial_budget_and_missing_results_do_not_trigger_loop(self):
        rows = [attempt("v00.1", 1), attempt("v00", 1)]
        with self.assertRaisesRegex(ValueError, "neither solved"): metrics(rows, [51, 52, 53])
        rows[-1]["runs"][0]["end"]["outcome"]["missing_seeds"] = [53]
        with self.assertRaisesRegex(ValueError, "incomplete"): metrics(rows, [51, 52, 53])

    def test_interrupted_run_and_repeated_result_reject(self):
        rows = [attempt("v00.1", 1), attempt("v00", 3)]
        for status in ("timeout", "interrupted"):
            bad = copy.deepcopy(rows);bad[-1]["runs"][0]["end"]["status"] = status
            with self.assertRaises(ValueError): metrics(bad, [51, 52, 53])
        rows[-1]["runs"].append(copy.deepcopy(rows[-1]["runs"][0]))
        with self.assertRaisesRegex(ValueError, "repeated"): metrics(rows, [51, 52, 53])

    def test_wrong_full_seed_set_rejects(self):
        rows = [attempt("v00.1", 1), attempt("v00", 1, (51,))]
        with self.assertRaisesRegex(ValueError, "frozen development"): metrics(rows, [51, 52, 53])

    def test_program_failure_does_not_count_as_success(self):
        rows = [attempt("v00.1", 1)] + [attempt(f"v{i:02d}", 3) for i in range(8)]
        for row in rows[1:]: row["runs"][0]["end"]["outcome"]["per_seed"][0]["program_ok"] = False
        self.assertEqual(metrics(rows, [51, 52, 53])["final_successes"], 2)
