import numpy as np
import pandas as pd
import pyvista as pv

from flow5bench.sphere import analytical_cp, compare_sphere


def test_reference_uses_center_and_flow_direction():
    cp = analytical_cp([[2, 4, 4], [3, 3, 4]], [2, 3, 4], [0, 2, 0])
    np.testing.assert_allclose(cp, [1, -1.25])


def test_linear_matches_cell_and_averages_vertex_references():
    points = np.array([[1.0, 0, 0], [0, 1, 0], [0, -0.6, 0.8]])
    mesh = pv.PolyData(points, [3, 0, 1, 2])
    cross = np.cross(points[1] - points[0], points[2] - points[0])
    table = pd.DataFrame(
        [[*points.mean(axis=0), *cross, np.linalg.norm(cross) / 2, -0.5]],
        columns=pd.Index(["x", "y", "z", "nx", "ny", "nz", "area", "cp"]),
    )
    result = compare_sphere(table, mesh, [0, 0, 0], "linear", 0)
    np.testing.assert_allclose(result["error"], [0], atol=1e-12)
