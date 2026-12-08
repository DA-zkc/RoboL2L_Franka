# RoboL2L Franka Studio

An experiment console for one Franka Research 3, a Franka Hand and two RGB-D cameras. Describe a task and its success criteria, choose a model and reference condition, and inspect the program, tool receipts and review for each attempt. The installed Franka Runtime owns hardware dispatch.

| Where are you starting? | First step | What you should see |
| --- | --- | --- |
| I have no robot | Run the offline preview below | **Software fixture** and a sample run in **Run history** |
| I am developing the console | Run the mock tests | A native Runtime accepting a software experiment and a separate preview rejecting writes |
| I am at a commissioned station | Open the [station bookmark](http://127.0.0.1:8770/panel) | The station connection page or **Experiment desk** |
| I have a different arm installation | Inventory and commission the hardware first | Verified serials, frames, package versions, safe return target and site approval |

Read the [operator tutorial](TUTORIAL.md) for a first experiment and the [feature map](docs/studio-feature-map.md) for the relationship between Studio, the station controls and the Runtime.

## Try it without hardware

Use Python 3.12. The offline preview needs only its standard library. Download the repository from GitHub or clone it with an authorized SSH key.

```bash
git clone git@github.com:DA-zkc/RoboL2L_Franka.git
cd RoboL2L_Franka
python3 -m studio_preview.server --demo --port 8784
```

Open [Experiment desk](http://127.0.0.1:8784/). Try **Review setup**, then open the example in **Run history**, expand a code revision and inspect a tool receipt. No device, login, GPU or model provider is contacted. Exit with Ctrl+C. If the port is occupied, choose another unused loopback port. Omitting `--demo` allows a fixed list of reads from the local Franka Runtime on 8771. Neither preview mode can send a hardware command.

## Run software acceptance

Use a separate environment. The optional `cap` packages include image, numerical, planning and execution dependencies. On Linux install the Python venv and OpenGL runtime packages if they are missing.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[cap]'
.venv/bin/python -m pip check
PYTHONPATH=.:tests .venv/bin/python -m unittest test_studio_meta test_measured_experiments test_desk_panel test_desk_unlock test_gripper_release test_session_shutdown
```

For the Chromium regression, use Node.js 22 or newer. Keep the browser tooling outside the source tree.

```bash
npm install --prefix /tmp/franka-studio-browser playwright@1.62.1
/tmp/franka-studio-browser/node_modules/.bin/playwright install chromium
node --test studio_preview/tests/activity.test.mjs
STUDIO_PYTHON="$PWD/.venv/bin/python" NODE_PATH=/tmp/franka-studio-browser/node_modules node studio_preview/tests/browser.cjs
```

Once the dependencies are installed, [check-studio-software.sh](scripts/check-studio-software.sh) runs the release checks together. Set `NODE_PATH` as in the browser command above.

The browser test binds ephemeral loopback ports and checks the native mock workflow and the read-only fixture at four widths. A test using a mock adapter cannot establish physical stop behavior, calibration accuracy or task success.

## Station controls

Manual control, Safety & recovery, saved poses, record management, and Advanced tools run in the same English Studio tab. Old hardware bookmarks resolve to their Studio room. If Desk sign-in is missing, open **Manual control → Sign in to Desk**. Viewing live camera images does not require control ownership.

The optional calibration services keep their existing local origins and device ownership. Install the matching [calibration service update](studio_preview/maintenance/services/README.md) before using explicit save and the shared calibration/reset interlock. For the reference calibration service layout, install the three files in [the Studio maintenance client](studio_preview/maintenance) as `index.html`, `app.js` and `style.css` in each service’s UI directory. Preserve the existing files first. The Calibration room only displays a recognized Studio client. Opening the room does not start a maintenance service.

## Commission a physical station

1. Check the [station configuration](config/station.json) and [native dependency versions](config/native-dependencies.json). This installation uses FR3, Franka Hand, global and wrist camera serials, camera-to-base and hand–eye transforms, and validated robot limits. Saved poses and calibration files belong to the original mounting. Do not apply them to another machine without verification.
2. Prepare a compatible real-time host, network, libfranka and **one** supported robot backend. See the [backend build notes](docs/robot-backends.md), [native build script](scripts/build-native.sh) and [franky build](scripts/build-franky.sh). SDKs, native binaries and model weights are separate installations.
3. Configure model authentication in the server environment. See [coding-agent setup](docs/franka-coding-agents.md) and the [perception dependency lock](config/perception-lock.json). Check model access and perception readiness separately. Never add credentials to Git, a URL or an export.
4. Review the two camera bindings and the recorded arm **and gripper** target. A change of camera mount requires calibration. An operator familiar with the physical stop, safety envelope and supported manual procedures must commission a new workcell.
5. On an installed station, use its existing launcher. On a new, commissioned workstation with no launcher or Runtime running, start `bash scripts/start-studio.sh` from the checkout. The browser bookmark is [8770/panel](http://127.0.0.1:8770/panel). Choosing a backend connects it. Opening the bookmark does not start an experiment.

| Local service | Purpose |
| --- | --- |
| 8770 / 8771 | Franka launcher / single Runtime. The published launcher opens the English Studio on the Runtime. |
| 8784 | Suggested Franka read-only preview port. |
| 8772 / 8773; 8782 / 8783 | Reserved for the ARX deployment and its preview. |
| 8765 / 8767 | Separately installed global / wrist calibration workbenches on the reference workstation. |

Keep the services on loopback. The port number alone does not identify a safe device or grant ownership. The [Runtime](robol2l_deploy/runtime.py), [experiment controller](robol2l_deploy/cap/experiment.py) and [Studio integration](studio_preview/native_ui.py) keep the operator interface separate from device ownership. Preserve third-party notices in the source and bundled assets.

See the [local ARX and Franka workflow comparison](docs/studio-arx-parity.md) for the shared desk, evidence tabs, browser playback and station-specific control boundaries.
