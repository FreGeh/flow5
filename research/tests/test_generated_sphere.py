import json
import os
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from flow5bench import cli
from flow5bench.config import (
    AnalysisConfig,
    CaseSpec,
    MeshPolicy,
    SphereGeometry,
    load_config,
)
from flow5bench.profile import read_profile
from flow5bench.runner import run_case
from flow5bench.terminal import format_runs, render_summary


def test_geometry_mesh_analysis_validation():
    with pytest.raises(ValueError, match="radius"):
        SphereGeometry(source="generated", radius=0.0)
    with pytest.raises(ValueError, match="center"):
        SphereGeometry(source="generated", center=(0.0, float("nan"), 0.0))
    with pytest.raises(ValueError, match="at least 20"):
        MeshPolicy(policy="gmsh", target_triangles=12, sizing_mode="approximate")
    with pytest.raises(ValueError, match="20 \\* 4\\^k"):
        MeshPolicy(policy="icosahedral", target_triangles=200, sizing_mode="exact")
    with pytest.raises(ValueError, match="sizing_mode"):
        MeshPolicy(policy="gmsh", target_triangles=200, sizing_mode="exact")
    with pytest.raises(ValueError, match="Fixture geometry"):
        CaseSpec(
            SphereGeometry(source="fixture"),
            MeshPolicy(policy="gmsh", target_triangles=200, sizing_mode="approximate"),
            AnalysisConfig(method="linear"),
        )


def test_cli_resolves_fixture_vs_generated_cases():
    settings = load_config(Path("bench.toml"))
    fixture_case = cli._resolve_case_spec(
        settings,
        count=80,
        source=cli.SphereSource.auto,
        radius=1.0,
        center=(0.0, 0.0, 0.0),
        mesh_policy=None,
        method=cli.PanelMethod.linear,
        speed=20.0,
        alpha=0.0,
        threads=1,
    )
    assert fixture_case.geometry.source == "fixture"
    assert fixture_case.mesh.policy == "fixture"
    assert fixture_case.mesh.sizing_mode == "exact"

    generated_case = cli._resolve_case_spec(
        settings,
        count=200,
        source=cli.SphereSource.auto,
        radius=1.5,
        center=(1.0, -0.5, 0.25),
        mesh_policy=None,
        method=cli.PanelMethod.uniform,
        speed=25.0,
        alpha=5.0,
        threads=2,
    )
    assert generated_case.geometry.source == "generated"
    assert generated_case.geometry.kind == "sphere"
    assert generated_case.geometry.radius == 1.5
    assert generated_case.geometry.center == (1.0, -0.5, 0.25)
    assert generated_case.mesh.policy == "gmsh"
    assert generated_case.mesh.sizing_mode == "approximate"
    assert generated_case.mesh.target_triangles == 200

    with pytest.raises(ValueError, match="requires --source generated"):
        cli._resolve_case_spec(
            settings,
            count=80,
            source=cli.SphereSource.fixture,
            radius=2.0,
            center=(0.0, 0.0, 0.0),
            mesh_policy=None,
            method=cli.PanelMethod.linear,
            speed=20.0,
            alpha=0.0,
            threads=1,
        )


def test_cli_rejects_conflicting_panel_and_target_options():
    runner = CliRunner()
    result = runner.invoke(
        cli.app,
        ["run", "sphere", "--panels", "80", "--target-triangles", "200"],
    )
    assert result.exit_code != 0
    assert "conflicting" in result.stderr


def test_terminal_renders_timing_distinction_and_generated_metadata(tmp_path: Path):
    run_dir = tmp_path / "20261213T120000Z-abc123def456"
    (run_dir / "results").mkdir(parents=True)
    manifest = {
        "status": "succeeded",
        "started_utc": "2026-12-13T12:00:00+00:00",
        "spec": {
            "panels": 200,
            "method": "linear",
            "speed": 20.0,
            "alpha": 0.0,
            "threads": 1,
        },
        "geometry": {
            "kind": "sphere",
            "source": "generated",
            "radius": 1.5,
            "center": [0.5, -0.2, 0.3],
        },
        "mesh_policy": {
            "policy": "gmsh",
            "target_triangles": 200,
            "sizing_mode": "approximate",
        },
        "requested_triangles": 200,
        "actual_triangles": 286,
        "mesh_hash": "889cedb0a0c163facaa11c4a443be8fa67244a09b262a2bc8f18544cbc160546",
        "quiet_solver": True,
        "solver_seconds": 0.412,
        "wall_seconds": 0.895,
        "instrumentation": {"mode": "off", "capture": None},
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (run_dir / "results/metrics.json").write_text(
        json.dumps(
            {
                "elements": 286,
                "matrix_size": 858,
                "influence_matrix_memory_mib": 5.62,
                "stages": [],
            }
        ),
        encoding="utf-8",
    )
    summary = render_summary(run_dir)
    assert "286 panels (requested 200)" in summary
    assert "Process wall time  895.000 ms" in summary
    assert "Solver wall time   412.000 ms" in summary
    assert "sphere (generated) · R=1.5" in summary
    assert "gmsh (approximate)" in summary
    assert "889cedb0a0c1" in summary
    assert "Clean solver timing" in summary

    table = format_runs([run_dir / "manifest.json"])
    assert "412.000 ms" in table
    assert "895.000 ms" in table
    assert "286" in table


@pytest.mark.skipif(
    os.environ.get("FLOW5_INTEGRATION") != "1", reason="requires the local flow5 build"
)
def test_generated_nonfixture_sphere_runs_and_validates(tmp_path: Path):
    settings = replace(load_config(Path("bench.toml")), runs=tmp_path)
    spec = CaseSpec(
        SphereGeometry(source="generated", radius=1.5, center=(0.5, -0.2, 0.3)),
        MeshPolicy(policy="gmsh", target_triangles=200, sizing_mode="approximate"),
        AnalysisConfig(method="linear", speed=20.0, alpha=5.0, threads=1),
    )
    run = run_case(settings, spec, instrument="off")
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["requested_triangles"] == 200
    assert manifest["actual_triangles"] not in {80, 320, 1280, 5120}
    assert manifest["quiet_solver"] is True
    assert 0 < manifest["solver_seconds"] < manifest["wall_seconds"]
    assert len(manifest["mesh_hash"]) == 64
    assert (run / "results/sphere.csv").is_file()
    log_text = (run / "raw/benchmark.log").read_text(encoding="utf-8")
    assert "Initializing task" not in log_text


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1", reason="requires both research builds"
)
def test_generated_sphere_cross_mode_mesh_identity_and_timing(tmp_path: Path):
    baseline = replace(load_config(Path("bench-baseline.toml")), runs=tmp_path)
    profile = replace(load_config(Path("bench.toml")), runs=tmp_path)
    spec = CaseSpec(
        SphereGeometry(source="generated", radius=1.25, center=(0.0, 0.0, 0.0)),
        MeshPolicy(policy="gmsh", target_triangles=160, sizing_mode="approximate"),
        AnalysisConfig(method="linear", speed=20.0, alpha=0.0, threads=1),
    )
    clean_run = run_case(baseline, spec, instrument="off")
    off_run = run_case(profile, spec, instrument="off")
    timing_run = run_case(profile, spec, instrument="timing")
    logged_run = run_case(profile, spec, quiet_solver=False)

    clean_manifest = json.loads(
        (clean_run / "manifest.json").read_text(encoding="utf-8")
    )
    off_manifest = json.loads((off_run / "manifest.json").read_text(encoding="utf-8"))
    timing_manifest = json.loads(
        (timing_run / "manifest.json").read_text(encoding="utf-8")
    )

    for manifest in (clean_manifest, off_manifest, timing_manifest):
        assert manifest["quiet_solver"] is True
        assert manifest["numerical_settings"] == clean_manifest["numerical_settings"]
        assert manifest["numerical_settings"]["assembly_threads"] == 1
        assert manifest["numerical_settings"]["lu_thread_limit"] == 1
        assert manifest["pressure_export_seconds"] > 0
        assert manifest["mesh_export_seconds"] > 0
        assert manifest["solver_build"]["numerical_dependencies"]

    assert "Initializing task" in (logged_run / "raw/benchmark.log").read_text()
    assert "Initializing task" not in (timing_run / "raw/benchmark.log").read_text()

    assert clean_manifest["mesh_hash"] == off_manifest["mesh_hash"]
    assert clean_manifest["mesh_hash"] == timing_manifest["mesh_hash"]
    assert clean_manifest["actual_triangles"] == timing_manifest["actual_triangles"]

    clean_cp = pd.read_csv(clean_run / "results/sphere.csv")
    timing_cp = pd.read_csv(timing_run / "results/sphere.csv")
    pd.testing.assert_frame_equal(clean_cp, timing_cp, rtol=1e-12, atol=1e-12)

    assert not (clean_run / "raw/profile.jsonl").exists()
    assert not (off_run / "raw/profile.jsonl").exists()
    assert 0 < clean_manifest["solver_seconds"] < clean_manifest["wall_seconds"]
    assert 0 < timing_manifest["solver_seconds"] < timing_manifest["wall_seconds"]
    rows = read_profile(timing_run / "raw/profile.jsonl", "timing")
    assert any(row.get("name") == "plane_task" for row in rows)
