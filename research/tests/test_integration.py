import os
from dataclasses import replace
from pathlib import Path

import pytest

from flow5bench.config import RunSpec, load_config
from flow5bench.runner import run_case


@pytest.mark.skipif(
    os.environ.get("FLOW5_INTEGRATION") != "1", reason="requires the local flow5 build"
)
def test_project_sphere(tmp_path: Path):
    settings = load_config(Path("bench.toml"))
    run = run_case(replace(settings, runs=tmp_path), RunSpec(80, "linear"))
    assert (run / "raw/benchmark.log").is_file()
    assert (run / "results/sphere.csv").is_file()
