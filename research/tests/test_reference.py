import json
import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flow5bench.config import RunSpec, load_config
from flow5bench.profile import read_profile
from flow5bench.reference import backward_error
from flow5bench.runner import run_case


def test_backward_error_uses_row_major_system():
    matrix = np.array([[3.0, 1.0], [-4.0, 2.0]])
    solution = np.array([2.0, -1.0])
    rhs = np.array([5.0, -10.0])
    assert backward_error(matrix, rhs, solution) == 0
    assert backward_error(matrix.T, rhs, solution) > 0.1


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1",
    reason="requires the research profile build",
)
def test_kernel_reference_is_replayable_and_thread_independent(tmp_path: Path):
    cfg = replace(load_config(Path("bench.toml")), runs=tmp_path)
    samples = []
    for workers in (1, 2):
        run = run_case(
            cfg,
            RunSpec(80, "linear", threads=workers),
            instrument="trace",
            capture="kernel_reference",
            blas_threads=1,
        )
        records = read_profile(run / "raw/profile.jsonl", "trace")
        report = json.loads((run / "results/system_replay.json").read_text())
        data = json.loads((run / "results/kernel_pairs.json").read_text())
        samples.append(data["samples"])
        assert len(data["samples"]) == 800
        assert report["order"] == 240
        assert report["flow5_backward_error_inf"] < 1e-13
        assert report["independent_backward_error_inf"] < 1e-13
        assert report["sample_block_max_absolute_error"] == 0
        files = {
            r["name"]: run / "raw" / r["file"]
            for r in records
            if r["kind"] == "array" and "file" in r
        }
        matrix = np.loadtxt(files["matrix_before_lu"], delimiter=",")
        rhs = np.loadtxt(files["unit_rhs_x"], delimiter=",")
        solution = np.loadtxt(files["unit_solution_x"], delimiter=",")
        assert backward_error(matrix.T, rhs, solution) > 1e-4
        assert {"surface_velocity", "pressure_coefficients"} <= files.keys()
    assert samples[0] == samples[1]


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1",
    reason="requires the research profile build",
)
def test_larger_sphere_capture_samples_far_field_without_arrays(tmp_path: Path):
    cfg = replace(load_config(Path("bench.toml")), runs=tmp_path)
    run = run_case(
        cfg,
        RunSpec(1280, "linear", threads=2),
        instrument="trace",
        capture="kernel_pairs",
        blas_threads=1,
    )
    data = json.loads((run / "results/kernel_pairs.json").read_text())
    assert len(data["samples"]) == 800
    assert data["branch_counts"]["doublet_potential"]["far"] > 0
    assert data["branch_counts"]["source_potential"]["far"] > 0
    records = read_profile(run / "raw/profile.jsonl")
    assert not any(r["kind"] == "array" for r in records)


def test_batched_backend_rejects_uniform_and_thin():
    from flow5bench.config import AnalysisConfig, CaseSpec, MeshPolicy, WingGeometry

    with pytest.raises(ValueError, match="requires thick TriLinear panels"):
        RunSpec(80, "uniform", potential_backend="cpu-batched").to_case_spec()
    with pytest.raises(ValueError, match="requires thick TriLinear panels"):
        CaseSpec(
            WingGeometry(),
            MeshPolicy("structured", 128, "approximate"),
            AnalysisConfig("linear", potential_backend="cpu-batched", surface="thin"),
        )


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1",
    reason="requires the research profile build",
)
def test_batched_backend_matches_reference_system_and_pressure(tmp_path: Path):
    cfg = replace(load_config(Path("bench.toml")), runs=tmp_path)
    runs = [
        run_case(
            cfg,
            RunSpec(80, "linear", alpha=5, threads=2, potential_backend=backend),
            instrument="trace",
            capture="kernel_reference",
            blas_threads=1,
        )
        for backend in ("reference", "cpu-batched")
    ]

    def capture_array(run: Path, name: str):
        raw = run / "raw"
        records = read_profile(raw / "profile.jsonl")
        path = next(
            raw / r["file"]
            for r in records
            if r.get("name") == name and r["kind"] == "array"
        )
        return np.loadtxt(path, delimiter=",")

    ref, batched = runs
    for run, backend in zip(runs, ("reference", "cpu-batched"), strict=True):
        manifest = json.loads((run / "manifest.json").read_text())
        assert manifest["potential_backend"] == backend
    reference_matrix = capture_array(ref, "matrix_before_lu")
    alternate_matrix = capture_array(batched, "matrix_before_lu")
    rhs = capture_array(ref, "unit_rhs_x")
    np.testing.assert_array_equal(rhs, capture_array(batched, "unit_rhs_x"))
    assert (
        np.linalg.norm(alternate_matrix - reference_matrix)
        / np.linalg.norm(reference_matrix)
        < 1e-13
    )
    assert (
        backward_error(reference_matrix, rhs, capture_array(batched, "unit_solution_x"))
        < 1e-13
    )
    np.testing.assert_allclose(
        capture_array(batched, "pressure_coefficients"),
        capture_array(ref, "pressure_coefficients"),
        atol=5e-12,
        rtol=5e-12,
    )
    pd.testing.assert_frame_equal(
        pd.read_csv(batched / "results/sphere.csv"),
        pd.read_csv(ref / "results/sphere.csv"),
        check_exact=False,
        atol=1e-9,
        rtol=1e-9,
    )


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1",
    reason="requires the research profile build",
)
def test_selected_stages_keep_worker_parents_and_independent_counters(tmp_path: Path):
    cfg = replace(load_config(Path("bench.toml")), runs=tmp_path)
    run = run_case(
        cfg,
        RunSpec(80, "linear", threads=2),
        instrument="timing",
        profile_counters=True,
        profile_array_stats=False,
        profile_depth=5,
        profile_stages=("influence_matrix", "matrix_block"),
    )
    rows = read_profile(run / "raw/profile.jsonl", "timing")
    scopes = {row["id"]: row for row in rows if row["kind"] == "scope"}
    assert {row["stage_id"] for row in scopes.values()} == {
        "sphere_driver",
        "influence_matrix",
        "matrix_block",
    }
    workers = [row for row in scopes.values() if row["stage_id"] == "matrix_block"]
    assert len(workers) == 2
    assert all(
        scopes[row["parent"]]["stage_id"] == "influence_matrix" for row in workers
    )
    assert all(row["file"].endswith("p3analysis.cpp") for row in workers)
    assert any(row["kind"] == "counts" for row in rows)
    assert not any(row["kind"] == "array" for row in rows)
