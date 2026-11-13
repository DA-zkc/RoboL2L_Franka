"""Small, deterministic contract around the read-only Verifier agent.

The agent assesses evidence; this module checks response shape and the facts
that no assessment may override. It never edits a candidate or admits a skill.
"""
from player.versions import LEARNING_PROTOCOL

VERSION = "agent-v1"
LEGACY = "naive-v1"
BENEFITS = {"outcome", "efficiency", "learning_behavior"}


def _terminal_errors(value, role):
    if not isinstance(value, dict):
        return [f"{role}: missing Player measurements"]
    errors = []
    if value.get("learning_protocol") != LEARNING_PROTOCOL:
        errors.append(f"{role}: incompatible learning protocol")
    limit = value.get("full_version_limit")
    if type(limit) is not int or limit < 1:
        errors.append(f"{role}: missing or invalid Player budget")
    status, solved = value.get("status"), value.get("solve_iterations")
    if status == "solved":
        if (type(solved) is not int or solved < 1 or
                (type(limit) is int and solved > limit)):
            errors.append(f"{role}: missing or invalid first-solve iteration count")
    elif status == "budget_exhausted":
        if solved is not None:
            errors.append(f"{role}: an exhausted Player has no first-solve iteration count")
    else:
        errors.append(f"{role}: Player results are not terminal")
    return errors


def _unseen_seeds(value):
    """Return the complete, internally consistent unseen seed set, or None."""
    if not isinstance(value, dict):
        return None
    rows, trials, successes = value.get("per_seed"), value.get("trials"), value.get("successes")
    if (not isinstance(rows, list) or type(trials) is not int or trials < 1 or
            type(successes) is not int or not 0 <= successes <= trials or len(rows) != trials):
        return None
    if any(not isinstance(row, dict) or type(row.get("seed")) is not int or
           row["seed"] < 0 or type(row.get("success")) is not bool for row in rows):
        return None
    seeds = {row["seed"] for row in rows}
    if len(seeds) != trials or sum(row["success"] for row in rows) != successes:
        return None
    return seeds


def hard_constraints(baseline, guided):
    """List reasons ACCEPT is forbidden; an empty list is not an endorsement."""
    errors = _terminal_errors(baseline, "baseline") + _terminal_errors(guided, "guided")
    if not isinstance(baseline, dict) or not isinstance(guided, dict):
        return errors
    if baseline.get("full_version_limit") != guided.get("full_version_limit"):
        errors.append("Player budgets differ")
    if not errors and baseline["status"] == "solved":
        if guided["status"] != "solved":
            errors.append("baseline solved but guided Player did not solve")
        elif guided["solve_iterations"] > baseline["solve_iterations"]:
            errors.append("guided first-solve iterations exceed baseline")
    b_unseen, g_unseen = baseline.get("unseen"), guided.get("unseen")
    b_seeds, g_seeds = _unseen_seeds(b_unseen), _unseen_seeds(g_unseen)
    if b_seeds is None or g_seeds is None:
        errors.append("complete unseen outcomes are required for both Players")
    elif b_seeds != g_seeds:
        errors.append("unseen seed sets differ")
    elif g_unseen["successes"] < b_unseen["successes"]:
        errors.append("guided unseen success rate is lower than baseline")
    return errors


def validate_response(response, request, measurements):
    """Validate a flat V response without changing it or any source evidence."""
    fields = {"request_id", "decision", "benefit_types", "reason", "evidence", "feedback"}
    if not isinstance(response, dict):
        raise ValueError("V response must be a JSON object")
    decision = response.get("decision")
    if not isinstance(decision, str) or decision not in {"ACCEPT", "ADJUST", "INSUFFICIENT"}:
        raise ValueError("V decision must be ACCEPT, ADJUST or INSUFFICIENT")
    selection = request.get("selection_required", False) and decision != "INSUFFICIENT"
    if selection:
        fields |= {"best_round", "selection_reason"}
    if set(response) != fields:
        raise ValueError("V response fields differ from its review contract; guidance and metric edits are forbidden")
    if response["request_id"] != request.get("request_id"):
        raise ValueError("V response request mismatch")
    for key in ("reason", "feedback"):
        if not isinstance(response[key], str) or not response[key].strip():
            raise ValueError(f"V response requires nonempty {key}")
    benefits = response["benefit_types"]
    if (not isinstance(benefits, list) or any(not isinstance(x, str) or x not in BENEFITS for x in benefits)
            or len(set(benefits)) != len(benefits)):
        raise ValueError("V benefit_types must be unique outcome/efficiency/learning_behavior labels")
    if bool(benefits) != (decision == "ACCEPT"):
        raise ValueError("only ACCEPT requires nonempty benefit_types; other decisions require an empty list")
    evidence = response["evidence"]
    if (not isinstance(evidence, list) or any(not isinstance(x, str) or x not in request["evidence"] for x in evidence)
            or len(set(evidence)) != len(evidence)):
        raise ValueError("V evidence must contain unique IDs from the request")
    if decision != "INSUFFICIENT" and not evidence:
        raise ValueError("an actionable V review requires evidence")
    if decision == "ACCEPT":
        if not set(evidence).intersection(request["current_guided_evidence"]):
            raise ValueError("ACCEPT requires evidence from the current guided Player")
        errors = hard_constraints(measurements.get("baseline"), measurements.get("guided"))
        if errors:
            raise ValueError("V cannot ACCEPT: " + "; ".join(errors))
    if selection:
        accepted = set(request["accepted_rounds"])
        if decision == "ACCEPT":
            accepted.add(request["round"])
        best = response["best_round"]
        if (accepted and (type(best) is not int or best not in accepted)) or (not accepted and best is not None):
            raise ValueError("best_round must select an accepted candidate, or be null when none was accepted")
        if not isinstance(response["selection_reason"], str) or not response["selection_reason"].strip():
            raise ValueError("final fixed-round V response requires a selection_reason")
    return response
