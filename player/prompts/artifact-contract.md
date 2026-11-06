# Public run artifact contract

This RoboL2L-owned reference describes the current Player's recorded outputs.
It grants no access to previous campaigns, registration evidence, runtime internals
or other Players. Use only the assigned Player commands to launch episodes.

Provenance: observed ASPIRE checkout HEAD
`510b4ff8232e8f0626a50f9e8a6e7680fb042ca2`.
Recording-contract source SHA-256:
`fe0b1573d8b15855695f2af28ac913de088541b427848d5028a003396959d348`.
These identifiers document provenance, not additional files to read.

## Locations and completion

The Player supplies an output root for each probe or version. Episode artifacts
use `<output-root>/<seed>/<run-id>/`; seed directory names have four digits.
Each invocation produces a new run directory rather than overwriting an earlier
episode. A version's `results.jsonl` records one row per completed seed as results
arrive; an interrupted sweep can contain only part of the assigned seed set.

`run.json` has lifecycle `status: in_progress` or `status: finalized`. JSON files
are replaced atomically, JSONL is flushed incrementally, and video files retain
the `*.partial.mp4` suffix until closed. Missing or incomplete artifacts cannot be
interpreted as a completed task verdict. Runtime finalization and task success are
separate properties.

| Relative file or directory | Contents |
| --- | --- |
| `run.json` | Run identity, task identity, capture configuration, timestamps, lifecycle status and optional environment hash. Configured backend names do not assert service health. |
| `outcome.json` | `program_ok`, `task_success`, termination reason, step counts, durations, and optional timing data. Final aggregate evaluator results are separate from robot-program outputs. |
| `manifest.json` | Paths, sizes and SHA-256 hashes for finalized artifacts. |
| `source/program-result.json` | Public program status/result, captured `stdout`, recorded calls and error information when present. |
| `source/` | Exact executed program and source provenance. |
| `trace/events.jsonl` | Parent-linked program/provider spans containing typed public inputs, outputs and durations. |
| `media/keyframes/` | RGB images before/after public motion calls and recorded depth keyframe data. |
| `media/overlays/` | Recorded segmentation overlays. |
| `media/videos/` | Per-camera MP4 recordings when enabled. |
| `media/video-index.json` | Camera/video metadata including effective frame rate. |
| `payloads/` | Content-addressed array payloads referenced by public serialized records. |

The recorder also maintains `episode/` and optional `evaluation/protocol.json`
for its own step/reset records and evaluator witnesses. Their existence does not
authorise using native reset state or evaluator predicates to derive a program.
The public task verdict for this workflow is the completed `outcome.json`, together
with the version's full seed results and process status.

Version-result rows identify `seed`, `run_dir`, `program_ok`, `task_success`,
`termination_reason`, error information and elapsed `wall_s`. A seed is counted as
solved only when both `program_ok` and `task_success` are true. Use the assigned
version's actual rows; do not infer a missing seed from another seed's result.

## Serialization and media

Large public arrays may be referenced by relative path, shape, dtype and hash;
small arrays can be inline. Observation records retain camera metadata rather
than duplicating each image. Segmentation records can retain candidate metadata,
scores and boxes plus an RGB overlay, without retaining raw masks. Point-cloud
artifact summaries retain frame, point count and color-presence information;
they do not persist the full XYZ/RGB cloud. Public arrays returned during a program
are governed by the API contract independently of artifact summaries.

When probe video capture is disabled, keyframes, overlays and traces can still be
present. LIBERO and Robosuite normally record at their 20 Hz control rate; BEHAVIOR
video records every third control frame, 10 fps at 30 Hz. The video index supplies
the actual recording rate.

Public generated-program results, API traces and per-step records exclude rewards,
benchmark success and private predicates. Recorded final aggregate outcomes do not
make those quantities available as robot-control tools. Credential-shaped data is
redacted by the recorder; source evidence is still limited to this Player's run.

## Termination reasons

`termination_reason` records why execution stopped, independently of `task_success`.
The earliest stopping reason is retained; cleanup errors are listed separately as
`finalization_errors`.

| Value | Meaning |
| --- | --- |
| `program_completed` | Generated Python returned normally. |
| `task_succeeded` | The environment ended after benchmark success. |
| `environment_terminated` | The environment terminated without benchmark success. |
| `environment_truncated` | The configured environment horizon was reached. |
| `step_limit` | The run-wide simulator-step cap was reached. |
| `program_error` | The program was rejected or raised an exception. |
| `provider_error` | An unrecoverable provider failure stopped execution. |
| `harness_error` | The adapter, serializer or recorder failed. |
| `user_interrupt` | Execution was interrupted by the user. |

## Timing fields

When present, `outcome.json.timing` contains `wall_s`, `attributed_s`,
`unattributed_s` and `buckets`. Each bucket contains `seconds` and `calls`.
Buckets exclude nested-call time, so they are disjoint. Older or incomplete
records may not have this block.

| Bucket | Recorded work |
| --- | --- |
| `setup`, `reset` | Environment construction and reset. |
| `adapter_step` | Simulator step and observation normalization. |
| `record_step` | Step-record serialization. |
| `video_encode` | Video frame encoding and final flushing. |
| `keyframe`, `overlay` | Media artifact writes. |
| `trace_write` | Trace serialization. |
| `provider.<name>` | One provider invocation excluding its trace-write time. |
| `finalize` | Recorder finalization through writing the outcome. |

Unattributed time covers generated Python and harness work outside those buckets.
Manifest hashing occurs after the outcome is written and is not in its timing block.
These are recorded timing semantics, not a permission to add trials or change budgets.
