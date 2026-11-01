# Runner request contract

Write requests in your workspace, then send their absolute path to the host. Each physical request needs a unique `id`. Retrying the same immutable ID reads the same receipt; it does not repeat the physical attempt. A changed request needs a new ID. Request and program snapshots are frozen before execution.

## Learning state and feedback

Initial example (replace the placeholder with your own tentative learning plan):

```json
{"op":"learn","plan":"Reusable capabilities; important unknowns; first useful attempt and why; when to change direction.","knowledge":[],"next":"Your next decision."}
```

After a physical receipt, use `after` to identify it:

```json
{"op":"learn","after":"attempt01","observed":"What the actual evidence establishes and what remains unknown.","evidence_refs":["receipts/attempt01.json"],"knowledge":[{"id":"claim01","kind":"hypothesis","scope":"conditional","claim":"Your tentative conclusion.","conditions":"When it might apply.","evidence_refs":["receipts/attempt01.json"]}],"next":"How you will use the result.","program_change":"Optional description of a local change or no change."}
```

Knowledge `kind`: observation, estimate, hypothesis, unknown. `scope`: scene, conditional, task. Updates merge by ID and preserve event history. State-dependent claims are marked for revalidation after reset. State validity is your evidence-based assessment, not a hidden oracle. `plan` is optional after initialization; change it only when needed. Evidence references are workspace-relative files under `input/`, `evidence/` or `receipts/`.

## Physical attempts

```json
{"op":"run","id":"attempt01","program":"code/v01.py","helpers":[],"knowledge_files":[],"seed":51,"start":"reset","max_ticks":1000,"billing":"normal","label":"execute","purpose":"Your concise purpose."}
```

- `op` is run, observe or reset. `run` needs a Python program; observe/reset do not.
- `start` is reset or continue. Use reset for the first episode, a new seed, a lost/unknown scene or a complete standard-initial-state test. Continue requires a valid live episode at the same seed.
- `max_ticks` reserves at most this many real ticks for the attempt, including reset settling. It must fit remaining total, episode, probe and validation-reserve limits. For a live no-action observation, zero is allowed. A reset needs allowance for settling.
- `billing` is normal or extra_probe. Labels execute/probe/mixed never change charging. An extra_probe also needs `question` and `decision_relevance` explaining the unknown and how the observation affects a decision.
- Helpers are your own `.py` files, concatenated before the main source; no arbitrary imports. Knowledge files are explicit JSON dependencies exposed as `task_knowledge["relative/path.json"]` in CaP.
- The program has only documented tools, constructors, normal safe builtins and `import math`. NumPy is not imported in CaP; returned arrays support their documented numerical operations. Use ordinary Python with NumPy/SciPy/PIL in offline analysis instead.
- Use `def main(): ...; result = main()` for early returns. `result` and stdout are returned with tool and stage evidence. A controlled early return is not task success.
- New attempt, fresh Python namespace. A persistent scene does not preserve your variables. Save needed state explicitly and reconfirm applicability.

The host returns receipt paths. Public evidence includes actual image/array files and JSON indices with hashes, scene epochs and ticks. Read those files, not raw Runner artifacts. `program_ok` and development `task_success` are different fields. Infrastructure failure is not a physical explanation for task failure.

## Offline coding and inspection

Write an ordinary Python script under `analysis/` and request:

```json
{"op":"analyze","script":"analysis/compare.py"}
```

The isolated script starts in `/workspace`, can read your workspace and write derived files, and has NumPy, SciPy and PIL. It cannot see host projects, secrets, simulators, devices or the host network. Original Runner records are outside this workspace. Read existing images/arrays, compare measurements, check syntax or geometry; do not substitute analysis estimates for new physical observations.

`{"op":"status"}` returns current budgets and pending feedback.

## Selection and stopping

```json
{"op":"submit","program":"code/selected.py","helpers":[],"knowledge_files":[],"reason":"Why this version is supported by development evidence, with limitations.","evidence_refs":["receipts/attempt01.json"]}
```

Then request `{"op":"validate"}`. The already locked bundle runs from standard initial states on the configured development seeds. Its dependencies and code cannot change. No more learning or candidate replacement is allowed in this phase. Report validation failure honestly.

If no justified submission is possible, save your most supported draft and findings, then request `{"op":"finish","status":"insufficient_information","reason":"Specific missing information or capability, and supporting evidence."}`. Other stop statuses: budget_exhausted, insufficient_capability, safety_stop, environment_blocked. Do not claim task_achieved yourself; it is determined by final validation.
