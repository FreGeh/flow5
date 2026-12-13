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
