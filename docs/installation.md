# Install the Franka deployment

The reference workcell uses a Franka Research 3 with a Franka Hand, a fixed Orbbec Gemini 435Le and an Orbbec Gemini 305 at the wrist. The deployment runs on an x86-64 Ubuntu 24.04 host with Python 3.12. A physical workcell needs a compatible real-time kernel, FCI access and a dedicated robot network interface. The reference local perception environment uses an NVIDIA GPU. [Offline Studio](../README.md#try-it-without-hardware) works with Python alone.

## Prepare software

1. Check out the deployment release and record `git rev-parse HEAD`. Run the offline preview before installing the physical stack.
2. On Ubuntu 24.04, prepare the build tools and Python environment:

   ```bash
   sudo apt-get install build-essential cmake ffmpeg git libeigen3-dev python3.12-dev python3.12-venv libseccomp2 libgl1 libglib2.0-0
   ```

   Install **libfranka 0.19.0** for the host distribution and robot firmware. CMake must find the package `Franka` before configuring the native helpers. [Franka installation guide](https://frankarobotics.github.io/docs/doc/libfranka/README.html)
3. Obtain **Orbbec SDK 2.10.6** for Linux x86-64. Place its `include/` and `lib/` under `vendor/orbbec/`, including `libOrbbecSDK.so`, or set `ORBBEC_ROOT` to the absolute SDK path. Both reference cameras use the Orbbec helper. The optional RealSense adapter uses the separate binding listed in the [native dependency manifest](../config/dependencies/native-dependencies.json). [Orbbec SDK release](https://github.com/orbbec/OrbbecSDK_v2/releases/tag/v2.10.6)
4. From the deployment root, prepare the Python environment, native helpers and the reference `franky` backend:

   ```bash
   bash scripts/setup-franka.sh
   ```

   The installer builds the deployment and calibration helpers, and the pinned franky and Ruckig sources with the repository patch and native bridge. The alternative `panda_py` backend has a separate revision and patch in the [dependency manifest](../config/dependencies/perception-lock.json). Keep the selected backend fixed for an experiment series.
5. Set up the [coding agent and perception service](model-and-perception.md). Record the provider/model ID and access mode. Configure credentials in the service environment and check model authorization and perception readiness separately.

## Optional Panda backend

The default installer builds franky. To install the alternative `panda_py` 1.1.1
backend against the same libfranka 0.19.0, start from the deployment root after
the software setup. The following commands require network access for the
pinned external source and build dependencies.

```bash
git clone https://github.com/JeanElsner/panda-py.git vendor/panda-py
git -C vendor/panda-py checkout --detach 4da8a6adffb49a8481739304b2fdff0bb46750fc
git -C vendor/panda-py apply --check "$PWD/patches/panda_py_deployment.patch"
git -C vendor/panda-py apply "$PWD/patches/panda_py_deployment.patch"
.venv/bin/python -m pip install pybind11==3.1.0 scikit-build-core==1.2.0 packaging==26.4 pathspec==1.1.1
CMAKE_BUILD_PARALLEL_LEVEL=1 .venv/bin/python -m pip install --no-build-isolation --no-deps vendor/panda-py
.venv/bin/python -m pip check
```

Select one backend per Runtime process. The native bindings register some of
the same pybind11 types and cannot be imported together. With devices and the
external network disconnected, run the isolated software preview and native
binding checks. These commands do not construct or connect a robot.

```bash
export PYTHONPATH=.:tests
.venv/bin/python -B -m unittest -v test_perception_deployment.PandaLibraryTests
.venv/bin/python -B tests/check_native_samples.py panda_py
.venv/bin/python -B tests/check_panda_binding.py --pybind-include "$(.venv/bin/python -c 'import pybind11; print(pybind11.get_include())')"
.venv/bin/python -B tests/check_panda_controller.py --pybind-include "$(.venv/bin/python -c 'import pybind11; print(pybind11.get_include())')"
```

## Commission the workcell

1. Treat [`config/reference/station.json`](../config/reference/station.json) as an offline schema example only. Generate a fresh local station as described in [calibration](calibration.md#select-the-checked-result). Bind the actual robot network address, the global and wrist camera identities, and the calibration files they use. Keep motion disabled during software and read-only checks. A changed mount, camera, tool or arm setup requires commissioning for the new configuration.
2. Start each bundled workbench from the [calibration guide](calibration.md). Save the candidate and independent check reports, then export accepted results to your local station configuration.
3. Run the [software acceptance checks](../README.md#run-software-acceptance). At the workcell, verify the controller state, camera roles and timestamps, the active calibration, the configured tool and load, the recorded arm and gripper target and the local stop procedure.
4. From the checkout, start one launcher with `bash scripts/start-studio.sh`. Open `http://127.0.0.1:8770/panel` for the launcher; the connected Runtime uses port `8771`. Follow the [operator tutorial](../TUTORIAL.md) for preflight, run conditions and evidence export.
