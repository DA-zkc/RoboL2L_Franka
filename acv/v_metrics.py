"""Read-only measurements for agent V, separate from frozen legacy metrics."""
import hashlib
import json
from pathlib import Path

from player.journal import LEDGER, Ledger, assemble

from .verifier import metrics


def _seed_set(seeds):
    if not seeds or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("V requires nonempty unique integer seed sets")
    return set(seeds)


def collect(manifest, dev_seeds, unseen_seeds):
    """Measure a verified archive without reading the original Player directory.

    Costs count completed episode records, including probes. Unknown work is
    reported explicitly, never silently turned into zero. Control steps exclude
    simulator reset settling, as defined by the recorded outcome field.
    """
    dev, unseen = _seed_set(dev_seeds), _seed_set(unseen_seeds)
    if dev & unseen:
        raise ValueError("development and unseen seeds overlap")
    files = manifest["files"]
    if LEDGER not in files:
        raise ValueError("V needs the archived Player ledger")
    root = Path(files[LEDGER]["path"]).absolute().parent

    def read(name, optional=False):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("V evidence path escapes its archive")
        ref = files.get(relative.as_posix())
        if ref is None:
            if optional:
                return None
            raise ValueError("missing archived evidence: " + str(name))
        path = Path(ref["path"]).absolute()
        if path != root / relative or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("V evidence reference is outside its archive")
        current = root
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise ValueError("V evidence cannot be a symlink")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != ref["sha256"]:
            raise ValueError("archived V evidence changed: " + str(name))
        return data

    read(LEDGER)
    events = Ledger(root, manifest["task"]).read()
    if not events or events[-1]["hash"] != manifest["ledger_head"]:
        raise ValueError("archived ledger head differs from manifest")
    attempts = assemble(events)
    core = metrics(list(attempts.values()), dev_seeds)
    if any(manifest["metrics"].get(key) != value for key, value in core.items()):
        raise ValueError("archived legacy metrics differ from the Player ledger")

    check = attempts.get("unseen")
    if not check or check["status"] != "closed" or len(check["runs"]) != 1:
        raise ValueError("V requires one complete unseen check with POST")
    run = check["runs"][0]
    end = run["end"]
    if not end or end["status"] != "completed" or end["exit_code"] != 0:
        raise ValueError("V requires normally completed unseen execution")
    outcome = end["outcome"]
    rows = outcome["per_seed"]
    if (_seed_set(run["seeds"]) != unseen or outcome.get("missing_seeds") or
            outcome["seeds_total"] != len(unseen) or len(rows) != len(unseen) or
            {row["seed"] for row in rows} != unseen or any(
                type(row["seed"]) is not int or type(row.get("task_success")) is not bool or
                type(row.get("program_ok")) is not bool for row in rows)):
        raise ValueError("incomplete or mismatched unseen seed results")

    def episode(directory, row=None):
        if not directory:
            return None, "missing episode directory"
        name = str(Path(directory) / "outcome.json")
        data = read(name, optional=True)
        if data is None:
            return None, "missing " + name
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError("raw outcome must be an object: " + name)
        if row is not None and any(type(result.get(key)) is not bool or result[key] != row[key]
                                   for key in ("task_success", "program_ok")):
            raise ValueError("raw outcome differs from recorded seed result: " + name)
        steps = result.get("steps_executed")
        if type(steps) is not int or steps < 0:
            return None, "missing or invalid steps_executed: " + name
        return steps, None

    unseen_rows = []
    for row in rows:
        steps, missing = episode(row.get("run_dir"), row)
        unseen_rows.append({"seed": row["seed"],
                            "success": row["task_success"] and row["program_ok"],
                            "task_success": row["task_success"], "program_ok": row["program_ok"],
                            "steps_executed": steps, "missing": missing,
                            "termination_reason": row.get("termination_reason"),
                            "run_dir": row.get("run_dir")})
    unseen_rows.sort(key=lambda row: row["seed"])

    selected = run.get("selected_version")
    selected_row = next((row for row in core["rows"] if row["version"] == selected), None)
    if selected_row is None:
        raise ValueError("unseen selected version is not a completed development version")
    selected_runs = attempts[selected]["runs"]
    if not any(old["program"]["sha256"] == run["program"]["sha256"] for old in selected_runs):
        raise ValueError("unseen program differs from the selected development version")

    def costs(cutoff):
        count, steps = 0, 0
        missing, unknown_episodes = [], False
        seen_directories = set()

        def add(directory, row=None):
            nonlocal count, steps, unknown_episodes
            if directory and directory in seen_directories:
                raise ValueError("episode directory is reused in the learning ledger")
            if directory:
                seen_directories.add(directory)
            value, problem = episode(directory, row)
            # Formal seed rows establish episode returns even if raw costs are missing.
            # For probes, a directory without an outcome does not establish completion.
            if row is not None or (directory and str(Path(directory) / "outcome.json") in files):
                count += 1
            else:
                unknown_episodes = True
            if problem:
                missing.append(problem)
            else:
                steps += value

        for attempt in attempts.values():
            if attempt["version"] == "unseen":
                continue
            for learning_run in attempt["runs"]:
                if learning_run["index"] > cutoff:
                    continue
                finish = learning_run["end"]
                if not finish or finish["index"] > cutoff:
                    missing.append("unfinished learning launch: " + attempt["version"])
                    unknown_episodes = True
                    continue
                returned = finish["outcome"]["per_seed"]
                if (finish["status"] != "completed" or finish["exit_code"] != 0 or
                        len(returned) != len(learning_run["seeds"])):
                    missing.append("incomplete or void learning launch: " + attempt["version"])
                    unknown_episodes = True
                for row in returned:
                    add(row.get("run_dir"), row)
        for event in events:
            if event["kind"] != "probe" or event["index"] > cutoff:
                continue
            probe = event["data"]
            directories = probe.get("run_dirs", [])
            if probe.get("status") != "completed" or probe.get("exit_code") != 0 or not directories:
                missing.append("incomplete or void probe at ledger event " + str(event["index"]))
                unknown_episodes = True
            for directory in directories:
                add(directory)
        return {"episodes": None if unknown_episodes else count,
                "recorded_episodes": count, "control_steps": None if missing else steps,
                "recorded_control_steps": steps, "complete": not missing,
                "missing": missing}

    solved = core["solve_iterations"]
    first_solve_cost = None
    if solved is not None:
        version = core["rows"][solved - 1]["version"]
        first_solve_end = next(item["end"]["index"] for item in attempts[version]["runs"]
                               if item["end"]["outcome"]["seeds_total"])
        first_solve_cost = costs(first_solve_end)
    return {**core, "solve_iterations_ok": solved <= 3 if solved is not None else None,
            "selected_version": selected, "selected_development": dict(selected_row),
            "unseen": {"successes": sum(row["success"] for row in unseen_rows),
                       "trials": len(unseen_rows), "per_seed": unseen_rows},
            "costs": {"to_first_solve": first_solve_cost,
                      "learning_total": costs(run["index"] - 1)}}


def paired_execution(baseline, guided):
    """Execution steps on the same seeds successfully completed by both Players."""
    left = {row["seed"]: row for row in baseline["unseen"]["per_seed"]}
    right = {row["seed"]: row for row in guided["unseen"]["per_seed"]}
    if left.keys() != right.keys():
        raise ValueError("cannot pair different unseen seed sets")
    seeds = sorted(seed for seed in left if left[seed]["success"] and right[seed]["success"])
    pairs = [{"seed": seed, "baseline_steps": left[seed]["steps_executed"],
              "guided_steps": right[seed]["steps_executed"]} for seed in seeds]
    complete = bool(pairs) and all(type(row[key]) is int and row[key] >= 0
                                  for row in pairs for key in ("baseline_steps", "guided_steps"))
    baseline_mean = sum(row["baseline_steps"] for row in pairs) / len(pairs) if complete else None
    guided_mean = sum(row["guided_steps"] for row in pairs) / len(pairs) if complete else None
    return {"seeds": seeds, "count": len(seeds), "complete": complete,
            "baseline_mean_steps": baseline_mean, "guided_mean_steps": guided_mean,
            "mean_delta": guided_mean - baseline_mean if complete else None,
            "per_seed": pairs}
