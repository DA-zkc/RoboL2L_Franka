#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage:
  bash scripts/start-franka-calibration.sh {global|wrist} --preview
  bash scripts/start-franka-calibration.sh {global|wrist} --robot-ip HOST --camera-serial SERIAL
  bash scripts/start-franka-calibration.sh wrist --robot-ip HOST --camera-serial SERIAL --frame-directory PATH

With --preview, neither the robot nor any camera is opened. Without --preview,
the workbench reads robot state and camera frames. It sends no motion commands.
Use --frame-directory only to attach to an existing Gemini 305 cache.
Wrist calibration can take --reference FILE and --import-source DIRECTORY.
EOF
}

if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    usage
    exit 0
fi

case "${1:-}" in
    global) panel=calibration_panel ;;
    wrist) panel=wrist_calibration_panel ;;
    *) usage >&2; exit 2 ;;
esac
role=$1
shift
preview=false
robot_ip=
serial=
frame_dir=
reference=
import_source=
while (( $# )); do
    case "$1" in
        --preview) preview=true ;;
        --robot-ip|--camera-serial|--frame-directory|--reference|--import-source)
            if [[ -z "${2:-}" || "$2" == --* ]]; then
                echo "$1 requires a value." >&2
                exit 2
            fi
            case "$1" in
                --robot-ip) robot_ip=$2 ;;
                --camera-serial) serial=$2 ;;
                --frame-directory) frame_dir=$2 ;;
                --reference) reference=$2 ;;
                --import-source) import_source=$2 ;;
            esac
            shift ;;
        *) echo "Unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done

project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
python="${FR3_CALIBRATION_PYTHON:-$project/.venv/bin/python}"
if [[ ! -x "$python" ]]; then
    echo 'Install the deployment environment first. See docs/installation.md.' >&2
    exit 2
fi

export FR3_CALIBRATION_ROOT="$project/robol2l_deploy/platforms/franka/calibration"
export FR3_CALIBRATION_UI="$project/studio/maintenance"
export PYTHONPATH="$FR3_CALIBRATION_ROOT:$project${PYTHONPATH:+:$PYTHONPATH}"
args=()
if "$preview"; then
    if [[ -n "$robot_ip$serial$frame_dir$reference$import_source" ]]; then
        echo '--preview takes no hardware arguments.' >&2
        exit 2
    fi
    args+=(--no-hardware)
else
    if [[ -z "$robot_ip" || ! "$serial" =~ ^[A-Za-z0-9]+$ ]]; then
        echo 'Provide the robot address and an alphanumeric camera serial.' >&2
        exit 2
    fi
    export FR3_CALIBRATION_ROBOT_IP="$robot_ip"
    native="$FR3_CALIBRATION_ROOT/native/build"
    if [[ "$role" == global ]]; then
        if [[ -n "$frame_dir$reference$import_source" ]]; then
            echo '--frame-directory is only for wrist calibration.' >&2
            exit 2
        fi
        export FR3_CALIBRATION_GLOBAL_SERIAL="$serial"
        helpers=(fr3_readonly gemini_stream)
    else
        args+=(--serial "$serial")
        if [[ -n "$reference" ]]; then args+=(--reference "$reference"); fi
        if [[ -n "$import_source" ]]; then args+=(--import-source "$import_source"); fi
        helpers=(fr3_timestamp_state)
        if [[ -n "$frame_dir" ]]; then
            args+=(--frame-directory "$frame_dir")
        else
            args+=(--own-gemini-stream)
            helpers+=(gemini305_stream)
        fi
    fi
    for helper in "${helpers[@]}"; do
        if [[ ! -x "$native/$helper" ]]; then
            echo "Build the calibration helpers with scripts/setup-franka.sh ($helper is missing)." >&2
            exit 2
        fi
    done
fi

exec "$python" "$FR3_CALIBRATION_UI/services/$panel.py" "${args[@]}"
