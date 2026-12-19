# Ubuntu installation checklist

Run from this branch root in a new checkout. Use an ordinary user, Ubuntu 24.04 on x86-64, CPython 3.12 and a separate environment for each deployment. Do not copy a lab virtual environment, saved poses, workstation data or secrets into the checkout. Do not connect hardware during these checks.

## 1. Check the release before installing dependencies

```bash
python3.12 -B scripts/preflight.py --manifest ../Deployment_Franka.SHA256SUMS
```

The combined archive places the manifests next to the branch directories. For a standalone ZIP, extract into its own directory with its matching manifest alongside. For Git use the same command without --manifest and record the commit. The script checks the API hashes, source, Bash syntax on Linux and the example archive through the real importer. Verify the outer ZIP separately against the distributor's SHA-256. A matching internal manifest alone does not authenticate a release.

## 2. Run offline tests without the control stack

Install git, python3.12-venv, libgl1, libglib2.0-0, libseccomp2 and Node.js 22 first. Package installation needs network access or a local wheelhouse. Tests use fixtures and do not require a login, weights or a robot. For browser checks, install Playwright’s Chromium system dependencies before disconnecting, as shown in [software acceptance](maintenance.md#run-software-acceptance). Install the Ubuntu package ffmpeg for video playback checks; it supplies both ffmpeg and ffprobe.

```bash
python3.12 -m venv .venv-dev
.venv-dev/bin/python -m pip install -r docs/offline-fixtures.txt
.venv-dev/bin/python -B scripts/preflight.py --software
```

Inspect every FAIL and SKIP. A missing worker dependency must be fixed on Linux. Keep process isolation enabled. A test failure before a device is connected should be resolved before moving on. See [software acceptance](maintenance.md#run-software-acceptance) for the extended browser checks. The CI workflow tests the checkout and a Git archive independently. The fixture requirements pin direct dependencies only. Save the actual pip freeze, Ubuntu packages, native SDK commits and build output for each host.

## 3. Prepare the control stack

Follow [installation](installation.md) for build dependencies, libfranka 0.19.0 and Orbbec 2.10.6. Set ORBBEC_ROOT before running the checks if using an external SDK. The host check verifies files and tools. CMake and the import test verify actual build compatibility.

```bash
python3.12 -B scripts/preflight.py --host
bash scripts/setup-franka.sh
.venv/bin/python -B scripts/preflight.py --software
```

Continue with [perception](model-and-perception.md) and [calibration](calibration.md). The optional panda_py backend needs separate validation.

## 4. Review deployment behavior before commissioning

- Runtime snapshot, plan diagnostics and trajectory receipts report collision_coverage. The statuses are unavailable, not_checked and checked. A positive result applies only to the stated scope. No automatic clearance is provided for the surroundings, held objects, added tooling, self collision or motion between samples.
- FR3 native trajectories have no integrated collision model. A visual preview does not establish collision clearance.
- Optional station JSON field `collision.required` defaults to false for compatibility. True blocks arm trajectories when the required check is missing. This option does not add a model, check standalone gripper operations or certify the workcell.
- Replan from current measurements after pause/resume, reset, configuration or control changes, a previous dispatch or stale_plan. The start check covers both arms on X5, the hand opening and measured velocities. Franky also checks q_d against the first commanded point. The software defaults for `start_check` are joint_rad 0.01, speed_rad_s 0.03, hand_fraction 0.03 and plan_age_s 120. The first three are strict upper bounds. Age applies to registered plans only. A newly constructed trajectory is checked against current measurements. These are provisional engineering values. Review them using recorded idle noise and tracking data before hardware approval. No automatic retry is performed by the check.
- `maximum_dispatches` counts host submissions, not individual joint samples. Zero blocks all session dispatches. Omitting the option leaves the count unlimited. Mandatory automatic probing is unsupported and explicitly rejected. Session scene validation, when invoked, requires automatic RGB-D evidence no older than 30 seconds. It is not a mandatory scene model on every dispatch.
- `projection_filter` defaults to raw. The optional surface mode erodes the mask by two pixels, removes invalid depth and local outliers beyond 3% of the 3×3 median, and discards components below nine pixels. Keep raw for comparison with unfiltered results. Record which setting was used.
- `worker_limits` supports max_calls, max_steps, timeout_s, memory_mib and output_chars. Output defaults to 1048576 characters. Defaults are 100000 traced steps, 30 seconds per Python waiting interval and 128 MiB total virtual address space. No tool count ceiling is set by default. Timeouts apply to Python waiting intervals. The Linux memory option limits total worker virtual address space. It must accommodate imports, images and array allocations. The owner waits for in-flight tool receipts. Output limits cover captured prints, not arbitrary result objects.
- The three examples under examples/cap use injected public tools and top-level result. No execution calls are included. Run `python3.12 -B scripts/build-green-bundle.py --output /tmp/preparation.zip` with a fresh destination for an example task import. It contains no experiment evidence or calibration.

## 5. Keep commissioning separate

After the software checks, use the branch workcell instructions for supervised commissioning. Record service versions, measured device identities, calibration quality, reset target, stop behavior, error recovery and the first independent run. A successful software check provides no physical evidence. Do not use a historical reference profile to authorize motion.
