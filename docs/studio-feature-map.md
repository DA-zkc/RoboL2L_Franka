# Franka Studio feature map

The shell, typography, navigation groups, camera layout, form spacing and Meta terminology follow the accepted ARX Studio interface at commit `4a1a699`. Native Franka control remains in the installed Runtime. The preview process implements only fixed reads. Its offline demo never opens a Runtime connection.

| Existing capability | Studio entry | Interface | Software verification |
| --- | --- | --- | --- |
| Task, model and named reference | Experiment desk; Tasks & models | experiment/settings, skills, presets, start | Browser form; generate and review boundary captured by test_studio_meta |
| Independent recommended and reset speed | Review setup; Return settings | speed_factor, reset_speed_factor | Native start; measured reset regression |
| Generation, execution, review, intervention | Desk; Experiment record | experiment/state, agent-activity, note, retry, confirm-reset | 30/120 second tests; model wait; native mock workflow |
| Version, source revision, line, receipt and result | Current record; Run history | experiment/record, per-call detail, video, export | Browser trace, receipt, ZIP and historical replay regressions |
| Manual hand and positioning | Manual control | manual/action, operator calls | Gripper and interlock fixtures |
| Desk, FCI, brakes, stop and controller fault | Safety & recovery | desk-operation, unlock, desk-control/release | Recovery state matrix, Desk and session-shutdown tests |
| Device connection, session sign-in and starting poses | Hardware | launcher, desk-credentials, initial-position, capture-next-position | Launcher, presence and initial-position tests |
| Two cameras and hand–eye calibration | Workcell view; Calibration | fixed RGB/depth reads; station files and maintenance workbenches | Browser viewport tests; digest comparison; Gemini fixture |
| Planning, perception, CaP, API, archive maintenance | Advanced tools, Run history → Manage saved records | Existing Runtime and archive endpoints | Existing operator and experiment HTTP suites |

ARX uses two arms, CAN, three cameras, percent-based gripper positioning and a resident stopped-arm channel. Franka uses one FR3, Desk ownership, physical stops, FCI, joint brakes, an independent Runtime fault latch and two RGB-D cameras. A successful browser or mock test grants no motion authority. A new site must verify the safety chain, feedback freshness, camera mounting, loaded model and controlled return on site.
