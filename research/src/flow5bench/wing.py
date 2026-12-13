"""Validate the fixed rectangular wing's mesh and integrated inviscid coefficients."""

import math

import numpy as np
import pyvista as pv


def validate_wing(
    mesh: pv.PolyData, panels: int, aerodynamics: object
) -> dict[str, float]:
    if not mesh.is_all_triangles or mesh.n_cells != panels:
        raise ValueError("Expected one STL triangle per wing pressure row")
    chord = mesh.bounds.x_max - mesh.bounds.x_min
    span = mesh.bounds.y_max - mesh.bounds.y_min
    if not np.allclose([chord, span, mesh.area], [1.0, 6.0, 6.0], rtol=1e-5, atol=1e-6):
        raise ValueError("Wing STL does not match the fixed rectangular planform")
    if not isinstance(aerodynamics, dict) or not all(
        isinstance(aerodynamics.get(key), (int, float))
        and math.isfinite(aerodynamics[key])
        for key in ("cl", "cdi")
    ):
        raise ValueError("Missing or nonfinite wing lift or induced drag")
    return {
        "cl": float(aerodynamics["cl"]),
        "cdi": float(aerodynamics["cdi"]),
        "span_m": span,
        "chord_m": chord,
        "area_m2": float(mesh.area),
        "aspect_ratio": span / chord,
    }
