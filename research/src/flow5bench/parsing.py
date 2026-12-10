"""Read native flow5 calculation logs and text pressure tables."""

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

STAGES = {
    "Connecting triangular panels": "connect_panels",
    "Making unit panel velocities": "unit_panel_velocities",
    "Making the unit RHS vectors": "rhs",
    "Making the influence matrix": "matrix",
    "Adding the wake's contribution": "wake",
    "LAPACK - LU factorization": "lu",
    "Back-substituting RHS": "back_substitution",
}
COLUMNS = ["panel", "x", "y", "z", "nx", "ny", "nz", "area", "cp"]


@dataclass
class Stage:
    name: str
    line: int
    seconds: float | None = None
    duration_line: int | None = None


@dataclass
class SolverMetrics:
    elements: int | None = None
    matrix_size: int | None = None
    influence_matrix_memory_mib: float | None = None
    stages: list[Stage] = field(default_factory=list)


def parse_log(text: str) -> SolverMetrics:
    metrics = SolverMetrics()
    patterns = (
        ("elements", r"Counted (\d+) elements", int),
        ("matrix_size", r"Matrix size = (\d+)", int),
        (
            "influence_matrix_memory_mib",
            r"Memory footprint of the influence matrices = ([\d.]+) MB",
            float,
        ),
    )
    pending = None
    for number, line in enumerate(text.splitlines(), 1):
        for attribute, pattern, convert in patterns:
            if match := re.search(pattern, line):
                setattr(metrics, attribute, convert(match[1]))
        for heading, name in STAGES.items():
            if heading in line:
                pending = Stage(name, number)
                metrics.stages.append(pending)
                break
        if pending and (match := re.search(r"done in\s+([\d.]+)\s+s\b", line)):
            pending.seconds = float(match[1])
            pending.duration_line = number
            pending = None
        elif pending and line.strip() and number != pending.line:
            pending = None
    return metrics


def read_panel_cp(path: Path) -> pd.DataFrame:
    rows = []
    component = ""
    in_table = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split()
        if fields[:2] == ["Panel", "CtrlPt.x"] and fields[-1] == "Cp":
            in_table = True
        elif in_table and line.strip().endswith(" - Cp Coefficients"):
            component = line.strip().removesuffix(" - Cp Coefficients")
        elif in_table and fields and fields[0].isdigit():
            if len(fields) != len(COLUMNS):
                raise ValueError(f"Malformed Cp row in {path}: {line}")
            values = tuple(map(float, fields[1:]))
            if not all(map(math.isfinite, values)) or values[-2] <= 0:
                raise ValueError(f"Invalid Cp row in {path}: {line}")
            rows.append((component, int(fields[0]), *values))
    table = pd.DataFrame(rows, columns=pd.Index(["component", *COLUMNS]))
    if table.empty or table.duplicated(["component", "panel"]).any():
        raise ValueError(f"Missing or duplicate Cp rows in {path}")
    return table
