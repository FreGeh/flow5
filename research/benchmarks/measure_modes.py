"""Measure profiling overhead on the 80-panel case in rotated execution order."""

import argparse
import json
from pathlib import Path

import pandas as pd

from flow5bench.config import RunSpec, load_config
from flow5bench.profile import Capture, Mode
from flow5bench.runner import run_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("runs/mode-overhead.csv"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    baseline = load_config(Path("bench-baseline.toml"))
    profile = load_config(Path("bench.toml"))
    modes: list[tuple[str, Mode, Capture | None]] = [
        ("compiled-out", "off", None),
        ("profile-off", "off", None),
        ("timing", "timing", None),
        ("statistics", "statistics", None),
        ("trace-matrix", "trace", "matrix_before_lu"),
    ]
    rows = []
    for repeat in range(args.repeat):
        shift = repeat % len(modes)
        for label, mode, capture in modes[shift:] + modes[:shift]:
            settings = baseline if label == "compiled-out" else profile
            run = run_case(
                settings, RunSpec(80, "linear"), instrument=mode, capture=capture
            )
            data = json.loads((run / "manifest.json").read_text())
            rows.append(
                {
                    "repeat": repeat,
                    "mode": label,
                    "wall_seconds": data["wall_seconds"],
                    "run": str(run),
                }
            )
    table = pd.DataFrame(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.output, index=False)
    print(table.groupby("mode")["wall_seconds"].agg(["count", "min", "median", "max"]))


if __name__ == "__main__":
    main()
