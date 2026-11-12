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
