"""Cryptographic source sealing for clean and dirty core solver trees."""

import hashlib
import subprocess
import sys
import tarfile
from pathlib import Path

CORE_SOURCE_PATHS = ("XFoil-lib", "flow5-lib", "flow5-io-lib", "flow5.pro")

DRIVER_SOURCE_PATHS = ("research/native", "research/src/flow5bench/source_seal.py")


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def compute_driver_sources(root: Path) -> dict[str, str]:
    return {
        rel: sha256_file(root / rel)
        for rel in source_paths(root, DRIVER_SOURCE_PATHS)
        if (root / rel).is_file()
    }


def source_paths(root: Path, scopes: tuple[str, ...]) -> list[str]:
    raw = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            *scopes,
        ]
    )
    return sorted({entry.decode("utf-8") for entry in raw.split(b"\0") if entry})


def compute_core_source_seal(root: Path) -> dict[str, object]:
    """Compute a deterministic SHA-256 digest over all tracked and untracked core sources."""
    rel_paths = source_paths(root, CORE_SOURCE_PATHS)
    hasher = hashlib.sha256()
    for rel in rel_paths:
        target = root / rel
        if target.is_file():
            state = sha256_file(target)
        elif not target.exists():
            state = "DELETED"
        else:
            raise ValueError(f"Unsupported non-file entry in core sources: {rel}")
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(state.encode("ascii"))
        hasher.update(b"\n")

    dirty_output = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--", *CORE_SOURCE_PATHS],
        text=True,
    )
    return {
        "source_digest": hasher.hexdigest(),
        "file_count": len(rel_paths),
        "dirty": bool(dirty_output.strip()),
    }


def snapshot_dirty_sources(root: Path, output: Path) -> str | None:
    scopes = CORE_SOURCE_PATHS + DRIVER_SOURCE_PATHS
    dirty = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            *scopes,
        ]
    )
    if not dirty:
        output.unlink(missing_ok=True)
        return None
    with tarfile.open(output, "w:gz", dereference=True) as archive:
        for rel in source_paths(root, scopes):
            if (root / rel).is_file():
                archive.add(root / rel, arcname=rel, recursive=False)
    return sha256_file(output)


if __name__ == "__main__":
    root_dir = Path(sys.argv[1])
    seal = compute_core_source_seal(root_dir)
    if sys.argv[2:] == ["driver"]:
        print(compute_driver_sources(root_dir))
    else:
        print(seal["source_digest"])
