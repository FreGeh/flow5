import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from flow5bench.cli import app
from flow5bench.config import RunSpec, load_config
from flow5bench.runner import run_case


@pytest.mark.skipif(
    os.environ.get("FLOW5_INTEGRATION") != "1", reason="requires the local flow5 build"
)
@pytest.mark.parametrize("method", ["linear", "uniform"])
def test_project_sphere(tmp_path: Path, method):
    settings = load_config(Path("bench.toml"))
    run = run_case(
        replace(settings, runs=tmp_path), RunSpec(80, method, threads=2), blas_threads=1
    )
    assert (run / "raw/benchmark.log").is_file()
    assert (run / "results/sphere.csv").is_file()
    manifest = json.loads((run / "manifest.json").read_text())
    assert manifest["numerical_settings"]["assembly_threads"] == 2
    assert manifest["numerical_settings"]["lu_thread_limit"] == 1
    assert manifest["numerical_settings"]["boundary_condition"] == "dirichlet"


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1", reason="requires both research builds"
)
def test_wing_cli_and_convergence(tmp_path: Path):
    # Resolve assets and build libraries relative to the original config directory.
    config = load_config(Path("bench-baseline.toml"))
    cfg = tmp_path / "wing.toml"
    cfg.write_text(
        f"[flow5]\nexecutable = {json.dumps(str(config.executable))}\n"
        f"sphere_driver = {json.dumps(str(config.sphere_driver))}\n"
        f"library_dirs = {json.dumps(list(map(str, config.library_dirs)))}\n"
        f"[paths]\nruns = {json.dumps(str(tmp_path / 'runs'))}\n[sphere.meshes]\n"
    )
    cli = CliRunner()
    result = cli.invoke(
        app,
        [
            "sweep",
            "wing",
            "--surface",
            "thin",
            "--config",
            str(cfg),
            "--method",
            "uniform",
            "--panels",
            "128",
            "--panels",
            "288",
            "--panels",
            "512",
            "--alpha",
            "0",
            "--alpha",
            "-5",
            "--alpha",
            "5",
        ],
    )
    assert result.exit_code == 0, (result.stderr, result.exception)
    coefficients = {}
    for line in result.stdout.splitlines():
        run = Path(line)
        manifest = json.loads((run / "manifest.json").read_text())
        assert manifest["schema_version"] == 2
        assert manifest["benchmark"] == "wing"
        assert manifest["numerical_settings"]["thin_surfaces"]
        assert (run / "results/panels.csv").is_file()
        assert not (run / "results/sphere.csv").exists()
        coefficients[manifest["actual_triangles"], manifest["spec"]["alpha"]] = (
            json.loads((run / "results/wing.json").read_text())
        )

    lift = []
    for panels in (128, 288, 512):
        zero, negative, positive = (coefficients[panels, alpha] for alpha in (0, -5, 5))
        assert abs(zero["cl"]) < 1e-4
        assert 0.3 < positive["cl"] < 0.5
        assert negative["cl"] == pytest.approx(-positive["cl"], abs=1e-4)
        assert positive["cdi"] > 0
        assert negative["cdi"] == pytest.approx(positive["cdi"], rel=1e-3)
        lift.append(positive["cl"])
    assert abs(lift[2] - lift[1]) < abs(lift[1] - lift[0])
    assert lift[2] == pytest.approx(lift[1], rel=0.02)


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1", reason="requires the profile driver"
)
def test_thick_wing_default_and_potential_backend(tmp_path: Path):
    import pandas as pd

    from flow5bench.experiment import (
        Benchmark,
        PanelMethod,
        SphereSource,
        resolve_case_spec,
        restore_case,
    )
    from flow5bench.profile import interaction_counts, read_profile

    cfg = replace(load_config(Path("bench.toml")), runs=tmp_path)
    runs = []
    for backend in ("reference", "cpu-batched"):
        spec = resolve_case_spec(
            cfg,
            benchmark=Benchmark.wing,
            count=288,
            source=SphereSource.auto,
            radius=1,
            center=(0, 0, 0),
            mesh_policy=None,
            method=PanelMethod.linear,
            speed=20,
            alpha=None,
            threads=2,
            potential_backend=backend,
            additional_alphas=(-5.0, 0.0),
        )
        run = run_case(cfg, spec, instrument="statistics", blas_threads=1)
        manifest = json.loads((run / "manifest.json").read_text())
        wing = json.loads((run / "results/wing.json").read_text())
        settings = manifest["numerical_settings"]
        assert restore_case(manifest) == spec
        assert manifest["spec"]["alpha"] == 5
        points = manifest["operating_points"]
        assert [point["alpha"] for point in points] == [5, -5, 0]
        assert points[1]["aerodynamics"]["cl"] < 0
        assert abs(points[2]["aerodynamics"]["cl"]) < 0.003
        assert settings["boundary_condition"] == "dirichlet"
        assert settings["precision"] == "double"
        assert settings["thin_surfaces"] is False
        assert manifest["pressure_panels"] == manifest["actual_triangles"]
        assert wing["aspect_ratio"] == pytest.approx(6)
        assert 0.3 < wing["cl"] < 0.5
        assert 0 < wing["cdi"] < 0.03
        rows = read_profile(run / "raw/profile.jsonl")
        assert sum(row.get("stage_id") == "lu_factorization" for row in rows) == 1
        assert sum(row.get("stage_id") == "operating_point" for row in rows) == 3
        counts = interaction_counts(rows)
        assert counts["potential_pairs"] == manifest["actual_triangles"] ** 2
        assert counts["velocity_pairs"] == 0
        assert any(row.get("stage_id") == "wake_block" for row in rows)
        primary = pd.read_csv(run / "results/panels.csv")
        assert (primary["component"] == "Wing tips").sum() == 12
        for point in points:
            assert len(pd.read_csv(run / point["results"] / "panels.csv")) == 268
        runs.append((wing, primary))
    assert runs[0][0] == pytest.approx(runs[1][0], rel=1e-10, abs=1e-12)
    pd.testing.assert_frame_equal(runs[0][1], runs[1][1], rtol=1e-10, atol=1e-12)


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1", reason="requires the profile driver"
)
def test_independent_kernel_selection(tmp_path: Path):
    config = load_config(Path("bench.toml"))
    cfg = tmp_path / "kernels.toml"
    cfg.write_text(
        f"[flow5]\nexecutable = {json.dumps(str(config.executable))}\n"
        f"sphere_driver = {json.dumps(str(config.sphere_driver))}\n"
        f"library_dirs = {json.dumps(list(map(str, config.library_dirs)))}\n"
        f"[paths]\nruns = {json.dumps(str(tmp_path / 'runs'))}\n"
        '[kernels]\ndoublet = "cpu-batched"\nsource = "cpu"\nquadrature = "cpu"\n'
    )
    common = [
        "run",
        "sphere",
        "--panels",
        "80",
        "--config",
        str(cfg),
        "--source",
        "generated",
        "--mesh-policy",
        "icosahedral",
        "--instrument",
        "timing",
    ]
    runner = CliRunner()
    result = runner.invoke(app, common)
    assert result.exit_code == 0, (result.stderr, result.exception)
    run = Path(result.stdout.strip())
    assert json.loads((run / "manifest.json").read_text())["kernels"] == {
        "doublet": "cpu-batched",
        "source": "cpu",
        "quadrature": "cpu",
    }
    reference = runner.invoke(app, [*common, "--kernel", "doublet=cpu"])
    assert reference.exit_code == 0, (reference.stderr, reference.exception)
    reference_run = Path(reference.stdout.strip())
    actual = json.loads((run / "manifest.json").read_text())
    expected = json.loads((reference_run / "manifest.json").read_text())
    for name in ("cl", "cdi"):
        assert actual["aerodynamics"][name] == pytest.approx(
            expected["aerodynamics"][name], abs=1e-12
        )
    modeled = runner.invoke(app, [*common, "--kernel", "quadrature=qant-model"])
    assert modeled.exit_code == 0, (modeled.stderr, modeled.exception)
    modeled_run = Path(modeled.stdout.strip())
    assert json.loads((modeled_run / "manifest.json").read_text())["kernels"] == {
        "doublet": "cpu-batched",
        "source": "cpu",
        "quadrature": "qant-model",
    }
    import pandas as pd

    cpu_cp = pd.read_csv(run / "results/sphere.csv")["cp"]
    model_cp = pd.read_csv(modeled_run / "results/sphere.csv")["cp"]
    max_difference = (cpu_cp - model_cp).abs().max()
    assert 0 < max_difference < 0.05

    unknown = runner.invoke(app, [*common, "--kernel", "source=qant"])
    assert unknown.exit_code == 1
    assert "Unsupported source kernel: qant" in unknown.stderr
