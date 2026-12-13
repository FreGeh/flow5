#!/usr/bin/env bash
# Build the libraries in an isolated tree and seal their source and binary identities.
set -euo pipefail
research=$(cd "$(dirname "$0")/.." && pwd)
root=$(cd "$research/.." && pwd)
mode=${1:-profile}
case "$mode" in
  profile) default_build="$root/build-profile"; flags=(CONFIG+=research_profile) ;;
  baseline) default_build="$root/build-clean"; flags=() ;;
  *) printf 'Usage: %s [profile|baseline] [build-dir]\n' "$0" >&2; exit 2 ;;
esac
build=${2:-"$default_build"}
mkdir -p "$build"
build=$(cd "$build" && pwd)
# Lock the build directory itself. Concurrent invocations must not interleave.
exec 9<"$build"
flock -x 9
if [[ ! -f "$build/.research-build-mode" && -n $(ls -A "$build") ]]; then
    printf 'Choose an empty directory for a new research build.\n' >&2
    exit 2
fi
if [[ -f "$build/.research-build-mode" && $(cat "$build/.research-build-mode") != "$mode" ]]; then
    printf 'Choose a separate build directory for each mode.\n' >&2
    exit 2
fi
revision=$(git -C "$root" rev-parse HEAD)
pre_build_digest=$(PYTHONPATH="$research/src" python3 -m flow5bench.source_seal "$root")
pre_driver_sources=$(PYTHONPATH="$research/src" python3 -m flow5bench.source_seal "$root" driver)
rm -f "$build/research-build.json"
printf '%s\n' "$mode" > "$build/.research-build-mode"
(
  cd "$build"
  qmake6 "$root/flow5.pro" "${flags[@]}"
  for project in XFoil-lib flow5-lib flow5-io-lib; do
      # A content seal must describe every object, even after edits with old mtimes.
      make "sub-$project-qmake_all"
      make "sub-$project-clean"
      make -j "${FLOW5_BUILD_JOBS:-4}" "sub-$project-make_first"
  done
)
bash "$research/native/build.sh" "$root" "$build" "$mode"
PYTHONPATH="$research/src" python3 "$research/native/seal-build.py" "$root" "$build" "$mode" "$revision" "$pre_build_digest" "$pre_driver_sources"
