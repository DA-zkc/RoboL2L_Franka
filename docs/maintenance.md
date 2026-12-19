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

On Ubuntu 24.04, with hardware disconnected, install the software-only environment and run:

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt -e .
.venv-dev/bin/python -B scripts/preflight.py --software
```

The release smoke opens the launcher and Mock Studio, exercises a fixture task and validates the demo evidence ZIP. No SDK, robot, model login or paid API is used. This check does not validate physical operation. See [commissioning](installation.md) before using hardware.

For the earlier development-only regression suite, diagnostic tools and Panda backend, use the prior source revision `611c21b`; these are not installed with this deployment.

## Internals

[Source architecture](architecture.md) · [Experiment workflow figure](images/experiment-workflow.svg)
