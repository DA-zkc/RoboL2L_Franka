# Player

The Player is a thin, enforced analysis layer over the official ASPIRE worker. The worker still explores, writes programs, debugs on the development seeds, checks the unseen seeds, writes `findings.md` and grades the shared robot skills. The coordinator still runs held-out validation, the independent verifier and skill promotion. The Player adds three things:

1. a written record around every program version (PRE-A, PRE-B, POST),
2. two gates that refuse to launch or advance a version unless that record exists,
3. a task reflection written after the task is finished.

Its outputs are raw material for an Assistant Coach and a Coach. The Player does not synthesise strategic or tactical skills itself. This is the sole Player implementation on main; Assistant Coach handoff uses its existing records and prompt-staging interface.

## The loop

```
v00.1  PRE-A → code → PRE-B → run → POST     one development seed, until it passes
v00.2  PRE-A → code → PRE-B → run → POST
v00    the v00.n that passed, copied unchanged → PRE-A → PRE-B → run (all development seeds) → POST
v01 …  PRE-A → code → PRE-B → run → POST     v01 to v07; eight versions in total with v00
unseen run (once) → POST
```

Version names extend ASPIRE's own `v00_initial.py`, `v01_<slug>.py` scheme. Only the first version gets decimals, because the coordinator guide keeps the worker on the first seed until it succeeds, without a cap, while the worker template budgets eight versions in total. The v00.n iterations run on one seed and do not count toward the eight.

| Record | Written | Contains |
|---|---|---|
| PRE-A | holding the task, or after the previous POST; before code | what is known, the approach, the change from the previous version, the targeted failure mode (`initial` or one of the seven Stage 1 modes). The command computes the relation to the previous approach: `first`, `same-class`, `new-class`, or `promoted` for v00 (an unchanged copy of the last v00.n, so it neither starts nor changes a line of attack) |
| PRE-B | code final | 1 to 6 risks, each with a prediction, a checkpoint label (or none), a cost (`free`, or `motion` with ticks and a fallback), and what would follow if confirmed. Bound to the program's sha256 |
| run | by `player run` | phase, seeds, exact command, output roots, program hash, then exit status, outcome per seed and the captured `CHECKPOINT` lines |
| POST | after the run | a verdict (`hit`, `miss`, `inconclusive`) with evidence files for every PRE-B risk, what was not predicted, and a root cause (one of the seven modes, or `none`) |

## Gates

`player run` is the only launcher. It builds the official `cap-harness run-batch` command from the profile in the worker template, so flags and output roots are the official ones.

| Gate | Refuses unless |
|---|---|
| PRE | PRE-A exists; PRE-B exists and its program hash equals the file being launched; static lint passes; the version is the next one in sequence |
| POST | every earlier attempt has a POST that gives one verdict per prediction, cites existing files, and names a root cause consistent with the outcome. Checked when the next PRE-A is written and again at launch |

The sequence is enforced: v00.1, v00.2, … until one passes the first development seed; then v00 (byte-identical to that program); then v01 … v07. A version that produced results never runs again. A launch that produced no results at all (the simulator never started) may be repeated. The unseen check runs once, on `fix_code.py`, which must equal a version that ran.

The gates establish that records exist and bind to the right program and results. They do not judge the thinking. A run started by calling cap-harness directly bypasses them, and `player check` finds it by comparing the official `debug/` outputs with the ledger.

## Lint

`player lint` (and PRE-B and `run`) check the program against the sandbox contract before anything launches: the harness's own validator rules (`global`, `from` imports, classes, `with`, private names, imports other than `math`), builtins outside the whitelist, and `ArmCommand`, `Trajectory` or `SynchronizedTrajectory` built without `embodiment=`. The rules are read from the ASPIRE checkout (`cap_harness.runtime`) when it is importable and fall back to a vendored copy otherwise; the rules' source is recorded.

Run against the saved programs of the 80-task campaign's tasks 1 and 3, the lint flags exactly the defective ones: task 3 v01 and v02 (zero information for fifteen seeds each) and task 1 v00 to v04, and passes every version after the fix. It cannot catch errors that appear only at run time.

## Files in `$TASK_DIR`

| File | Role |
|---|---|
| `player_events.jsonl` | the ledger: append-only, hash-chained, the only source of truth |
| `learning_journal.md` | generated view for people, in time order |
| `attempts.jsonl` | generated view for Assistant Coach and Coach: one object per version, with approach, risks, run, outcome, checkpoints, POST. `schema_version` is 1 |
| `task_reflection.md` | written by the worker last: path, judgments that mattered, mistakes, information that came too late, analysis that transfers |

`player check` verifies the chain, that both views still equal what the ledger renders, that programs were not edited after they ran, that every launched version has a POST, and that no official output exists without a logged launch. With `--final` it also requires `findings.md`, `skill_report.json`, `fix_code.py`, the unseen measurement and a reflection with its five sections. `player summary` prints the counts the reflection needs.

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

This runs the official `dispatch.py worker` unchanged and appends `player.md` and `reflection.md` through its `--append` option, so the Player prompt is the last thing in the worker prompt. The prompt says explicitly which official statements it replaces (the launch commands, the all-seeds rule for early versions, the version budget, the probe command). `player coordinator` does the same for the coordinator guide with a short overlay. A provenance file with source hashes is written next to each staged prompt. Verifier prompts are the official ones, unchanged.

## Not covered

- Phase-3 reruns write to a new attempt directory; the Player assumes the standard task directory.
- Single-GPU campaigns, where the coordinator launches episodes for the worker.
- Errors that appear only at run time are not caught by lint. Whether `import math` raises `SystemError` in some programs (task 1 v00) is unreproduced and is not linted.
- No claim is made that the prompts improve results. Evaluation is separate and later.

## Tests

`python -m unittest discover -s tests` runs the Player's tests against a fake `cap-harness`; no simulator is used. The gate flow, refusals, bypass audit, lint rules (including parity with the real ASPIRE runtime when the checkout is present), record parsing, ledger views, the CLI and prompt staging are covered. Assistant Coach handoff tests use the same fake worker; real-runtime lint parity checks require the sibling ASPIRE checkout.
