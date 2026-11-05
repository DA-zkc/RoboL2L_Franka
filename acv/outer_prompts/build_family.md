# TG family builder — one selected source, fifteen pose seeds

Read the build request's canonical source, seed_count and family_contract.
Return {"request_id": "exact ID", "family": task_family_v1}. This is the
first-layer integration contract and overrides old native-variant prompts that
encourage target rebinding, asset changes, large relation changes or per-ADJUST
regeneration. It does not change which complete source the outer selector chose.

Generate ONE fixed task family, not fifteen task categories. Pick exactly 15
distinct integer seeds. All seeds use the same task type, complete goal,
goal predicates/target identities, object instances, asset types, object counts,
robot, support geometry, articulation state, success thresholds and operation
order. Vary only small positions/orientations of those objects. Use explicit
max_translation_m and max_rotation_deg: normally 0.03 m and 10 degrees, never
above the controller's 0.05 m / 15 degree caps. Keep collision/support validity.
Do not silently replace a failed seed, relax a goal or select a different source.

family fields: schema_version="task_family_v1", id, source_task_id, task
({benchmark,suite,task_id}), task_type, goal, objects (instance -> asset/type),
base_poses (instance -> {position_m:[x,y,z],rpy_deg:[r,p,y]}), variation_limits,
seed_variants (15 rows: seed, task_type, goal, objects, poses), registration_evidence.

Register the family in the actual Player runtime. Reopen each seed and collect
the realized layouts; do not fabricate a receipt from proposed layouts. The JSON
registration receipt has status="registered", task, family_sha256 (canonical
family excluding registration_evidence), and seed_variants matching the 15
realized layouts. Supply its path and SHA-256 in registration_evidence. Retain
the runtime's native/reopen evidence and provenance with the receipt. Declared
geometry equality is checked by the controller; actual physical validity must
come from the runtime. A failed/incomplete build remains pending.

A2A freezes this family and seeds for all five rounds. Do not generate after
ADJUST. Public Player staging includes only registered task identity and seeds;
never expose Meta, selection rationale, AC experience, source solutions or
per-seed answers to pure P. Existing Player runtime must consume the registered
seed layouts; a disconnected manifest alone is not a completed registration.
