"""Naive V: compare learning iterations within ONE frozen task, never across tasks."""
from fractions import Fraction


def metrics(attempts, dev_seeds, full_version_limit=8):
    """Consume audited Player attempts. v00 promotion is evaluation, not new code.

    Count each executed v00.n and v01..v07 once; omit unseen, probes, lint-only
    records and void launches. A complete all-dev sweep establishes solve. The
    stock Player's eight-full-version budget is separate from the five AC rounds.
    """
    expected = set(dev_seeds)
    if not expected:
        raise ValueError("development seeds must not be empty")
    iterations, solved_at, rows, fulls = 0, None, [], []
    for attempt in attempts:
        name = attempt["version"]
        if name == "unseen":
            continue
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
            if attempt["kind"] == "full" and seeds != expected:
                raise ValueError("full sweep does not use the frozen development seeds")
            if attempt["kind"] == "gate" and seeds != {dev_seeds[0]}:
                raise ValueError("gate iteration does not use the first development seed")
            success = sum(x["task_success"] is True and x["program_ok"] is True for x in per_seed)
            executed.append((run, success, len(seeds)))
        if not executed:
            continue
        if len(executed) != 1 or attempt.get("status") != "closed":
            raise ValueError("repeated execution or missing POST")
        run, success, total = executed[0]
        if name != "v00":
            iterations += 1
        if attempt["kind"] == "full":
            fulls.append(name)
            if fulls != [f"v{i:02d}" for i in range(len(fulls))]:
                raise ValueError("full versions are not consecutive")
            if not iterations:
                raise ValueError("missing initial learning iterations")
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
    return {"status": "solved" if solved_at is not None else "budget_exhausted",
            "solve_iterations": solved_at, "learning_iterations": iterations,
            "full_versions": len(fulls), "full_version_limit": full_version_limit,
            "final_successes": last["successes"], "final_trials": last["trials"],
            "final_version": last["version"], "rows": rows}


def compare(baseline, guided):
    """Strict gain admits; equality and regression request the next task/AC round."""
    for value in (baseline, guided):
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
                      "Baseline Player is no worse; revise experience on a new similar task."}
