#!/usr/bin/env bash
# Select the library before starting an experiment. Starts read-only.
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
backend="${1:-}"
case "$backend" in
    panda_py|franky) shift ;;
    *) echo 'Usage: scripts/start-hardware.sh {panda_py|franky} [server options]'; exit 0 ;;
esac
cd "$project"
export LD_LIBRARY_PATH="$project/vendor/realsense/lib:$project/vendor/orbbec/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$project/.venv/bin/python" -m experiment_player.server \
    --hardware-station "${ROBOL2L_FRANKA_STATION:-$project/.robol2l/workcell/station.json}" --robot-backend "$backend" \
    --data-dir "$project/.robol2l/workbench-$backend" --port 8767 "$@"
