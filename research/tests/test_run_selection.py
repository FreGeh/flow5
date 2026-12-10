import json
from pathlib import Path

import pytest

from flow5bench.plots import load_runs


def write_run(root: Path, name: str, mode: str):
    directory = root / name
    results = directory / "results"
    results.mkdir(parents=True)
    manifest = {
        "status": "succeeded",
        "spec": {"panels": 80},
        "instrumentation": {"mode": mode},
        "host": {"platform": "test", "cpu": "test", "logical_cpus": 1},
        "environment": {},
        "family": "test-sphere",
        "wall_seconds": 1,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))
    (results / "metrics.json").write_text("{}")


def test_analysis_can_read_profiles_and_baselines(tmp_path):
    profiles = tmp_path / "runs"
    baseline = tmp_path / "runs-baseline"
    write_run(profiles, "trace-run", "trace")
    write_run(baseline, "clean-run", "off")

    with pytest.raises(ValueError, match="instrumentation off"):
        load_runs(profiles)
    assert load_runs(profiles, baseline)["instrument"].tolist() == ["off"]
    assert load_runs(profiles, baseline, include_instrumented=True)[
        "instrument"
    ].tolist() == ["off", "trace"]
