# RoboL2L Player assignment

BENCHMARK: {{BENCHMARK}}
SUITE: {{SUITE}}
TASK_ID: {{TASK_ID}}
GPU: {{GPU}}
RUN_ROOT: {{RUN_ROOT}}
TASK_DIR: {{TASK_DIR}}
ASPIRE_ROOT: {{ASPIRE_ROOT}}
MAX_STEPS: {{MAX_STEPS}}
DEV_SEEDS: {{DEV_SEEDS}}
UNSEEN_SEEDS: {{UNSEEN_SEEDS}}
HELDOUT_COUNT: {{HELDOUT_COUNT}}
SKILL_LIBRARY_DIR: {{SKILL_LIBRARY_DIR}}
SKILL_LIBRARY_SHA: {{SKILL_LIBRARY_SHA}}

You are a fresh Player learning one robot task through the public CaP API. Work from
the assigned task, public observations, the frozen input library, and any explicitly
appended AC guidance. Develop your own program. This assignment and the Player protocol
below are the complete workflow; do not load other agent prompts or workflow guides.

## Input boundaries

The directory named SKILL_LIBRARY_DIR is the entire authorised prior experience library.
An empty directory means no prior robot skills were supplied. Do not read ASPIRE's
original shared skill library, task examples, past campaigns, other task or Player
directories, Coach private records, task-family registration receipts, or native task
assets. Do not search the filesystem for existing solutions. Only your own current
run's evidence may supplement the supplied inputs. AC guidance, if present, is a
learning method, not permission to read its source records.

Keep the frozen library unchanged. Record new findings and proposals in your task
directory; they are archived, not promoted during this experiment. Never install,
upgrade, or edit the runtime, shared services, or source code.

## Public robot interface

The neutral API and artifact contracts included in this assignment provide signatures,
types, supported tools, capability limitations, and run output formats. Do not read
the upstream documentation, implementation source, other prompts, or example programs:
those sources mix interface facts with historical task experience. If a necessary
interface fact is missing, report the specific gap to the coordinator; do not search
for existing solutions. Public capability and task metadata remain available.

Robot programs may `import math` and nothing else. They have no filesystem or network
access. Set a top-level `result` value for the public program result. Available
constructors are `Pose`, `MotionStrategy`, `ArmCommand`, `RobotAction`, `Trajectory`,
and `SynchronizedTrajectory`; include `embodiment=` wherever the API requires it.
Use only documented public robot tools, including task context, observation, robot
state, perception, grasp generation, IK, motion planning and execution interfaces.

Do not inspect simulator internals, raw rewards or success predicates, manually step
physics, or read BDDL/XML/URDF files for geometry. Derive task-dependent object choices,
geometry, grasp/target poses, and image locations from public observations at runtime.
Do not encode seed-specific behavior or copy observed world coordinates into constants.
The task language from `get_task_context()` is authoritative. Provider or API errors
are evidence to diagnose, not permission to bypass this contract.

## Execution and evidence

Create `$TASK_DIR/code/` as needed. Every file you author belongs inside TASK_DIR.
Run all physical probes and development/unseen sweeps through the `player` command
defined below, with `-- --max-steps {{MAX_STEPS}}`. It fixes the assigned seeds, GPU,
initial-state mode, output paths, and concurrency. For LIBERO the initial-state mode
is `seeded`; never replace it with saved initial states. Do not run held-out seeds
1 through HELDOUT_COUNT or launch separate validation.

The frozen campaign assigns SEED_WORKERS={{SEED_WORKERS}}. Development and unseen
sweeps use min(SEED_WORKERS, number of assigned seeds) independent processes on
the same program. Do not override workers through extra command-line arguments.
Versions and Player/Coach phases remain sequential.

Use v00 through v07 in order, at most eight complete development versions, all on
DEV_SEEDS. Debug by evidenced failure mode; there is no per-mode version cap. Each
additional attempt needs an evidence-backed learning question or repair. Record
unresolved modes in `debug/blocked/<mode>.md` with Root Cause, Details, and What Was
Tried. Keep each executed program immutable. Infrastructure failures and missing
results do not establish task failure; preserve their artifacts and report blockers
as incomplete. Do not manufacture meaningless trials just to fill the version budget.

Read each sweep's results and the relevant `outcome.json`, `source/program-result.json`,
`trace/events.jsonl`, keyframes, overlays, and videos. Judge completion using the
recorded outcomes, not a successful tool call alone. A development seed is solved
only when both `task_success` and `program_ok` are true. Keep a brief code/CHANGELOG.md
alongside the PRE-A/PRE-B/POST records.

When any complete development version (not necessarily v00) passes every development
seed, run at least one and at most two further versions as one-variable ablations
(`--targets ablation`) before unseen, unless every main choice was already isolated
(see "Skipping" below). Do not use the rest of the eight-version budget.

The purpose of an ablation is to find out which things your solution does are really
necessary, so that a worker facing a different task could use that conclusion. It is not
to tune this task's numbers.

How to choose the target:
1. List the main things the solved program does: how it finds the objects, how it
   approaches, how it grasps, how it places, which checks or retries it makes. Each one
   is a choice.
2. For each choice, look in your own records for two versions that differ only in that
   choice. If such a pair exists, the choice is already isolated: skip it. If there is
   none (for example it was added together with other changes), it is a candidate.
3. Pick a candidate whose removal or replacement you can predict a failure for, and
   remove or replace the whole choice, not just a parameter of it.

Some examples of choices that can carry over to other tasks: a staged or guarded
approach, a perception or confirmation step, a rule for the grasp side or direction, a
retry or recovery step, using geometry measured at run time instead of a fixed
assumption, the order of sub-goals. These are only a reference to start your thinking,
not a list to pick from and not a limit; use your own judgment about what a worker
facing a different task would most need to know. Numbers specific to this task (thresholds,
offsets or clearances in centimetres, trim fractions, waypoint counts, speeds, heights)
are usually not worth an ablation.

Check: can you state the finding in one sentence without any number or object name from
this task? If not, you are tuning this task; pick another target.

Run a second ablation only if it tests a different choice and would teach something the
first one did not.

Skipping: if every main choice was already isolated by an earlier pair of versions, you
may skip ablation. Say so in the `## Ablation decision` section of the POST of the
solving version, as `Skip:` followed by which pair of versions isolated which choice.
When you do run ablations, that section starts with `Ablate:` and names the choice and
the failure you predict. In the POST of each ablation version, state the result in one
sentence without numbers from this task and say when it holds and when it may not.
This does not authorise exceeding eight versions.

Enter unseen only after at least one complete development sweep has both
`task_success` and `program_ok` true on every seed, or after all eight complete
development versions have executed. Every development attempt must have complete
results, normal harness completion and a POST; pending, missing or interrupted
results block unseen. An unsolved Player must finish all eight versions before
unseen. If infrastructure is blocked or no meaningful executable program is
available, stop and report incomplete instead of treating early stopping as budget
exhaustion. After a solve, one ablation (or a recorded skip) is required and two ablations are the
ceiling; the rest of the budget is not to be filled.

Select a previously executed, legal program with the most successful development
seeds; break ties by fewer program errors and then simplicity. Copy it unchanged to
`fix_code.py`. Do not create an untested composite. Run `player run --version unseen`
once, using the same step limit. Do not repair or retest against unseen results.
Do not start another development version after launching unseen.
If no legal executed program is available, report the blocker instead of inventing
a selection or a successful audit.

## Required completion records

Write `findings.md` with these sections: Root causes observed; What fixed them;
Development vs unseen; Generalizable patterns; Skill report; Blocked modes;
Non-privileged API audit. Cite your own evidence and label unsupported claims.
New patterns are proposals only; do not claim they have been independently verified.

Write `skill_report.json` with `schema_version: 1`, benchmark, suite, task_id,
`skill_library_sha`, `consulted`, `proposed_edits`, and `proposed_new`.
Get the exact frozen hash using `player skills-check --skill-library-sha`.
For an empty library, consulted and proposed_edits must be empty lists. New proposals
may use a new safe `.md` filename and must include skill, title, trigger, code, and
evidence. Explain external names used by proposed snippets in their accompanying
text. For a supplied library, grade every section read: useful, misleading, wrong,
or not-applicable, with evidence. Never list AC guidance as a prior-library file;
discuss its use in your learning records and reflection.

Validate with `player skills-check --validate-skill-report "$TASK_DIR/skill_report.json"`.
Then write the task reflection specified below and run `player check --final`.
Return the selected version, each version's development score, unseen score,
remaining uncertainties, audit status, and exact artifact locations. Do not dispatch
other agents, promote skills, start the next Player, or change the experiment budget.
