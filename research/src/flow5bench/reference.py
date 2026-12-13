"""Validate and independently replay one bounded FP64 TriLinear capture."""

from collections import Counter
from pathlib import Path

import numpy as np


def backward_error(matrix: np.ndarray, rhs: np.ndarray, solution: np.ndarray) -> float:
    residual = np.linalg.norm(rhs - matrix @ solution, np.inf)
    scale = np.linalg.norm(matrix, np.inf) * np.linalg.norm(solution, np.inf)
    scale += np.linalg.norm(rhs, np.inf)
    return float(residual / scale) if scale > 0 else float(residual)


def kernel_pairs(records: list[dict], panels: int, settings: dict) -> dict:
    if not 0 < panels <= 5120 or settings.get("precision") != "double":
        raise ValueError("Expected a bounded FP64 kernel capture")

    samples = sorted(
        (
            {k: v for k, v in row.items() if k not in {"kind", "parent"}}
            for row in records
            if row["kind"] == "kernel_pair"
        ),
        key=lambda row: (row["name"], row["row"], row["column"]),
    )
    stride = (panels + 79) // 80
    expected = {
        (name, i, (i + offset) % panels)
        for name in ("source_potential", "doublet_potential")
        for i in range(0, panels, stride)
        for offset in (0, 1, panels // 4, panels // 2, 3 * panels // 4)
    }
    keys = {(r["name"], r["row"], r["column"]) for r in samples}
    if keys != expected or len(keys) != len(samples):
        raise ValueError("Missing or duplicate kernel samples")

    branch_counts = {"source_potential": Counter(), "doublet_potential": Counter()}
    vertices: dict[int, np.ndarray] = {}
    for sample in samples:
        name, i, j = sample["name"], sample["row"], sample["column"]
        values = np.asarray(sample["values"], dtype=float)
        if (
            sample.get("schema_version") != 1
            or sample["self"] != (i == j)
            or values.shape != ((9,) if name == "doublet_potential" else (3,))
            or not np.isfinite(values).all()
            or not sample["branches"]
        ):
            raise ValueError(f"Invalid kernel sample for {name} ({i}, {j})")
        branch_counts[name].update(branch["name"] for branch in sample["branches"])
        for index, key in ((i, "receiver"), (j, "emitter")):
            coords = np.asarray(sample[key], dtype=float)
            if coords.shape != (3, 3) or not np.isfinite(coords).all():
                raise ValueError(f"Invalid panel vertices at index {index}")
            if not np.array_equal(vertices.setdefault(index, coords), coords):
                raise ValueError(f"Conflicting geometry for panel {index}")
    return {
        "schema_version": 1,
        "panel_count": panels,
        "numerical_settings": settings,
        "samples": samples,
        "branch_counts": branch_counts,
    }


def analyze_reference(
    raw: Path, records: list[dict], panels: int, settings: dict
) -> tuple[dict, dict]:
    order = 3 * panels
    if not 0 < panels <= 80 or settings.get("precision") != "double":
        raise ValueError("Expected a bounded FP64 TriLinear capture")

    def get_array(name: str, shape: tuple[int, int]) -> np.ndarray:
        matches = [r for r in records if r["kind"] == "array" and r["name"] == name]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one captured array: {name}")
        record = matches[0]
        if (
            record.get("shape") != list(shape)
            or record.get("dtype") != "float64"
            or record.get("layout") != "row-major"
            or record.get("nonfinite") != 0
            or "file" not in record
            or Path(record["file"]).name != record["file"]
        ):
            raise ValueError(f"Invalid captured array metadata: {name}")
        data = np.loadtxt(raw / record["file"], delimiter=",", ndmin=2)
        if data.shape != shape or not np.isfinite(data).all():
            raise ValueError(f"Invalid captured array values: {name}")
        return data

    matrix = get_array("matrix_before_lu", (order, order))
    rhs = get_array("unit_rhs_x", (order, 1))[:, 0]
    solution = get_array("unit_solution_x", (order, 1))[:, 0]
    # Surface vectors and nodal pressure arrays need not use the same cardinality.
    velocity = next(
        (
            r
            for r in records
            if r["kind"] == "array" and r["name"] == "surface_velocity"
        ),
        None,
    )
    if velocity is None or velocity["shape"][0] not in {panels, order}:
        raise ValueError("Unexpected captured surface velocity count")
    get_array("surface_velocity", (velocity["shape"][0], 3))
    get_array("pressure_coefficients", (order, 1))

    dataset = kernel_pairs(records, panels, settings)
    block_error = 0.0
    for sample in dataset["samples"]:
        if sample["name"] != "doublet_potential":
            continue
        i, j = sample["row"], sample["column"]
        values = np.asarray(sample["values"])
        block = matrix[3 * i : 3 * i + 3, 3 * j : 3 * j + 3].ravel()
        block_error = max(block_error, float(np.max(np.abs(block - values))))
        if not np.allclose(block, values, rtol=2e-12, atol=5e-14):
            raise ValueError(
                f"Captured doublet block differs from matrix at ({i}, {j})"
            )

    independent = np.linalg.solve(matrix, rhs)
    eta = backward_error(matrix, rhs, solution)
    independent_eta = backward_error(matrix, rhs, independent)
    # A loose bound on FP64 backward error scaled by the system order.
    tolerance = 100 * order * np.finfo(np.float64).eps
    if max(eta, independent_eta) > tolerance:
        raise ValueError(
            f"Unit-x reference solve exceeds backward-error tolerance: {eta:.3g}"
        )

    return dataset, {
        "schema_version": 1,
        "system": "unit_rhs_x",
        "order": order,
        "flow5_backward_error_inf": eta,
        "independent_backward_error_inf": independent_eta,
        "backward_error_tolerance": tolerance,
        "condition_number_2": float(np.linalg.cond(matrix)),
        "relative_solution_error_2": float(
            np.linalg.norm(independent - solution)
            / max(np.linalg.norm(independent), np.finfo(float).tiny)
        ),
        "sample_block_max_absolute_error": block_error,
    }
