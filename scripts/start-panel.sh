#!/usr/bin/env bash
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export LD_LIBRARY_PATH="$project/vendor/realsense/lib:$project/vendor/orbbec/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
station="${ROBOL2L_FRANKA_STATION:?Set ROBOL2L_FRANKA_STATION to a commissioned local station}"
exec "$project/.venv/bin/python" -m experiment_player --port 8768 --data-dir "$project/.robol2l" --cap-station "$station" --runtime-factory robol2l_deploy.platforms.franka.cap.runtime:create_runtime "$@"
