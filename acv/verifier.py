"""Naive V: compare learning iterations within ONE frozen task, never across tasks."""
from fractions import Fraction

from player import SCHEMA_VERSION
from player.versions import LEARNING_PROTOCOL


def metrics(attempts, dev_seeds, full_version_limit=8):
    """Consume audited schema-v2 Player attempts, starting with a full v00 sweep.

    Count each executed v00..v07 once; omit unseen, probes, lint-only
    records and void launches. A complete all-dev sweep establishes solve. The
    stock Player's eight-full-version budget is separate from the five AC rounds.
    """
    expected = set(dev_seeds)
    if not expected:
        raise ValueError("development seeds must not be empty")
    iterations, solved_at, rows, fulls = 0, None, [], []
    for attempt in attempts:
        if attempt.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("V requires schema-v2 Player records; legacy learning protocols cannot be re-counted")
        name = attempt["version"]
        if name == "unseen":
            continue
        if attempt.get("kind") != "full":
            raise ValueError("V requires the full-development-v2 learning protocol, without first-seed gates")
        runs = attempt.get("runs", [])
        executed = []
        for run in runs:
            end = run.get("end")
            if not end:
                raise ValueError("unfinished Player execution")
            outcome = end["outcome"]
            if outcome.get("seeds_total", 0) == 0:
                if end.get("status") not in {"completed", "launch-failed"}:
                    raise ValueError("interrupted Player execution")
                continue
            if end.get("status") != "completed" or end.get("exit_code") != 0:
                raise ValueError("failed or interrupted harness is not a learning verdict")
            seeds = set(run["seeds"])
            per_seed = outcome["per_seed"]
            if (outcome.get("missing_seeds") or outcome["seeds_total"] != len(seeds)
                    or len(per_seed) != len(seeds) or {x["seed"] for x in per_seed} != seeds):
                raise ValueError("incomplete or duplicate seed results")
            if seeds != expected:
                raise ValueError("full sweep does not use the frozen development seeds")
            success = sum(x["task_success"] is True and x["program_ok"] is True for x in per_seed)
            executed.append((run, success, len(seeds)))
        if not executed:
            continue
        if len(executed) != 1 or attempt.get("status") != "closed":
            raise ValueError("repeated execution or missing POST")
        run, success, total = executed[0]
        iterations += 1
        fulls.append(name)
        if fulls != [f"v{i:02d}" for i in range(len(fulls))]:
            raise ValueError("full versions are not consecutive")
        if len(fulls) > full_version_limit:
            raise ValueError("Player exceeded its frozen full-version budget")
        if success == total and solved_at is None:
            solved_at = iterations
        rows.append({"version": name, "kind": attempt["kind"], "iterations": iterations,
                     "successes": success, "trials": total})
    if not fulls:
        raise ValueError("no comparable full development sweep")
    last = next(r for r in reversed(rows) if r["kind"] == "full")
    exhausted = solved_at is None and len(fulls) == full_version_limit
    if solved_at is None and not exhausted:
        raise ValueError("Player neither solved nor exhausted its frozen full-version budget")
    return {"learning_protocol": LEARNING_PROTOCOL,
            "status": "solved" if solved_at is not None else "budget_exhausted",
            "solve_iterations": solved_at, "learning_iterations": iterations,
            "full_versions": len(fulls), "full_version_limit": full_version_limit,
            "final_successes": last["successes"], "final_trials": last["trials"],
            "final_version": last["version"], "rows": rows}


def compare(baseline, guided):
    """Strict gain admits; equality and regression revise AC on the same task."""
    for value in (baseline, guided):
        if value.get("learning_protocol") != LEARNING_PROTOCOL:
            raise ValueError("incompatible learning protocol: V compares only full-development-v2 results")
        if value["status"] not in {"solved", "budget_exhausted"}:
            raise ValueError("nonterminal results cannot be compared")
        if value["status"] == "solved":
            n = value["solve_iterations"]
            if type(n) is not int or n < 1:
                raise ValueError("invalid solve iteration count")
        else:
            s, n = value["final_successes"], value["final_trials"]
            if type(s) is not int or type(n) is not int or n < 1 or not 0 <= s <= n:
                raise ValueError("invalid terminal success rate")
    if baseline["full_version_limit"] != guided["full_version_limit"]:
        raise ValueError("unequal Player budgets")
    b, g = baseline["status"], guided["status"]
    if b == g == "solved":
        gain = guided["solve_iterations"] < baseline["solve_iterations"]
        criterion = "solve_iterations"
    elif b == g == "budget_exhausted":
        if baseline["final_trials"] != guided["final_trials"]:
            raise ValueError("unequal final development sample size")
        gain = Fraction(guided["final_successes"], guided["final_trials"]) > Fraction(
            baseline["final_successes"], baseline["final_trials"])
        criterion = "final_success_rate"
    else:
        gain = g == "solved"
        criterion = "solve_vs_budget_exhaustion"
    return {"decision": "ACCEPT" if gain else "ADJUST", "improved": gain,
            "criterion": criterion, "baseline": baseline, "guided": guided,
            "reason": "Guided Player strictly improves." if gain else
                      "Baseline Player is no worse; revise experience on the same frozen task family."}
