# FR3 operator reference

For a first run, use [the reproduction guide](../TUTORIAL.md) on a commissioned station. These notes cover the decisions that affect the run or its record.

## 0. Try Studio offline

Use the [read-only demo](maintenance.md#try-it-without-hardware). In **Run history**, select the saved software run, inspect **Versions & code**, then use **Outcome & export → Export evidence ZIP**. It contains synthetic evidence and cannot operate a robot.

## 1. Prepare the experiment

Review the actual camera roles and fixed arm/hand target, model, Meta condition, return settings and recording channels. Configure models through [Model and perception](model-and-perception.md); the saved profile should supply the key variable name, not the secret itself. Testing a live API profile may incur a charge.

Record the current starting target only while idle under the accepted procedure. A new station must record its own target. An optional one-time arm target is consumed when the next run starts; review the resulting arm and gripper target before Start.

## 2. Start, observe and review

Start can return the robot to its frozen target before capturing the scene. Inspect the **View execution trace** call receipts and visible result; neither a model assessment nor a successful dispatch alone verifies success.

A run allows up to eight counted versions. Cumulative joint travel/deviation of 0.02 rad, TCP deviation of 0.005 m, or a gripper dispatch counts an attempt. Validation or planning alone does not count. A repair with complete below-threshold evidence uses the **original observation**; faults, missing evidence or uncertain dispatch stop automatic repair. A new counted version needs an explicit return and a new observation. At the budget limit choose final assessment if offered.

## 3. Reset and continue

Restore the objects and verify the full return path, including the camera and any load. Use **Reset** for the saved arm/hand target; it does not start a new attempt. **Reset and continue** explicitly authorizes return/capture and the next attempt. The reference FR3 planner does not establish scene collision clearance.

Use **Manual control** for scene correction only with verified Desk ownership and operating state. The approved Desk procedure governs Programming and guidance; remote hand commands are unavailable in Programming. Deliberately return to Execution and verify FCI before later Runtime commands. Support any object before opening the hand, and verify the measured result. Previewing a path sends no motion.

## 4. Stop and recover

Use the physical emergency stop and site procedure for immediate danger. **Stop next dispatch** blocks future commands, not necessarily an in-flight motion. **End experiment** closes the run after recording available evidence; neither button proves physical standstill.

In **Safety & recovery → Device recovery**, inspect the actual controller, brakes, Desk holder and receipt before issuing an explicitly approved recovery. Never repeat an uncertain operation. Recovering a fault, unlocking brakes, confirming the owner/mode/FCI, returning and continuing are separate decisions. Reopening Studio does not resume a halted run. See the [manufacturer documentation](https://frankarobotics.github.io/docs/).

## 5. Archive and hand over

In **Run history → Outcome & export**, save an independent outcome and **Export evidence ZIP**. Keep the exact source revision, station/calibration and starting target, goal/criterion, model and access mode, Meta condition/digest, execution and return settings, and run ID. Review observations and notes before sharing the archive.

Viewing and exporting do not move the robot. **Reset & rerun** is a separate physical operation that uses the selected version's latest saved program, not an older revision open for inspection. Verify the actual scene, approved return and compatible station before considering it.

## 6. Maintain the station

Follow [commissioning](installation.md) and [camera calibration](calibration.md). For camera maintenance, finish active jobs and release Runtime camera ownership before opening the physical workbench. Camera, tool or mount changes require a newly accepted calibration and target.

## 7. Advanced tools

Use **Advanced tools** only to inspect a specific pose, perception or Runtime issue. Read the declared coverage and verify the device state independently. Changing the input or the robot state invalidates an old plan.
