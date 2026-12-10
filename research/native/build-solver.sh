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
if [[ ! -f "$build/.research-build-mode" && -n $(ls -A "$build") ]]; then
    printf 'Choose an empty directory for a new research build.\n' >&2
    exit 2
fi
if [[ -f "$build/.research-build-mode" && $(cat "$build/.research-build-mode") != "$mode" ]]; then
    printf 'Choose a separate build directory for each mode.\n' >&2
    exit 2
fi
if [[ -n $(git -C "$root" status --porcelain -- flow5-lib flow5-io-lib XFoil-lib flow5.pro) ]]; then
    printf 'Commit solver source changes before creating a reproducible build.\n' >&2
    exit 2
fi
revision=$(git -C "$root" rev-parse HEAD)
rm -f "$build/research-build.json"
printf '%s\n' "$mode" > "$build/.research-build-mode"
(
  cd "$build"
  qmake6 "$root/flow5.pro" "${flags[@]}"
  for project in XFoil-lib flow5-lib flow5-io-lib; do
      make -j "${FLOW5_BUILD_JOBS:-4}" "sub-$project-make_first"
  done
)
bash "$research/native/build.sh" "$root" "$build" "$mode"
python3 "$research/native/seal-build.py" "$root" "$build" "$mode" "$revision"
