"""A dependency-free terminal menu for the existing benchmark commands."""

from pathlib import Path
from typing import get_args

import typer

from .config import Config, RunSpec, load_config
from .profile import Capture, Mode


def _integer(label: str, *, default: int = 1, maximum: int | None = None) -> int:
    while True:
        value = typer.prompt(label, default=default, type=int)
        if value >= 1 and (maximum is None or value <= maximum):
            return value
        typer.echo(
            f"Enter a number from 1 to {maximum}."
            if maximum
            else "Enter a positive number."
        )


def choose(title: str, options: list[str], *, default: int = 1) -> int:
    typer.echo(f"\n{title}")
    for number, label in enumerate(options, 1):
        typer.echo(f"  {number}. {label}")
    return _integer("Select", default=default, maximum=len(options)) - 1


def _mesh(config: Config) -> int:
    counts = sorted(config.meshes)
    if not counts:
        raise ValueError("No sphere meshes are configured")
    return counts[choose("Sphere mesh", [f"{count:,} panels" for count in counts])]


def _execute(config: Config, spec: RunSpec, mode: Mode, capture: Capture | None = None):
    from .runner import run_case
    from .terminal import render_summary

    if spec.panels >= 5120 and spec.method == "linear":
        typer.echo(
            "The 5,120-panel linear case needs about 1.8 GiB for matrix allocations."
        )
        if not typer.confirm("Start this run?", default=False):
            return
    typer.echo(f"\nRunning {spec.panels:,} panels · {spec.method} · {mode}…")
    directory = run_case(config, spec, instrument=mode, capture=capture)
    typer.echo(render_summary(directory))
    typer.echo(f"Run directory  {directory}")


def _guided_run(config: Config):
    panels = _mesh(config)
    method = (
        "uniform"
        if choose("Panel formulation", ["TriLinear", "TriUniform"])
        else "linear"
    )
    mode: Mode = get_args(Mode)[
        choose(
            "What do you want to measure?",
            [
                "Off — native calculation log only",
                "Timing — elapsed time by solver stage",
                "Statistics — timings, interaction counts, and array summaries",
                "Trace — statistics plus one exported intermediate array",
            ],
            default=2,
        )
    ]
    capture: Capture | None = None
    if mode == "trace":
        captures = list(get_args(Capture))
        if panels > 80:
            captures.remove("matrix_before_lu")
        if panels > 80 or method == "uniform":
            captures.remove("kernel_reference")
        if panels > 5120 or method == "uniform":
            captures.remove("kernel_pairs")
        capture = captures[
            choose(
                "Intermediate to export", [name.replace("_", " ") for name in captures]
            )
        ]
    speed = typer.prompt("Freestream speed (m/s)", default=20.0)
    alpha = typer.prompt("Angle of attack (degrees)", default=0.0)
    threads = _integer("flow5 threads")
    _execute(config, RunSpec(panels, method, speed, alpha, threads), mode, capture)


def _compare(config_path: Path, config: Config):
    from .cli import Benchmark, PanelMethod, sweep

    counts = sorted(config.meshes)[:2]
    if not counts:
        raise ValueError("No sphere meshes are configured")
    typer.echo(
        f"\nCompare TriLinear and TriUniform on {', '.join(map(str, counts))} panels."
    )
    repeat = _integer("Repeats per case")
    from .terminal import format_runs

    completed = sweep(
        Benchmark.sphere,
        method=[PanelMethod.linear, PanelMethod.uniform],
        panels=counts,
        repeat=repeat,
        config=config_path,
        instrument="timing",
    )
    typer.echo(format_runs([path / "manifest.json" for path in completed]))
    typer.echo("Select Browse results for a per-stage report.")


def _browse(config_path: Path, baseline_path: Path):
    from .cli import inspect
    from .terminal import read_json, run_manifests

    roots = {load_config(config_path).runs: config_path}
    if baseline_path.is_file():
        roots[load_config(baseline_path).runs] = baseline_path
    choices = run_manifests(list(roots))[:10]
    if not choices:
        typer.echo("No runs yet. Start a sphere run from the menu.")
        return
    labels = []
    for path in choices:
        info = read_json(path)
        spec = info["spec"]
        mode = info.get("instrumentation", {}).get("mode", "off")
        labels.append(
            f"{spec['panels']:,} panels · {spec['method']} · {mode} · "
            f"{info['status']} · {path.parent.name}"
        )
    selected = choose("Recent runs", [*labels, "Back to main menu"])
    if selected == len(labels):
        return
    directory = choices[selected].parent
    inspect(directory.name, config=roots[directory.parent])
    if typer.confirm("Show detailed records?", default=False):
        inspect(directory.name, config=roots[directory.parent], details=True)


def open_menu(config_path: Path) -> None:
    config = load_config(config_path)
    baseline_path = config_path.with_name("bench-baseline.toml")
    while True:
        action = choose(
            "flow5 sphere benchmarks",
            [
                "Quick start — smallest sphere with stage timings",
                "Configure a sphere run",
                "Compare panel formulations — a small timing sweep",
                "Browse results",
                "Run the compiled-out performance baseline",
                "Exit",
            ],
        )
        try:
            match action:
                case 0:
                    if not config.meshes:
                        raise ValueError("No sphere meshes are configured")
                    _execute(config, RunSpec(min(config.meshes), "linear"), "timing")
                case 1:
                    _guided_run(config)
                case 2:
                    _compare(config_path, config)
                case 3:
                    _browse(config_path, baseline_path)
                case 4:
                    baseline = load_config(baseline_path)
                    _execute(baseline, RunSpec(_mesh(baseline), "linear"), "off")
                case 5:
                    return
        except (OSError, ValueError, RuntimeError) as error:
            typer.echo(str(error), err=True)
        except typer.Exit as error:
            if not error.exit_code:
                return
