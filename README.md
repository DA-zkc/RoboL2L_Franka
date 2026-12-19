# RoboL2L Studio · Franka Research 3

[Project page](https://robolearn2learn.github.io/) · [Real-robot demonstrations](https://robolearn2learn.github.io/#real) · [Operator tutorial](TUTORIAL.md)

RoboL2L Studio provides a code-as-policy experiment environment for a Franka Research 3 arm and Franka Hand. A coding agent receives the task, a captured observation and optional Meta guidance, generates a complete robot program, and reviews measured execution feedback. Researchers can inspect every program revision and tool receipt, intervene between attempts, and export the evidence for subsequent analysis.

![A Franka Research 3 arm drawing a circle on a whiteboard in a real-robot experiment](docs/images/real-experiment.jpg)

*Real-robot experiment: a Franka Research 3 draws a circle on a whiteboard.*

## Overview

- **Experiment workflow.** Evaluate a fixed task with or without a named Meta library. Record generation, program revisions, measured feedback, video, model assessment and operator decisions.
- **Operator control.** Manage Desk ownership, joint brakes and FCI; confirm the initial return and every further counted attempt; perform manual corrections and recovery using the installed Runtime.
- **Reproducible evidence.** Inspect a stored observation, source program and individual call receipts, compare recorded outcomes, and export the original evidence ZIP. Archived replay is a separate, explicitly authorized operation.

### How an experiment runs

Use this diagram to follow a Studio run from task setup to archived evidence. Solid arrows show the normal sequence; dashed arrows show when the workflow returns to an earlier step. The labels distinguish operator decisions from work done by Studio's Runtime and the coding agent.

![Experiment workflow from task setup to archived evidence. Dashed arrows show code validation retries, same-version repair without motion, and operator-authorized return for the next counted attempt.](docs/images/experiment-workflow.svg)

A rejected program returns to code revision before dispatch. If no motion occurred and the run is eligible for repair, the agent can revise the same version using the original observation. A new counted attempt requires the operator to prepare the scene and authorize return; Studio then reads a fresh observation before the agent writes the next version. See the [operator tutorial](TUTORIAL.md#2-start-observe-and-review) for the controls and version-counting rules.

`cap_harness/` contains the adapted ASPIRE public API. The experiment controller, evidence components and common utilities provide the shared protocol. The Franka platform package owns FR3-specific adapters, Desk handover, calibration, kinematics and native control integrations. A Runtime selects one robot backend for an experiment series.

## Get the source

For the combined ZIP, verify the accompanying SHA-256, extract it, and enter `Deployment_Franka`. Or clone this repository:

```bash
git clone https://github.com/DA-zkc/RoboL2L_Franka.git "$HOME/RoboL2L_Franka"
cd "$HOME/RoboL2L_Franka"
git rev-parse HEAD
```

Record the exact revision or ZIP digest with experiments. The [Ubuntu checklist](docs/ubuntu-preflight.md) explains archive versus Git integrity verification.

## Try it without hardware

Python 3.12 alone is sufficient for the read-only demo. Run from the repository root:

```bash
python3.12 -B -m studio.server --demo --port 8784
```

Open [the example Studio](http://127.0.0.1:8784/) and follow the [offline walkthrough](TUTORIAL.md#0-try-studio-offline). Inspect the example task, Review setup, synthetic camera views, program revision, call receipt and archived model request. Export the example ZIP without a robot, model login or inference service. The draft stays local to the tab and live command buttons remain unavailable. Stop the foreground process with Ctrl+C. Choose an unused loopback port if 8784 is occupied.

Starting the preview without `--demo` provides read-only inspection of a local Runtime on 8771, when present. Use the demo flag for a fully independent software example.

| What you want to do | Where to start |
| --- | --- |
| Explore Studio without devices or model credentials | Follow the preview above to inspect and export a read-only example. |
| Check a release on Ubuntu without devices | Run [software acceptance](#run-software-acceptance) with local fixtures. |
| Run or replay a physical experiment | Commission a compatible FR3, Desk/FCI and calibrated cameras before following the [operator tutorial](TUTORIAL.md). |

## Workcell and dependencies

| Component | Reference configuration |
| --- | --- |
| Host | Ubuntu 24.04 x86-64; CPython 3.12 |
| Robot | Franka Research 3 and Franka Hand; compatible real-time kernel, FCI access and dedicated robot network |
| RGB-D | Fixed Orbbec Gemini 435Le; wrist Gemini 305; calibration for each camera |
| Motion | libfranka 0.19.0; pinned Franky or optional patched Panda backend, selected per process |
| Perception | SAM3 text segmentation and Contact-GraspNet proposals; separate CUDA environment and authorized local weights |
| Coding agent | Codex plan, Codex Responses API or Claude Code Messages API, as configured on the service host |

The [dependency manifests](config/dependencies/) record native and model versions. The example station and joint/gripper measurements in [reference configuration](config/reference/) illustrate the expected format. The physical installation requires a newly commissioned local station with checked camera sessions and a locally captured starting target.

## Run software acceptance

Follow the [Ubuntu checklist](docs/ubuntu-preflight.md) for host packages (including libseccomp2), Node.js 22, archive integrity and isolation. Install the Ubuntu package FFmpeg before disconnecting. Create a separate test environment from the repository root:

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt -e .
npm install --prefix /tmp/franka-studio-browser playwright@1.62.1
/tmp/franka-studio-browser/node_modules/.bin/playwright install --with-deps chromium
```

Disconnect external networking and devices for the software tests:

```bash
.venv-dev/bin/python -B scripts/preflight.py --software
STUDIO_PYTHON="$PWD/.venv-dev/bin/python" \
  NODE_PATH=/tmp/franka-studio-browser/node_modules bash scripts/check-studio-software.sh
```

For native-library regressions, follow the [installation guide](docs/installation.md). With the pinned Franky backend installed in `.venv`, use `STUDIO_PYTHON="$PWD/.venv/bin/python"` and pass `--with-franky` to the same script. The optional patched Panda installation and its separate native checks are documented there. The browser and mock Desk tests use local fixtures. Inspect every failure or skip. Software success does not establish physical safety, camera accuracy or real task success.

## Prepare a physical station

1. Follow the [installation guide](docs/installation.md) for host packages, libfranka, Orbbec SDK and one selected backend. Franky and Panda use separate native binding processes. Verify the robot/tool identities and the actual camera mounting.
2. Collect and independently check both camera calibration sessions using the [calibration guide](docs/calibration.md#select-the-checked-result). Generate the new local station configuration, then record the arm and hand target in Studio. The default location is `.robol2l/workcell/station.json`.
3. Configure the coding agent and local providers from [model and perception setup](docs/model-and-perception.md). Check provider readiness on a known RGB-D observation with the authorized checkpoint files before experimental use.
4. Verify site stop, motion and ownership procedures and the entire operating envelope. The reference FR3 physical planner does not perform scene collision checking. IK or trajectory completion provides no clearance verification.

## Open the commissioned station

Start the launcher from the checkout:

```bash
bash scripts/start-studio.sh
```

Open [the launcher](http://127.0.0.1:8770/), select the commissioned backend and connect only under the site's procedure. The launcher opens the operator Studio on the Runtime. Open **Manual control → Sign in to Desk**, acquire control from Studio and confirm Grant in Franka Desk. Verify owner, operating mode, FCI, brake state, camera roles, then follow the [operator tutorial](TUTORIAL.md#1-prepare-the-experiment) to configure the starting target and task.

| Local service | Purpose |
| --- | --- |
| 8770 / 8771 | Launcher / one selected Runtime |
| 8784 | Suggested separate read-only preview |
| 8765 / 8767 | Global / wrist camera calibration workbenches |

Keep the services on loopback. The Runtime controls device ownership and records operator decisions. Open a new experiment only after control, feedback and the complete return path are verified. Reopening a window never resumes a halted experiment automatically.

## Documentation and source map

| Guide | Purpose |
| --- | --- |
| [TUTORIAL.md](TUTORIAL.md) | Complete offline and physical Studio workflow, including every operator workspace |
| [Installation](docs/installation.md) · [Calibration](docs/calibration.md) | Supported host, SDK, camera workbenches, native builds and local commissioning |
| [Model and perception configuration](docs/model-and-perception.md) | Provider access, checkpoints and disconnected inference checks |
| [Architecture](docs/architecture.md) · [Studio feature map](docs/studio-feature-map.md) | Source boundaries, interface and Runtime contracts |

| Source | Responsibility |
| --- | --- |
| `studio/` | Studio interfaces and read-only fixtures |
| `robol2l_deploy/common/`, `experiment_player/`, `cap_harness/` | Shared contracts, experiment data and adapted ASPIRE API |
| `robol2l_deploy/cap/`, `runtime.py`, `web.py`, `launcher.py` | Deployment integration and experiment orchestration |
| `robol2l_deploy/platforms/franka/`, `native/` | FR3 ownership, devices, planning models, native bindings and calibration |
| `config/reference/`, `config/dependencies/`, `scripts/` | Reference configuration, dependency locks and setup entry points |
| `references/meta/`, `tests/`, `studio/tests/` | Frozen guidance examples and software regression suites |

## Research use and licensing

For the reference Meta condition, import the [frozen hardware demonstration reference](references/meta/README.md) by following the tutorial. Record the goal, criteria, exact source revision, workcell binding, starting target, model and provider, selected Meta, experiment and return factors, and run ID. Preserve the evidence ZIP and record physical outcomes independently.

This deployment includes an adapted ASPIRE API, with pinned source listed in [`cap_harness/UPSTREAM.json`](cap_harness/UPSTREAM.json). See the [ASPIRE project](https://research.nvidia.com/labs/gear/aspire/) for its research context. For RoboL2L research information see the [project page](https://robolearn2learn.github.io/). Retain the [component licensing and attribution](LICENSING.md) and [third-party notices](THIRD_PARTY_NOTICES.md) in redistributed source.
