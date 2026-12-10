"""Potential-flow reference and association of exported triangles with Cp."""

import numpy as np
import pandas as pd
import pyvista as pv
from numpy.typing import ArrayLike

from .config import Method


def analytical_cp(points: ArrayLike, center: ArrayLike, direction: ArrayLike):
    radial = np.asarray(points, dtype=float) - np.asarray(center)
    radius = np.linalg.norm(radial, axis=-1)
    wind = np.asarray(direction, dtype=float)
    speed = np.linalg.norm(wind)
    if np.any(radius == 0) or speed == 0:
        raise ValueError("Undefined radial or freestream direction")
    cosine = np.clip((radial @ (wind / speed)) / radius, -1, 1)
    return 1 - 2.25 * (1 - cosine**2)


def compare_sphere(
    panels: pd.DataFrame,
    mesh: pv.PolyData,
    center: ArrayLike,
    method: Method,
    alpha: float,
) -> pd.DataFrame:
    if not mesh.is_all_triangles or mesh.n_cells != len(panels):
        raise ValueError("Expected one STL triangle per pressure row")
    vertices = mesh.points[mesh.faces.reshape(-1, 4)[:, 1:]]
    centroids = vertices.mean(axis=1)
    exported = panels[["x", "y", "z"]].to_numpy(dtype=float)
    order = np.lexsort(centroids.T[::-1])
    # Rounded text centroids can change the relative ordering of near ties.
    indices = np.empty(len(exported), dtype=int)
    tolerance = 2e-6 * max(1.0, float(np.max(np.abs(vertices))))
    sorted_x = centroids[order, 0]
    for row, point in enumerate(exported):
        first, last = sorted_x.searchsorted(
            [point[0] - tolerance, point[0] + tolerance]
        )
        candidates = order[first:last]
        matches = candidates[
            np.linalg.norm(centroids[candidates] - point, axis=1) <= tolerance
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Ambiguous or missing STL triangle for pressure row {row}"
            )
        indices[row] = matches[0]
    if len(np.unique(indices)) != len(indices):
        raise ValueError("STL association is not one-to-one")
    triangles = vertices[indices]
    cross = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    area = np.linalg.norm(cross, axis=1) / 2
    normals = panels[["nx", "ny", "nz"]].to_numpy(dtype=float)
    if not np.allclose(area, panels["area"], rtol=1e-4, atol=1e-12):
        raise ValueError("STL and pressure table disagree on triangle areas")
    if np.any(np.sum(cross * normals, axis=1) <= 0):
        raise ValueError("STL and pressure table disagree on triangle orientation")
    result = panels.copy()
    result["cell"] = indices
    angle = np.deg2rad(alpha)
    wind = np.array([np.cos(angle), 0.0, np.sin(angle)])
    if method == "linear":
        reference = analytical_cp(triangles, center, wind).mean(axis=1)
    else:
        reference = analytical_cp(centroids[indices], center, wind)
    result["cp_reference"] = reference
    result["error"] = result["cp"] - result["cp_reference"]
    radial = exported - np.asarray(center)
    result["theta_deg"] = np.degrees(
        np.arccos(np.clip((radial @ wind) / np.linalg.norm(radial, axis=1), -1, 1))
    )
    return result
