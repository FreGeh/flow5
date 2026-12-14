from pathlib import Path

from flow5bench.computation_graph import computation_graph
from flow5bench.report_data import Run


def test_wing_graph_distinguishes_dependencies_and_scope_measurements():
    run = Run.load(Path(__file__).parents[1] / "examples/wing-report")
    graph, data = computation_graph(run)
    nodes = {node["id"]: node for node in graph["nodes"]}

    def parents(node):
        return {edge["sourceNodeId"] for edge in nodes[node]["incomingEdges"]}

    assert parents("rhs") == {"mesh"}
    assert parents("wake") == {"body", "wake_mesh"}
    assert parents("solve") == {"lu", "rhs"}
    assert nodes["pairs"]["namespace"] == nodes["body"]["namespace"]
    assert {"key": "Recorded operator", "value": "Normal velocity"} in nodes["pairs"][
        "attrs"
    ]
    results = data[graph["id"]]["results"]
    assert "pairs" not in results
    assert "mesh" not in results
    assert results["body"]["value"] == 34.467159
    assert results["wake"]["value"] == 66.759478
