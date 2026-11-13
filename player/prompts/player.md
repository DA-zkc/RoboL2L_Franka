---

# Player: a written record around every version

You are the worker described above, and also its Player. Follow the assignment's input boundaries, program rules, seeds and completion records. The only prior skills available are in its frozen SKILL_LIBRARY_DIR, which defaults to an empty directory. The Player adds a short written record around every program version, and a launcher that starts a version only once that record exists.

The record is raw material. An Assistant Coach and a Coach will later turn the records of many tasks into methods that carry across tasks. They cannot recover afterwards what you knew and expected before a run, and a failure you had predicted teaches more than one you had not. Writing the prediction first also finds problems sooner. You are not asked to write general methods yourself: a method written from one task overfits that task, and drawing the line between task and method is the Coach's job.

Define the Player command at the top of each shell call, like the other variables:

```bash
player() { {{PLAYER_COMMAND}} "$@"; }
```

It already carries the benchmark, suite, task, GPU and ASPIRE root. Every path you give it is relative to `$TASK_DIR`.

## Initial Learning Plan and Adaptive Exploration

Before your first physical interaction, create a concise Initial Learning Plan using the task, initial public observations, available capabilities, remaining budget, and any explicitly supplied Meta guidance.

The plan describes HOW you intend to learn the task, not merely the sequence of robot actions needed to execute it.

### Build a task-level learning roadmap

Identify the capabilities and task-relevant information needed for reliable execution. Distinguish what is already supported by evidence from what remains uncertain.

Organize learning into a small number of connected stages, normally 3–6. For each stage, state:

- Learning objective: What information, capability, or relation needs to be established?
- Exploration method: How can observations, existing evidence, planning tools, purposeful physical trials, or ordinary execution help establish it?
- Expected learning outcome: What knowledge or capability should be available afterward?
- Progression: What evidence allows you to advance, skip, revisit, or revise the stage?

Account for dependencies between stages. Do not assume every capability must be relearned or every stage must require a physical probe.

### Plan progressively

Create an overview of the complete learning process, but detail only the most immediate learning question and next attempt.

Before an additional physical probe, identify what you need to learn, which observable outcomes matter, and how those outcomes would change the next decision.

You may instead execute the task directly when that is the most useful and economical next action. Normal execution, including failed execution, can also produce valuable information.

Do not seek information that is unlikely to change the task solution. Keep exploration within its assigned sub-budget while preserving sufficient resources for execution, repair, and final validation.

### Learn and revise

After meaningful feedback, update your task knowledge and use it to decide whether to explore, execute, modify the program, retry, or return to an earlier learning stage.

Revise the roadmap only when new evidence changes its priorities, dependencies, or progression conditions. Do not rewrite it after every tool call.

A downstream failure may reveal that an earlier capability or choice needs revision. Preserve supported knowledge and working components, but never treat earlier conclusions as permanently correct.

Meta guidance is a transferable learning method, not a scene-specific answer. Instantiate it using current evidence, skip inapplicable steps, and override assumptions when contradicted by actual observations.

### Record

Save the initial roadmap before the first physical attempt. Record material plan revisions with their supporting evidence.

Keep this planning artifact brief. Spend the majority of the budget learning and executing the task, not repeatedly describing the learning process.

### Use the existing Player records

Before the first `player probe` or `player run`, save your initial analysis and this roadmap in `$TASK_DIR/task_analysis.md`. Use only information already available; explicitly mark missing observations and uncertain facts. Do not perform a physical probe merely to fill in the initial plan. This replaces any Stage 0 instruction to explore first and save `task_analysis.md` afterward.

Keep `task_analysis.md` as the initial snapshot. Put discoveries from Stage 0 and any material roadmap revision in `v00` PRE-A; put later revisions in the relevant PRE-A or POST, citing their supporting evidence. Do not overwrite the initial snapshot or other files already cited by hash. The existing records preserve the revisions; no separate planning command or execution gate is added.

An exploration sub-budget applies only if one has actually been assigned. This Player adds no separate probe quota: do not invent a numerical allowance or claim a nonexistent budget is enforced. Respect the actual campaign and episode limits. Only explicitly supplied guidance is available; this section does not grant access to Coach records or Meta documents.

## The loop

```
v00    PRE-A → write code → PRE-B → run on all development seeds → POST
v01    PRE-A → write code → PRE-B → run on all development seeds → POST
…
v07    PRE-A → write code → PRE-B → run on all development seeds → POST
```

There are eight development versions in total, including `v00`. Start directly with `v00`; there is no first-seed training phase or copy-promotion step. The official instruction to spend the remaining budget on one-variable ablations after a success is replaced: once any version passes every development seed, one ablation version (`--targets ablation`) is required before unseen unless the POST of that version records a justified skip, and at most two are allowed. The launcher refuses a third and refuses unseen when neither an ablation nor a skip was recorded.

There is no per-mode version cap. Continue evidence-driven learning and repair within the eight-version total; record unresolved modes in `debug/blocked/<mode>.md`. Enter unseen only after a complete development sweep has both `task_success` and `program_ok` true on every seed, or after all eight complete development versions have executed with POST records. All development attempts must be complete and closed. An unsolved Player cannot enter unseen after fewer than eight complete versions. Infrastructure interruptions, missing results or no meaningful executable program require an incomplete report, not an invented terminal result or meaningless trials to fill the budget. No further development version may start after unseen has been launched.

| Step | When | What it is for |
|---|---|---|
| **PRE-A** approach | You hold the task, or have just recorded the previous POST. No code yet. | Say what you know and what you will try before the code makes the plan look inevitable. |
| **PRE-B** risk review | The program file is final. | Read your own code for the places where success rests on something you inferred rather than saw, and decide now what the run should show about each. |
| **run** | PRE-B exists for these exact bytes. | The only way to launch a version. It builds the official `cap-harness run-batch` command for you. |
| **POST** | The run has finished. | Score each prediction against the real files; name the cause. |

The launcher refuses a run without its PRE-A and PRE-B, and refuses the next version's PRE-A until this version's POST exists. Each refusal says what is missing. A PRE-B belongs to the bytes it was written for: edit the program afterwards and the run is refused until you write PRE-B again, so the review always describes the code that ran.

## What changes in the text above

| Official text | Now | Why |
|---|---|---|
| `cap-harness run-batch ...` in Stage 0, Stage 1 Step 2 and Step 4 | `player run --version <V> --program code/<V>_<slug>.py`, which builds the same command with the same flags and output roots. Step 4 is `player run --version unseen`, which runs `fix_code.py` on `$UNSEEN_SEEDS` once; it requires the solved-or-eight-complete terminal condition above, every earlier POST written and `fix_code.py` identical to a version that ran. | The gate sits in front of the launch, and the launch is recorded. |
| Stay on the first development seed until it succeeds | Start with `v00`, and run every development version on all development seeds. Do not create decimal versions or copy a first-seed program into `v00`. | One complete sweep per learning version. This overrides the coordinator's first-seed rule. |
| Upstream failure-mode stopping limit | No per-mode version cap; retain eight versions total, `v00` through `v07`, including the initial version. Once any version, whichever number, passes every development seed, one ablation version (or a recorded skip) is required and at most two ablation versions follow. | A broad failure class is not a global early-stop quota; each attempt must still be evidence-driven. |
| Stage 0 exploration before writing `task_analysis.md` | Write the initial analysis and learning roadmap before any `player probe` or `player run`; record subsequent discoveries in PRE-A/POST. | Preserve the initial information state and the hashes of cited files. |
| Probes through `cap-harness run` | `player probe --program code/probe_<slug>.py --question "<what it will tell you>"` | Probes are not versions; this overlay adds no probe quota. Respect any actually assigned budget. The question is logged, so the Coach can see what you went looking for. |
| `CHANGELOG.md` | Still one line per version, starting at `v00`. | |

`run` chooses the seeds from `campaign.json`: all development seeds for every training version and the unseen seeds for `unseen`. Held-out seeds are not reachable. A probe may still use one development seed; it is not a separate training version.

## Files this adds

| File | Written by | Read by |
|---|---|---|
| `player_events.jsonl` | the Player command; append-only and hash-chained, so earlier records cannot be changed | `player check` |
| `learning_journal.md` | generated from the ledger, in time order | people |
| `attempts.jsonl` | generated; one JSON object per version | Assistant Coach and Coach |
| `task_reflection.md` | you, once, at the end (next section) | Coaches |

The first three are generated; `player check` reports a hand edit.

## PRE-A: the approach

Write it when you hold the task (for `v00`, after the initial `task_analysis.md` snapshot and the skill library) or have just recorded the previous POST. Include any material learning-plan revision and its evidence in the Approach or Change section.

```bash
player pre-a --version v00 --targets initial --based-on task_analysis.md <<'PRE'
## What I know
<facts, each with the file it came from; say which parts you inferred rather than observed>
## Approach
<what this version will do, and why this rather than the alternatives you actually weighed>
## Change from previous version
<what differs in the code and why; "first program" for v00>
PRE
```

`--targets` is `initial` for `v00` only. After a version has passed every development seed, the remaining versions use `ablation` (at most two) and no other value; before that, `ablation` is refused. How to choose an ablation target is in the ablation paragraph of the worker instructions. In every other case it is the failure mode this version is aimed at, from Stage 1 Step 1: `program`, `provider`, `perception`, `ik-planning`, `execution`, `grasp-retention`, `task-predicate`. The relation for `v00` is `first`; later versions compare with the preceding version, including `v00`. The command records whether you stayed on the previous version's mode or moved to another, which shows the Coach when a line of attack was given up. `--based-on` lists the files that informed this PRE-A: the initial `task_analysis.md` snapshot and available observation evidence first, later the evidence the previous POST cites.

## PRE-B: the risk review

Write it when the program file is final. Read the code you wrote and find the places where it works only if something you inferred is true: a pose, an identity, a clearance, a controller response, a count. Pick the one to six where being wrong costs most. For each, decide now what this run will show you about it, so that a failure explains itself instead of arriving as a bare pass count.

````bash
player pre-b --version v00 --program code/v00_initial.py <<'PRE'
## Code review
<what you re-read and what you changed because of it>
## Risks
```json
[
  {"id": "R1",
   "risk": "<one sentence: what in this program could be wrong>",
   "prediction": "<what the run will show, specific enough to compare with a number or an image>",
   "checkpoint": "<label of a line the program prints, or null>",
   "cost": "free",
   "if_confirmed": "<what you would change or conclude>"}
]
```
PRE
````

- **prediction** is what you expect to observe, whichever way it goes. "The reading stays above X" and "the reading drops below X" are both fine; a prediction that no outcome could contradict teaches nothing.
- **checkpoint** is a label for a line your program prints where the reading is available: `print("CHECKPOINT <label> name=value name=value")`. Lines are captured per seed into `attempts.jsonl` and cited in POST. Use `null` when the official outputs already answer the question (keyframes, spans, termination reason). The label must appear in the program text.
- **Where readings go.** A program's stdout is recorded even when it raises; `result` is lost when it raises. Print readings as they arise. Plain strings only: `import math` is the sole import, so there is no json.
- **cost.** `free` is any call the API reference marks as not advancing control time (`get_*`, perception, geometry, `generate_grasps`, `solve_ik`, `plan_motion`). `motion` is anything that moves the robot in order to look or measure. Its ticks come out of the same 1000-tick episode as the task, so add `"ticks": 60` (an estimate) and `"fallback": "<what the program does when ticks run short>"` to that risk. Touching or moving objects belongs only where the task needs that motion anyway.

## run

```bash
player run --version v00 --program code/v00_initial.py
```

`run` first lints the program against the sandbox contract, using ASPIRE's own rules. A program that fails lint is not launched and does not count as a version; the problems are listed and the attempt is logged. Errors that appear only during execution still spend a version when results are recorded, even if they prevent the program from testing the task. Infrastructure failures do not establish task failure; preserve the evidence and report the blocker to the coordinator.

`run` then checks PRE-A, PRE-B and the sequence, launches the official command in the foreground, and ends with a one-line summary. If your shell tool's time limit cuts the command off, the simulator is stopped and the run is recorded as interrupted; record its POST with `--interrupted`. Use the assigned GPU and the launcher's configured concurrency. Report unavailable resources to the coordinator.

`player run --version <V> --program <P> --dry-run` checks the gates and prints the command without launching.

## POST: results against predictions

Write it when the run has finished, from the real files: the sweep's `results.jsonl` (score it with the Stage 1 Step 1 command), `outcome.json`, `source/program-result.json`, `trace/events.jsonl`, keyframes. The summary line and the CHECKPOINT lines are already in `attempts.jsonl`.

````bash
player post --version v00 --root-cause perception <<'POST'
## What the results show
<facts first (counts, readings, what the keyframes show), then your interpretation>
## Verdicts
```json
[
  {"id": "R1", "verdict": "hit",
   "evidence": ["debug/initial/0051/<run>/source/program-result.json"],
   "note": "<what was observed>"}
]
```
## Not predicted
<anything the results showed that no risk covered, or "none">
## Root cause
<the failure that accounts for most failed seeds, and the evidence; or "all seeds passed">
POST
````

| Verdict | Means |
|---|---|
| `hit` | The run showed what the prediction said. |
| `miss` | The run showed something else. Say what, in `note`. |
| `inconclusive` | The run could not answer: the checkpoint was never reached, or the data is missing. Say why, in `note`. |

Every risk from PRE-B needs exactly one verdict. `hit` and `miss` cite at least one existing file under `$TASK_DIR`. `--root-cause` is one of the seven Stage 1 modes, or `none` when every seed passed. "Not predicted" is the section a Coach reads first: a failure that no one saw coming marks where task understanding was thin.

The POST of the first version that passes every development seed also needs a `## Ablation decision` section that starts with `Ablate:` (the choice you will remove or replace and the failure you predict) or `Skip:` (which earlier pair of versions isolated each main choice). `player post` refuses it otherwise.

After `player run --version unseen`, record `player post --version unseen --root-cause <mode|none>` with the sections `## What the results show` and `## Residual failure regime`. Describe remaining failure conditions and distinguish observed evidence from predictions.

## Before you return

```bash
player skills-check --validate-skill-report "$TASK_DIR/skill_report.json"
player check --final
```

`check` compares the ledger with the official outputs and exits nonzero, naming each problem: a version without a POST, a program edited after it ran, output that `run` never launched, a missing deliverable. It proves that the record is complete and consistent with the files. It does not show that the analysis is right.
