"""Command-line entry points for simulations and stored results."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from .config import PotentialBackend, Surface, load_config
from .experiment import (
    DEFAULT_BASELINE_CONFIG,
    DEFAULT_PROFILE_CONFIG,
    Benchmark,
    Figure,
    MeshPolicyOption,
    PanelMethod,
    SphereSource,
    parse_center,
    resolve_case_spec,
    resolve_config_path,
    resolve_result_roots,
    resolve_sweep_specs,
)
from .profile import (
    Capture,
    Mode,
    call_table,
    interaction_counts,
    raw_profile,
    read_profile,
)

# Preserve module-level aliases used by existing tests and callers.
_resolve_case_spec = resolve_case_spec
_result_roots = resolve_result_roots
_parse_center = parse_center

app = typer.Typer(invoke_without_command=True, no_args_is_help=False)


@app.callback()
def main(context: typer.Context):
    """Run and inspect reproducible flow5 sphere experiments."""
    if context.invoked_subcommand is None:
        if sys.stdin.isatty():
            menu()
        else:
            typer.echo(context.get_help())


@app.command()
def menu(
    config: Path = DEFAULT_PROFILE_CONFIG,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Use the clean baseline build (bench-baseline.toml) instead of the profile build.",
        ),
    ] = False,
):
    """Open the guided sphere benchmark menu."""
    from .menu import open_menu

    try:
        open_menu(resolve_config_path(config, baseline=baseline))
    except typer.Abort:
        typer.echo("\nMenu closed")
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def run(
    benchmark: Benchmark,
    panels: Annotated[int | None, typer.Option()] = None,
    target_triangles: Annotated[int | None, typer.Option()] = None,
    source: SphereSource = SphereSource.auto,
    radius: float = 1.0,
    center: str = "0,0,0",
    mesh_policy: MeshPolicyOption | None = None,
    method: PanelMethod = PanelMethod.linear,
    speed: float = 20,
    alpha: Annotated[
        float | None,
        typer.Option(
            help="Angle of attack in degrees. Defaults to 5 for wing and 0 for sphere."
        ),
    ] = None,
    threads: int = 1,
    config: Annotated[
        Path,
        typer.Option(
            help="Config TOML path (defaults to bench.toml, the profiling-enabled build)."
        ),
    ] = DEFAULT_PROFILE_CONFIG,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Use the clean baseline build (bench-baseline.toml) with instrumentation compiled out.",
        ),
    ] = False,
    instrument: Mode = "off",
    capture: Capture | None = None,
    solver_log: bool = False,
    blas_threads: int | None = None,
    potential_backend: PotentialBackend = "reference",
    surface: Annotated[
        Surface, typer.Option(help="Thick Dirichlet panels or thin wing panels.")
    ] = "thick",
    span: Annotated[float | None, typer.Option(help="Wing span in metres.")] = None,
    chord: Annotated[float | None, typer.Option(help="Wing chord in metres.")] = None,
    wake_streamwise_panels: Annotated[int | None, typer.Option(min=1)] = None,
    profile_counters: Annotated[
        bool | None, typer.Option("--profile-counters/--no-profile-counters")
    ] = None,
    profile_array_stats: Annotated[
        bool | None, typer.Option("--profile-array-stats/--no-profile-array-stats")
    ] = None,
    profile_depth: Annotated[int | None, typer.Option(min=0, max=100)] = None,
    profile_stage: Annotated[list[str] | None, typer.Option()] = None,
    live: Annotated[
        bool,
        typer.Option("--live/--no-live", help="Animate profiled runs on a terminal."),
    ] = True,
):
    """Run one operating point."""
    from .cli_display import run_with_display, show_run
    from .runner import run_case

    try:
        if (
            panels is not None
            and target_triangles is not None
            and panels != target_triangles
        ):
            raise ValueError(
                "Pass either --panels or --target-triangles, not conflicting values"
            )
        count = target_triangles if target_triangles is not None else panels
        if count is None:
            raise ValueError("Specify --target-triangles or --panels")
        settings = load_config(resolve_config_path(config, baseline=baseline))
        spec = resolve_case_spec(
            settings,
            count=count,
            benchmark=benchmark,
            source=source,
            radius=radius,
            center=parse_center(center),
            mesh_policy=mesh_policy,
            method=method,
            speed=speed,
            alpha=alpha,
            threads=threads,
            potential_backend=potential_backend,
            surface=surface,
            span=span,
            chord=chord,
            wake_streamwise_panels=wake_streamwise_panels,
        )
        directory = run_with_display(
            run_case,
            settings,
            spec,
            animate=live and not baseline and instrument != "off",
            instrument=instrument,
            capture=capture,
            quiet_solver=not solver_log,
            blas_threads=blas_threads,
            profile_counters=profile_counters,
            profile_array_stats=profile_array_stats,
            profile_depth=profile_depth,
            profile_stages=tuple(profile_stage or ()),
        )
        show_run(directory)
        typer.echo(directory)
    except (OSError, ValueError, RuntimeError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def sweep(
    benchmark: Benchmark,
    method: Annotated[list[PanelMethod] | None, typer.Option()] = None,
    panels: Annotated[list[int] | None, typer.Option()] = None,
    target_triangles: Annotated[list[int] | None, typer.Option()] = None,
    source: SphereSource = SphereSource.auto,
    radius: float = 1.0,
    center: str = "0,0,0",
    mesh_policy: MeshPolicyOption | None = None,
    speed: Annotated[list[float] | None, typer.Option()] = None,
    alpha: Annotated[list[float] | None, typer.Option()] = None,
    threads: Annotated[list[int] | None, typer.Option()] = None,
    repeat: int = 1,
    config: Annotated[
        Path,
        typer.Option(
            help="Config TOML path (defaults to bench.toml, the profiling-enabled build)."
        ),
    ] = DEFAULT_PROFILE_CONFIG,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Use the clean baseline build (bench-baseline.toml) with instrumentation compiled out.",
        ),
    ] = False,
    instrument: Mode = "off",
    solver_log: bool = False,
    blas_threads: int | None = None,
    potential_backend: PotentialBackend = "reference",
    surface: Annotated[
        Surface, typer.Option(help="Thick Dirichlet panels or thin wing panels.")
    ] = "thick",
    span: Annotated[float | None, typer.Option(help="Wing span in metres.")] = None,
    chord: Annotated[float | None, typer.Option(help="Wing chord in metres.")] = None,
    wake_streamwise_panels: Annotated[int | None, typer.Option(min=1)] = None,
):
    """Run a Cartesian product of benchmark cases sequentially."""
    from .cli_display import show_cases
    from .runner import run_case

    try:
        settings = load_config(resolve_config_path(config, baseline=baseline))
        if instrument == "trace":
            raise ValueError("Use bench run with --capture for an explicit trace")
        if panels and target_triangles:
            raise ValueError("Pass either --panels or --target-triangles in a sweep")
        default_counts = (
            sorted(settings.meshes) if benchmark is Benchmark.sphere else [128, 512]
        )
        counts = target_triangles or panels or default_counts
        if repeat < 1 or not counts:
            raise ValueError(
                "Sweep requires a positive repeat count and target triangle counts"
            )
        specs = resolve_sweep_specs(
            settings,
            counts=counts,
            benchmark=benchmark,
            source=source,
            radius=radius,
            center=parse_center(center),
            mesh_policy=mesh_policy,
            methods=method,
            speeds=speed,
            alphas=alpha,
            threads=threads,
            potential_backend=potential_backend,
            surface=surface,
            span=span,
            chord=chord,
            wake_streamwise_panels=wake_streamwise_panels,
        )
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    failed = False
    completed = []
    for spec in specs:
        for _ in range(repeat):
            try:
                directory = run_case(
                    settings,
                    spec,
                    instrument=instrument,
                    quiet_solver=not solver_log,
                    blas_threads=blas_threads,
                )
                completed.append(directory)
                typer.echo(directory)
            except (OSError, ValueError, RuntimeError) as error:
                typer.echo(str(error), err=True)
                failed = True
    if completed:
        show_cases(completed, title="Sweep results")
    if failed:
        raise typer.Exit(1)
    return completed


@app.command("replay-system")
def replay_system(run: Path):
    """Independently replay the unit-x system from a stored kernel-reference run."""
    from .reference import analyze_reference

    try:
        manifest = json.loads((run / "manifest.json").read_text())
        if manifest.get("instrumentation", {}).get("capture") != "kernel_reference":
            raise ValueError("Expected a kernel_reference run")
        raw = run / "raw"
        _, checks = analyze_reference(
            raw,
            read_profile(raw / "profile.jsonl", "trace"),
            manifest["actual_triangles"],
            manifest["numerical_settings"],
        )
        typer.echo(json.dumps(checks, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def kernel(
    run: Path,
    output: Path = Path("runs/kernel-benchmark.json"),
    repetitions: Annotated[int, typer.Option(min=1)] = 5,
    config: Path = DEFAULT_BASELINE_CONFIG,
):
    """Benchmark the FP64 kernels from a kernel-reference run."""
    from .kernels import benchmark_kernels

    try:
        benchmark_kernels(load_config(config), run.resolve(), output, repetitions)
        typer.echo(output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def plot(
    figure: Figure,
    output: Path | None = None,
    config: Path = DEFAULT_PROFILE_CONFIG,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Read runs from the clean baseline config (bench-baseline.toml).",
        ),
    ] = False,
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
        root = load_config(resolve_config_path(config, baseline=baseline)).runs
        if figure is Figure.workflow:
            if run_id is None:
                raise ValueError("Workflow requires --run-id")
            image = workflow_plot(read_profile(raw_profile(root, run_id)))
            destination = output or Path("workflow.png")
            image.savefig(destination, dpi=180)
            typer.echo(destination)
            return
        runs = load_runs(
            root,
            include_instrumented=figure is not Figure.scaling,
            benchmark=None if figure is Figure.runtime else "sphere",
            potential_backend=None if run_id is not None else "reference",
        )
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
def runs(
    limit: Annotated[int, typer.Option(min=1)] = 10,
    config: Path | None = None,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="List only runs from the clean baseline config (bench-baseline.toml).",
        ),
    ] = False,
):
    """List recent runs, including their build, mode and process wall time."""
    from .terminal import format_runs, run_manifests

    try:
        selected = resolve_config_path(config, baseline=True) if baseline else config
        paths = run_manifests(_result_roots(selected))
        if not paths:
            raise ValueError("No runs found")
        typer.echo(format_runs(paths[:limit]))
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def inspect(
    run_id: Annotated[str | None, typer.Argument()] = None,
    config: Path | None = None,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Inspect runs from the clean baseline config (bench-baseline.toml).",
        ),
    ] = False,
    details: bool = False,
):
    """Show timings and accuracy for a stored run, defaulting to the latest."""
    from .terminal import render_summary, run_manifests

    try:
        selected = resolve_config_path(config, baseline=True) if baseline else config
        paths = run_manifests(_result_roots(selected), run_id)
        if not paths:
            raise ValueError(f"No run found: {run_id}" if run_id else "No runs found")
        directory = paths[0].parent
        typer.echo(render_summary(directory))
        if not details:
            return

        path = directory / "raw/profile.jsonl"
        if not path.is_file():
            typer.echo(f"Original log: {directory / 'raw/benchmark.log'}")
            return
        rows = read_profile(path)
        table = call_table(rows)
        typer.echo("\nScope durations by lane")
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


def _artifact_run(value: str, config: Path | None) -> Path:
    from .terminal import run_manifests

    path = Path(value)
    if (path / "manifest.json").is_file():
        return path.resolve()
    matches = run_manifests(_result_roots(config), value)
    if len(matches) != 1:
        raise ValueError(f"Expected one run matching {value}")
    return matches[0].parent.resolve()


@app.command()
def trace(run_id: str, output: Path | None = None, config: Path | None = None):
    """Export a saved profile as a Perfetto-compatible Chrome trace."""
    from .trace import export_trace

    try:
        run = _artifact_run(run_id, config)
        path = export_trace(run, output or run / "trace.perfetto.json")
        typer.echo(path)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def compare(
    reference: str,
    candidate: str,
    config: Path | None = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
):
    """Compare solver and process timings for two recorded runs."""
    from .cli_display import compare_runs

    try:
        compare_runs(
            _artifact_run(reference, config),
            _artifact_run(candidate, config),
            json_output=json_output,
        )
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def graph(
    run_id: str,
    output: Path | None = None,
    config: Path | None = None,
    visualizer: Path | None = None,
    json_only: bool = typer.Option(
        False, help="Export Model Explorer JSON without the viewer."
    ),
):
    """Explore the TriLinear numerical dataflow in Model Explorer."""
    from .computation_graph import VISUALIZER, export_computation_graph, write_explorer
    from .report_data import Run

    try:
        run = _artifact_run(run_id, config)
        target = output or run / "report.graph.html"
        if target.suffix != (".json" if json_only else ".html"):
            raise ValueError(
                "Use a .json output with --json-only or a .html output for the viewer"
            )
        model, timing = export_computation_graph(
            Run.load(run), target.with_suffix(".json")
        )
        if json_only:
            typer.echo(model)
            typer.echo(timing)
        else:
            report = run / "report.html"
            trace_path = run / "report.perfetto.json"
            typer.echo(
                write_explorer(
                    model,
                    timing,
                    target,
                    visualizer or VISUALIZER,
                    report if report.is_file() else None,
                    trace_path if trace_path.is_file() else None,
                )
            )
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command()
def report(
    run_id: str,
    output: Path | None = None,
    compare: str | None = None,
    config: Path | None = None,
    depth: Annotated[
        int, typer.Option(min=0, help="Increase the report table-of-contents depth.")
    ] = 1,
):
    """Write offline timings, formulas, validation and a Model Explorer graph export."""
    from .report import write_report

    try:
        run = _artifact_run(run_id, config)
        other = _artifact_run(compare, config) if compare else None
        typer.echo(write_report(run, output or run / "report.html", other, depth))
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
