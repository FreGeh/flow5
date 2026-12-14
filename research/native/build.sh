#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
flow=$(cd "${1:-"$repo/.."}" && pwd)
build=${2:-"$flow/build"}
profile_flags=()
if [[ ${3:-baseline} == profile ]]; then profile_flags=(-DFLOW5_RESEARCH_PROFILE); fi
qt_flags=$(pkg-config --cflags --libs Qt6Core)
# pkg-config emits individual compiler arguments separated by spaces.
read -r -a qt <<< "$qt_flags"
command=("${CXX:-g++}" -std=c++20 -O2 -fPIC "${profile_flags[@]}" \
  -I"$flow/flow5-lib/api" -I"$flow/flow5-lib/kernels" -I"$flow/flow5-io-lib/api" -I/usr/include/opencascade \
  "$repo/native/sphere.cpp" "$repo/native/simulation.cpp" "$repo/native/mesh_identity.cpp" \
  "$repo/native/sphere_geometry.cpp" "$repo/native/wing_geometry.cpp" -o "$build/sphere-native" \
  -L"$build/flow5-lib" -L"$build/flow5-io-lib" \
  -Wl,-rpath-link,"$build/XFoil-lib" \
  -lflow5-io-lib -lflow5-lib -lTKernel -lgmsh "${qt[@]}")
"${command[@]}"
printf '%s\0' "${command[@]}" > "$build/sphere-native.command"
