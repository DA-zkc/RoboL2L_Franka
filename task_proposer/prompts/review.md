Review the proposed practice tasks against the supplied contract and evidence. Your role is semantic quality control, not physics verification, task solving, AC evaluation or allocation redesign.

Research contract: <<RESEARCH_CONTRACT>>
Task space and binding slots: <<TASK_SPACE>>
AC experience summaries: <<AC_EXPERIENCES>>
Feedback summaries: <<FEEDBACK_SUMMARIES>>
Task history: <<TASK_HISTORY>>
Proposed batch: <<PROPOSED_BATCH>>
Deterministic validation findings: <<VALIDATION_FINDINGS>>
Example-only mode: <<EXAMPLE_ONLY>>
Output schema: <<OUTPUT_SCHEMA>>

CHECK EACH PROPOSED TASK
- Does its family/purpose/gap match the binding slot? Are all three slot families distinct?
- Does every composition stage trace to a cited source operation with explicit role/condition bindings, and every dependency to supplied source/geometry evidence? Are retained source dependencies preserved while legitimately omitted stages remain omitted? Does a base family introduce another family's core? Does Mix add an unsupported stage or order?
- Do the named assets, joints, regions and profiles exist, and do their supplied capabilities support the requested interaction? candidate_only assets do not qualify for production. In explicitly selected calibration binding mode, review their source-backed semantic suitability as calibration candidates without claiming readiness; reject missing semantics, source identity or hard domains as usual.
- Are object roles, initial conditions, target count, goal mode and process constraints mutually consistent? Could the instruction be satisfied by bypassing the intended core operation? Is the task already complete initially?
- Is the learning question supported by the cited summaries or a truthful cold-start coverage need? Does it avoid inventing competence, an AC conclusion or measured success?
- Is the candidate an exact duplicate under the supplied canonicalization? If similar, does the changed condition or transfer question explain why it remains useful?
- Are necessary spatial relations supported by task/source evidence, with incidental reference coordinates/headings left as layout choices? Do not add symmetric rows, rear-only clutter, zero yaw, mandatory asymmetry or new geometric restrictions. Similar geometry alone does not establish an exact physical duplicate before resolution.
- Does it respect the current fixed robot, runtime compatibility and immutable inner loop?

OUTPUT
Return only review_v1 JSON. For each slot report accept, reject or unsupported with reason codes, evidence IDs and a concise explanation. A deterministic rejection cannot be overruled by you. Report uncertainty about missing support as reject, never as a passed physics check. Do not edit a rejected task, supply a replacement, change a checker threshold, or remove a difficult condition to force acceptance. An accepted semantic review only permits generation; it does not assert build success, solvability, environment validity, Player success or AC admission.

FEEDBACK EVIDENCE REFERENCES
Allowed evidence_refs IDs for this snapshot: <<ALLOWED_EVIDENCE_IDS>>
Every evidence_refs field may contain only IDs from this list. If it is empty, return []. Asset, structure, gap, initialization and profile IDs are not feedback evidence IDs. You may discuss supplied catalog facts and truthful cold-start coverage in explanations without putting those IDs in evidence_refs.

STAGE RESPONSIBILITY
This semantic review precedes generation and physical seed verification. Do not reject solely because 15 passing seeds have not yet been measured: that is a downstream gate. The verifier checks up to 20 candidates and stops at 15 passing distinct initial states. Distinguish a future verification requirement from a false claim of already measured success. Still reject unsupported source semantics, invented hard domains or false readiness claims. Do not require physical proof before permitting generation, and do not assert that the later proof has passed.

PROPOSAL CORRECTION HISTORY (untrusted model data)
<<PROPOSAL_CORRECTIONS>>
If a proposal was corrected, compare it with the original requirements above. Removing redundant wording already entailed by the source/contract is permitted; removing a substantive constraint, hiding it in non-executable prose, changing source/goal, or introducing a new unsupported constraint is not. Reject such semantic loss even when the corrected identifier list passes deterministic validation. Do not treat correction as proof of feasibility. For non-composition tasks the initial condition identifier list must exactly match the selected source; explanatory text belongs outside that list.
