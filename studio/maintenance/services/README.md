# Franka calibration service integration

For a new checkout, use the [bundled calibration workbenches](../../../docs/calibration.md). The following steps update an existing station that already runs the original workbench layout.

These two Python modules belong in the existing FR3 calibration workbench. They use its camera readers, solvers, board configuration and run folders. Do not run them from this directory. Install while both maintenance services are stopped. Keep a backup of the current tools and UI files.

From the Franka Studio checkout, set `FR3_WORKBENCH` to the installed workbench and run the following commands.

```sh
test -f "${FR3_WORKBENCH:?Set the workbench path}/tools/solve_wrist_panel.py" || exit 1
cp studio/maintenance/services/{calibration_panel,wrist_calibration_panel}.py "$FR3_WORKBENCH/tools/"
cp robol2l_deploy/platforms/franka/calibration_lock.py "$FR3_WORKBENCH/tools/"
for ui in calibration_ui wrist_calibration_ui; do
  cp studio/maintenance/{index.html,app.js,style.css} "$FR3_WORKBENCH/$ui/"
done
```

Use Bash for these commands. Keep the station’s existing serial, frame source and service launch arguments. Both services and the Runtime must run under the same local user and share the same /tmp mount for the capture/reset lock. Run them only when their camera source is available. Studio leaves the maintenance services stopped until the operator starts them. The global and wrist workflows remain separate. Updating these files does not install any calibration, capture an image or move the arm.

## Verify without hardware

Using the workbench Python environment, run the HTTP regression from the Studio checkout. It constructs each service with hardware disabled, uses an ephemeral loopback port and stores the candidate in a temporary directory.

```sh
"$WORKBENCH_PYTHON" studio/tests/calibration_service_check.py "$FR3_WORKBENCH"
```

The check exercises a stale tab, explicit save and a download bound to the candidate digest.
