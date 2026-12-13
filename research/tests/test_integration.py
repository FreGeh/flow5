import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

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
