import json

from typer.testing import CliRunner

from flow5bench import cli
from flow5bench.terminal import render_summary


def test_native_summary_distinguishes_reported_zero_from_missing(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "status": "succeeded",
                "spec": {
                    "panels": 80,
                    "method": "linear",
                    "speed": 20,
                    "alpha": 0,
                    "threads": 1,
                },
                "wall_seconds": 0.5,
            }
        )
    )
    (tmp_path / "results").mkdir()
    (tmp_path / "results/metrics.json").write_text(
        json.dumps(
            {
                "matrix_size": 240,
                "influence_matrix_memory_mib": 0.44,
                "stages": [
                    {"name": "connect_panels", "seconds": 0},
                    {"name": "unit_panel_velocities", "seconds": None},
                ],
            }
        )
    )
    report = render_summary(tmp_path)
    assert "240 × 240" in report
    assert "0 ms (reported)" in report
    assert "unreported" in report
    assert "500.000 ms" in report


def test_inspect_accepts_a_run_id_and_defaults_to_actual_latest(tmp_path, monkeypatch):
    for run_id, started in (
        ("same-second-fff", "2026-12-10T16:30:00.100Z"),
        ("same-second-aaa", "2026-12-10T16:30:00.200Z"),
    ):
        directory = tmp_path / run_id
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps(
                {
                    "status": "failed",
                    "started_utc": started,
                    "spec": {
                        "panels": 80,
                        "method": "linear",
                        "speed": 20,
                        "alpha": 0,
                        "threads": 1,
                    },
                }
            )
        )
    monkeypatch.setattr(cli, "_result_roots", lambda _config: [tmp_path])
    runner = CliRunner()
    saved = runner.invoke(cli.app, ["inspect", "same-second-fff"])
    assert saved.exit_code == 0
    assert "same-second-fff" in saved.stdout
    latest = runner.invoke(cli.app, ["inspect"])
    assert latest.exit_code == 0
    assert "same-second-aaa" in latest.stdout
