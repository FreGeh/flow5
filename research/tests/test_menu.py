from typer.testing import CliRunner

from flow5bench import cli, menu


def test_menu_reprompts_for_invalid_choice_and_exits():
    result = CliRunner().invoke(cli.app, ["menu"], input="7\n6\n")
    assert result.exit_code == 0
    assert "Quick start" in result.stdout
    assert "Enter a number from 1 to 6" in result.stdout


def test_guided_menu_selects_uniform_statistics(monkeypatch):
    cases = []
    monkeypatch.setattr(
        menu,
        "_execute",
        lambda config, spec, mode, capture=None: cases.append((spec, mode, capture)),
    )
    result = CliRunner().invoke(cli.app, ["menu"], input="2\n1\n2\n2\n3\n25\n5\n2\n6\n")
    assert result.exit_code == 0
    assert len(cases) == 1
    spec, mode, capture = cases[0]
    assert (
        spec.mesh.target_triangles,
        spec.analysis.method,
        spec.analysis.speed,
        spec.analysis.alpha,
        spec.analysis.threads,
    ) == (
        320,
        "uniform",
        25,
        5,
        2,
    )
    assert (mode, capture) == ("statistics", None)


def test_results_menu_can_compare_latest_runs(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "compare", lambda **options: calls.append(options))
    result = CliRunner().invoke(cli.app, ["menu"], input="4\n3\n6\n")
    assert result.exit_code == 0, result.output
    assert calls == [{"config": None}]
