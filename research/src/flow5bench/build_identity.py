"""Reject mismatches between the configured solver and the running checkout."""

import json
import subprocess
from pathlib import Path

from .source_seal import (
    compute_core_source_seal,
    compute_driver_sources,
    sha256_file,
)

sha256 = sha256_file


def verify_build(
    driver: Path, directories: tuple[Path, ...], env: dict[str, str]
) -> dict:
    root = Path(__file__).resolve().parents[3]
    build = driver.parent
    stamp = build / "research-build.json"
    if not stamp.is_file():
        raise ValueError(
            f"No solver build stamp at {stamp}. Run native/build-solver.sh."
        )
    metadata = json.loads(stamp.read_text(encoding="utf-8"))
    if metadata.get("schema_version") != 3 or sha256(driver) != metadata.get(
        "driver_sha256"
    ):
        raise ValueError("Adapter differs from the sealed solver build")
    if compute_driver_sources(root) != metadata.get("driver_sources"):
        raise ValueError("Adapter source differs from the sealed build")
    seal = compute_core_source_seal(root)
    if seal["source_digest"] != metadata.get("source_digest"):
        raise ValueError(
            "Solver source differs from the sealed build. Rebuild before measuring."
        )
    linked = subprocess.check_output(["ldd", str(driver)], env=env, text=True)
    resolved: dict[str, str] = {}
    dependencies: dict[str, dict[str, str]] = {}
    for line in linked.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "=>":
            continue
        name = fields[0]
        if fields[2] == "not":
            raise ValueError(f"Unresolved driver dependency: {name}")
        path = Path(fields[2]).resolve()
        if name not in metadata["libraries"]:
            if name.lower().startswith(
                (
                    "libopenblas",
                    "libblas",
                    "liblapack",
                    "libmkl",
                    "libgmsh",
                    "libtk",
                    "libqant_native_computing_",
                )
            ):
                dependencies[name] = {"path": str(path), "sha256": sha256(path)}
            continue
        expected = {
            (folder / fields[0]).resolve()
            for folder in directories
            if folder.parent == build
        }
        if path not in expected or sha256(path) != metadata["libraries"][fields[0]]:
            raise ValueError(f"Unexpected linked solver library: {line.strip()}")
        resolved[fields[0]] = str(path)
    if resolved.keys() != metadata["libraries"].keys():
        raise ValueError("Could not verify all configured solver libraries")
    return {
        **metadata,
        "resolved_libraries": resolved,
        "numerical_dependencies": dependencies,
    }
