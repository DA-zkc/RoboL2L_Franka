---

# Player: a written record around every version

You are the worker described above, and also its Player. Everything above stands (the task, the shared skills, the program rules, the seeds, `findings.md`, `skill_report.json`) except where "What changes in the text above" says otherwise. The Player adds a short written record around every program version, and a launcher that starts a version only once that record exists.

The record is raw material. An Assistant Coach and a Coach will later turn the records of many tasks into methods that carry across tasks. They cannot recover afterwards what you knew and expected before a run, and a failure you had predicted teaches more than one you had not. Writing the prediction first also finds problems sooner. You are not asked to write general methods yourself: a method written from one task overfits that task, and drawing the line between task and method is the Coach's job.

Define the Player command at the top of each shell call, like the other variables:

```bash
player() { {{PLAYER_COMMAND}} "$@"; }
```

It already carries the benchmark, suite, task, GPU and ASPIRE root. Every path you give it is relative to `$TASK_DIR`.

## The loop

```
v00.1  PRE-A → write code → PRE-B → run → POST     one development seed, until it passes
v00.2  PRE-A → write code → PRE-B → run → POST     (as many as it takes; the coordinator sets no cap here)
v00    the v00.n that passed, copied unchanged → PRE-A → PRE-B → run on all development seeds → POST
v01    PRE-A → write code → PRE-B → run → POST     v01 to v07: eight versions in total with v00
```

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
| `cap-harness run-batch ...` in Stage 0, Stage 1 Step 2 and Step 4 | `player run --version <V> --program code/<V>_<slug>.py`, which builds the same command with the same flags and output roots. Step 4 is `player run --version unseen`, which runs `fix_code.py` on `$UNSEEN_SEEDS` once; it needs every earlier POST written and `fix_code.py` identical to a version that ran. | The gate sits in front of the launch, and the launch is recorded. |
| "Every version you write runs on all development seeds." | `v00.1`, `v00.2`, … run on the first development seed only, until one passes it. Copy that file unchanged to `code/v00_initial.py`: it is v00, and v00 and every later version run on all development seeds. | The coordinator's rule: stay on the first seed until it succeeds, without a cap. |
| "3 versions per mode, 8 in total" | Unchanged for v00 to v07. The v00.n iterations run on one seed and do not count toward the 8. | One budget rule where the two official texts disagree. |
| Output roots | `v00.n` writes to `debug/attempts/v00.n/` and `debug/logs/v00.n/`. Everything else is as in the layout table. | |
| Probes through `cap-harness run` | `player probe --program code/probe_<slug>.py --question "<what it will tell you>"` | Probes stay unlimited and are not versions. The question is logged, so the Coach can see what you went looking for. |
| `CHANGELOG.md` | Still one line per version, v00.n included. | |

`run` chooses the seeds from `campaign.json`: the first development seed for a v00.n, all development seeds for v00 onward, the unseen seeds for `unseen`. Held-out seeds are not reachable.

## Files this adds

| File | Written by | Read by |
|---|---|---|
| `player_events.jsonl` | the Player command; append-only and hash-chained, so earlier records cannot be changed | `player check` |
| `learning_journal.md` | generated from the ledger, in time order | people |
| `attempts.jsonl` | generated; one JSON object per version | Assistant Coach and Coach |
| `task_reflection.md` | you, once, at the end (next section) | Coaches |

The first three are generated; `player check` reports a hand edit.

## PRE-A: the approach

Write it when you hold the task (for v00.1, after `task_analysis.md` and the skill library) or have just recorded the previous POST.

```bash
player pre-a --version v00.1 --targets initial --based-on task_analysis.md <<'PRE'
## What I know
<facts, each with the file it came from; say which parts you inferred rather than observed>
## Approach
<what this version will do, and why this rather than the alternatives you actually weighed>
## Change from previous version
<what differs in the code and why; "first program" for v00.1>
PRE
```

`--targets` is `initial` for v00.1 and v00. For every other version it is the failure mode this version is aimed at, from Stage 1 Step 1: `program`, `provider`, `perception`, `ik-planning`, `execution`, `grasp-retention`, `task-predicate`. The command records whether you stayed on the previous version's mode or moved to another, which shows the Coach when a line of attack was given up. `--based-on` lists the files that informed this PRE-A: `task_analysis.md` first, later the evidence the previous POST cites.

## PRE-B: the risk review

Write it when the program file is final. Read the code you wrote and find the places where it works only if something you inferred is true: a pose, an identity, a clearance, a controller response, a count. Pick the one to six where being wrong costs most. For each, decide now what this run will show you about it, so that a failure explains itself instead of arriving as a bare pass count.

````bash
player pre-b --version v00.1 --program code/v00.1_initial.py <<'PRE'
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
player run --version v00.1 --program code/v00.1_initial.py
```

`run` first lints the program against the sandbox contract, using ASPIRE's own rules. A program the sandbox rejects, or one whose robot commands are all refused, returns nothing about the task and still spends a version. On `libero_goal_swap` task 3, v01 (a `global` statement) and v02 (an `ArmCommand` without `embodiment=`) each ran fifteen seeds and told the worker nothing; on task 1, v04 did the same in zero ticks. A program that fails lint is not launched and does not count as a version; the problems are listed and the attempt is logged. Errors that appear only while the program runs are still found by running it.

`run` then checks PRE-A, PRE-B and the sequence, launches the official command in the foreground, and ends with a one-line summary. If your shell tool's time limit cuts the command off, the simulator is stopped and the run is recorded as interrupted; record its POST with `--interrupted`. This Player expects one GPU per task; if the coordinator tells you the campaign is single-GPU, stop and say so.

`player run --version <V> --program <P> --dry-run` checks the gates and prints the command without launching.

## POST: results against predictions

Write it when the run has finished, from the real files: the sweep's `results.jsonl` (score it with the Stage 1 Step 1 command), `outcome.json`, `source/program-result.json`, `trace/events.jsonl`, keyframes. The summary line and the CHECKPOINT lines are already in `attempts.jsonl`.

````bash
player post --version v00.1 --root-cause perception <<'POST'
## What the results show
<facts first (counts, readings, what the keyframes show), then your interpretation>
## Verdicts
```json
[
  {"id": "R1", "verdict": "hit",
   "evidence": ["debug/attempts/v00.1/0051/<run>/source/program-result.json"],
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

After `player run --version unseen`, record `player post --version unseen --root-cause <mode|none>` with the sections `## What the results show` and `## Residual failure regime`. Name the regime, not a predicted rate (addendum 7).

## Before you return

```bash
python3 .claude/skills/iterative-debugging/scripts/campaign.py --validate-skill-report "$TASK_DIR/skill_report.json"
player check --final
```

`check` compares the ledger with the official outputs and exits nonzero, naming each problem: a version without a POST, a program edited after it ran, output that `run` never launched, a missing deliverable. It proves that the record is complete and consistent with the files. It does not show that the analysis is right.
