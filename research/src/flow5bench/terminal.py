"""Compact reports from persisted runs, independent of plotting and Jupyter."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from .profile import interaction_counts, read_profile

DRIVER_STAGES = {
    "load_project": "Load sphere project",
    "prepare_plane": "Prepare plane geometry",
    "configure_analysis": "Configure analysis",
    "export_pressure": "Export pressure results",
    "export_mesh": "Export STL mesh",
}

PROFILE_STAGES = {
    "initialize_task": "Task initialization",
    "connect_tri_mesh": "  Mesh connectivity",
    "make_wake_panels": "Wake setup",
    "unit_rhs": "Unit right-hand sides",
    "influence_matrix": "Influence matrix assembly",
    "wake_contribution": "Wake contribution",
    "matrix_observation": "Matrix observation",
    "lu_factorization": "LU factorization",
    "back_substitution": "Back substitution",
    "unit_panel_velocities": "Unit panel velocities",
    "operating_point": "Operating-point evaluation",
}

NATIVE_STAGES = {
    "connect_panels": "Mesh connectivity",
    "rhs": "Unit right-hand sides",
    "matrix": "Influence matrix assembly",
    "wake": "Wake contribution",
    "lu": "LU factorization",
    "back_substitution": "Back substitution",
    "unit_panel_velocities": "Unit panel velocities",
}


def run_manifests(roots: list[Path], run_id: str | None = None) -> list[Path]:
    if run_id is not None and (
        Path(run_id).name != run_id or run_id in {"", ".", ".."}
    ):
        raise ValueError("Expected a run directory name")
    paths = {path for root in roots for path in root.glob("*/manifest.json")}
    if run_id is not None:
        paths = {path for path in paths if path.parent.name == run_id}
    return sorted(
        paths,
        key=lambda path: (read_json(path).get("started_utc", ""), path.parent.name),
        reverse=True,
    )


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def duration(seconds: float | None) -> str:
    return "unreported" if seconds is None else f"{seconds * 1000:,.3f} ms"


def format_runs(paths: list[Path]) -> str:
    lines = [
        f"{'Run ID':38} {'Status':10} {'Panels':>6} {'Method':8} {'Mode':10} {'Process wall':>15}"
    ]
    for path in paths:
        data = read_json(path)
        spec = data["spec"]
        mode = data.get("instrumentation", {}).get("mode", "off")
        lines.append(
            f"{path.parent.name:38} {data['status']:10} {spec['panels']:>6} "
            f"{spec['method']:8} {mode:10} {duration(data.get('wall_seconds')):>15}"
        )
    return "\n".join(lines)


def _profile_timing(rows: list[dict]) -> list[str]:
    scopes = sorted(
        (row for row in rows if row["kind"] == "scope"), key=lambda row: row["id"]
    )
    stages: defaultdict[str, list[int]] = defaultdict(list)
    for row in scopes:
        stages[row["name"]].append(row["elapsed_ns"])
    task_seconds = sum(stages["plane_task"]) / 1e9 if "plane_task" in stages else None
    lines = ["", "Structured elapsed times"]

    def show_stages(labels: dict[str, str]) -> None:
        for name, times in stages.items():
            if name in labels:
                repeat = f" ({len(times)} calls)" if len(times) > 1 else ""
                lines.append(
                    f"  {labels[name]:29} {duration(sum(times) / 1e9):>14}{repeat}"
                )

    if driver := stages.get("sphere_driver"):
        lines.append(f"Native driver wall time  {duration(sum(driver) / 1e9)}")
        show_stages(DRIVER_STAGES)
    lines.append(f"Solver task wall time    {duration(task_seconds)}")
    show_stages(PROFILE_STAGES)
    for key, label in (
        ("rhs_block", "RHS"),
        ("matrix_block", "Matrix"),
        ("wake_block", "Wake"),
    ):
        if workers := stages.get(key):
            lines.append(
                f"  {label + ' worker blocks':29} {len(workers)}"
                f" · slowest {duration(max(workers) / 1e9)}"
            )
    lines.append(
        "Stage timings are inclusive. Worker elapsed time is already inside its parent stage."
    )
    return lines


def render_summary(directory: Path) -> str:
    data = read_json(directory / "manifest.json")
    spec = data["spec"]
    mode = data.get("instrumentation", {}).get("mode", "off")
    lines = [
        f"{directory.name}  ·  {data['status']}",
        (
            f"{spec['panels']:,} panels · {spec['method']} · {spec['speed']:g} m/s · "
            f"alpha {spec['alpha']:g}° · {spec['threads']} flow5 thread(s) · {mode}"
        ),
        f"Process wall time  {duration(data.get('wall_seconds'))}",
    ]
    if data["status"] != "succeeded":
        if data.get("error"):
            lines.append(data["error"])
        return "\n".join(lines)

    metrics = read_json(directory / "results/metrics.json")
    matrix_order = metrics.get("matrix_size")
    memory = metrics.get("influence_matrix_memory_mib")
    order_label = (
        f"{matrix_order:,} × {matrix_order:,}"
        if matrix_order is not None
        else "unreported"
    )
    memory_label = f"{memory:,.2f} MiB" if memory is not None else "unreported"
    lines.append(
        f"Influence matrix  {order_label} · reported allocation {memory_label}"
    )
    comparison = directory / "results/sphere.csv"
    if comparison.is_file():
        pressure = pd.read_csv(comparison, usecols=["area", "error"])
        rms = np.sqrt(np.average(pressure["error"] ** 2, weights=pressure["area"]))
        peak = pressure["error"].abs().max()
        lines.append(
            f"Sphere Cp error  area-weighted RMS {rms:.5g} · max absolute {peak:.5g}"
        )
    elif reason := data.get("comparison_unavailable"):
        lines.append(f"Sphere Cp comparison unavailable · {reason}")

    profile = directory / "raw/profile.jsonl"
    if profile.is_file():
        rows = read_profile(profile, mode)
        lines.extend(_profile_timing(rows))
        counts = interaction_counts(rows)
        if counts:
            lines.append(
                f"Measured panel pairs  potential {counts.get('potential_pairs', 0):,}"
                f" · velocity {counts.get('velocity_pairs', 0):,}"
                f" · reflected {counts.get('reflected_pairs', 0):,}"
            )
    else:
        lines.extend(["", "Native flow5 timings"])
        for stage in metrics.get("stages", []):
            label = NATIVE_STAGES.get(stage["name"], stage["name"])
            value = (
                "0 ms (reported)"
                if stage["seconds"] == 0
                else duration(stage["seconds"])
            )
            lines.append(f"  {label:29} {value:>14}")
    return "\n".join(lines)
