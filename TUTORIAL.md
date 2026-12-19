# Franka Studio operator tutorial

[Project overview and installation](README.md) · [Camera calibration](docs/calibration.md) · [Model and perception setup](docs/model-and-perception.md)

Learn the complete RoboL2L experiment workflow, then use the reference sections for each Studio workspace. The no-hardware demo contains example records. Sections 1–7 describe the installed operator console. Physical commands require a commissioned local workcell, a qualified operator and the site's approved procedures. The read-only preview has no control authority.

| I want to… | Go to |
| --- | --- |
| Explore Studio offline | [Offline walkthrough](#0-try-studio-offline) |
| Configure the model, task, Meta and starting pose | [Prepare the experiment](#1-prepare-the-experiment) |
| Run and understand version accounting | [Start, observe and review](#2-start-observe-and-review) |
| Restore the scene or position the arm manually | [Reset and continue](#3-reset-and-continue) |
| Handle a stop, fault or failed request | [Stop and recover](#4-stop-and-recover) |
| Review, replay or export experiments | [Archive and hand over](#5-archive-and-hand-over) |
| Commission and maintain the workcell | [Maintain the station](#6-maintain-the-station) |
| Inspect perception, planning, API, CaP or diagnostics | [Advanced tools](#7-advanced-tools) |

## 0. Try Studio offline

1. Run the [demo command](README.md#try-it-without-hardware), then open [the demo](http://127.0.0.1:8784/). The badge identifies a Software fixture. No robot, inference service or model login is required.
2. On **Experiment desk**, change the draft goal and criterion, switch Global/Wrist and Color/Depth, and open **Review setup**. Inspect the starting target, model, Meta, recommended experiment speed and return settings. The draft stays in your tab. The software example cannot Start a live experiment.

![Review setup on the read-only example](docs/images/franka-review-fixture.png)

3. Choose **Run history**, select the saved software example and open **Versions & code**. Choose the recorded version/revision and **View execution trace** for its synthetic robot-state receipt. Open **Agent input → Browse recorded requests** and inspect the example prompt. In **Outcome & export**, choose **Export evidence ZIP**. The fixture ZIP includes `demo-001/experiment.json` and a sample model request, both synthetic.

![Recorded example in the Franka demo](docs/images/franka-history-fixture.png)

4. Explore **Hardware**, **Calibration**, **Manual control**, **Safety & recovery**, **Tasks & models** and **Advanced tools**. The preview shows available read-only evidence or an unavailable state; it cannot acquire Desk control or operate the robot. Stop the demo process with Ctrl+C when finished.

## 1. Prepare the experiment

### Connect and verify the workcell

- Complete the [physical installation](docs/installation.md), [both camera calibration sessions](docs/calibration.md), [local station publication](docs/calibration.md#select-the-checked-result) and provider setup. The reference workstation has a Franka Research 3, Franka Hand, fixed Gemini 435Le and wrist Gemini 305.
- Start the launcher and open [Station](http://127.0.0.1:8770/). Select the commissioned Franky or patched Panda backend, connect under the site procedure and open the operator Studio. The optional mock backend is for software tests. Changing the physical backend requires an idle maintenance decision, and the two native libraries are used in separate Runtime processes.
- Open **Manual control → Sign in to Desk**. Sign in to the actual robot's Desk account, close the dialog, and choose **Acquire control** under **Desk access**. Open Franka Desk and confirm **Grant**. Return to Studio and check its verified control holder. Signing in and acquiring control are separate actions. In **Device status**, verify the operating mode and FCI, including joint brake state; resolve any reported fault before motion. See the [manufacturer's FCI documentation](https://frankarobotics.github.io/docs/).
- On **Hardware** review Runtime status, backend, camera roles and reported collision coverage. On **Experiment desk → Workcell view** switch between Global/Wrist and Color/Depth, or enlarge the camera. Verify the actual scene, device identities and feedback freshness. Displayed depth and metric measurements are distinct. The reference physical planner does not check scene collision clearance.

### Record the fixed starting target

1. While idle, use the approved manual positioning procedure in [Section 3](#3-reset-and-continue) to put the arm and hand at the locally verified initial target. Release guidance, verify stationary measured state and check the return path.
2. Open **Hardware → Manage starting poses → Starting poses** and choose **Update from current pose (record only)**. This saves the measured joint positions and gripper opening without commanding a return. Check the saved digest and target. A new station requires this recording; the reference file illustrates the format.
3. To use an alternate arm configuration for the next run only, position the arm safely while the fixed gripper target is already configured. When the idle/writable station offers **Use current arm pose for this run** in Starting poses, record the current arm pose. The one-time record keeps the station's fixed gripper opening by default. Check the displayed one-time digest; the next successful start consumes this queued reference into that run. Later runs use the fixed station target again unless another one-time target is saved. The general fixed target remains unchanged.
4. In **Experiment desk → Review setup**, inspect the effective starting pose and gripper. If the target changed or is unavailable, resolve the blocker and review again. A started run retains its frozen target, including the hand opening.

### Tasks & models

**Task presets.** Enter a goal and criterion in the desk draft or open **Tasks & models → Task presets → Manage task presets**. In the saved task editor, enter the task fields and expand **Save task preset**, supply the name and select **Save** or **Update**. For an existing task use the list's load/use control to populate an editable draft; change it and save as intended. **Delete** requires confirmation. A task load does not start an experiment.

**Coding agent.** Complete the [coding-agent setup](docs/model-and-perception.md#coding-agent) for the pinned official CLIs or select a compatible existing CLI. Open **Tasks & models → Model profiles → Manage model profiles**.

| Mode | Configuration |
| --- | --- |
| Codex plan | Choose Codex plan, enter the model if needed and select reasoning. Use the service user's official ChatGPT CLI login. |
| API | Choose API, choose an existing profile or **Add profile**. Set profile name, `openai` (Responses API) or `claude` (Messages API), supported Base URL including `/v1` as required, model and reasoning, and the **Server key variable name**. The actual key belongs in the service environment. |
| Software fixture | Available for software mock checks only. It cannot be used as a provider to authorize a physical task. |

Choose **Save as default** after configuring the profile. With the saved API selected, **Test active API** sends a real request and may incur a small charge. Inspect its result and resolve any endpoint or credential issue. Use the saved profile's **Delete** and confirmation when removing a profile. Apply the selected model while idle. Confirm the desk's **Model mode** and the expected selection before Start.

**Meta guidance.** Meta is text reference material supplied to generation and review. For the reference condition use the [frozen hardware demonstration reference](references/meta/README.md).

1. In **Tasks & models → Reference material → Manage reference libraries**, inspect saved libraries and their file counts. Use **Tasks & models → Task presets → Manage task presets → References, speed & video → Choose files** to select Markdown files or one ZIP. Inspect the pending list, then name the task, fill its goal and criterion and choose **Save** or **Update** under Save task preset to upload the pending reference before saving the preset. Choosing files alone stages them. The reference library manager displays the persisted library. Imported text is reusable; each prompt includes the portion that fits its budget. Import either one ZIP up to 8 MiB or Markdown files totalling up to 24 MiB (up to 256 KiB per file). Do not mix the two formats in one import.
2. Select the desired named reference in the task editor/desk; use the saved task editor's reference picker and the library manager's Delete control to maintain the installed library. Removing a library does not rewrite the context recorded by past experiments.
3. In the new experiment draft choose **With Meta** and the intended library, or **Without Meta**. The run freezes the bounded text actually used in both generation and review and records its SHA-256. Without Meta omits these references. The guidance choice belongs to the run; it is not automatic skill discovery. Inspect the recorded messages from the run's Agent input.

### Review a concrete task

| Field | Example |
| --- | --- |
| Goal | Place the blue block inside the tray. |
| Success criteria | Final images and operator inspection show the released block inside the tray, with the hand clear. |

This is an example instruction, not a fixed-coordinate recipe or a claimed successful physical trial. Use locally approved objects, conditions and clearance.

1. Set **Recommended experiment speed** above zero and at most one (default 0.05). The FR3 factor is an agent recommendation supplied to planning; the agent can choose a different valid factor. Inspect actual plan speed/duration and applicable local limits in receipts. This field does not impose a separate host-enforced safety limit.
2. Under **Review setup → Return settings**, set the independent reset speed factor (default 0.3), which is frozen for the run and used for return motion.
3. Under **Record camera video**, independently select Global color/depth and Wrist color/depth. Depth includes a preview MP4 and an archive of 16-bit metric PNG frames. For each frame multiply nonzero pixel values by the recorded scale in `frames.json` for metres; zero marks invalid depth. Camera display selection is independent of recording.
4. Review the selected model, Meta condition, effective arm/hand target, scene and all **Preflight** messages. Make sure the actual return path is clear, including wrist camera and held object. A successful IK or trajectory is not proof of scene clearance.

## 2. Start, observe and review

Choose **Start experiment** and read the motion confirmation. Starting can return the arm and hand to the frozen target before capturing the actual scene. Confirm only with full path clearance and a locally verified stop procedure.

The Runtime verifies the return, captures the scene, requests a complete program, validates and compiles it, authorizes execution through its gated public tools, collects measured feedback, then revokes program execution authorization for review. Generation and review intentionally have no program motion authorization.

| Phase | What to inspect or do |
| --- | --- |
| Returning / initializing | Wait for the verified return and initial capture. A capture failure stops initialization; **Retry initial capture** may repeat the return if offered. |
| Generating | The desk shows reported work as it arrives. No initial activity at 30 seconds or no new activity for 120 seconds displays informational reminders. These notices do not cancel, retry or dispatch. |
| Executing | Inspect live scene and feedback. **Stop next dispatch** prevents subsequent commands. An in-flight command may continue. |
| Reviewing | The model assesses the recorded execution/observation. Scene correction and verified reset can proceed if the UI permits. |
| Awaiting reset | Restore the actual scene, verify the device, and authorize the next attempt explicitly. |
| Operator attention needed / Run error | Inspect the failure or Assistance request and last receipt. Use **Record intervention** for the relevant incident and follow Section 4. |
| Completed / Stopped / Exhausted | Review the outcome, preserve notes and export evidence. A new attempt does not launch automatically. |

### Read the record and count attempts

Open **Experiment record → Versions & code**, choose a version and **Program revision**, then expand **Program source**. PRE-A analysis, PRE-B predictions and POST review are saved when present. Select **View execution trace** and a call for its numbered source line, inputs, result and error. Planned and elapsed durations differ. Begin at the first failed or uncertain receipt. **Timeline** retains recorded events/interventions, **Initial scene** shows frozen images and reset target, and **Agent input → Browse recorded requests** shows available model requests. Read the stored guidance and actual context. SDK acknowledgement or model completion alone does not verify physical task success.

A run permits at most eight counted versions `v00`–`v07`. A version may contain multiple complete revised programs `c001`, `c002`, etc. Under measured-motion accounting, the host counts a physical attempt when cumulative joint travel or deviation from the initial target reaches 0.02 rad, measured TCP deviation reaches 0.005 m, or a gripper command is dispatched. Dispatch counts without proving arrival. Plans and compilation alone do not count.

Complete below-threshold evidence without an intervening blocker permits a revised program for the same version using the **original observation**, without fresh capture/reset or a counted charge. Motion accounting accumulates across revisions. Missing evidence, failed or uncertain dispatches, faults, pause and genuine external intervention stop automatic repair. Another counted version requires fresh operator-authorized reset and observation. After eight counted attempts, **Continue to final assessment**, when offered, permits assessment only.

## 3. Reset and continue

### Restore the scene

1. During **Reviewing** or **Awaiting reset**, wait for appropriate completion feedback. Review uses the recorded scene while you restore the actual objects. The robot's return restores only the recorded arm/hand target.
2. If an object must be released, support it and keep fingers clear. Choose **Open gripper** beside Reset when offered. For a partial opening, use **Correct the scene** or Manual control. Verify release before moving the arm.
3. Choose **Reset** to return the arm and hand to the frozen target at the run's return factor. Check the entire motion path, the wrist camera and all props/payloads. Resolve obstacles using the approved local procedure before authorizing an automatic return. Reset alone starts no next attempt.
4. When review and restoring the scene finish, choose **Reset and continue** when offered. Separately confirm verification/return and capture of the next scene. At the budget boundary follow the final-assessment confirmation. A successful Reset alone does not authorize continuation.

On the idle desk, Reset returns to the saved station arm and hand target with the currently selected return factor. It works with an empty task form. The Calibration room uses 0.3 independently; its reset never consumes a queued one-time experiment target or takes a calibration sample. A busy calibration blocks return.

### Manual control and positioning

Open **Manual control** in the sidebar (or **Correct the scene** on the desk). Check a fresh Runtime and Desk holder, device mode, station busy/stop state and the workcell. During ordinary hand guiding, choose **Programming** under the approved Desk/site procedure and use the manufacturer's local controls. Remote gripper commands are unavailable while Programming is active. When positioning is complete, release guidance, verify the stationary measured state and choose **Execution & enable FCI** under the approved site procedure. Confirm the actual Desk holder, mode, FCI and brake state before any subsequent Runtime command.

| Control | Operation |
| --- | --- |
| **Gripper opening** | In verified Execution mode, enter a Target opening in centimetres (UI range 0–8) and choose **Set**, **Open** or **Close**. Inspect measured state and receipt. Support any object before releasing it; a requested opening does not prove an exact achieved opening. |
| **Move robot** | In **Manual control → Position & measure**, enter X, Y and Up offsets in millimetres. Choose **Preview only** to inspect the path, then **Move** only when the site's motion conditions are met. A plan preview sends no movement. |
| **Current position** | Expand the measured TCP, gripper and mode information, and choose Refresh. Inspect endpoint deviation and joint errors when reported. |
| **Cameras / Freeze & measure** | Freeze the current calibrated frame for inspection, click a pixel for coordinates or Shift+click for a region where supported. Inspect the measurement and return to live images. Editing a measurement does not move the arm. |

A camera/frame, mode, ownership, target or station change can invalidate a pending command. Re-read the current state. During review these interventions are recorded separately from the saved model observation, and the run still requires its explicit next authorization.

## 4. Stop and recover

Use the physical emergency stop and the site's procedure for immediate danger. **Stop next dispatch** blocks future commands; an in-flight motion may continue. **End experiment** cancels model wait, blocks further dispatch and saves available receipts before closing the run. A web label cannot verify the physical stop or standstill.

In **Safety & recovery → Device recovery**, read the actual Desk/controller condition and choose the action it reports. Treat recovery, ownership, unlocking brakes, returning to Execution/FCI, reset and continuation as separate decisions. For Locked/Mixed brakes, only after site clearance and authorization select **Unlock joints**, and wait for Desk to verify the result. For displayed controller errors, inspect and resolve their cause before an explicit **Confirm displayed recovery** or **Recover controller errors** when offered. An unknown unlock result must be verified at Desk and never blindly retried. A controller reflex revokes motion authorization and waits for the operator; it sends no Desk mode or FCI command automatically. Use [manufacturer documentation](https://frankarobotics.github.io/docs/) and the locally approved procedure.

| Symptom | Check and action |
| --- | --- |
| Station busy | Wait for the receipt or fresh status. Busy may include an in-flight device operation. |
| Missing or unverified state/camera | Open Hardware, verify identity and freshness. Enter no movement until confirmed. |
| Programming | Remote hand commands remain blocked. Use the approved local procedure or return deliberately to Execution and verify FCI as needed. |
| Physical stop / user stop / dispatch locked | Inspect the actual device and stop condition. Read Safety & recovery. No error means there is no reported controller recovery to send. |
| Initial capture failure | Check the return target and cameras. **Retry initial capture** may repeat the physical return. |
| Model generation failure/timeout | Verify saved model profile, access and connectivity. **Retry model request** uses the original scene. Correct the issue first. |
| Review error | **Retry review** reuses recorded feedback and does not replay motion. |
| Unknown command result | Keep people clear, inspect actual device and last tool receipt/job. Never automatically repeat an uncertain dispatch. |

If a model asks for outside assistance, inspect **Assistance request**, use **Record intervention** when offered and preserve the concrete physical correction/evidence. Resolve the issue before a separately authorized continuation.

### Desk control handover and tab ownership

In Manual control, verify the Desk holder and current operating mode. If no holder exists, **Acquire control** and Grant in Desk (or use the locally approved Desk take-control procedure). Changing operating mode does not imply a change of ownership. Use the displayed release control and verify Desk release before transferring ownership; release does not grant control to another tab.

A normal reload reconnects the same tab to the same Runtime and invalidates the previous document's command permission. Studio allows eight seconds after a page closing notification for that tab to return. After a lost stream, the previous key is revoked, and the tab can reconnect until its heartbeat expires (75 seconds). When no control tab remains, the Runtime pauses further dispatch and verifies release of Desk control. A different tab cannot inherit an abandoned session during that interval. An unverified reading leaves ownership unknown. Reopening Studio after cleanup never resumes an experiment automatically.

## 5. Archive and hand over

Open **Run history**, search goal, summary, status, ID or tag, and choose the stored run. Inspect the version/program revision, source SHA-256, execution trace, review, recorded images/video, **Timeline**, **Initial scene**, and **Agent input → Browse recorded requests**. Under Versions & code, **Play recording** offers pause/seek; **Download original MP4** preserves the original. The depth archive holds metric frames when that channel was recorded.

In **Outcome & export**, inspect Model outcome and Independent physical success. Record a terminal **Operator summary** through the evidence/summary controls when offered, stating observed outcome, problems and next steps. A model report, successful call and independent assessment are distinct. **Export evidence ZIP** preserves run evidence including the available observations, source, requests, feedback and recordings, subject to the actual run's schema and selections.

Open **Manage saved records** for selections, tags and batch management. Enter comma-separated Tags, choose **Apply tags**, refresh records, or review and confirm **Delete selected**. Export evidence first; deleting recorded runs removes local data. Reusing a task from a saved preset populates the draft and does not replay execution.

For an eligible finished version, check **Replay target** before choosing **Reset & rerun**. The control uses that version’s last saved program, not whichever revision is open for inspection. Choose optional **Global color** and **Global depth** recordings, then review the return target and motion confirmation. This explicitly executes archived code on the robot after returning to the recorded pose. It requires an idle compatible station, restored scene and approved path. It is independently recorded and spends no new development version. Viewing/exporting records never requires replay.

For a research handover preserve the original archive, exact deployment revision or digest, local station/accepted calibration, effective starting arm/hand target, goal/criteria, provider/access mode and model ID, Meta condition, frozen reference digest, speed/return factors, run ID and independent outcome. Review the ZIP for sensitive observations and notes before publishing it externally.

## 6. Maintain the station

### Hardware and Desk

On **Hardware**, read Runtime connectivity, selected backend, robot mode, collision coverage, camera roles and the recorded fixed/one-time target. **Station connection** returns to the launcher. **Manage starting poses** opens the recording controls described in Section 1; inspect the effective target again before starting. Device mode, camera role and starting position changes require their own verification. Opening Hardware does not connect or acquire Desk control.

**Manual control** displays Desk access, device status, hand opening and the positioning workbench. Use these controls for sign-in/owner handover, Programming and Execution/FCI as described in Section 3. **Safety & recovery** handles the specific displayed fault and joint brake recovery as described in Section 4. Finish the current job and explicitly release control under the local procedure when taking the station out of use. A backend switch is an idle workstation maintenance operation.

### Camera calibration

Calibration shows global and wrist streams together. Choose **Channel** for Color/Depth and switch between **Samples & results** and **Board & capture**. Under Samples & results, inspect configured serials, calibration file digests and baseline match; a matching digest cannot verify the actual physical mount.

Follow the [camera calibration guide](docs/calibration.md) for the vendor-specific workbenches. Use this order:

1. Finish active work, place the site in its approved maintenance condition, and release Runtime camera ownership before launching a physical calibration service. Use the [workbench launch commands](docs/calibration.md#start-a-workbench) with the actual robot address/serial of the selected camera. A separate `--preview` mode demonstrates the calibration UI without hardware.
2. In **Calibration → Board & capture**, select **Global camera** or **Wrist camera** to inspect the selected workbench. The standalone services use loopback ports 8765 and 8767. Verify the actual ChArUco board definition and mounting. For global calibration fix the board to the end effector; for wrist calibration fix it on the work surface. Use approved Programming/local placement when collecting poses and verify stationary readable feedback before each sample.
3. Choose **New session** when starting a different setup. Collect at least 12 distinct fit poses with rotation about two axes using **Capture fit pose**. Inspect sample RMS, diversity and rejected rows. Use **Solve** to preview fit, then **Save calibration result** to store the displayed candidate in the session.
4. Collect at least three new **Capture independent check** poses. Inspect reprojection, board-origin translation and orientation errors; the reference thresholds are 2 px, 3 mm and 1°. Optional comparison inputs are local display values and do not change station acceptance. Editing the fit membership invalidates the prior candidate/checks.
5. Download the saved result JSON and **Export session ZIP** for each camera, including the raw evidence and checks. Follow the [checked station exporter](docs/calibration.md#select-the-checked-result) to verify both sessions, identity/frames and create a fresh local station. Saving the candidate alone does not deploy a baseline. Record the new arm and hand target after commissioning.

At the idle calibration room **Reset** returns the arm and hand to the saved station target at factor 0.3. It cannot be run during capture, takes no sample and does not consume a queued one-time experiment position. Finish guidance and verify the full path before confirming.

## 7. Advanced tools

Use **Advanced tools** to investigate a specific capability under the approved site state. Opening a tool does not authorize movement. Ordinary task execution and scene correction use the Experiment desk and Manual control. The installed Runtime capability catalogue identifies the supported tools and those requiring motion permission. All controls remain in the same Studio document and ownership session.

### Pose & planning

1. Open **Advanced tools → Pose & planning**. Read the measured pose and select the desired target. Pose input uses XYZ in metres and a unit WXYZ quaternion; the relative offset tool uses millimetres. **Current pose + offset** constructs a goal. Changes to input or state invalidate the old plan.
2. Choose **Solve IK** and **Preview plan**. Inspect the reported joint solution, path, actual speed factor/duration and diagnostics in **Trajectory preview**. Planning does not command movement. The reference physical planner does not establish scene collision clearance.
3. If the registered plan is valid and the path/site are independently verified, **Move to target** requires explicit authorization and dispatches that plan. Read the execution receipt and measured endpoint. Replan after expiry or start changes. A trajectory result cannot verify physical clearance or task success.

### Perception — from frozen RGB-D to grasp proposals

1. Complete [provider setup](docs/model-and-perception.md) with the authorized SAM3 and Contact-GraspNet checkpoints and verified calibration. Under **Perception** inspect provider status. Choose the global or wrist Camera, then **New snapshot**. Inspect the frozen frame.
2. Enter a Text query and choose **Segment text** or **Localize object**. Inspect masks and their scores/reference/output frame. Choose a returned **Segmentation index**, then **Mask → cloud** followed by **Estimate geometry**. Check object validity, coordinate frame and metric units in the result. Missing depth or provider is reported as an error.
3. Choose **Maximum candidates**, then **Generate grasps** and, if appropriate, **Select top-down**. **Detect & propose grasps** runs the perception chain as a convenience. Inspect candidates, returned frame, poses and overlays; grasp proposals refer to the configured Franka Hand TCP. These steps generate/choose poses without commanding a grasp or motion.
4. Keep the chain within the same observation and compatible camera configuration. Use a new snapshot for a changed scene. A proposed grasp provides neither verified collision-free motion nor a successful grasp. Review the planned motion and use an explicitly authorized task or controlled operation for actual execution.

### API explorer

Open **API explorer** to inspect the supported Function, signature, motion status and result references. Enter **JSON arguments** and choose **Call API**. Start with a harmless state read, for example `get_robot_state` with `{}` if the displayed signature permits. Expand the returned values and typed references. Example reference syntax displayed by the explorer is `{"$ref":"id","path":["segmentations",0]}`; use an actual reference returned by this session. Pose arguments use the displayed frame and normalized WXYZ quaternion; do not mix camera, arm and base coordinates.

Motion calls require a confirmation for the selected operation. The one-call authorization expires when that call completes or fails. A read, valid JSON or preview plan grants no motion permission. Observe the resulting job and receipt. If the command's outcome is unknown, assess the physical scene and original receipt before taking further action. Operator calls are logged separately from autonomous experiment calls.

### CaP tasks

The standalone **CaP tasks** tool has a different purpose from the full Experiment desk. It provides a task conversation and program feedback loop. Select the chosen Model (Codex plan, configured API or a compatible software fixture), then the Task appropriate to the station.

| Task | Scope |
| --- | --- |
| Mock loop | Software-only mock adapter for testing generation/feedback. |
| Read-only preparation | Inspect/preparation with a real model and observations; no physical task execution. |
| Physical clearance probe | A separate explicitly authorized physical task; follow the site's approved scope and clearance procedure. |
| Physical pick and place | A separate physical task with explicit authorization and checked scene/preconditions. |

Check **Task requirements** when needed, resolve all readiness conditions and select the actual supported task. For a probe, the displayed Probe distance is a task parameter; it neither represents a clearance guarantee nor authorizes movement. **Start selected task** can move the arm and hand when the selected task is physical. Start only on an eligible idle station with a real model and explicit confirmation of the intended motion. End any active experiment first. A software fixture cannot authorize a physical task.

Inspect **Task conversation** and its input/program/execution feedback. Expand the recorded turn and **Raw state & verification** to review the current outcome. **Pause CaP** stops future task dispatch. When **Continue current task** is offered, add an optional note and confirm for the compatible resumable session. This preserves its conversation and receipts. A standalone CaP session has its own records; it does not spend or continue an Experiment desk run's counted version budget. Use the physical stop for immediate danger.

### Diagnostics

Open **Diagnostics → Calls, receipts & evidence**. **Refresh** updates Jobs, Artifacts and Runtime events. Locate the original request/job ID after an unconfirmed reply and inspect that operation before another attempt. Use **Technical details** and **Status request timings** for request failures and latency. A short or missing poll is not an execution receipt. Inspect permitted artifacts, report the source revision, run ID, phase, failed tool, device conditions and receipt for troubleshooting.

For a maintenance handover, save/export the run, explicitly end the current experiment when needed, verify the control holder, use the approved ownership-release and launcher disconnect procedure, and leave the physical workcell in the site's approved state.

See [source architecture](docs/architecture.md), [Studio feature map](docs/studio-feature-map.md), [model and perception](docs/model-and-perception.md) and [installation](docs/installation.md) for additional configuration and service details.
