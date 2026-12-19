# Calibrate the Franka cameras

Use the global workbench for the fixed camera and the wrist workbench for the camera on the end effector. The result binds the measured transform to the camera identity and the configured robot frames. Record the active result file and digest with an experiment.

| Camera | Fit setup | Output used by the deployment |
| --- | --- | --- |
| Global RGB-D | Attach the target to the end effector and collect diverse views from the fixed camera. | A transform linking the global camera to the robot base. |
| Wrist Gemini 305 | Fix the target in the workcell and collect distinct views from the wrist camera. | A hand–eye transform linking the camera to the configured end-effector frame. |

Use the ChArUco board definition from your actual workbench setup. The included [reference board](../robol2l_deploy/platforms/franka/calibration/config/board.json) has 14 × 9 squares, 20 mm squares, 15 mm markers and uses `DICT_5X5_100`. Check the board and camera mode before you start.

## Start a workbench

Build the read-only helpers with [the installation script](installation.md). Release Runtime camera ownership before opening a physical workbench. Run the command for the selected camera with the real robot address and camera serial:

```bash
bash scripts/start-franka-calibration.sh global --robot-ip "$ROBOT_IP" --camera-serial "$GLOBAL_SERIAL"
bash scripts/start-franka-calibration.sh wrist --robot-ip "$ROBOT_IP" --camera-serial "$WRIST_SERIAL"
```

Use **Global camera** or **Wrist camera** in Studio's **Calibration** room, or open the workbench directly on loopback at port 8765 or 8767. For a software-only preview, use `bash scripts/start-franka-calibration.sh global --preview` or `wrist --preview` after installing the Python dependencies. The panels and Runtime use the same user and local temporary directory for the capture/reset interlock.

## Collect and check a calibration

Capture at least 12 distinct fit poses with rotation about two axes. Review rejected samples, solve and save the candidate. Capture at least three new poses with **Capture independent check**. Each check compares reprojection RMS, board-origin position error and orientation error to **2 px, 3 mm and 1°**. Export the session ZIP to preserve the candidate, board definition, camera ID and reports together.

## Select the checked result

Keep both workbench session folders under the local calibration workspace. Each must include the saved candidate and three or more passing independent checks. Use a new directory for each local installation or mounting change. The following command invokes the checked exporter for both roles, verifies their identities and frames, and publishes the new directory only after both pass.

```bash
STATION_DIR="$PWD/.robol2l/workcell"
.venv/bin/python -m robol2l_deploy.platforms.franka.workcell "$STATION_DIR" \
    --robot-ip "$ROBOT_IP" --robot-id "$ROBOT_ASSET_ID" --tool-id "$TOOL_ASSET_ID" \
    --global-session "$GLOBAL_SESSION_DIR" --wrist-session "$WRIST_SESSION_DIR"
bash scripts/start-studio.sh --station "$STATION_DIR/station.json"
```

ROBOT_ASSET_ID is a local serial or unique inventory label. TOOL_ASSET_ID includes the hand, fingers and mounting revision. Check these identifiers against the physical labels yourself. They are operator assertions, not a hardware attestation. Never copy a commissioned folder to another machine. The default launcher uses .robol2l/workcell/station.json. ROBOL2L_FRANKA_STATION or --station selects an alternate absolute JSON path.

Check both camera serials, the robot, tool, active end-effector frame and local operating envelope before recording a new arm and gripper target in Studio. No initial target is installed by this command. The original measurement in config/reference/initial-position.reference.json is offline reference data. Old station JSON cannot be used with the production FR3 driver. If the mounting or devices change, repeat commissioning in a fresh directory, verify the workcell and record a fresh target. Stop and review any change to a live calibration file before restarting.
