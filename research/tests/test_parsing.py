from pathlib import Path

from flow5bench.parsing import parse_log, read_panel_cp

FIXTURES = Path(__file__).parent / "fixtures"


def test_real_sphere_log():
    result = parse_log((FIXTURES / "sphere-80-linear.log").read_text())
    assert result.elements == 80
    assert result.matrix_size == 240
    assert result.influence_matrix_memory_mib == 0.44
    stages = {stage.name: stage.seconds for stage in result.stages}
    assert stages["lu"] == 0.0
    assert stages["unit_panel_velocities"] is None


def test_native_pressure_excerpt():
    table = read_panel_cp(FIXTURES / "sphere-80-pressure.txt")
    assert table.iloc[0]["panel"] == 0
    assert table.iloc[0]["component"] == "Sphere_STL_fuse_1"
    assert table.iloc[0]["cp"] == -0.941342
