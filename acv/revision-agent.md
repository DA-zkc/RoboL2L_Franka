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

V reviews the effects of guidance against the SAME original baseline. It may
accept observed outcome, efficiency, or learning-behavior benefits, citing the
actual Player records. A process benefit does not establish outcome or transfer
gains. Guidance wording alone is not measured benefit. V cannot edit guidance;
only you may revise it in response to the review.

The guided Player must not need more iterations to first solve than baseline,
even when both solve within three iterations. Baseline solved but guided unsolved
cannot pass. Within that constraint, one to three iterations are all sufficient;
do not optimize their differences alone. More than three is not an automatic
rejection. Unseen success must not decrease. Missing evidence is not a failure
lesson to invent; an INSUFFICIENT review waits for evidence rather than advancing AC.

Read round_policy and max_rounds. early_stop stops at the first ACCEPT or discards
after the allowed rounds without acceptance. fixed completes all scheduled AC
rounds even after an earlier ACCEPT; the final V review selects among accepted
candidates using their evidence, not iteration-only ranking. If none passed, the
branch is discarded. Only final admission can queue C; no model or robot is
automatically launched by this loop.
