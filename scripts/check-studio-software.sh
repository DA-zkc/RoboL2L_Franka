#!/usr/bin/env bash
# Offline acceptance after dependencies have been installed. No physical probes.
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 1 )) || [[ -n "${1:-}" && "$1" != --with-franky ]]; then
    echo "Usage: bash scripts/check-studio-software.sh [--with-franky]" >&2
    exit 2
fi
export STUDIO_PYTHON="${STUDIO_PYTHON:-$PWD/.venv/bin/python}"
if [[ ! -x "$STUDIO_PYTHON" ]]; then echo "Install the software environment in docs/maintenance.md or set STUDIO_PYTHON." >&2; exit 2; fi
export PYTHONPATH=".:tests" PYTHONDONTWRITEBYTECODE=1
"$STUDIO_PYTHON" -m unittest test_release_contract test_physical_session test_workcell test_studio_evidence_reads test_rgbd_recording test_studio_meta test_experiment_pipeline test_measured_experiments test_desk_panel test_gripper_release test_model_wait test_panel_presence test_control_continuity test_gemini305 test_initial_position test_launcher_credentials
if [[ "${1:-}" == --with-franky ]]; then
    "$STUDIO_PYTHON" -m unittest test_desk_unlock test_session_shutdown
fi
"$STUDIO_PYTHON" studio/tests/calibration_service_check.py
node --test studio/tests/*.test.mjs
node tests/test_recovery_buttons.cjs
if ! node -e 'require("playwright")' >/dev/null 2>&1; then echo "Install Playwright and Chromium as described in docs/maintenance.md, then set NODE_PATH." >&2; exit 2; fi
node studio/tests/browser.cjs

node studio/tests/maintenance.cjs
