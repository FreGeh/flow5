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


@pytest.fixture
def saved_runs(tmp_path, monkeypatch):
    from flow5bench import cli

    roots = [tmp_path / "profile", tmp_path / "baseline"]
    monkeypatch.setattr(cli, "_result_roots", lambda config: roots)
    directories = {}
    for minute, name, status, root in (
        (1, "profiled", "succeeded", roots[0]),
        (2, "clean", "succeeded", roots[1]),
        (3, "failed", "failed", roots[0]),
    ):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "status": status,
                    "started_utc": f"2026-01-01T00:0{minute}:00Z",
                    "solver_seconds": 1.0,
                    "wall_seconds": 2.0,
                }
            )
        )
        directories[name] = folder
    return directories


@pytest.mark.parametrize(
    ("arguments", "reference", "candidate"),
    [
        ([], "profiled", "clean"),
        (["clean"], "clean", "profiled"),
    ],
)
def test_compare_defaults_to_distinct_successful_runs(
    saved_runs, arguments, reference, candidate
):
    from typer.testing import CliRunner

    from flow5bench import cli

    result = CliRunner().invoke(cli.app, ["compare", "--json", *arguments])
    assert result.exit_code == 0, result.output
    comparison = json.loads(result.stdout)
    assert comparison["reference"]["path"] == str(saved_runs[reference])
    assert comparison["candidate"]["path"] == str(saved_runs[candidate])


def test_trace_default_uses_latest_run_with_profile(saved_runs, monkeypatch):
    from typer.testing import CliRunner

    from flow5bench import cli, trace

    profiled = saved_runs["profiled"]
    (profiled / "raw").mkdir()
    (profiled / "raw/profile.jsonl").touch()

    def export(folder, destination):
        assert folder == profiled
        return destination

    monkeypatch.setattr(trace, "export_trace", export)
    result = CliRunner().invoke(cli.app, ["trace"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == str(profiled / "trace.perfetto.json")


def test_profile_timing_groups_legacy_scopes_under_their_parent():
    from flow5bench.terminal import _profile_timing

    scopes = [
        (1, 0, "plane_task", 0, 10_000_000),
        (2, 1, "influence_matrix", 0, 8_000_000),
        (3, 2, "matrix_block", 0, 6_000_000),
        (4, 2, "matrix_block", 2_000_000, 5_000_000),
        (5, 1, "previously_unlisted", 8_000_000, 100_000),
    ]
    rows = [
        {
            "kind": "scope",
            "id": id_,
            "parent": parent,
            "name": name,
            "start_ns": start,
            "elapsed_ns": elapsed,
        }
        for id_, parent, name, start, elapsed in reversed(scopes)
    ]
    assert [line.split(" · ", 1)[0] for line in _profile_timing(rows, 0.02)[2:6]] == [
        "  Solver task  10.000 ms wall (50.0%)",
        "    Influence matrix assembly  8.000 ms wall (80.0%)",
        "      Matrix worker block  7.000 ms wall (87.5%)",
        "    Previously unlisted  0.100 ms wall (1.0%)",
    ]
