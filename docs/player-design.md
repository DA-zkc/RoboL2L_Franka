# Player

The Player is a thin, enforced analysis layer over the official ASPIRE worker. The worker still explores, writes programs, debugs on the development seeds, checks the unseen seeds, writes `findings.md` and grades the shared robot skills. The coordinator still runs held-out validation, the independent verifier and skill promotion. The Player adds:

1. a written record around every program version (PRE-A, PRE-B, POST),
2. two gates that refuse to launch or advance a version unless that record exists,
3. a task reflection written after the task is finished.
4. a concise initial learning roadmap, kept with the initial analysis and revised through the existing records.

Its outputs are raw material for an Assistant Coach and a Coach. The Player does not synthesise strategic or tactical skills itself. This is the sole Player implementation on main; Assistant Coach handoff uses its existing records and prompt-staging interface.

## The loop

```
v00    PRE-A → code → PRE-B → run (all development seeds) → POST
v01 …  PRE-A → code → PRE-B → run (all development seeds) → POST
v07    the eighth and final development version
unseen run (once) → POST
```

Version names use ASPIRE's `v00_initial.py`, `v01_<slug>.py` scheme. New runs start directly at `v00`; every version runs all development seeds and counts toward the eight-version budget. There is no first-seed training phase or byte-identical copy promotion. The worker and coordinator overlays explicitly override the upstream first-seed instruction. The official per-mode limit and successful-first-version ablation requirement remain in force within that budget.

Before any `player probe` or `player run`, save the initial analysis and learning roadmap in `task_analysis.md`, using available public evidence and marking unknowns. The roadmap normally has 3–6 connected learning stages, each with an objective, exploration method, expected learning outcome and progression conditions. It describes how to learn, not only which robot actions to perform. Detail the next useful question; direct execution can itself provide information.

Keep that file as the initial snapshot. Record new observations and material roadmap revisions in `v00` PRE-A and subsequent PRE-A/POST, with supporting evidence. Do not rewrite files already cited by hash: AC indexing checks those references. This replaces Stage 0's exploration-before-analysis order without adding a planning command or hard execution gate. Exploration sub-budgets apply only when actually assigned; no new probe quota is introduced. The full wording is in [the Player prompt](../player/prompts/player.md).

| Record | Written | Contains |
|---|---|---|
| PRE-A | holding the task, or after the previous POST; before code | what is known, the approach, material learning-plan revisions, the change from the previous version, the targeted failure mode (`initial` for v00 or one of the seven Stage 1 modes thereafter). The relation is `first` for v00; later versions compare with the preceding version as `same-class` or `new-class` |
| PRE-B | code final | 1 to 6 risks, each with a prediction, a checkpoint label (or none), a cost (`free`, or `motion` with ticks and a fallback), and what would follow if confirmed. Bound to the program's sha256 |
| run | by `player run` | phase, seeds, exact command, output roots, program hash, then exit status, outcome per seed and the captured `CHECKPOINT` lines |
| POST | after the run | a verdict (`hit`, `miss`, `inconclusive`) with evidence files for every PRE-B risk, what was not predicted, and a root cause (one of the seven modes, or `none`) |

## Gates

`player run` is the only launcher. It builds the official `cap-harness run-batch` command from the profile in the worker template, so flags and output roots are the official ones.

| Gate | Refuses unless |
|---|---|
| PRE | PRE-A exists; PRE-B exists and its program hash equals the file being launched; static lint passes; the version is the next one in sequence |
| POST | every earlier attempt has a POST that gives one verdict per prediction, cites existing files, and names a root cause consistent with the outcome. Checked when the next PRE-A is written and again at launch |

The sequence is enforced: `v00`, `v01`, … `v07`. Decimal versions are refused by new execution commands. A version that produced results never runs again. A launch that produced no results at all (the simulator never started) may be repeated. The unseen check runs once, on `fix_code.py`, which must equal a version that ran. Independent probes may still default to the first development seed; this does not create a separate training phase.

The gates establish that records exist and bind to the right program and results. They do not judge the thinking. A run started by calling cap-harness directly bypasses them, and `player check` finds it by comparing the official `debug/` outputs with the ledger.

## Lint

`player lint` (and PRE-B and `run`) check the program against the sandbox contract before anything launches: the harness's own validator rules (`global`, `from` imports, classes, `with`, private names, imports other than `math`), builtins outside the whitelist, and `ArmCommand`, `Trajectory` or `SynchronizedTrajectory` built without `embodiment=`. The rules are read from the ASPIRE checkout (`cap_harness.runtime`) when it is importable and fall back to a vendored copy otherwise; the rules' source is recorded.

Run against the saved programs of the 80-task campaign's tasks 1 and 3, the lint flags exactly the defective ones: task 3 v01 and v02 (zero information for fifteen seeds each) and task 1 v00 to v04, and passes every version after the fix. It cannot catch errors that appear only at run time.

## Files in `$TASK_DIR`

| File | Role |
|---|---|
| `player_events.jsonl` | the ledger: append-only, hash-chained, the only source of truth |
| `learning_journal.md` | generated view for people, in time order |
| `attempts.jsonl` | generated view for Assistant Coach and Coach: one object per version, with approach, risks, run, outcome, checkpoints, POST. New records use `schema_version` 2 and the full-development learning protocol |
| `task_reflection.md` | written by the worker last: path, judgments that mattered, mistakes, information that came too late, analysis that transfers |

`player check` verifies the chain, that both views still equal what the ledger renders, that programs were not edited after they ran, that every launched version has a POST, and that no official output exists without a logged launch. With `--final` it also requires `findings.md`, `skill_report.json`, `fix_code.py`, the unseen measurement and a reflection with its five sections. `player summary` prints the counts the reflection needs.

Schema v1 ledgers remain readable with their original rendering, decimal version names and promotion records. They are not migrated or rewritten. Appending to a v1 ledger and mixing schemas within one ledger are refused; use the frozen old implementation to continue an old experiment. New V metrics accept only the schema v2 full-development protocol, count `v00` as learning iteration 1, and reject cross-protocol comparisons rather than reinterpreting historical results.

## Commands

```
player pre-a   --version V --targets T --based-on FILE... < body
player pre-b   --version V --program code/V_<slug>.py < body
player run     --version V [--program P] [--dry-run] [--timeout-s N] [-- extra cap-harness args]
player post    --version V --root-cause C [--interrupted] < body
player probe   --program code/probe_<slug>.py --question "..." [--seed N]
player check   [--final]        player summary        player lint --program P
player dispatch worker|verify   player coordinator    player init|progress|validate|skills-check -- ARGS
```

Global options (`--aspire-root --run-root --benchmark --suite --task-id --gpu`) go before the subcommand. The staged worker prompt defines a shell function `player` that already carries them.

## Staging a worker

```
python -m player --aspire-root ../ASPIRE --run-root RUN --benchmark libero-pro \
  --suite libero_goal_swap --task-id 3 --gpu 0 dispatch worker
```

This runs the official `dispatch.py worker` unchanged and appends `player.md` and `reflection.md` through its `--append` option. The prompt says explicitly which official statements it replaces: launch commands, first-seed training, the initial analysis order and the probe command. Every development version uses all seeds within the eight-version budget; successful-first-version ablations remain required. `player coordinator` applies the same sequence and planning replacements to the coordinator guide. A provenance file with source hashes is written next to each staged prompt. Verifier prompts are the official ones, unchanged.

## Not covered

- Phase-3 reruns write to a new attempt directory; the Player assumes the standard task directory.
- Single-GPU campaigns, where the coordinator launches episodes for the worker.
- Errors that appear only at run time are not caught by lint. Whether `import math` raises `SystemError` in some programs (task 1 v00) is unreproduced and is not linted.
- No claim is made that the prompts improve results. Evaluation is separate and later.

## Tests

`python -m unittest discover -s tests` runs the Player's tests against a fake `cap-harness`; no simulator is used. The gate flow, refusals, bypass audit, lint rules (including parity with the real ASPIRE runtime when the checkout is present), record parsing, ledger views, the CLI and prompt staging are covered. Assistant Coach handoff tests use the same fake worker; real-runtime lint parity checks require the sibling ASPIRE checkout.
