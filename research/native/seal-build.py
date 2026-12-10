"""Record source and library identities after a successful research build."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def main():
    root, build = map(Path, sys.argv[1:3])
    mode, revision = sys.argv[3:]
    names = ("XFoil-lib", "flow5-lib", "flow5-io-lib")
    current = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != current:
        raise SystemExit("Solver revision changed during build")
    dirty = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--", *names, "flow5.pro"],
        text=True,
    )
    if dirty:
        raise SystemExit("Solver source changed during build")
    driver_sources = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            root / "research/native/sphere.cpp",
            root / "research/native/build.sh",
        )
    }
    libraries = {}
    for name in names:
        for lib in sorted((build / name).glob("*.so.1")):
            with lib.open("rb") as stream:
                libraries[lib.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    trees = {}
    for name in (*names, "flow5.pro"):
        trees[name] = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", f"{revision}:{name}"], text=True
        ).strip()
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
        "schema_version": 1,
        "mode": mode,
        "revision": revision,
        "source_trees": trees,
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
