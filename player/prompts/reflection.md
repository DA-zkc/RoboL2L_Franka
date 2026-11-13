
# Task reflection

Write `task_reflection.md` last: after `findings.md` and `skill_report.json` are written and valid, and after the unseen check is recorded. By then you know how the task ended, and the unseen check has shown what remains unsolved. `findings.md` records evidence and possible new skill proposals; proposals are archived without changing any Player's frozen input library. This file looks back at how you worked, for the Coaches. It adds to those two files and replaces neither.

For a completed trajectory, unseen follows either a full development sweep with `task_success` and `program_ok` on every seed, or eight complete development versions with POST records. There is no per-mode version cap. If an infrastructure blocker, missing results or no meaningful executable program stops the task earlier, preserve an incomplete reflection with the available evidence and missing measurements; do not invent unseen results or claim a successful final audit. Never resume development after unseen has been launched. After a version passes every development seed, one ablation version (or a recorded skip in that POST) and at most two ablation versions come before unseen.

Read the initial learning roadmap in `task_analysis.md`, `learning_journal.md` in full, then `attempts.jsonl`, then `player summary`. The summary gives you the counts (complete development versions used from `v00` onward, how often you changed failure mode, hits, misses and inconclusive predictions) so you do not have to recount them.

Write `$TASK_DIR/task_reflection.md` with these five sections. `player check --final` looks for the headings and a real body under each. Cite versions and records (`v00 POST R1`, `v03 PRE-A`) and original evidence files. Mark each claim as observed, inferred, or a counterfactual such as "this would have saved two versions"; a Coach weighs the three differently.

## Path through the attempts

What each version taught, and where the direction changed. Explain which initial learning stages were advanced, skipped, revisited or revised and which evidence changed the roadmap. Cite the existing PRE-A/POST revisions rather than rewriting the plan retrospectively. Include the abandoned directions and the versions that added little; the winning program alone is not the story. If the first attempt succeeded, say which of the ideas you wrote down were never tested.

## Judgments that mattered

The analysis steps and decisions that moved the task forward, and the ones that looked sound and misled you. Say what the judgment rested on (a reading, an image, a skill, a habit) and what showed it right or wrong.

## Mistakes

Assumptions that were wrong or stayed untested, and versions spent on them. For each: what the assumption was, the earliest evidence in your records that contradicted it, and when you noticed. Alternative causes that are still plausible belong here too.

## Information that came too late

A table, one row per item, for facts you learned later than you could have:

| Information | Earliest version where it was obtainable, and how | Version where you obtained it | What would have exposed it earlier |
|---|---|---|---|

Add what your predictions say about this: which kinds of risk you foresaw, which failures were not predicted (from the "Not predicted" sections), and whether the checkpoints you planted answered their questions or cost more than they returned.

## Analysis that would work without having seen this task

Ways of examining a task and a failure that a worker new to this kind of task could use, without having memorised this task's answer. State each as a procedure plus its limits: when it applies, which versions show it working or failing here, and the narrowest scope the evidence supports (this scene only, this kind of object, or this kind of mechanism). A successful number from this task is a result, not a method. You need not produce a skill; the Coach decides what transfers, and an honest account of where each idea would break helps it more than a confident one.

Do not read other tasks' directories, change the frozen solution after the unseen check, or use held-out results. The coordinator owns those.
