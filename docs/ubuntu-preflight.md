# Ubuntu installation checklist

Run from this branch root in a new checkout. Use an ordinary user, Ubuntu 24.04 on x86-64, CPython 3.12 and a separate environment for each deployment. Do not copy a lab virtual environment, saved poses, workstation data or secrets into the checkout. Do not connect hardware during these checks.

## 1. Check the release before installing dependencies

```bash
python3.12 -B scripts/preflight.py --manifest ../Deployment_Franka.SHA256SUMS
```

The combined archive places the manifests next to the branch directories. For a standalone ZIP, extract into its own directory with its matching manifest alongside. For Git use the same command without --manifest and record the commit. The script checks the API hashes, source, Bash syntax on Linux. Verify the outer ZIP separately against the distributor's SHA-256. A matching internal manifest alone does not authenticate a release.

## 2. Run offline tests without the control stack

Install git, python3.12-venv, libgl1, libglib2.0-0, libseccomp2 first. Package installation needs network access or a local wheelhouse. Tests use fixtures and do not require a login, weights or a robot.

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt
.venv-dev/bin/python -B scripts/preflight.py --software
```

Inspect every FAIL and SKIP. A missing worker dependency must be fixed on Linux. Keep process isolation enabled. A test failure before a device is connected should be resolved before moving on. The CI workflow tests the checkout and a Git archive independently. The fixture requirements pin direct dependencies only. Save the actual pip freeze, Ubuntu packages, native SDK commits and build output for each host.

## 3. Prepare the control stack

Follow [installation](installation.md) for build dependencies, libfranka 0.19.0 and Orbbec 2.10.6. Set ORBBEC_ROOT before running the checks if using an external SDK. The host check verifies files and tools. CMake and the import test verify actual build compatibility.

```bash
python3.12 -B scripts/preflight.py --host
bash scripts/setup-franka.sh
.venv/bin/python -B scripts/preflight.py --software
```

Continue with [perception](model-and-perception.md) and [calibration](calibration.md).

## 4. Review deployment behavior before commissioning

The FR3 reference controller does not establish scene clearance. Treat a plan or preview as an input to local checks, not as collision approval. After a configuration, control or start-state change, read fresh feedback and replan. Use the [operator reference](operator-reference.md) for motion permission, stop and recovery, and attempt boundaries.

## 5. Keep commissioning separate

After the software checks, use the branch workcell instructions for supervised commissioning. Record service versions, measured device identities, calibration quality, reset target, stop behavior, error recovery and the first independent run. A successful software check provides no physical evidence. Do not use a historical reference profile to authorize motion.
