"""Measure profiling overhead with matched logging and rotated execution order."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from flow5bench.build_identity import sha256
from flow5bench.config import RunSpec, load_config
from flow5bench.profile import Mode
from flow5bench.runner import run_case

TIMES = (
    "wall_seconds",
    "solver_seconds",
    "pressure_export_seconds",
    "mesh_export_seconds",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--panels", type=int, action="append", choices=[80, 320, 1280, 5120]
    )
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--blas-threads", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("runs/mode-overhead.csv"))
    args = parser.parse_args()
    if min(args.repeat, args.threads, args.blas_threads) < 1:
        parser.error("repeat and thread counts must be positive")
    baseline = load_config(Path("bench-baseline.toml"))
    profile = load_config(Path("bench.toml"))
    modes: list[tuple[str, Mode]] = [
        ("compiled-out", "off"),
        ("profile-off", "off"),
        ("timing", "timing"),
        ("statistics", "statistics"),
    ]
    rows = []
    for panels in args.panels or [80, 320, 1280]:
        expected = None
        for repeat in range(args.repeat):
            shift = repeat % len(modes)
            for label, mode in modes[shift:] + modes[:shift]:
                settings = baseline if label == "compiled-out" else profile
                run = run_case(
                    settings,
                    RunSpec(panels, "linear", threads=args.threads),
                    instrument=mode,
                    quiet_solver=True,
                    blas_threads=args.blas_threads,
                )
                data = json.loads((run / "manifest.json").read_text())
                comparison_path = run / "results/sphere.csv"
                identity = (
                    data["mesh_hash"],
                    data["numerical_settings"],
                    data["solver_build"]["source_digest"],
                    data["solver_build"]["driver_sources"],
                    data["solver_build"]["numerical_dependencies"],
                    sha256(comparison_path),
                )
                if expected is None:
                    expected = identity
                elif identity != expected:
                    raise ValueError(
                        f"{run}: numerical inputs, dependencies or pressure differ"
                    )

                comparison = pd.read_csv(comparison_path)
                rows.append(
                    {
                        "panels": panels,
                        "repeat": repeat + 1,
                        "mode": label,
                        **{field: data[field] for field in TIMES},
                        "cp_weighted_rms": np.sqrt(
                            np.average(
                                comparison["error"] ** 2, weights=comparison["area"]
                            )
                        ),
                        "cp_max_absolute": comparison["error"].abs().max(),
                        "run": str(run),
                    }
                )
                args.output.parent.mkdir(parents=True, exist_ok=True)
                pd.DataFrame(rows).to_csv(args.output, index=False)

    table = pd.DataFrame(rows)
    for field in TIMES:
        print(field)
        print(
            table.groupby(["panels", "mode"])[field].agg(
                ["count", "min", "median", "max"]
            )
        )


if __name__ == "__main__":
    main()
