#!/usr/bin/env bash
# Prepare the Python environment and the reference native backend.
set -euo pipefail

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    echo "Usage: bash scripts/setup-franka.sh"
    echo "Builds the native helpers and franky. Install libfranka and the Orbbec SDK first."
    echo "Set ORBBEC_ROOT to an absolute path if the SDK is outside vendor/orbbec."
    exit 0
fi
if (( $# )); then
    echo "Unknown argument: $1. Use --help." >&2
    exit 2
fi

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project"
for command in python3.12 cmake git; do
    if ! command -v "$command" >/dev/null; then
        echo "Missing $command. See docs/installation.md." >&2
        exit 2
    fi
done

orbbec_root="${ORBBEC_ROOT:-$project/vendor/orbbec}"
if [[ "$orbbec_root" != /* || ! -d "$orbbec_root/include" || ! -e "$orbbec_root/lib/libOrbbecSDK.so" ]]; then
    echo "Set ORBBEC_ROOT to the absolute SDK path with include/ and lib/libOrbbecSDK.so." >&2
    exit 2
fi

if [[ ! -x .venv/bin/python ]]; then
    python3.12 -m venv .venv
fi
.venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else "Use a Python 3.12 virtual environment")'
.venv/bin/python -m pip install -e '.[studio,cap]'
.venv/bin/python -m pip check
ORBBEC_ROOT="$orbbec_root" bash scripts/build-native.sh
cmake -S robol2l_deploy/platforms/franka/calibration/native -B robol2l_deploy/platforms/franka/calibration/native/build -DCMAKE_BUILD_TYPE=Release "-DORBBEC_ROOT=$orbbec_root"
cmake --build robol2l_deploy/platforms/franka/calibration/native/build --parallel 2
bash scripts/build-franky.sh
echo 'Franka software is prepared. Continue with workcell commissioning in docs/installation.md.'
