# Franka Studio operator tutorial

**First visit without a robot?** Start the [offline demo](README.md#try-it-without-hardware). You can complete the draft, inspect a receipt and export the example without connecting anything. **At the robot?** Use the authorized station bookmark. A read-only preview never becomes a control session.

![Experiment desk displaying the offline Franka software fixture](docs/images/franka-desk-fixture.png)

## 1. Prepare the experiment

1. Open **Experiment desk**. **Workcell view** shows the selected Global or Wrist channel. Color and depth are separate views. Confirm the scene at the station. A displayed frame alone does not verify the current arm mode.
2. Enter a **Task goal** and an observable **Success criteria**. For example, “Place the blue block inside the tray” and “Both cameras show the released block resting inside the tray.” **Tasks & models** can load a saved task or select a model. Applying a station model requires an idle experiment.
3. Choose **With Meta** and a named reference library, or **Without Meta**. Meta means reference material supplied to model generation and review. A new run freezes the bounded reference block, records its SHA-256 and exports it. Without Meta omits this material even if another library is installed. Older records can lack this evidence.
4. Set **Recommended experiment speed**. Franka uses a dimensionless time-dilation factor greater than zero and at most one. The starting recommendation defaults to 0.05. It is advice to the program. Under **Review setup → Return settings**, the independent reset factor defaults to 0.3 and applies to the return. Neither is a percentage of ARX station speed.
5. Check the selected model, the saved arm and hand target, scene, return path and recording selections. The installed Runtime performs fresh checks before dispatch. If **Start experiment** is unavailable, read **Preflight**, then open **Hardware**, **Tasks & models** or **Safety & recovery** as directed. Do not start just to test connectivity.

## 2. Start, generate and execute

**Start experiment can move the arm and hand to the frozen starting target.** Support objects, clear people and cables and confirm the intended setup before accepting. After reset the Runtime captures the scene, requests code and checks it before allowing execution. Reviewing code or changing a draft does not authorize motion.

During generation the desk shows recorded tool activity as soon as it is reported. A first wait of 30 seconds and a continuous quiet period of 120 seconds produce informational reminders. They do not cancel, issue a retry or prove that the model failed. Check the network, provider and credentials in **Tasks & models**. Do not infer model activity from repeated page polls.

Open **Experiment record**. Expand a version, then its program revision. **Source code** is numbered. **Execution trace** lists individual calls, their source lines and status. Click a call for inputs, returned data and any reported error. **PRE-A / PRE-B / POST** preserves intent, prediction and review where recorded. Older runs may lack a field. A command acknowledgement or a completed program does not verify physical success.

The protocol allows up to eight counted versions. A version may contain several source revisions. Measured movement and gripper dispatch determine the count. A correction without verified movement can reuse the same version and observation. Another counted attempt requires fresh human reset authorization.

## 3. Handle a pause or a blocker

| What you see | What it means for motion | What to do next |
| --- | --- | --- |
| **Station busy** | Another operation owns the station or its state read. Motion state may be unknown. | Wait for the receipt. Status reads retry automatically. |
| **Robot state unverified** or missing camera | The shown data cannot authorize movement. | Open **Hardware**. Check the connection, camera role and owner. Return after fresh evidence appears. |
| Desk in **Programming** | Execution-mode hand commands are unavailable. | For local adjustment, use Desk and the installed device’s approved hand-guiding procedure. Do not force the fingers. To command an opening remotely, return to Execution and verify the hand interlocks. |
| Physical stop or **User stop reported** | Remote arm commands are blocked or their outcome is uncertain. | Inspect the robot and physical stop on site. Follow station recovery. A web label cannot establish that the button was released. |
| **Runtime dispatch locked** | New Runtime motions are blocked. The stop cause may still be unknown. | Open **Safety & recovery** and read fresh Desk and controller feedback. Resolve only the reported fault. No error means there is no controller recovery to send. |
| Model timeout or configuration problem | The failed request has no new accepted program to execute. | Inspect the selected model and the recorded input. Retry the indicated model or review phase only when offered. A review retry does not replay the arm. |
| Unknown command outcome | The device might have moved. | Keep people clear, inspect the scene and open the last tool receipt. Never repeat an uncertain command automatically. |

**Pause dispatch** holds future commands. An in-flight command may continue. **End experiment** closes the run and preserves the evidence. Neither replaces a physical emergency stop.

## 4. Correct the scene or continue

On **Manual control**, choose **Switch to Programming** for local hand guiding. In Programming, select the hand with the wrist Pilot-Mode button and hold left to open or right to close. In Execution, use **Open**, **Close**, or enter an opening in centimetres and choose **Set**. Opening the page leaves the mode and gripper unchanged. Use **Safety & recovery** for Desk handover, brakes, FCI and controller recovery. These controls stay in Studio and check the current condition again before dispatch. If Desk sign-in is required, open **Hardware → Desk sign-in** and enter the credentials for this Runtime session. The password stays in memory. Unlocking brakes can move the joints slightly. Inspect and support objects before releasing a gripper. The manual hand uses centimetres (0–8). A fault in an arm program does not by itself grant or revoke a hand command.

Record an intervention if only the notes changed. **Return** moves to the recorded target when allowed. **Reset and continue** authorizes the designated reset and a fresh observation for the same experiment. Releasing control, clearing a fault or reopening a page does not resume an experiment.

## 5. Archive and hand over

Open **Run history**, search the goal, tag or run ID, then select a run. Inspect the version, revision, SHA-256, individual calls, review, recorded video and outcome. **Export evidence ZIP** downloads that run. Preserve the ZIP before deleting any local record. Use **Manage saved records** for tagging and batch management. Open **Experiment desk → Run evidence & summary** for model inputs, initial observations and the operator summary. Operator notes and model-reported completion remain distinct from independent physical verification.

**Reset & rerun** can execute an archived revision on the robot after returning to the recorded pose. The adjacent recording choice applies to that rerun. It does not spend a new development version. Viewing or exporting a record never requires a rerun.

## 6. Maintain the station

**Calibration** shows the global and wrist color views together. Each view refreshes independently and retries if its camera is unavailable. The configured camera bindings and their digest checks appear below the previews. An old validation record is evidence about that installation. If the mount, serial or board changes, start a new calibration session in the corresponding installed workbench. Capture a diverse set of fit poses, reserve independent validation poses, check pixel, translation and rotation errors, and archive the report. Applying a different transform is a separate maintenance decision. See the [Gemini 305 baseline](docs/gemini305-console.md).

For planning, perception, CaP or API issues use **Advanced tools**. Choose the tool in the same Studio workspace. The page keeps the same control session as you switch rooms. Record the run ID, source revision, last tool and its receipt when handing over. Leave the site in its approved state.

Under **Calibration**, select **Global camera** or **Wrist camera** to open the installed maintenance client within Studio. Release station camera ownership before maintenance. If the service is offline, Studio explains how to reconnect. A calibration change is never applied automatically.
