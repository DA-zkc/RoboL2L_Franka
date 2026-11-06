import copy
import unittest

from acv.verifier import compare, metrics
from player.versions import LEARNING_PROTOCOL


def result(solved=2, successes=2, trials=3):
    return {"learning_protocol": LEARNING_PROTOCOL,
            "status": "solved" if solved is not None else "budget_exhausted",
            "solve_iterations": solved, "learning_iterations": solved or 8,
            "full_version_limit": 8, "final_successes": successes, "final_trials": trials}


def attempt(name, successes, seeds=(51, 52, 53), schema_version=2):
    kind = "gate" if "." in name else "full"
    if kind == "gate":
        seeds = (51,)
    per_seed = [{"seed": s, "task_success": i < successes, "program_ok": True} for i, s in enumerate(seeds)]
    return {"schema_version": schema_version, "version": name, "kind": kind, "status": "closed", "runs": [{"seeds": list(seeds),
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

    def test_counts_full_v00_as_first_learning_iteration(self):
        value = metrics([attempt("v00", 3)], [51, 52, 53])
        self.assertEqual(value["solve_iterations"], 1)
        self.assertEqual(value["learning_protocol"], LEARNING_PROTOCOL)

    def test_counts_v01_success_as_second_learning_iteration(self):
        rows = [attempt("v00", 2), attempt("v01", 3)]
        value = metrics(rows, [51, 52, 53])
        self.assertEqual(value["solve_iterations"], 2)

    def test_uses_first_solve_and_ignores_unseen(self):
        rows = [attempt("v00", 3), attempt("v01", 1), {"schema_version": 2, "version": "unseen"}]
        self.assertEqual(metrics(rows, [51, 52, 53])["solve_iterations"], 1)

    def test_eight_full_versions_exhaust_budget(self):
        rows = [attempt(f"v{i:02d}", 1 + (i % 2)) for i in range(8)]
        value = metrics(rows, [51, 52, 53])
        self.assertEqual(value["status"], "budget_exhausted")
        self.assertEqual(value["final_successes"], 2)
        self.assertEqual(value["learning_iterations"], 8)

    def test_partial_budget_and_missing_results_do_not_trigger_loop(self):
        rows = [attempt("v00", 1)]
        with self.assertRaisesRegex(ValueError, "neither solved"): metrics(rows, [51, 52, 53])
        rows[-1]["runs"][0]["end"]["outcome"]["missing_seeds"] = [53]
        with self.assertRaisesRegex(ValueError, "incomplete"): metrics(rows, [51, 52, 53])

    def test_interrupted_run_and_repeated_result_reject(self):
        rows = [attempt("v00", 3)]
        for status in ("timeout", "interrupted"):
            bad = copy.deepcopy(rows);bad[-1]["runs"][0]["end"]["status"] = status
            with self.assertRaises(ValueError): metrics(bad, [51, 52, 53])
        rows[-1]["runs"].append(copy.deepcopy(rows[-1]["runs"][0]))
        with self.assertRaisesRegex(ValueError, "repeated"): metrics(rows, [51, 52, 53])

    def test_wrong_full_seed_set_rejects(self):
        rows = [attempt("v00", 1, (51,))]
        with self.assertRaisesRegex(ValueError, "frozen development"): metrics(rows, [51, 52, 53])

    def test_program_failure_does_not_count_as_success(self):
        rows = [attempt(f"v{i:02d}", 3) for i in range(8)]
        for row in rows: row["runs"][0]["end"]["outcome"]["per_seed"][0]["program_ok"] = False
        self.assertEqual(metrics(rows, [51, 52, 53])["final_successes"], 2)

    def test_legacy_or_mixed_records_cannot_be_recounted(self):
        for rows in ([attempt("v00.1", 1, schema_version=1), attempt("v00", 3, schema_version=1)],
                     [attempt("v00", 2), attempt("v01", 3, schema_version=1)],
                     [attempt("v00", 3), {"schema_version": 1, "version": "unseen"}]):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "schema-v2"):
                metrics(rows, [51, 52, 53])

    def test_schema_v2_cannot_smuggle_in_gate_attempts(self):
        with self.assertRaisesRegex(ValueError, "without first-seed gates"):
            metrics([attempt("v00.1", 1), attempt("v00", 3)], [51, 52, 53])

    def test_missing_or_different_protocol_cannot_be_compared(self):
        for protocol in (None, "first-seed-v1"):
            guided = result()
            if protocol is None:
                del guided["learning_protocol"]
            else:
                guided["learning_protocol"] = protocol
            with self.subTest(protocol=protocol), self.assertRaisesRegex(ValueError, "protocol"):
                compare(result(), guided)

    def test_lint_only_and_void_launch_do_not_consume_iterations(self):
        lint_only = {"schema_version": 2, "version": "v01", "kind": "full", "status": "blocked-by-lint", "runs": []}
        first = attempt("v00", 3)
        void = {"seeds": [51, 52, 53], "end": {"status": "launch-failed", "exit_code": 127,
                                                  "outcome": {"seeds_total": 0}}}
        first["runs"].insert(0, void)
        value = metrics([first, lint_only], [51, 52, 53])
        self.assertEqual((value["solve_iterations"], value["learning_iterations"]), (1, 1))

    def test_skipped_versions_and_over_budget_records_reject(self):
        for rows in ([attempt("v01", 3)], [attempt("v00", 1), attempt("v02", 3)],
                     [attempt(f"v{i:02d}", 1) for i in range(9)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                metrics(rows, [51, 52, 53])
