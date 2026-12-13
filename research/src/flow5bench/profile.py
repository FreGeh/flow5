"""Load and validate the solver's versioned instrumentation records."""

import json
from collections import Counter
from pathlib import Path
from typing import Literal

import pandas as pd

Mode = Literal["off", "timing", "statistics", "trace"]
Capture = Literal[
    "matrix_before_lu",
    "kernel_reference",
    "kernel_pairs",
    "unit_rhs_x",
    "source_strengths",
    "doublet_strengths",
    "pressure_coefficients",
]


def read_profile(path: Path, expected_mode: str | None = None) -> list[dict]:
    with path.open(encoding="utf-8") as lines:
        try:
            header = json.loads(next(lines))
        except StopIteration as error:
            raise ValueError(f"Empty instrumentation file: {path}") from error
        rows = [json.loads(line) for line in lines]
    version = header["schema_version"]
    if version not in {1, 2} or (expected_mode and header["mode"] != expected_mode):
        raise ValueError("Unexpected instrumentation schema or mode")
    if version == 2:
        if not rows or rows[-1] != {"kind": "complete"}:
            raise ValueError(f"Incomplete instrumentation file: {path}")
        rows.pop()
    scopes = {entry["id"]: entry for entry in rows if entry["kind"] == "scope"}
    if not scopes or len(scopes) != sum(entry["kind"] == "scope" for entry in rows):
        raise ValueError("Missing or duplicate instrumentation scope IDs")
    for entry in rows:
        parent = entry["parent"]
        if parent and (
            parent not in scopes or ("id" in entry and parent >= entry["id"])
        ):
            raise ValueError("Invalid instrumentation parent")
        if entry["kind"] != "scope":
            continue
        if not 0 <= entry["self_lane_ns"] <= entry["elapsed_ns"]:
            raise ValueError("Invalid instrumentation scope duration")
        if parent:
            owner = scopes[parent]
            if not (
                owner["start_ns"] <= entry["start_ns"]
                and entry["start_ns"] + entry["elapsed_ns"]
                <= owner["start_ns"] + owner["elapsed_ns"]
            ):
                raise ValueError("Instrumentation child outside parent interval")
    return rows


def call_table(rows: list[dict]) -> pd.DataFrame:
    scopes = sorted(
        (row for row in rows if row["kind"] == "scope"), key=lambda row: row["id"]
    )
    paths = {0: ""}
    records = []
    for row in scopes:
        prefix = paths[row["parent"]]
        paths[row["id"]] = f"{prefix}/{row['name']}".lstrip("/")
        records.append(
            {
                **row,
                "path": paths[row["id"]],
                "elapsed_ms": row["elapsed_ns"] / 1e6,
                "self_lane_ms": row["self_lane_ns"] / 1e6,
            }
        )
    return pd.DataFrame(records)


def interaction_counts(rows: list[dict]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for row in rows:
        if row["kind"] == "counts":
            counts.update(
                {
                    key: value
                    for key, value in row.items()
                    if key not in {"kind", "parent"}
                }
            )
    return dict(counts)


def raw_profile(root: Path, run_id: str) -> Path:
    if Path(run_id).name != run_id or run_id in {"", ".", ".."}:
        raise ValueError("Expected a run directory name")
    return root / run_id / "raw" / "profile.jsonl"
