import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from flow5bench.experiment import (
    DEFAULT_BASELINE_CONFIG,
    DEFAULT_PROFILE_CONFIG,
    resolve_config_path,
)
from flow5bench.runner import _wait_for_solver
from flow5bench.source_seal import compute_core_source_seal, compute_driver_sources
from flow5bench.terminal import format_runs, render_summary


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True)


def test_source_seal_tracks_dirty_edits_new_files_and_deletions(tmp_path: Path):
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test User")
    for folder in ("XFoil-lib", "flow5-lib", "flow5-io-lib"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "file.cpp").write_text("int x = 1;\n", encoding="utf-8")
    (tmp_path / "flow5.pro").write_text("TEMPLATE = subdirs\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "init")

    clean = compute_core_source_seal(tmp_path)
    assert clean["dirty"] is False
    assert clean["file_count"] == 4

    # Dirty modification to a tracked core file changes digest.
    (tmp_path / "flow5-lib/file.cpp").write_text("int x = 2;\n", encoding="utf-8")
    edited = compute_core_source_seal(tmp_path)
    assert edited["dirty"] is True
    assert edited["source_digest"] != clean["source_digest"]

    # Adding a new untracked core file changes digest.
    (tmp_path / "flow5-lib/new_helper.cpp").write_text("int y = 3;\n", encoding="utf-8")
    added = compute_core_source_seal(tmp_path)
    assert added["dirty"] is True
    assert added["file_count"] == 5
    assert added["source_digest"] != edited["source_digest"]

    # Deleting a tracked core file changes digest.
    (tmp_path / "XFoil-lib/file.cpp").unlink()
    deleted = compute_core_source_seal(tmp_path)
    assert deleted["dirty"] is True
    assert deleted["source_digest"] != added["source_digest"]


def test_driver_seal_includes_new_native_headers(tmp_path: Path):
    _git(tmp_path, "init")
    native = tmp_path / "research/native"
    native.mkdir(parents=True)
    (native / "sphere.cpp").write_text("int main() {}\n")
    before = compute_driver_sources(tmp_path)
    header = native / "other.h"
    header.write_text("#pragma once\n")
    after = compute_driver_sources(tmp_path)
    assert set(after) - set(before) == {"research/native/other.h"}
    header.unlink()
    assert compute_driver_sources(tmp_path) == before


def test_resolve_config_path_explicit_baseline_vs_profile():
    assert resolve_config_path(None) == DEFAULT_PROFILE_CONFIG
    assert resolve_config_path(None, baseline=True) == DEFAULT_BASELINE_CONFIG
    assert (
        resolve_config_path(DEFAULT_PROFILE_CONFIG, baseline=True)
        == DEFAULT_BASELINE_CONFIG
    )
    with pytest.raises(ValueError, match="not both"):
        resolve_config_path(Path("custom.toml"), baseline=True)


def test_terminal_displays_baseline_vs_profile_build_mode(tmp_path: Path):
    runs = []
    for name, mode in (("run-clean", "baseline"), ("run-prof", "profile")):
        run_dir = tmp_path / name
        (run_dir / "results").mkdir(parents=True)
        manifest = {
            "status": "succeeded",
            "spec": {
                "panels": 80,
                "method": "linear",
                "speed": 20.0,
                "alpha": 0.0,
                "threads": 1,
            },
            "solver_build": {"mode": mode},
            "instrumentation": {"mode": "off"},
            "wall_seconds": 0.5,
            "solver_seconds": 0.2,
        }
        (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (run_dir / "results/metrics.json").write_text(
            json.dumps({"matrix_size": 240, "influence_matrix_memory_mib": 0.44}),
            encoding="utf-8",
        )
        runs.append(run_dir)

    clean_summary = render_summary(runs[0])
    profile_summary = render_summary(runs[1])
    assert "clean baseline" in clean_summary
    assert "profiling-enabled" in profile_summary

    table = format_runs([run / "manifest.json" for run in runs])
    assert "clean-baseline" in table
    assert "profile-build" in table


def test_solver_wait_enforces_timeout(tmp_path: Path):
    with (
        (tmp_path / "stdout.txt").open("wb") as stdout,
        (tmp_path / "stderr.txt").open("wb") as stderr,
        pytest.raises(subprocess.TimeoutExpired),
    ):
        _wait_for_solver(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            directory=tmp_path,
            env=os.environ.copy(),
            stdout=stdout,
            stderr=stderr,
            timeout=0.1,
        )
