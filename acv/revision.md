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
In round 1 derive AC1 from that baseline. In rounds 2–5 inspect the previous
guided Player logs, the previous AC candidate, and the original baseline;
all earlier candidates, logs and V feedback remain available. Revise AC1 into
AC2 etc. Explain how guidance was used, why it failed to help, and exactly which
rules are retained/changed/removed. Do not invent a new task or request TG here.

From round 2 candidate.revision requires parent_candidate_sha256,
failure_analysis, changes, and evidence (all required_revision_evidence IDs).
The original baseline is context, not a new run. The current round guided result
cannot be read before sealing the candidate. Only guidance.strategic and
guidance.tactical reach each fresh guided Player; no source solution, program,
coordinates, seed answers, AC audit or Meta documents may be injected.

V always compares to the SAME original baseline: fewer learning iterations to
solve, or strictly higher last-full-round success rate if both exhaust budget.
Ties are not gains. ADJUST revises AC on the same T, never invokes TG. At most
five total rounds; the fifth no-gain discards the branch without library entry.
Only V admits experience. An admission triggers C then the outer TG decision.
