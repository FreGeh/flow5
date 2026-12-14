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


def test_repeated_nested_scopes_and_concurrent_workers(tmp_path):
    import json

    from flow5bench.terminal import _profile_timing

    def scope(id_, parent, stage, start, elapsed, lane=0, *, name=None):
        return {
            "kind": "scope",
            "id": id_,
            "parent": parent,
            "stage_id": stage,
            "name": name or stage,
            "start_ns": start * 1_000_000,
            "elapsed_ns": elapsed * 1_000_000,
            "self_lane_ns": elapsed * 1_000_000,
            "lane": lane,
        }

    rows = [
        scope(1, 0, "plane_task", 0, 100),
        scope(2, 1, "influence_matrix", 0, 40),
        scope(3, 2, "worker", 0, 30, 1, name="worker_a"),
        scope(4, 3, "pack", 0, 10, 1),
        scope(5, 2, "worker", 10, 20, 2, name="worker_b"),
        scope(6, 5, "pack", 10, 15, 2),
        scope(7, 1, "influence_matrix", 50, 40),
        scope(8, 7, "worker", 50, 10, 1),
        scope(9, 8, "pack", 50, 5, 1),
        scope(10, 1, "unit_rhs", 90, 10),
        scope(11, 10, "worker", 90, 10, 1),
    ]
    (tmp_path / "manifest.json").write_text(
        json.dumps({"wall_seconds": 0.125, "solver_seconds": 0.1})
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    profile = raw / "profile.jsonl"
    original = "\n".join(
        json.dumps(row) for row in ({"schema_version": 1, "mode": "timing"}, *rows)
    )
    profile.write_text(original)
    run = Run.load(tmp_path)
    tree = TimingTree(run)

    # The phase and full-tree views agree on the repeated logical subtree.
    tree.toggle()
    phase_assembly = tree.rows[1][0]
    tree.view = "Full tree"
    tree.refresh()
    tree.toggle()
    assembly = tree.rows[1][0]
    assert assembly.durations == phase_assembly.durations == (40_000_000, 40_000_000)
    assert len(tree.rows) == 3  # task, assembly, RHS

    tree.move(1)
    tree.toggle()
    worker, depth, parent_seconds = tree.rows[2]
    assert (worker.title, depth, parent_seconds) == ("Worker", 2, 0.08)
    assert worker.seconds == 0.04  # [0,30] union [10,30] union [50,60]
    assert worker.total_seconds == 0.06
    assert worker.durations == (30_000_000, 20_000_000, 10_000_000)
    assert tree.rows[3][0].title == "Unit right-hand sides"
    assert len(tree.rows[3][0].children[0].scopes) == 1

    tree.move(1)
    tree.toggle()
    pack = tree.rows[3][0]
    assert pack.seconds == 0.03
    assert pack.durations == (10_000_000, 15_000_000, 5_000_000)
    details = (
        "40.000 ms wall (50.0% of parent) · 3 calls · total 60.000 ms · "
        "mean 20.000 ms · min 10.000 ms · max 30.000 ms"
    )
    assert details in tree.details()
    summary = "\n".join(_profile_timing(run.profile, 0.125))
    assert summary.count("Worker  ") == 2  # one row per logical parent
    assert "Worker  40.000 ms wall (50.0%) · " + details.split(" · ", 1)[1] in summary

    tree.toggle(invocations=True)
    assert [row[0].title for row in tree.rows[3:6]] == [
        "Invocation #3",
        "Invocation #5",
        "Invocation #8",
    ]
    tree.move(2)
    tree.toggle()
    assert tree.rows[5][0].title == "Pack"
    assert tree.rows[5][0].durations == (15_000_000,)
    assert profile.read_text() == original
