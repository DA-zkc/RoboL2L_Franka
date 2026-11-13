import copy
import unittest

from acv.review import hard_constraints, validate_response
from player.versions import LEARNING_PROTOCOL


def measurement(solved=3, successes=2, seeds=(66, 67, 68)):
    return {"learning_protocol": LEARNING_PROTOCOL, "full_version_limit": 8,
            "status": "solved" if solved is not None else "budget_exhausted",
            "solve_iterations": solved,
            "unseen": {"successes": successes, "trials": len(seeds),
                       "per_seed": [{"seed": seed, "success": i < successes,
                                     "steps_executed": None} for i, seed in enumerate(seeds)]}}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.request = {"request_id": "frozen-request", "round": 2,
                        "selection_required": False, "accepted_rounds": [1],
                        "evidence": {"candidate": {}, "metrics": {}, "round-2/guided/trace": {}},
                        "current_guided_evidence": ["round-2/guided/trace"]}
        self.measurements = {"baseline": measurement(), "guided": measurement(), "paired_execution": {}}
        self.response = {"request_id": "frozen-request", "decision": "ACCEPT",
                         "benefit_types": ["learning_behavior"],
                         "reason": "The cited trace supports a useful change in evidence handling; outcome metrics tied.",
                         "evidence": ["round-2/guided/trace"],
                         "feedback": "The uncertainty handling was useful; cost evidence remains unavailable."}

    def test_round_constraint_applies_inside_good_enough_band(self):
        for baseline, guided, allowed in ((2, 3, False), (3, 3, True), (3, 2, True),
                                          (5, 4, True), (4, 5, False)):
            with self.subTest(baseline=baseline, guided=guided):
                errors = hard_constraints(measurement(baseline), measurement(guided))
                self.assertEqual(not errors, allowed)
                self.measurements.update(baseline=measurement(baseline), guided=measurement(guided))
                if allowed:
                    validate_response(self.response, self.request, self.measurements)
                else:
                    with self.assertRaisesRegex(ValueError, "first-solve iterations exceed"):
                        validate_response(self.response, self.request, self.measurements)

    def test_exhaustion_is_not_a_solve_count(self):
        self.assertTrue(hard_constraints(measurement(3), measurement(None)))
        self.assertEqual(hard_constraints(measurement(None), measurement(7)), [])
        self.assertEqual(hard_constraints(measurement(None), measurement(None)), [])
        bad = measurement(None); bad["solve_iterations"] = 8
        self.assertTrue(hard_constraints(measurement(None), bad))

    def test_unseen_regression_and_incomparable_seed_results_block_accept(self):
        bad_cases = [measurement(successes=1), measurement(seeds=(66, 67, 69))]
        duplicate = measurement(); duplicate["unseen"]["per_seed"][1]["seed"] = 66
        bad_cases.append(duplicate)
        missing = measurement(); missing["unseen"]["per_seed"].pop()
        bad_cases.append(missing)
        inconsistent = measurement(); inconsistent["unseen"]["successes"] = 3
        bad_cases.append(inconsistent)
        invalid = measurement(); invalid["unseen"]["per_seed"][0]["success"] = 1
        bad_cases.append(invalid)
        absent = measurement(); absent.pop("unseen")
        bad_cases.append(absent)
        for guided in bad_cases:
            with self.subTest(guided=guided):
                self.measurements["guided"] = guided
                with self.assertRaisesRegex(ValueError, "cannot ACCEPT"):
                    validate_response(self.response, self.request, self.measurements)

    def test_missing_protocol_budget_or_terminal_measurement_blocks_accept(self):
        for key, value in (("learning_protocol", "old"), ("full_version_limit", 7),
                           ("status", "incomplete"), ("solve_iterations", None),
                           ("solve_iterations", True), ("solve_iterations", 9)):
            bad = measurement(); bad[key] = value
            with self.subTest(key=key, value=value):
                self.assertTrue(hard_constraints(measurement(), bad))
        self.assertTrue(hard_constraints(None, measurement()))

    def test_observed_behavior_can_pass_with_tied_outcomes_and_missing_costs(self):
        before = copy.deepcopy((self.response, self.request, self.measurements))
        self.assertIs(validate_response(self.response, self.request, self.measurements), self.response)
        self.assertEqual((self.response, self.request, self.measurements), before)

    def test_accept_requires_actual_current_player_evidence(self):
        for citations in ([], ["candidate"], ["metrics"], ["made-up"]):
            bad = {**self.response, "evidence": citations}
            with self.subTest(citations=citations), self.assertRaises(ValueError):
                validate_response(bad, self.request, self.measurements)

    def test_response_cannot_change_guidance_or_metrics(self):
        for key in ("guidance", "candidate", "baseline", "guided", "metrics", "instructions"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "edits are forbidden"):
                validate_response({**self.response, key: "override"}, self.request, self.measurements)

    def test_exact_request_and_basic_response_contract(self):
        cases = [("request_id", "other"), ("decision", "REFUSED"), ("decision", []), ("benefit_types", []),
                 ("benefit_types", ["nicer_wording"]), ("benefit_types", ["outcome", "outcome"]),
                 ("reason", " "), ("feedback", {}), ("evidence", "round-2/guided/trace"),
                 ("evidence", ["metrics", "metrics"])]
        for key, value in cases:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_response({**self.response, key: value}, self.request, self.measurements)

    def test_adjust_and_insufficient_do_not_assert_benefits(self):
        self.measurements["guided"] = measurement(4, successes=1)
        for decision in ("ADJUST", "INSUFFICIENT"):
            response = {**self.response, "decision": decision, "benefit_types": []}
            validate_response(response, self.request, self.measurements)
            response["benefit_types"] = ["outcome"]
            with self.assertRaises(ValueError):
                validate_response(response, self.request, self.measurements)

    def test_adjust_requires_evidence_for_its_findings(self):
        response = {**self.response, "decision": "ADJUST", "benefit_types": [], "evidence": []}
        with self.assertRaises(ValueError):
            validate_response(response, self.request, self.measurements)

    def test_final_selection_can_choose_earlier_accepted_candidate(self):
        self.request["selection_required"] = True
        for best in (1, 2):
            validate_response({**self.response, "best_round": best, "selection_reason": "Supported by the records."},
                              self.request, self.measurements)
        for best in (None, 0, 3, True):
            with self.subTest(best=best), self.assertRaises(ValueError):
                validate_response({**self.response, "best_round": best, "selection_reason": "Selection."},
                                  self.request, self.measurements)

    def test_final_adjust_can_select_previous_accept_or_none_if_no_accepts(self):
        self.request["selection_required"] = True
        response = {**self.response, "decision": "ADJUST", "benefit_types": [],
                    "best_round": 1, "selection_reason": "Earlier candidate retains supported benefit."}
        validate_response(response, self.request, self.measurements)
        response["best_round"] = 2
        with self.assertRaises(ValueError):
            validate_response(response, self.request, self.measurements)
        self.request["accepted_rounds"] = []
        response["best_round"] = None
        validate_response(response, self.request, self.measurements)

    def test_insufficient_has_no_final_selection_and_cannot_occupy_a_final_decision(self):
        self.request["selection_required"] = True
        response = {**self.response, "decision": "INSUFFICIENT", "benefit_types": [], "evidence": []}
        validate_response(response, self.request, self.measurements)
        with self.assertRaises(ValueError):
            validate_response({**response, "best_round": 1, "selection_reason": "Premature."},
                              self.request, self.measurements)


if __name__ == "__main__":
    unittest.main()
