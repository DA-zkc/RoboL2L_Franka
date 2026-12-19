# Offline checks and maintenance · Franka Research 3

Start with [the deployment README](../README.md) for a real experiment. These procedures are for software-only inspection, maintainers and non-default installations.

## Try it without hardware

Python 3.12 alone is sufficient for the read-only demo. Run from the repository root:

```bash
python3.12 -B -m studio.server --demo --port 8784
```

Open [the example Studio](http://127.0.0.1:8784/) and follow the [offline walkthrough](operator-reference.md#0-try-studio-offline). Inspect the example task, Review setup, synthetic camera views, program revision, call receipt and archived model request. Export the example ZIP without a robot, model login or inference service. The draft stays local to the tab and live command buttons remain unavailable. Stop the foreground process with Ctrl+C. Choose an unused loopback port if 8784 is occupied.

Starting the preview without `--demo` provides read-only inspection of a local Runtime on 8771, when present. Use the demo flag for a fully independent software example.

## Run software acceptance

Follow the [Ubuntu checklist](ubuntu-preflight.md) for host packages (including libseccomp2), Node.js 22, archive integrity and isolation. Install the Ubuntu package FFmpeg before disconnecting. Create a separate test environment from the repository root:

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

For native-library regressions, follow the [installation guide](installation.md). With the pinned Franky backend installed in `.venv`, use `STUDIO_PYTHON="$PWD/.venv/bin/python"` and pass `--with-franky` to the same script. The optional patched Panda installation and its separate native checks are documented there. The browser and mock Desk tests use local fixtures. Inspect every failure or skip. Software success does not establish physical safety, camera accuracy or real task success.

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


## Internals

[Source architecture](architecture.md) · [Experiment workflow figure](images/experiment-workflow.svg)
