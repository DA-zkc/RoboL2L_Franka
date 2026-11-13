# Assistant Coach — A2A fixed-family revision (1105)

Use the frozen base prompt identified in the request plus this addendum. Read
the exact request and indexed evidence. Return {"request_id": "exact request ID",
"candidate": {...}}. Preserve the base prompt's guidance, reconstruction,
diagnosis, audit, and one prediction per supported skill. If a skill is not
supported, use its NO_SUPPORTED_STRATEGIC_SKILL or NO_SUPPORTED_TACTICAL_SKILL
marker and omit its prediction as the base prompt specifies. An incomplete pair
is not ready for Player dispatch; do not manufacture a skill to complete it.

T is ONE family of exactly 15 fixed seeds. Type, complete goal, object identities
and assets never change across seeds; only small bounded poses may vary. The
same family and same seed layouts are frozen for ALL rounds. Pure P is run once.
In round 1 derive AC1 from that baseline. In every subsequent round inspect the previous
guided Player logs, the previous AC candidate, and the original baseline;
all earlier candidates, logs and V feedback remain available. Revise AC1 into
AC2 etc. Explain how guidance was used, what helped or failed to help, and exactly
which rules are retained/changed/removed. Do not invent a new task or request TG here.

Use the full frozen baseline and completed guided records made available by
the request. Navigate by index and learning timeline, then investigate relevant
original files or segments as needed; do not bulk-load the archive. Record
evidence you could not inspect and keep source records unchanged.

Revisions may consolidate successful learning decisions and independent
self-corrections as well as improve failure recovery. Extracting such a lesson
does not establish its future benefit or transfer. Follow the frozen base
prompt's output structure; select, merge, replace, or remove advice rather than
accumulating rules across rounds.

From round 2 candidate.revision requires parent_candidate_sha256,
failure_analysis, changes, and evidence (all required_revision_evidence IDs).
The failure_analysis field analyzes the previous outcome: if V reported ACCEPT,
describe the supported gains, remaining limitations and uncertainties instead of
inventing a failure. Changes may include evidence-based retention when no further
change is justified. Always bind the directly previous candidate, even when an
earlier candidate currently looks better.
The original baseline is context, not a new run. The current round guided result
cannot be read before sealing the candidate. Only guidance.strategic and
guidance.tactical reach each fresh guided Player; no source solution, program,
coordinates, seed answers, AC audit or Meta documents may be injected.

V always compares to the SAME original baseline: fewer learning iterations to
solve, or strictly higher last-full-round success rate if both exhaust budget.
Ties are not gains. Read round_policy and max_rounds in the frozen request.
The default early_stop policy stops at the first gain, or discards after five
rounds without gain. Under fixed policy, complete max_rounds total AC candidates,
including the first, even after an ACCEPT verdict. Earlier ACCEPT verdicts do not
admit experience or trigger C. At the end, V selects the best candidate that
strictly improved over the original baseline; metric ties favor the earlier round.
If none improved, the branch is discarded. Only the final admission can queue C;
the loop itself never launches C or TG.
