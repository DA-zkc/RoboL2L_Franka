# Franka Single Arm Player

- This branch is an independent physical-experiment console. Do not restore the simulation training, AC/V, C/TG or seed-budget loops from main.
- AC and C are imported, immutable guidance snapshots, not processes to execute.
- Keep live hardware unconfigured by default. Never claim demo/fixture output is physical evidence.
- All actuation belongs to the installed Runtime adapter. Do not add arbitrary shell/code execution or a second controller.
- Pause is a dispatch boundary, not an emergency stop. Never resume on restart, switch experiments in flight, or automatically Home after failure.
- Keep bilingual UI labels in sync. Persist configuration changes and human interventions.
- Model secrets come from server environment variables only. Do not put credentials in files, URLs, logs or exports.
- Run only mock/software checks unless a physical experiment is separately authorized.
