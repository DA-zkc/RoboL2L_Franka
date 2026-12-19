#!/usr/bin/env bash
set -euo pipefail
project="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sdk_options=()
if [[ -n "${ORBBEC_ROOT:-}" ]]; then
    sdk_options+=("-DORBBEC_ROOT=$ORBBEC_ROOT")
fi
cmake -S "$project/native" -B "$project/native/build" -DCMAKE_BUILD_TYPE=Release "${sdk_options[@]}"
cmake --build "$project/native/build" -j2
