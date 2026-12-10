"""Command-line entry points for simulations and stored results."""

from enum import Enum
from itertools import product
from pathlib import Path
from typing import Annotated

import typer

from .config import RunSpec, load_config
from .profile import (
    Capture,
    Mode,
    call_table,
    interaction_counts,
    raw_profile,
    read_profile,
)

app = typer.Typer(no_args_is_help=True)


class Benchmark(str, Enum):
    sphere = "sphere"


class PanelMethod(str, Enum):
    linear = "linear"
    uniform = "uniform"


class Figure(str, Enum):
    convergence = "convergence"
    runtime = "runtime"
    scaling = "scaling"
    workflow = "workflow"


@app.command()
def run(
    benchmark: Benchmark,
    panels: int = typer.Option(...),
    method: PanelMethod = PanelMethod.linear,
    speed: float = 20,
    alpha: float = 0,
    threads: int = 1,
    config: Path = Path("bench.toml"),
    instrument: Mode = "off",
    capture: Capture | None = None,
):
    """Run one operating point."""
    from .runner import run_case

    try:
        typer.echo(
            run_case(
                load_config(config),
                RunSpec(
                    panels,
                    "linear" if method is PanelMethod.linear else "uniform",
                    speed,
                    alpha,
                    threads,
                ),
                instrument=instrument,
                capture=capture,
            )
        )
    except (OSError, ValueError, RuntimeError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def sweep(
    benchmark: Benchmark,
    method: Annotated[list[PanelMethod] | None, typer.Option()] = None,
    panels: Annotated[list[int] | None, typer.Option()] = None,
    speed: Annotated[list[float] | None, typer.Option()] = None,
    alpha: Annotated[list[float] | None, typer.Option()] = None,
    threads: Annotated[list[int] | None, typer.Option()] = None,
    repeat: int = 1,
    config: Path = Path("bench.toml"),
):
    """Run a Cartesian product of sphere cases sequentially."""
    from .runner import run_case

    try:
        settings = load_config(config)
        counts = panels or sorted(settings.meshes)
        if repeat < 1 or not counts or set(counts) - settings.meshes.keys():
            raise ValueError(
                "Sweep requires a positive repeat count and configured sphere meshes"
            )
        specs = [
            RunSpec(
                count,
                "linear" if model is PanelMethod.linear else "uniform",
                velocity,
                angle,
                limit,
            )
            for count, model, velocity, angle, limit in product(
                counts,
                method or [PanelMethod.linear],
                speed or [20.0],
                alpha or [0.0],
                threads or [1],
            )
        ]
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    failed = False
    for spec in specs:
        for _ in range(repeat):
            try:
                typer.echo(run_case(settings, spec))
            except (OSError, ValueError, RuntimeError) as error:
                typer.echo(str(error), err=True)
                failed = True
    if failed:
        raise typer.Exit(1)


@app.command()
def plot(
    figure: Figure,
    output: Path | None = None,
    config: Path = Path("bench.toml"),
    run_id: str | None = None,
):
    """Save a figure from completed runs."""
    from .plots import (
        convergence_plot,
        load_runs,
        runtime_plot,
        scaling_plot,
        workflow_plot,
    )

    try:
        root = load_config(config).runs
        if figure is Figure.workflow:
            if run_id is None:
                raise ValueError("Workflow requires --run-id")
            image = workflow_plot(read_profile(raw_profile(root, run_id)))
            destination = output or Path("workflow.png")
            image.savefig(destination, dpi=180)
            typer.echo(destination)
            return
        runs = load_runs(root, include_instrumented=figure is not Figure.scaling)
        if run_id is not None and figure is not Figure.runtime:
            raise ValueError("--run-id applies to runtime and workflow figures")
        match figure:
            case Figure.convergence:
                image = convergence_plot(runs)
            case Figure.runtime:
                candidates = (
                    runs
                    if run_id is None
                    else runs[runs["run"].map(lambda p: p.name == run_id)]
                )
                if candidates.empty:
                    raise ValueError(f"No completed run with ID {run_id}")
                case = candidates.iloc[-1]
                image = runtime_plot(
                    case["stages"],
                    f"{case['method'].capitalize()} · {case['panels']:,} panels · {case['alpha']:g}° · {case['instrument']}",
                )
            case Figure.scaling:
                image = scaling_plot(runs)
        destination = output or Path(f"{figure.value}.png")
        image.savefig(destination, dpi=180)
        typer.echo(destination)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def inspect(run_id: str, config: Path = Path("bench.toml")):
    """Print measured scopes, interaction counts, and captured objects."""
    try:
        rows = read_profile(raw_profile(load_config(config).runs, run_id))
        table = call_table(rows)
        typer.echo(
            table[["path", "lane", "elapsed_ms", "self_lane_ms"]].to_string(index=False)
        )
        counts = interaction_counts(rows)
        if counts:
            typer.echo(counts)
        for row in rows:
            if row["kind"] in {"array", "routine"}:
                typer.echo(row)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
