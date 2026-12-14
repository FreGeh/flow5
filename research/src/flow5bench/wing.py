"""Validate a rectangular wing mesh and its integrated inviscid coefficients."""

import math

import numpy as np
import pyvista as pv

from .config import WingGeometry


def validate_wing(
    mesh: pv.PolyData,
    panels: int,
    aerodynamics: object,
    *,
    geometry: WingGeometry,
    thick: bool,
) -> dict[str, float]:
    if not mesh.is_all_triangles or mesh.n_cells != panels:
        raise ValueError("Expected one STL triangle per wing pressure row")
    chord = mesh.bounds.x_max - mesh.bounds.x_min
    span = mesh.bounds.y_max - mesh.bounds.y_min
    if not np.allclose(
        [chord, span], [geometry.chord, geometry.span], rtol=1e-5, atol=1e-6
    ):
        raise ValueError("Wing STL does not match the requested rectangular planform")
    area = span * chord
    thickness = mesh.bounds.z_max - mesh.bounds.z_min
    if thick:
        if (
            mesh.n_open_edges
            or mesh.volume <= 0
            or not 0.05 < thickness / chord <= 0.121
        ):
            raise ValueError("Expected a closed thick NACA 0012 wing mesh")
    elif not np.isclose(mesh.area, area, rtol=1e-5, atol=1e-6):
        raise ValueError("Thin wing surface area differs from the rectangular planform")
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
        "area_m2": area,
        "wetted_area_m2": float(mesh.area),
        "thickness_m": thickness,
        "aspect_ratio": span**2 / area,
    }
