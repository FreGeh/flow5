"""Figures built from persisted benchmark results."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyvista as pv


def load_runs(
    root: Path,
    *additional_roots: Path,
    include_instrumented: bool = False,
    benchmark: str | None = "sphere",
    potential_backend: str | None = "reference",
) -> pd.DataFrame:
    rows = []
    manifests = {
        path
        for folder in (root, *additional_roots)
        for path in folder.glob("*/manifest.json")
    }
    for path in sorted(manifests, key=lambda manifest: manifest.parent.name):
        manifest = json.loads(path.read_text())
        if manifest["status"] != "succeeded":
            continue
        if benchmark is not None and manifest.get("benchmark", "sphere") != benchmark:
            continue
        backend = manifest.get("potential_backend", "reference")
        if potential_backend is not None and backend != potential_backend:
            continue
        mode = manifest.get("instrumentation", {}).get("mode", "off")
        if mode != "off" and not include_instrumented:
            continue
        run = path.parent
        metrics = json.loads((run / "results/metrics.json").read_text())
        env = manifest["environment"]
        host = manifest["host"]
        build = manifest.get("solver_build", {})
        row = dict(
            manifest["spec"],
            **metrics,
            panels=manifest.get("actual_triangles", manifest["spec"]["panels"]),
            requested_triangles=manifest.get(
                "requested_triangles", manifest["spec"]["panels"]
            ),
            actual_triangles=manifest.get(
                "actual_triangles", manifest["spec"]["panels"]
            ),
            solver_seconds=manifest.get("solver_seconds"),
            mesh_hash=manifest.get("mesh_hash"),
            run=run,
            family=manifest["family"],
            wall_seconds=manifest["wall_seconds"],
            machine=f"{host['platform']} / {host['cpu']} / {host['logical_cpus']} CPUs",
            blas_threads=tuple(
                env.get(key)
                for key in (
                    "OPENBLAS_NUM_THREADS",
                    "MKL_NUM_THREADS",
                    "OMP_NUM_THREADS",
                )
            ),
            precision=manifest.get("precision", "double"),
            solver=manifest.get("flow5_log_header", "unknown"),
            instrument=mode,
            build_mode=build.get("mode", "unknown"),
            solver_binary=build.get("libraries", {}).get(
                "libflow5-lib.so.1", "unknown"
            ),
        )
        comparison = run / "results/sphere.csv"
        if comparison.exists():
            pressure = pd.read_csv(comparison)
            row["rms_error"] = float(
                np.sqrt(np.average(pressure["error"] ** 2, weights=pressure["area"]))
            )
            row["max_error"] = float(pressure["error"].abs().max())
        rows.append(row)
    if not rows:
        kind = (
            "completed runs"
            if include_instrumented
            else "completed runs with instrumentation off"
        )
        folders = ", ".join(str(folder) for folder in (root, *additional_roots))
        raise ValueError(f"No {kind} in {folders}")
    return pd.DataFrame(rows)


METHOD_COLORS = {"linear": "#1e6678", "uniform": "#a4492b"}
STAGE_LABELS = {
    "connect_panels": "Panel connections",
    "rhs": "Right-hand sides",
    "matrix": "Influence matrix",
    "wake": "Wake contribution",
    "lu": "LU factorization",
    "back_substitution": "Back substitution",
    "unit_panel_velocities": "Unit panel velocities",
}


def format_axis(axis):
    axis.spines[["top", "right"]].set_visible(False)
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="#dde4e8", linewidth=0.8)
    axis.tick_params(color="#acb8bf", labelcolor="#27343c")
    axis.title.set_fontweight("bold")


def pressure_plot(pressure: pd.DataFrame):
    fig, axis = plt.subplots(figsize=(7.4, 3.7), layout="constrained")
    angles = np.linspace(0, 180, 361)
    axis.plot(
        angles,
        1 - 2.25 * np.sin(np.deg2rad(angles)) ** 2,
        color="#bac4ca",
        linewidth=1.5,
        label="Analytical surface",
    )
    axis.scatter(
        pressure["theta_deg"],
        pressure["cp_reference"],
        s=12,
        facecolors="none",
        edgecolors="#a4492b",
        alpha=0.55,
        label="Analytical at solver samples",
    )
    axis.scatter(
        pressure["theta_deg"],
        pressure["cp"],
        color="#1e6678",
        s=7,
        alpha=0.55,
        label="flow5",
    )
    axis.set(
        title="Sphere surface pressure",
        xlabel="Polar angle (°)",
        ylabel="Pressure coefficient",
        xlim=(0, 180),
        xticks=range(0, 181, 30),
    )
    axis.legend(frameon=False, loc="upper center", fontsize=9)
    format_axis(axis)
    return fig


def spatial_error(mesh: pv.PolyData, pressure: pd.DataFrame):
    surface = mesh.copy()
    error = pressure.sort_values("cell")["error"].to_numpy()
    limit = max(float(np.max(np.abs(error))), np.finfo(float).eps)
    surface.cell_data["Cp error"] = error
    plotter = pv.Plotter(window_size=[760, 500])
    plotter.set_background("white")
    plotter.add_mesh(
        surface,
        scalars="Cp error",
        cmap="coolwarm",
        clim=(-limit, limit),
        scalar_bar_args={"title": "Signed Cp error", "fmt": "%.3f", "color": "#27343c"},
    )
    return plotter


def convergence_plot(runs: pd.DataFrame):
    if "rms_error" not in runs:
        raise ValueError("No sphere comparisons available")
    data = runs.dropna(subset=["rms_error"])
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4), layout="constrained", sharex=True)
    for _, group in data.groupby(["family", "method", "alpha", "speed"]):
        case = group.iloc[0]
        family, method, alpha, speed = (
            case[field] for field in ("family", "method", "alpha", "speed")
        )
        medians = group.groupby("panels")[["rms_error", "max_error"]].median()
        label = f"{method.capitalize()} · {alpha:g}°"
        if data["speed"].nunique() > 1:
            label += f" · {speed:g} m/s"
        if data["family"].nunique() > 1:
            label += f" · {family}"
        for axis, column in zip(axes, medians.columns, strict=True):
            axis.loglog(
                medians.index,
                medians[column],
                marker="o" if alpha == 0 else "D",
                markerfacecolor=None if alpha == 0 else "none",
                markersize=5 if alpha == 0 else 8,
                color=METHOD_COLORS.get(method),
                linestyle="-" if alpha == 0 else "--",
                label=label,
            )
    ticks = sorted(data["panels"].unique())
    for axis, title in zip(
        axes, ("Area-weighted RMS", "Maximum absolute error"), strict=True
    ):
        axis.set(title=title, xlabel="Surface panels")
        axis.set_xticks(ticks, [f"{value:,}" for value in ticks])
        format_axis(axis)
    axes[0].set_ylabel("Pressure coefficient error")
    axes[0].legend(frameon=False, fontsize=9)
    return fig


def runtime_plot(stages: list[dict], title: str = "Reported solver stages"):
    fig, axis = plt.subplots(figsize=(7.4, 4), layout="constrained")
    labels = []
    for position, stage in enumerate(stages):
        seconds = stage["seconds"]
        labels.append(STAGE_LABELS.get(stage["name"], stage["name"]))
        if seconds is None:
            axis.annotate(
                "Unreported",
                (0, position),
                xytext=(5, 0),
                textcoords="offset points",
                va="center",
                color="#596d78",
                fontsize=9,
            )
        elif seconds == 0:
            axis.scatter(0, position, color="#1e6678", s=18, clip_on=False, zorder=3)
        else:
            axis.barh(position, seconds, height=0.55, color="#1e6678")
    axis.set_yticks(range(len(labels)), labels)
    axis.invert_yaxis()
    axis.set(title=title, xlabel="Time (s)", xlim=(0, None))
    format_axis(axis)
    axis.grid(False, axis="y")
    axis.grid(True, axis="x", color="#dde4e8", linewidth=0.8)
    return fig


def scaling_plot(runs: pd.DataFrame):
    runs = runs[runs["instrument"] == "off"]
    if runs.empty:
        raise ValueError("Scaling requires completed runs with instrumentation off")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8), layout="constrained")
    keys = [
        "method",
        "threads",
        "family",
        "speed",
        "alpha",
        "machine",
        "blas_threads",
        "precision",
        "solver",
        "build_mode",
        "solver_binary",
    ]
    # Each performance series keeps its original solver and thread provenance.
    for _, group in runs.groupby(keys):
        case = group.iloc[0]
        method = case["method"]
        blas = case["blas_threads"][0] or "default"
        label = f"{method.capitalize()} · {case['alpha']:g}° · {case['threads']} thread(s) · BLAS {blas}"
        for field in ("speed", "family", "precision", "machine"):
            if runs[field].nunique() > 1:
                label += f" · {case[field]}"
        if runs["blas_threads"].nunique() > 1 and any(case["blas_threads"][1:]):
            label += f" · MKL {case['blas_threads'][1]} / OMP {case['blas_threads'][2]}"
        if runs["solver_binary"].nunique() > 1:
            label += f" · {case['build_mode']} {case['solver_binary'][:7]}"
        label += " · version unrecorded" if case["solver"] == "unknown" else ""
        for axis, column in zip(
            axes, ("wall_seconds", "influence_matrix_memory_mib"), strict=True
        ):
            valid = group.loc[group[column] > 0].dropna(subset=["matrix_size"])
            summary = valid.groupby("matrix_size")[column].agg(["min", "median", "max"])
            if summary.empty:
                continue
            color = METHOD_COLORS.get(method)
            axis.loglog(
                summary.index,
                summary["median"],
                marker="o",
                markersize=5,
                linewidth=1.4,
                color=color,
                linestyle="--" if case["solver"] == "unknown" else "-",
                label=label,
            )
            if (summary["min"] < summary["max"]).any():
                axis.vlines(
                    summary.index,
                    summary["min"],
                    summary["max"],
                    color=color,
                    alpha=0.45,
                )
    for axis, title, unit in zip(
        axes,
        ("End-to-end runtime", "Influence matrix memory"),
        ("Seconds", "MiB"),
        strict=True,
    ):
        axis.set(title=title, xlabel="Matrix dimension", ylabel=unit)
        format_axis(axis)
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].legend(handles, labels, frameon=False, fontsize=8)
    return fig


def workflow_plot(rows: list[dict]):
    from .profile import call_table

    table = call_table(rows)
    origin = table["start_ns"].min()
    visible = table[table["name"] != "matrix_block"]
    fig, axis = plt.subplots(
        figsize=(9, max(3, len(visible) * 0.30)), layout="constrained"
    )
    labels = []
    for index, row in enumerate(visible.itertuples(index=False)):
        depth = row.path.count("/")
        labels.append("   " * depth + row.name.replace("_", " "))
        axis.barh(
            index,
            row.elapsed_ms,
            left=(row.start_ns - origin) / 1e6,
            height=0.66,
            color=("#1e6678" if depth <= 1 else "#58939f"),
        )
    axis.set_yticks(range(len(labels)), labels)
    axis.invert_yaxis()
    axis.set(
        title="Solver execution timeline", xlabel="Elapsed time from solver entry (ms)"
    )
    format_axis(axis)
    axis.grid(False, axis="y")
    return fig
