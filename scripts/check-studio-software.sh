#!/usr/bin/env bash
# Offline acceptance after dependencies have been installed. No physical probes.
set -euo pipefail
cd "$(dirname "$0")/.."
export STUDIO_PYTHON="${STUDIO_PYTHON:-$PWD/.venv/bin/python}"
if [[ ! -x "$STUDIO_PYTHON" ]]; then echo "Install the software environment in README.md or set STUDIO_PYTHON." >&2; exit 2; fi
export PYTHONPATH=".:tests" PYTHONDONTWRITEBYTECODE=1
"$STUDIO_PYTHON" -m unittest test_studio_evidence_reads test_rgbd_recording test_studio_meta test_experiment_pipeline test_measured_experiments test_desk_panel test_desk_unlock test_gripper_release test_session_shutdown test_model_wait test_panel_presence test_control_continuity test_gemini305 test_initial_position test_launcher_credentials
node --test studio_preview/tests/*.test.mjs
node tests/test_recovery_buttons.cjs
if ! node -e 'require("playwright")' >/dev/null 2>&1; then echo "Install Playwright and Chromium as described in README.md, then set NODE_PATH." >&2; exit 2; fi
node studio_preview/tests/browser.cjs

node studio_preview/tests/maintenance.cjs
