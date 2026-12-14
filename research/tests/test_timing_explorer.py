from pathlib import Path

from typer.testing import CliRunner

from flow5bench import cli
from flow5bench.report_data import Run, interval_union
from flow5bench.timing_explorer import TimingTree

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/sphere-report"


def test_explorer_expands_phases_and_preserves_recorded_children():
    run = Run.load(EXAMPLE)
    tree = TimingTree(run)
    phase, depth, _ = tree.rows[0]
    assert phase.title == "Influence matrix"
    assert depth == 0
    assert phase.seconds == interval_union(run.solver_phase_scopes()[phase.title]) / 1e9

    tree.toggle()
    assembly, depth, _ = tree.rows[1]
    assert assembly.title == "Influence matrix assembly"
    assert depth == 1
    tree.move(1)
    tree.toggle()
    assert tree.rows[2][0].title == "Matrix worker block"
    worker, depth, denominator = tree.rows[2]
    assert depth == 2
    assert denominator == assembly.seconds
    content = tree.create_content(100, 20)
    assert f"{worker.seconds / assembly.seconds:.1%}" in content.get_line(2)[0][1]
    assert "class:bar-2" in content.get_line(2)[1][0]
    assert "class:bar-1" in content.get_line(1)[1][0]
    assert "█" in content.get_line(2)[1][1]

    tree.view = "Full tree"
    tree.refresh()
    assert tree.rows[0][0].title == "Sphere driver"
    tree.toggle()
    project_index = next(
        i for i, (node, _, _) in enumerate(tree.rows) if node.title == "Load project"
    )
    project, depth, denominator = tree.rows[project_index]
    assert depth == 1
    assert denominator == tree.rows[0][0].seconds
    assert (
        f"{project.seconds / denominator:.1%}"
        in tree.create_content(56, 20).get_line(project_index)[0][1]
    )
    assert "█" in tree.create_content(56, 20).get_line(project_index)[1][1]

    tree.view = "Phases"
    tree.refresh()
    assert tree.rows[2][0].title == "Matrix worker block"


def test_interactive_inspect_requires_a_terminal():
    result = CliRunner().invoke(cli.app, ["inspect", str(EXAMPLE), "--interactive"])
    assert result.exit_code == 1
    assert "requires an interactive terminal" in result.stderr
