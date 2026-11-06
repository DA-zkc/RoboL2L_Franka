
---

# Player overlay for the coordinator

The coordinator guide above stands except for the explicit replacements below: initialisation, GPU ownership, seed partitions, skill-report validation, Stage 2 `run_validation.py`, the independent verifier, skill promotion and phase-3 reruns remain official operations. This overlay changes the initial training sequence, planning record, worker staging and hand-off checks.

**Training sequence.** Override the instruction to stay on the first development seed until it succeeds. Every Player starts directly at `v00` and runs all development seeds for each version, through `v07` at most. These eight versions include the initial version; there is no decimal-version phase or unchanged-copy promotion. Keep the official per-mode limit and the successful-first-version one-variable ablation requirement within this version budget. Do not ask a worker to return to first-seed training.

**Initial learning plan.** Before any `player probe` or `player run`, the worker saves its initial analysis and concise learning roadmap in `task_analysis.md`, using available evidence and marking unknowns. This replaces the Stage 0 order of exploring before saving that file. Preserve it as an initial snapshot; subsequent observations and material plan revisions belong in PRE-A/POST with evidence references. This is a prompt and record convention, not a new execution gate. No additional exploration quota is introduced: an exploration sub-budget applies only when actually assigned.

**Staging a worker.** Use the Player command; it runs the official `dispatch.py worker` with its own `--append`, so the worker receives the official template plus the Player prompt in one file.

```bash
player() { {{PLAYER_COMMAND}} "$@"; }
player --run-root "$RUN_ROOT" --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" --gpu "$GPU" dispatch worker
```

It prints the path of the prompt file. Start a fresh worker conversation, tell it to read that file and follow it, and keep using that conversation. Verifiers still come from the official `dispatch.py verify`. The verifier must not receive the journal, `attempts.jsonl` or the reflection: it re-solves from the proposal and the library alone, and anything else would leak the worker's path into the check.

**Which tasks.** The tasks you stage come from the campaign's task list, as in the official guide. The task generator will take over choosing them; nothing else about staging changes when it does.

**At hand-off.** In addition to the official deliverables, run the worker's check and read its answer:

```bash
player --run-root "$RUN_ROOT" --benchmark "$BENCHMARK" --suite "$SUITE" --task-id "$TASK_ID" check --final
```

It exits nonzero and names each problem. Typical ones: a version with no POST, a program edited after it ran, output in the `debug/` directories that did not come from `player run`, a missing `task_reflection.md`. A bypass means the worker launched cap-harness directly; ask it for a labelled retrospective note and keep the output, because deleting it would hide the omission. Do not reuse a worker's journal for a different task.

**Reruns and coaches.** A phase-3 rerun starts a new attempt directory as the official guide describes. The previous attempt's journal and ledger stay with it. Assistant Coach and Coach are not run by this overlay; they will read `attempts.jsonl` and `task_reflection.md`, whose layout is versioned by `schema_version`.
