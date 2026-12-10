"""Reject mismatches between the configured solver and the running checkout."""

import hashlib
import json
import subprocess
from pathlib import Path


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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
    if metadata["schema_version"] != 1 or sha256(driver) != metadata["driver_sha256"]:
        raise ValueError("Adapter differs from the sealed solver build")
    if any(
        sha256(root / path) != digest
        for path, digest in metadata.get("driver_sources", {}).items()
    ):
        raise ValueError("Adapter source differs from the sealed build")
    names = list(metadata["source_trees"])
    status = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--", *names], text=True
    )
    trees = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", *(f"HEAD:{name}" for name in names)],
        text=True,
    ).splitlines()
    if status or dict(zip(names, trees, strict=True)) != metadata["source_trees"]:
        raise ValueError(
            "Solver source differs from the sealed build. Rebuild before measuring."
        )
    linked = subprocess.check_output(["ldd", str(driver)], env=env, text=True)
    resolved: dict[str, str] = {}
    for line in linked.splitlines():
        fields = line.split()
        if (
            len(fields) < 3
            or fields[0] not in metadata["libraries"]
            or fields[1] != "=>"
        ):
            continue
        path = Path(fields[2]).resolve()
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
    return {**metadata, "resolved_libraries": resolved}
