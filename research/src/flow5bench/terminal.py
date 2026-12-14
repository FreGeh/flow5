"""Compact reports from persisted runs, independent of plotting and Jupyter."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from .profile import interaction_counts, read_profile

DRIVER_STAGES = {
    "load_project": "Load project",
    "generate_geometry": "Generate geometry",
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


def _build_label(data: dict) -> str:
    build_mode = data.get("solver_build", {}).get("mode")
    if build_mode == "baseline":
        return "clean-baseline"
    if build_mode == "profile":
        return "profile-build"
    return "unsealed"


def format_runs(paths: list[Path]) -> str:
    lines = [
        f"{'Run ID':38} {'Status':10} {'Panels':>6} {'Method':8} {'Build':14} {'Mode':10} {'Solver wall':>14} {'Process wall':>15}"
    ]
    for path in paths:
        data = read_json(path)
        spec = data["spec"]
        panels = data.get("actual_triangles", spec["panels"])
        mode = data.get("instrumentation", {}).get("mode", "off")
        build = _build_label(data)
        lines.append(
            f"{path.parent.name:38} {data['status']:10} {panels:>6} "
            f"{spec['method']:8} {build:14} {mode:10} {duration(data.get('solver_seconds')):>14} "
            f"{duration(data.get('wall_seconds')):>15}"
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

    if driver := stages.get("sphere_driver") or stages.get("wing_driver"):
        lines.append(f"Native driver wall time  {duration(sum(driver) / 1e9)}")
        show_stages(DRIVER_STAGES)
        lines.append("")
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
    lines.extend(
        [
            "",
            "Stage timings are inclusive. Worker elapsed time is already inside its parent stage.",
        ]
    )
    return lines


def render_summary(directory: Path, *, include_timings: bool = True) -> str:
    data = read_json(directory / "manifest.json")
    spec = data["spec"]
    mode = data.get("instrumentation", {}).get("mode", "off")
    actual = data.get("actual_triangles", spec["panels"])
    requested = data.get("requested_triangles", spec["panels"])
    panel_label = (
        f"{actual:,} panels"
        if actual == requested
        else f"{actual:,} panels (requested {requested:,})"
    )
    lines = [
        f"{directory.name}  ·  {data['status']}",
        (
            f"{panel_label} · {spec['method']} · {spec['speed']:g} m/s · "
            f"alpha {spec['alpha']:g}° · {spec['threads']} flow5 thread(s) · {mode}"
        ),
        "",
        f"Process wall time  {duration(data.get('wall_seconds'))}",
    ]
    if "solver_build" in data:
        build_mode = data["solver_build"].get("mode")
        build_desc = (
            "clean baseline (instrumentation compiled out)"
            if build_mode == "baseline"
            else "profiling-enabled"
            if build_mode == "profile"
            else str(build_mode)
        )
        lines.append(f"Solver build       {build_desc}")
    if data.get("potential_backend", "reference") != "reference":
        lines.append(f"Doublet potential  {data['potential_backend']}")
    if "solver_seconds" in data:
        lines.append(f"Solver wall time   {duration(data.get('solver_seconds'))}")
    geometry = data.get("geometry", {})
    if geometry or data.get("mesh_hash"):
        lines.append("")
    if geometry.get("kind") == "wing":
        surface = data.get("surface") or (
            "thin"
            if data.get("numerical_settings", {}).get("thin_surfaces")
            else "thick"
        )
        lines.append(
            f"Geometry           {surface} NACA 0012 wing · "
            f"span {geometry.get('span', 6):g} m · chord {geometry.get('chord', 1):g} m"
        )
    elif geometry:
        mesh_policy = data.get("mesh_policy", {})
        sizing = mesh_policy.get("sizing_mode", "exact")
        policy = mesh_policy.get("policy", geometry.get("source", "fixture"))
        center = tuple(geometry.get("center", (0.0, 0.0, 0.0)))
        lines.append(
            f"Geometry           {geometry.get('kind', 'sphere')} ({geometry.get('source', 'fixture')}) · "
            f"R={geometry.get('radius', 1.0):g} · center={center} · {policy} ({sizing})"
        )
    if mesh_hash := data.get("mesh_hash"):
        lines.append(f"Mesh hash          {mesh_hash[:12]}")
    if data["status"] != "succeeded":
        if data.get("error"):
            lines.extend(["", data["error"]])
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
    elif (directory / "results/wing.json").is_file():
        wing = read_json(directory / "results/wing.json")
        lines.append(f"Wing coefficients  CL {wing['cl']:.6g} · CDi {wing['cdi']:.6g}")
    elif reason := data.get("comparison_unavailable"):
        lines.append(f"Sphere Cp comparison unavailable · {reason}")

    points = data.get("operating_points", [])
    if len(points) > 1:
        lines.extend(["", "Operating points · shared factorization"])
        for point in points:
            forces = point["aerodynamics"]
            lines.append(
                f"  {point['alpha']:g}°  CL {forces['cl']:.6g} · CDi {forces['cdi']:.6g}"
            )

    if not include_timings:
        return "\n".join(lines)

    profile = directory / "raw/profile.jsonl"
    if profile.is_file():
        rows = read_profile(profile, mode)
        lines.extend(_profile_timing(rows))
        counts = interaction_counts(rows)
        if counts:
            lines.append(
                f"\nMeasured panel pairs  potential {counts.get('potential_pairs', 0):,}"
                f" · velocity {counts.get('velocity_pairs', 0):,}"
                f" · reflected {counts.get('reflected_pairs', 0):,}"
            )
    else:
        stages = metrics.get("stages", [])
        if stages:
            lines.extend(["", "Native flow5 timings"])
            for stage in stages:
                label = NATIVE_STAGES.get(stage["name"], stage["name"])
                value = (
                    "0 ms (reported)"
                    if stage["seconds"] == 0
                    else duration(stage["seconds"])
                )
                lines.append(f"  {label:29} {value:>14}")
        elif data.get("quiet_solver"):
            lines.append(
                "\nClean solver timing: no stage tracking or log emission during PlaneTask::run"
            )
    return "\n".join(lines)
