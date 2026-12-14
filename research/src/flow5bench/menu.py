"""Interactive benchmark workflow built on the existing CLI commands."""

from pathlib import Path
from typing import get_args

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .config import CaseSpec, Config, RunSpec, load_config
from .experiment import (
    DEFAULT_BASELINE_CONFIG,
    DEFAULT_PROFILE_CONFIG,
    Benchmark,
    Figure,
    PanelMethod,
    SphereSource,
    resolve_case_spec,
)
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


def choose(
    title: str,
    options: list[str] | list[tuple[str, str]],
    *,
    default: int = 1,
    workflow: bool = False,
) -> int:
    console = Console()
    console.print()
    if workflow:
        console.print(
            Panel(
                "Sphere and wing benchmarks\n"
                "[bold cyan]Run[/] a case or sweep  →  [bold cyan]Review[/] timings"
                "  →  [bold cyan]Export[/] results\n"
                "[dim]Use bench COMMAND --help for options and examples.[/]",
                title=title,
                title_align="left",
                border_style="cyan",
                expand=False,
            )
        )
    else:
        console.print(Text(title, style="bold cyan"))
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold cyan", justify="right")
    table.add_column(style="bold")
    table.add_column(style="dim")
    for number, option in enumerate(options, 1):
        label, detail = (option, "") if isinstance(option, str) else option
        table.add_row(str(number), Text(label), Text(detail))
    console.print(table)
    return _integer("Select", default=default, maximum=len(options)) - 1


def _mesh(config: Config) -> int:
    counts = sorted(config.meshes)
    if not counts:
        raise ValueError("No sphere meshes are configured")
    return counts[choose("Sphere mesh", [f"{count:,} panels" for count in counts])]


def _execute(
    config: Config, spec: RunSpec | CaseSpec, mode: Mode, capture: Capture | None = None
):
    from .cli_display import run_with_display, show_run
    from .runner import run_case

    panels = spec.panels if isinstance(spec, RunSpec) else spec.mesh.target_triangles
    method = spec.method if isinstance(spec, RunSpec) else spec.analysis.method
    if panels >= 5120 and method == "linear":
        typer.echo(
            "The 5,120-panel linear case needs about 1.8 GiB for matrix allocations."
        )
        if not typer.confirm("Start this run?", default=False):
            return
    typer.echo(f"\nRunning {panels:,} panels · {method} · {mode}…")
    directory = run_with_display(
        run_case, config, spec, animate=mode != "off", instrument=mode, capture=capture
    )
    show_run(directory)
    typer.echo(f"Run directory  {directory}")
    if mode != "off" and (directory / "raw/profile.jsonl").is_file():
        from .timing_explorer import explore_timings, terminal_available

        if terminal_available() and typer.confirm("Explore timings?", default=False):
            explore_timings(directory)


def _guided_run(config: Config, *, baseline: bool = False):
    benchmark = (Benchmark.sphere, Benchmark.wing)[
        choose("Geometry", ["Sphere", "Rectangular NACA 0012 wing"])
    ]
    panels = (
        _mesh(config)
        if benchmark is Benchmark.sphere
        else _integer("Wing target panels", default=288)
    )
    method = (
        "uniform"
        if choose("Panel formulation", ["TriLinear", "TriUniform"])
        else "linear"
    )
    mode: Mode = (
        "off"
        if baseline
        else get_args(Mode)[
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
    )
    capture: Capture | None = None
    if mode == "trace":
        captures = list(get_args(Capture))
        if panels > 80:
            captures.remove("matrix_before_lu")
        if panels > 80 or method == "uniform" or benchmark is Benchmark.wing:
            captures.remove("kernel_reference")
        if panels > 5120 or method == "uniform":
            captures.remove("kernel_pairs")
        capture = captures[
            choose(
                "Intermediate to export", [name.replace("_", " ") for name in captures]
            )
        ]
    speed = typer.prompt("Freestream speed (m/s)", default=20.0)
    alpha = typer.prompt(
        "Angle of attack (degrees)", default=5.0 if benchmark is Benchmark.wing else 0.0
    )
    threads = _integer("flow5 threads")
    spec = resolve_case_spec(
        config,
        count=panels,
        benchmark=benchmark,
        source=SphereSource.auto,
        radius=1.0,
        center=(0.0, 0.0, 0.0),
        mesh_policy=None,
        method=PanelMethod(method),
        speed=speed,
        alpha=alpha,
        threads=threads,
    )
    _execute(config, spec, mode, capture)


def _sweep(config_path: Path, config: Config, *, baseline: bool = False):
    from .cli import sweep

    counts = sorted(config.meshes)[:2]
    if not counts:
        raise ValueError("No sphere meshes are configured")
    typer.echo(
        f"\nCompare TriLinear and TriUniform on {', '.join(map(str, counts))} panels."
    )
    repeat = _integer("Repeats per case")
    sweep(
        Benchmark.sphere,
        method=[PanelMethod.linear, PanelMethod.uniform],
        panels=counts,
        repeat=repeat,
        config=config_path,
        instrument="off" if baseline else "timing",
    )
    typer.echo("\nOpen Results to inspect, compare, or export the saved runs.")


def _browse(config_path: Path, baseline_path: Path):
    from .cli import inspect
    from .terminal import read_json, run_manifests

    roots = {load_config(config_path).runs: config_path}
    if baseline_path.is_file():
        roots[load_config(baseline_path).runs] = baseline_path
    choices = run_manifests(list(roots))[:10]
    if not choices:
        typer.echo("No runs yet. Start a benchmark from the main menu.")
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
    inspect(str(directory))
    if typer.confirm("\nShow detailed records?", default=False):
        inspect(str(directory), details=True)


def _results(config_path: Path, baseline_path: Path):
    from . import cli

    # Standard CLI lookups include both builds. A custom menu uses its own runs.
    config = (
        None
        if config_path.resolve() == DEFAULT_PROFILE_CONFIG.resolve()
        else config_path
    )
    action = choose(
        "Review and export results",
        [
            ("Inspect latest", "Timings and accuracy for the most recent attempt"),
            ("Browse runs", "Pick a saved run and view detailed measurements"),
            ("Compare latest two", "Review solver and process timings side by side"),
            ("Rerun latest", "Repeat the newest case with its recorded settings"),
            ("Export plot", "Runtime, workflow, convergence, or scaling PNG"),
            ("Build report", "Offline HTML with timings, equations, and validation"),
            ("Export trace", "Open structured profile events in Perfetto"),
            ("Export graph", "Export TriLinear dataflow as Model Explorer JSON"),
            ("Replay system", "Verify a kernel_reference capture with NumPy"),
            ("Time kernels", "Benchmark a saved kernel capture on the baseline build"),
            (
                "Explore timings",
                "Expand phases and scopes from the latest profiled run",
            ),
            ("Back", ""),
        ],
    )
    match action:
        case 0:
            cli.inspect(config=config)
        case 1:
            _browse(config_path, baseline_path)
        case 2:
            cli.compare(config=config)
        case 3:
            cli.rerun(config=config)
        case 4:
            figures = (
                Figure.convergence,
                Figure.runtime,
                Figure.scaling,
                Figure.workflow,
            )
            index = choose(
                "Plot type",
                [
                    ("Convergence", "Sphere pressure error by mesh size"),
                    ("Runtime", "Solver stage durations for one run"),
                    ("Scaling", "Sphere timings from runs with instrumentation off"),
                    ("Workflow", "Scope timings from a saved profile"),
                    ("Back", ""),
                ],
            )
            if index < len(figures):
                cli.plot(figures[index], config=config)
        case 5:
            cli.report(config=config)
        case 6:
            cli.trace(config=config)
        case 7:
            cli.graph(config=config, json_only=True)
        case 8:
            cli.replay_system(config=config)
        case 9:
            cli.kernel(config=baseline_path, run_config=config)
        case 10:
            cli.inspect(config=config, interactive=True)


def open_menu(config_path: Path, *, baseline: bool = False) -> None:
    config = load_config(config_path)
    baseline = baseline or config_path.name == DEFAULT_BASELINE_CONFIG.name
    baseline_path = config_path.with_name(DEFAULT_BASELINE_CONFIG.name)
    while True:
        action = choose(
            "flow5 bench",
            [
                (
                    "Quick start",
                    "Run the smallest sphere with stage timings"
                    if not baseline
                    else "Run the smallest sphere on the clean build",
                ),
                ("Run a case", "Choose geometry, mesh, solver settings, and profiling"),
                ("Run a sweep", "Test TriLinear and TriUniform on small sphere meshes"),
                (
                    "Results",
                    "Inspect, compare, rerun, plot, report, trace, graph, and kernel tools",
                ),
                (
                    "Run a baseline",
                    "Measure a sphere with instrumentation compiled out",
                ),
                ("Exit", ""),
            ],
            workflow=True,
        )
        try:
            match action:
                case 0:
                    if not config.meshes:
                        raise ValueError("No sphere meshes are configured")
                    _execute(
                        config,
                        RunSpec(min(config.meshes), "linear"),
                        "off" if baseline else "timing",
                    )
                case 1:
                    _guided_run(config, baseline=baseline)
                case 2:
                    _sweep(config_path, config, baseline=baseline)
                case 3:
                    _results(config_path, baseline_path)
                case 4:
                    clean = load_config(baseline_path)
                    _execute(clean, RunSpec(_mesh(clean), "linear"), "off")
                case 5:
                    return
        except (OSError, ValueError, RuntimeError) as error:
            typer.echo(str(error), err=True)
        except typer.Exit as error:
            if not error.exit_code:
                return
