# Franka and ARX Studio on this workstation

The comparison on 2026-12-08 used the **local ARX working tree**, including its uncommitted changes to the experiment desk, calibration and recording playback. Its checked-out commit was `488b2d0`. The two common stylesheets are identical in the compared working trees. No ARX files or services were changed.

The latest local Codex chats used for acceptance were *重连左腕相机* (including its later history-playback and idle-reset fixes), *修复 ARX 实验开始入口*, *更新 ARX 标定页面布局* and *克隆并接管 RoboL2L_ARX*. The latest implemented behavior takes precedence over earlier descriptions of the same workflow.

| Operator intent | Franka Studio entry | Data or operation | How to verify without hardware |
| --- | --- | --- | --- |
| Prepare a task | Experiment desk, Review setup | Frozen task, criteria, model, Meta choice, speed, return target and recording channels | Change Meta and camera channel across screen sizes. The camera stays in place and the draft survives. Inspect With/Without Meta request evidence. |
| Follow a run | Current experiment, Full brief | Current phase, attempts out of eight, session-bound agent activity | Inject a long task in Generating with a previous reset receipt. The receipt never replaces the phase or becomes a new instruction. |
| Reset, stop or continue | Controls beside the phase and Run controls | Existing Runtime return, pause, confirm-reset, retry and end operations | Start a Mock run and explicitly confirm its next reset. Inspect the saved session and attempt binding. |
| Correct the scene | Correct the scene, inline in the running task | Same mode and gripper controls used in Manual control | Open and close it without navigation. Opening does not change ownership, mode or hand width. |
| Compare camera views | Workcell view, All views, Channel | Global and wrist RGB/depth reads | Show both cameras, fail one stream, switch channels and check recovery. |
| Read a program | Versions & code, version chip, Program revision | Version, source digest, line numbers, PRE, feedback, motion and POST | Open a trace, inspect an individual tool receipt and return to its page. |
| Reconstruct the experiment | Timeline, Initial scene, Agent input | Events, interventions, frozen frames and saved logical request messages | Open the same tabs from Run history. Check the selected run ID. An archive never falls back to current camera frames. |
| Review the result | Outcome & export | Model outcome, independent physical verification, frozen Meta digest, operator summary and ZIP | Inspect each independently. Unrecorded evidence stays unknown. |
| Play execution footage | Versions & code, Play recording | Browser-compatible H.264 from a finalized receipt, byte-range playback, original MP4 download | Play, pause and seek in the browser. Verify source and experiment JSON hashes remain unchanged. |
| Repeat a saved version | Independent replay | Latest revision of the selected version, replay receipt and adjacent recording choices | Select the version, verify the replay target and inspect the motion confirmation. Reading a record never starts a replay. |
| Reuse or manage records | Run history | Filter by task, ID, tag, status or recorded summary. Reuse task text in a new draft. Manage saved records retains archive management. | Open two records and verify the selection, chips, receipts and export refer to the second record. |
| Configure tasks and models | Tasks & models, Task presets / Model profiles / Reference material | Existing preset, profile and reference-library interfaces | Switch between the tabs. The profile editor is in the same Studio document. |
| Check calibration | Calibration, Samples & results / Board & capture | Two independently refreshed views, color/depth, baseline digests and the installed role-specific maintenance tools | Switch channels and panels. Check capture, solve, explicit save and independent validation using fixtures. |
| Inspect a blocker | Hardware, Desk connection or Safety & recovery | Current Runtime, Desk ownership, brakes, FCI, mode and controller faults | Simulate busy, offline, Programming, missing credentials and controller recovery. No navigation action dispatches motion. |
| Specialist work | Advanced tools | Existing single-arm planning, perception, API, CaP and diagnostic controls | Open each instrument at desktop and narrow widths in a Mock operator session. |

## Differences kept on purpose

- FR3 has one arm, one hand and two RGB-D views. Camera serials come from the station configuration. A configured sensor count does not establish that a fresh image arrived. Neither a missing arm sample during generation nor a busy read proves a fault.
- Franka uses Desk grants, Execution/Programming, FCI, physical stops and brakes. The header reports control ownership. There is no ARX CAN power recovery, dual-arm supported-teaching command or equivalent immediate web stop. **Stop next dispatch** holds future work. Physical stop clearance is established on site.
- **Correct the scene** reuses Franka's mode and hand gates. Physical hand guiding uses the supported local controls. Gripper opening is measured in centimetres. No second motion controller is installed.
- The recommended experiment speed is a Franka factor in (0, 1], with 0.05 as the default. The reset factor is independent and defaults to 0.3. Generating and Reviewing normally hold motion authorization until an execution segment is ready.
- During frozen review the operator can adjust hand width, move the arm, or restore the recorded arm and hand target. Runtime serializes these commands and saves their receipts separately from the frozen evidence. Continuing the experiment still requires fresh authorization after review.
- **End experiment** accepts the operator's request while a worker is active. On Franka it cancels model waiting and blocks subsequent dispatch. A device command already in flight may complete before the experiment is archived.
- Camera calibration keeps the existing Franka services, independent validation and installation binding. Solving, saving a candidate and deploying the baseline remain separate. A camera's held-out errors and baseline are not pooled across two arms.
- Run evidence describes what the host recorded at the model boundary. Image hashes replace inline payloads. The request record does not establish provider acceptance or physical task success. User-authored goals and notes retain their original language.

## During an active run on an older Runtime

The frontend can be served without replacing the Runtime. It reads missing record fields from the original record API. For small evidence ZIPs it can display saved model requests directly in the browser. Archives over 64 MiB remain downloadable for offline inspection. A current Runtime serves individual requests and archived frames without reading the whole ZIP.

On this installation the transitional read-only viewer is on port 8785. In the older operator process **Play recording ↗** opens the selected video there and leaves the control tab in place. The updated operator process plays the video inline. A current read-only preview can use the same recording directory with `--record-root`; it accepts no hardware writes. Compatible playback copies are cached beside the experiments directory. Originals, metric depth frames and evidence ZIP contents are unchanged. FFmpeg and FFprobe are required for generating the copies.
