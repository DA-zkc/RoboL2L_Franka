# Run the first experiment · Franka Research 3

Use an [installed and commissioned workcell](installation.md), an authorized operator and the site's stop and motion procedures. The software preview is not an operator console.

## 1. Open Studio and check the station

From the checkout run `bash scripts/start-studio.sh`, then open the [local launcher](http://127.0.0.1:8770/). Choose the commissioned **Franky** backend, open the operator Studio, then use **Manual control → Sign in to Desk → Acquire control** and confirm **Grant** in Franka Desk. Verify the actual owner, operating mode, FCI, brakes and both camera roles. At idle, record the measured arm and hand target in **Hardware → Manage starting poses → Starting poses → Update from current pose (record only)**.

Verify the calibrated scene, fresh feedback, the local emergency stop and the full path to the recorded starting target. The reference FR3 planner does not check scene collision clearance. Saving the target records the current state; it does not move the robot.

## 2. Set up and run the task

**Example task:** Place the green cube in the plate. Success means the cube is released and stable in the plate, and a fresh observation supports that result. The included [read/perceive/plan example](../examples/green-cube-to-plate.json) is a separate software check; it does not establish a physical pickup or placement.

1. In **Experiment desk**, enter a task goal and an observable success criterion. Use the configured [coding agent profile](model-and-perception.md).
2. Choose **Without Meta** for an unguided run. For **With Meta**, use **Tasks & models → Task presets → Manage task presets → References, speed & video** to stage the reference, then **Save** the task preset to import it. Select that saved reference on the desk. See the [frozen reference files](../references/meta/README.md) for the recorded conditions.
3. In **Review setup**, verify the task, model, Meta selection, return target and speed, and required video channels. Choose **Start experiment** only after checking the motion confirmation and return clearance. The run can return the robot to the recorded target before taking the first observation.
4. Check **Experiment record → Versions & code → View execution trace** to inspect the generated program and measured receipts. If the run needs another counted attempt, restore the scene and explicitly authorize the next attempt. For uncertain feedback or a stop, use [Stop and recover](operator-reference.md#4-stop-and-recover) rather than retrying blindly.

## 3. Record the outcome and export

Open **Run history → Outcome & export → Export evidence ZIP**. Keep the run ID, source revision, local workcell/calibration and starting target, model ID, Meta condition and execution/return settings. Record the physical result independently: a successful dispatch or model assessment is not proof the task succeeded.

See the [operator reference](operator-reference.md) for version accounting, manual intervention, recovery, and reviewing archived runs. Use the [offline walkthrough](operator-reference.md#0-try-studio-offline) to practice inspecting Studio before using hardware.
