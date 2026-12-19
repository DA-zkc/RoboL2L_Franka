# Run a RoboL2L experiment · Franka Research 3

This guide takes you from opening Studio to exporting one run. Start on an [installed and commissioned workcell](docs/installation.md) with an authorized operator, a verified local stop procedure and calibrated cameras.

## 1. Prepare the experiment

From the deployment checkout:

```bash
bash scripts/start-studio.sh
```

1. Open the [local launcher](http://127.0.0.1:8770/). In the launcher select **Franky**, then open Studio. In **Manual control**, sign in to Franka Desk, choose **Acquire control** in Studio and confirm **Grant** in Desk. Verify the owner, operating mode, FCI and brake state before continuing.
2. In **Experiment desk → Workcell view**, check the global and wrist views. Confirm the live images match the actual scene and that device feedback is fresh.
3. If the station has no accepted starting target, position it using the approved local procedure while idle. On **Hardware → Manage starting poses → Starting poses**, use **Update from current pose (record only)** to save the approved arm and hand position. Saving records the measured state; it does not move the robot. Use your station's own target, not one from an example file.

## 2. Start, observe and review

In **Experiment desk**, enter a goal and say what would count as success. For a first run on a suitable, approved setup:

| Field | Example |
| --- | --- |
| **Task goal** | Place the green cube in the plate. |
| **Success criteria** | The cube is released and rests stably in the plate; the final observation shows its placement. |

- **Model:** Use the configured model shown on the desk. Change the profile from **Tasks & models → Model profiles → Manage model profiles**. Set up [model access](docs/model-and-perception.md) once per workstation rather than changing it mid-run.
- **Meta:** Choose **Without Meta** for an unguided run. For a guided run, use **Tasks & models → Task presets → Manage task presets → References, speed & video** to choose the Markdown reference. **Save** the task preset to import it, then select that reference under **With Meta** on the desk. The [frozen hardware demo reference](references/meta/README.md) is provided for comparison with the recorded runs.
- **Review setup:** Check the goal, success criterion, model, Meta choice, starting pose, execution and return speeds, and required camera recordings. **Start experiment** can return the robot to the starting target before it captures the first observation. Confirm only when the whole return path is clear. The FR3 planner does not verify scene collision clearance.

While the run proceeds, watch the actual workcell and the run status. In **Experiment record → Versions & code → View execution trace**, inspect the generated program and measured tool receipts. If a step fails, start with the first failed or uncertain receipt, not the agent's final summary.

## 3. Reset and continue

If you need another attempt, restore the physical scene and verify the return path again. **Reset** returns the robot to its saved target but does not authorize another attempt. Use **Reset and continue** when ready to explicitly start the next attempt with a fresh observation. If the device state or an earlier command result is uncertain, resolve it before retrying.

## 4. Stop and recover

For immediate danger, use the physical emergency stop and the site's procedure. **Stop next dispatch** can block later commands; it does not prove the robot is stopped. Use **Safety & recovery** to inspect the reported condition and measured feedback. Do not clear an uncertain stop or reset the station just because the browser is responsive.

## 5. Archive and hand over

1. Open **Run history**, select the run, then open **Outcome & export**. Record what actually happened in **Operator summary** when available. A successful tool receipt or model assessment does not prove the task succeeded.
2. Choose **Export evidence ZIP**. Keep the ZIP with the run ID, source revision, workcell/calibration ID, starting target, model and Meta condition, and execution/return settings. If you plan to share it, check the included observations and notes.
3. To inspect a past program, open **Versions & code**. Viewing or exporting it does not require replaying it on the robot.

## Optional checks and maintenance

<a name="0-try-studio-offline"></a>

### Try Studio offline

To explore Studio without a robot, run `python3.12 -B -m studio.server --demo --port 8784` from the checkout and open the [read-only demo](http://127.0.0.1:8784/). It includes a saved fixture run and an example export. It cannot start a physical task.

<a name="6-maintain-the-station"></a>

### When the workcell changes

Recheck the workcell after a camera, mount or tool changes. Follow [calibration](docs/calibration.md) rather than reusing the old measurements.

<a name="7-advanced-tools"></a>

### Detailed controls

Use the [operator reference](docs/operator-reference.md) for handover, recovery, version accounting, and specialist tools. You don't need those sections for an ordinary first run.
