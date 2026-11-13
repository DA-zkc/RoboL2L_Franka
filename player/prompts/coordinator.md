
---

# Player overlay for the coordinator

Follow the experiment assignment and the input boundaries above. Initialise only new campaign directories with explicit GPU, seed partitions and frozen prior-skill settings. A missing or null `prior_skill_library` means an empty library. Skill promotion, independent skill verification, held-out validation and reruns are not automatic operations.

**Training sequence.** Override the instruction to stay on the first development seed until it succeeds. Every Player starts directly at `v00` and runs all development seeds for each version, through `v07` at most. These eight versions include the initial version; there is no decimal-version phase or unchanged-copy promotion. There is no per-mode version cap; require evidence-driven attempts and preserve unresolved-mode records in `debug/blocked/<mode>.md`. After any version passes every development seed, require one one-variable ablation (`--targets ablation`) or a skip recorded in that version's POST, allow at most two ablations, then unseen; the launcher refuses a third and refuses unseen with neither. Do not ask a worker to return to first-seed training.

**Before unseen.** Require either a complete development sweep with both `task_success` and `program_ok` true on every seed, or all eight complete development versions with POST records. Every development attempt must have complete results, normal harness completion and a POST. An unsolved Player cannot enter unseen after fewer than eight complete versions. Pending, missing or interrupted results block unseen. If infrastructure is blocked or no meaningful executable program is available, preserve evidence and report incomplete; do not force meaningless trials to fill the budget or hand an incomplete trajectory to V as a terminal result. After a solve, one ablation or a justified skip is required and two ablations are the ceiling; unseen is still a single measurement. Never resume development after unseen has been launched, including to fill an earlier incomplete budget.

**Initial learning plan.** Before any `player probe` or `player run`, the worker saves its initial analysis and concise learning roadmap in `task_analysis.md`, using available evidence and marking unknowns. This replaces the Stage 0 order of exploring before saving that file. Preserve it as an initial snapshot; subsequent observations and material plan revisions belong in PRE-A/POST with evidence references. This is a prompt and record convention, not a new execution gate. No additional exploration quota is introduced: an exploration sub-budget applies only when actually assigned.

**Staging a worker.** Use the Player command. It assembles the neutral RoboL2L assignment, learning protocol, reflection instructions and any explicit guidance, with the frozen skill-library path and hash. It does not append upstream historical-experience instructions.

```bash
player() { {{PLAYER_COMMAND}} "$@"; }
player --run-root "$RUN_ROOT" --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" --gpu "$GPU" dispatch worker
```

It prints the path of the prompt file. Start a fresh worker conversation, tell it to read that file and follow it, and keep using that conversation. Do not read or promote its skill proposals into another Player's library. This experiment dispatches no independent skill verifier.

**Which tasks.** The tasks you stage come from the campaign's task list, as in the official guide. The task generator will take over choosing them; nothing else about staging changes when it does.

**At hand-off.** In addition to the official deliverables, run the worker's check and read its answer:

```bash
player --run-root "$RUN_ROOT" --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" check --final
```

It exits nonzero and names each problem. Typical ones: a version with no POST, a program edited after it ran, output in the `debug/` directories that did not come from `player run`, a missing `task_reflection.md`. A bypass means the worker launched cap-harness directly; ask it for a labelled retrospective note and keep the output, because deleting it would hide the omission. Do not reuse a worker's journal for a different task.

**Reruns and coaches.** Follow only the assigned AC loop. Each guided Player has a fresh task directory and the identical frozen initial library; the previous Player's programs and records remain private to the coordinator and AC. Assistant Coach reads the authorised history and sends only its two guidance sections to the fresh Player. This overlay does not start C/TG or grant permission to continue old experiments with new inputs.
