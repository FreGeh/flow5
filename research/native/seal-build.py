"""Record source and library identities after a successful research build."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from flow5bench.source_seal import (
    compute_core_source_seal,
    compute_driver_sources,
)


def main():
    root, build = map(Path, sys.argv[1:3])
    mode, revision, pre_build_digest = sys.argv[3:6]
    names = ("XFoil-lib", "flow5-lib", "flow5-io-lib")
    current = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != current:
        raise SystemExit("Solver revision changed during build")
    seal = compute_core_source_seal(root)
    if seal["source_digest"] != pre_build_digest:
        raise SystemExit("Solver source changed during build")

    driver_sources = compute_driver_sources(root)
    libraries = {}
    for name in names:
        for lib in sorted((build / name).glob("*.so.1")):
            with lib.open("rb") as stream:
                libraries[lib.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if len(libraries) != 3:
        raise SystemExit("Expected flow5, flow5 IO, and XFoil libraries")
    with (build / "sphere-native").open("rb") as stream:
        driver_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    stamp = {
        "driver_sha256": driver_hash,
        "driver_sources": driver_sources,
        "solver_defines": next(
            line.partition("=")[2].strip()
            for line in (build / "flow5-lib/Makefile").read_text().splitlines()
            if line.startswith("DEFINES ")
        ),
        "schema_version": 2,
        "mode": mode,
        "revision": revision,
        "source_digest": seal["source_digest"],
        "source_file_count": seal["file_count"],
        "dirty_worktree": seal["dirty"],
        "libraries": libraries,
        "qmake": subprocess.check_output(
            ["qmake6", "-query", "QT_VERSION"], text=True
        ).strip(),
    }
    if ("-DFLOW5_RESEARCH_PROFILE" in stamp["solver_defines"].split()) != (
        mode == "profile"
    ):
        raise SystemExit("Profiling define disagrees with requested build mode")
    pending = build / "research-build.tmp"
    pending.write_text(json.dumps(stamp, indent=2) + "\n")
    pending.replace(build / "research-build.json")


if __name__ == "__main__":
    main()
