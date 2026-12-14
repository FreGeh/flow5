import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flow5bench.config import RunSpec, load_config
from flow5bench.profile import call_table, interaction_counts, read_profile
from flow5bench.runner import run_case


def test_rejects_child_outside_parent(tmp_path: Path):
    records = [
        {"schema_version": 1, "mode": "timing"},
        {
            "kind": "scope",
            "id": 2,
            "parent": 0,
            "start_ns": 10,
            "elapsed_ns": 3,
            "self_lane_ns": 3,
        },
        {
            "kind": "scope",
            "id": 3,
            "parent": 2,
            "start_ns": 15,
            "elapsed_ns": 1,
            "self_lane_ns": 1,
        },
    ]
    path = tmp_path / "profile.jsonl"
    path.write_text("\n".join(map(json.dumps, records)))
    with pytest.raises(ValueError, match="outside parent"):
        read_profile(path)


@pytest.mark.skipif(
    os.environ.get("FLOW5_PROFILE_TEST") != "1", reason="requires both research builds"
)
def test_sphere_modes(tmp_path: Path):
    from dataclasses import replace

    config = replace(load_config(Path("bench.toml")), runs=tmp_path)
    baseline = replace(load_config(Path("bench-baseline.toml")), runs=tmp_path)
    spec = RunSpec(80, "linear")
    clean = run_case(baseline, spec)
    assert not (clean / "raw/profile.jsonl").exists()
    assert not (clean / "raw/live-stages.txt").exists()
    pressure = (clean / "results/sphere.csv").read_bytes()
    off = run_case(config, spec)
    assert not (off / "raw/profile.jsonl").exists()
    assert (off / "results/sphere.csv").read_bytes() == pressure

    for mode in ("timing", "statistics", "trace"):
        capture = "matrix_before_lu" if mode == "trace" else None
        live_paths = []
        run = run_case(
            config,
            spec,
            instrument=mode,
            capture=capture,
            live_events=live_paths.append if mode == "timing" else None,
        )
        assert (run / "results/sphere.csv").read_bytes() == pressure
        rows = read_profile(run / "raw/profile.jsonl", mode)
        calls = call_table(rows)
        task = calls.query("name == 'plane_task'").iloc[0]
        driver = calls.query("name == 'sphere_driver'").iloc[0]
        assert task["parent"] == driver["id"]
        assert {
            "load_project",
            "prepare_plane",
            "rhs_block",
            "matrix_block",
            "reconstruct_node_velocities",
            "export_pressure",
            "export_mesh",
        } <= set(calls["name"])
        counts = interaction_counts(rows)
        if mode == "timing":
            assert not counts
            assert live_paths == [run / "raw/live-stages.txt"]
            events = [line.split() for line in live_paths[0].read_text().splitlines()]
            matrix = calls.query("name == 'influence_matrix'").iloc[0]
            assert [int(ns) for id_, ns, _ in events if int(id_) == matrix["id"]] == [
                -1,
                matrix["elapsed_ns"],
            ]
            assert not any(name == "matrix_block" for _, _, name in events)
        else:
            assert counts["potential_pairs"] == 80**2
            assert counts["self_basis"] == 80 * 7
        if mode == "trace":
            matrix = next(row for row in rows if row.get("name") == capture)
            scopes = {row["name"]: row for row in rows if row["kind"] == "scope"}
            observation = scopes["matrix_observation"]
            lu = scopes["lu_factorization"]
            assert matrix["parent"] == observation["id"]
            assert observation["parent"] == lu["parent"]
            assert observation["start_ns"] + observation["elapsed_ns"] <= lu["start_ns"]
            values = np.loadtxt(run / "raw" / matrix["file"], delimiter=",")
            assert values.shape == (240, 240)
            np.testing.assert_allclose(values.mean(), matrix["mean"], rtol=1e-12)

    parallel_spec = RunSpec(320, "linear", threads=2)
    clean_parallel = run_case(baseline, parallel_spec)
    parallel = run_case(config, parallel_spec, instrument="statistics")
    pd.testing.assert_frame_equal(
        pd.read_csv(clean_parallel / "results/sphere.csv"),
        pd.read_csv(parallel / "results/sphere.csv"),
        rtol=1e-12,
        atol=1e-12,
    )
    rows = read_profile(parallel / "raw/profile.jsonl", "statistics")
    assert interaction_counts(rows)["potential_pairs"] == 320**2
    assert call_table(rows).query("name == 'matrix_block'")["lane"].nunique() == 2
