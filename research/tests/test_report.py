import hashlib
import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from flow5bench.profile import read_profile
from flow5bench.report import _interval_union, write_report
from flow5bench.stage_docs import CONFIG, documentation, read_doxygen
from flow5bench.trace import trace_events


def _scope(event_id, parent, lane, start, width, name):
    return {
        "kind": "scope",
        "id": event_id,
        "parent": parent,
        "lane": lane,
        "name": name,
        "stage_id": name,
        "start_ns": start,
        "elapsed_ns": width,
        "self_lane_ns": width,
        "file": "flow5-lib/analysis3d/planetask.cpp",
        "line": 7,
    }


def test_worker_trace_retains_parallel_tracks_and_duration_union():
    rows = [
        _scope(1, 0, 1, 0, 20_000, "influence_matrix"),
        _scope(2, 1, 2, 4_000, 10_000, "matrix_block"),
        _scope(3, 1, 3, 6_000, 10_000, "matrix_block"),
    ]
    assert _interval_union(rows[1:]) == 12_000
    events = trace_events(rows, "sphere")
    slices = [event for event in events if event["ph"] == "X"]
    assert {event["tid"] for event in slices} == {1, 2, 3}
    assert [event["dur"] for event in slices] == [20, 10, 10]
    assert [event["args"]["parent_event_id"] for event in slices] == [0, 1, 1]
    assert {
        (event["id"], event["ph"]) for event in events if event["ph"] in {"s", "f"}
    } == {
        (2, "s"),
        (2, "f"),
        (3, "s"),
        (3, "f"),
    }


def test_rejects_profile_without_completion_marker(tmp_path):
    path = tmp_path / "profile.jsonl"
    header = {"schema_version": 2, "mode": "timing"}
    row = _scope(1, 0, 1, 0, 20_000, "sphere_driver")
    path.write_text("\n".join(map(json.dumps, (header, row))))
    with pytest.raises(ValueError, match="Incomplete"):
        read_profile(path)
    path.write_text("\n".join(map(json.dumps, (header, row, {"kind": "complete"}))))
    assert read_profile(path) == [row]


def _snapshot(run: Path, source: str) -> dict:
    inputs = run / "inputs"
    inputs.mkdir(exist_ok=True)
    file = inputs / "build-sources.tar.gz"
    data = source.encode()
    with tarfile.open(file, "w:gz") as archive:
        member = tarfile.TarInfo("flow5-lib/analysis3d/planetask.cpp")
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))
    return {
        "solver_build": {
            "source_snapshot_sha256": hashlib.sha256(file.read_bytes()).hexdigest()
        }
    }


@pytest.mark.skipif(
    shutil.which("doxygen") is None, reason="optional Doxygen executable"
)
def test_real_doxygen_formulas_update_and_unverified_sources_are_rejected(tmp_path):
    path = tmp_path / "raw"
    path.mkdir()
    row = _scope(1, 0, 1, 0, 20_000, "sphere_driver")
    (path / "profile.jsonl").write_text(
        "\n".join(map(json.dumps, ({"schema_version": 1, "mode": "timing"}, row)))
    )
    for equation in ("A = 1", "A = 2"):
        source = f"/** @brief Small verified formula.\n * @stage{{sphere_driver}}\n * \\f[ {equation} \\f]\n */\nvoid function() {{}}\n"
        manifest = _snapshot(tmp_path, source)
        (tmp_path / "manifest.json").write_text(json.dumps(manifest))
        docs = documentation(tmp_path, manifest)
        assert equation in docs.stages["sphere_driver"][0].formulas[0]
        report = write_report(tmp_path, tmp_path / "report.html").read_text()
        assert 'src="data:image/svg+xml;base64,' in report
        assert f'alt="{equation}"' in report
        assert "Verified source snapshot" in report
        assert "Small verified formula." in report

    manifest["solver_build"]["source_snapshot_sha256"] = "0" * 64
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    report = write_report(tmp_path, tmp_path / "report.html").read_text()
    assert "differs from its recorded hash" in report
    assert "Small verified formula." not in report


@pytest.mark.skipif(
    shutil.which("doxygen") is None, reason="optional Doxygen executable"
)
def test_upstream_carley_formula_extraction(tmp_path):
    source = CONFIG.parent.parent
    config = tmp_path / "Doxyfile"
    config.write_text(
        CONFIG.read_text().replace(
            "OUTPUT_DIRECTORY = .", f'OUTPUT_DIRECTORY = "{tmp_path}"'
        )
    )
    subprocess.run(
        ["doxygen", str(config)], cwd=source, capture_output=True, check=True
    )
    docs = read_doxygen(tmp_path / "xml")
    carley = next(
        doc for doc in docs["matrix_block"] if "computeMCIntegrals" in doc.title
    )
    assert len(carley.formulas) >= 10
    assert "G3[0]" in "".join(carley.formulas)


def test_report_from_a_clean_run_keeps_phase_measurements_explicit(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "benchmark": "sphere",
                "status": "succeeded",
                "wall_seconds": 0.25,
                "solver_seconds": 0.1,
            }
        )
    )
    report = write_report(tmp_path, tmp_path / "report.html").read_text()
    assert "250.000 ms" in report
    assert "100.000 ms" in report
    assert "Unmeasured" in report
    assert "no structured trace" in report
    assert not (tmp_path / "report.perfetto.json").exists()
