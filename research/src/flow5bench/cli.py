"""Command-line entry points for simulations and stored results."""

import json
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

from .config import (
    IntegrationMethod,
    MatrixPrecision,
    PotentialBackend,
    Surface,
    load_config,
)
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
    read_profile,
)

# Preserve module-level aliases used by existing tests and callers.
_resolve_case_spec = resolve_case_spec
_result_roots = resolve_result_roots
_parse_center = parse_center

app = typer.Typer(
    invoke_without_command=True,
    no_args_is_help=False,
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog="Start with bench menu, or use bench COMMAND --help for options.",
)
RUN = "1. Run benchmarks"
RESULTS = "2. Review results"
EXPORT = "3. Export and investigate"
RunArgument = Annotated[
    str | None,
    typer.Argument(help="Run ID or directory. Omit to use the latest eligible run."),
]
RunConfig = Annotated[
    Path | None,
    typer.Option(
        help="Find runs in this config's results directory. Defaults to both standard run directories."
    ),
]


@app.callback()
def main(context: typer.Context):
    """Run, compare, and analyze flow5 sphere and wing benchmarks."""
    if context.invoked_subcommand is None:
        if sys.stdin.isatty():
            menu()
        else:
            typer.echo(context.get_help())


@app.command(rich_help_panel=RUN)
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
    """Open the interactive workflow for benchmarks and results."""
    from .menu import open_menu

    try:
        open_menu(resolve_config_path(config, baseline=baseline), baseline=baseline)
    except typer.Abort:
        typer.echo("\nMenu closed")
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


def _numerics(settings, options):
    return replace(
        settings.numerics,
        **{
            key: options[key]
            for key in settings.numerics.__dataclass_fields__
            if options.get(key) is not None
        },
    )


def _wing_mesh_count(numerics, surface: Surface) -> int | None:
    nx, ny = numerics.chordwise_panels, numerics.spanwise_panels
    if nx is None or ny is None:
        return None
    return 4 * nx * ny if surface == "thin" else 8 * nx * ny + 4 * (nx - 1)


@app.command(
    rich_help_panel=RUN,
    epilog="Example: bench run sphere --panels 80 --instrument timing",
)
def run(
    benchmark: Annotated[Benchmark, typer.Argument(help="Geometry to simulate.")],
    panels: Annotated[int | None, typer.Option(help="Requested panel count.")] = None,
    target_triangles: Annotated[
        int | None, typer.Option(help="Alias for --panels.")
    ] = None,
    source: Annotated[
        SphereSource,
        typer.Option(
            help="Sphere geometry source. Auto uses a fixture when available."
        ),
    ] = SphereSource.auto,
    radius: Annotated[
        float, typer.Option(help="Generated sphere radius in metres.")
    ] = 1.0,
    center: Annotated[
        str, typer.Option(help="Generated sphere center as x,y,z in metres.")
    ] = "0,0,0",
    mesh_policy: MeshPolicyOption | None = None,
    method: Annotated[
        PanelMethod, typer.Option(help="Choose TriLinear or TriUniform panels.")
    ] = PanelMethod.linear,
    speed: Annotated[float, typer.Option(help="Freestream speed in m/s.")] = 20,
    alpha: Annotated[
        float | None,
        typer.Option(
            help="Angle of attack in degrees. Defaults to 5 for wing and 0 for sphere."
        ),
    ] = None,
    threads: Annotated[int, typer.Option(help="Solver assembly threads.")] = 1,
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
    instrument: Annotated[
        Mode | None,
        typer.Option(
            help="Profiling level. Defaults to timing with bench.toml and off with other builds."
        ),
    ] = None,
    capture: Annotated[
        Capture | None,
        typer.Option(help="Intermediate data to save with --instrument trace."),
    ] = None,
    solver_log: Annotated[
        bool, typer.Option(help="Show native solver progress and diagnostics.")
    ] = False,
    blas_threads: Annotated[
        int | None,
        typer.Option(help="Override the BLAS thread limit for factorization."),
    ] = None,
    potential_backend: Annotated[
        PotentialBackend | None,
        typer.Option(help="Legacy alias for selecting the doublet kernel."),
    ] = None,
    kernel: Annotated[
        list[str] | None,
        typer.Option(
            help="Select KIND=IMPLEMENTATION. Repeat for doublet, source, and quadrature."
        ),
    ] = None,
    surface: Annotated[
        Surface, typer.Option(help="Thick Dirichlet panels or thin wing panels.")
    ] = "thick",
    span: Annotated[float | None, typer.Option(help="Wing span in metres.")] = None,
    chord: Annotated[float | None, typer.Option(help="Wing chord in metres.")] = None,
    wake_streamwise_panels: Annotated[int | None, typer.Option(min=1)] = None,
    quadrature_order: Annotated[int | None, typer.Option(min=1, max=8)] = None,
    integration_method: IntegrationMethod | None = None,
    matrix_precision: MatrixPrecision | None = None,
    far_field_threshold: float | None = None,
    wake_length: Annotated[
        float | None, typer.Option(help="Wake length in reference chord lengths.")
    ] = None,
    wake_growth: float | None = None,
    chordwise_panels: Annotated[int | None, typer.Option(min=2)] = None,
    spanwise_panels: Annotated[
        int | None, typer.Option(min=1, help="Spanwise panels per half-wing.")
    ] = None,
    operating_alpha: Annotated[
        list[float] | None,
        typer.Option(
            help="Additional angle sharing the same factorization. Repeat for more angles."
        ),
    ] = None,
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
    """Run a sphere or wing case and save its results.

    Use --instrument timing for solver stage timings, statistics for counters
    and array summaries, or trace with --capture to save intermediate data.
    Use --baseline for a build with instrumentation compiled out.
    """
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
        config_path = resolve_config_path(config, baseline=baseline)
        if instrument is None:
            instrument = (
                "timing"
                if config_path.resolve() == DEFAULT_PROFILE_CONFIG.resolve()
                else "off"
            )
        settings = load_config(config_path)
        numerics = _numerics(settings, locals())
        if count is None and benchmark is Benchmark.wing:
            count = _wing_mesh_count(numerics, surface)
        if count is None:
            raise ValueError("Specify --target-triangles or --panels")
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
            kernels=settings.kernels.with_overrides(kernel, potential_backend),
            surface=surface,
            span=span,
            chord=chord,
            wake_streamwise_panels=wake_streamwise_panels,
            numerics=numerics,
            additional_alphas=tuple(operating_alpha or ()),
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


@app.command(
    rich_help_panel=RUN,
    epilog="Example: bench sweep sphere --panels 80 --panels 320 --instrument timing",
)
def sweep(
    benchmark: Annotated[Benchmark, typer.Argument(help="Geometry to simulate.")],
    method: Annotated[list[PanelMethod] | None, typer.Option()] = None,
    panels: Annotated[list[int] | None, typer.Option()] = None,
    target_triangles: Annotated[list[int] | None, typer.Option()] = None,
    source: Annotated[
        SphereSource,
        typer.Option(
            help="Sphere geometry source. Auto uses a fixture when available."
        ),
    ] = SphereSource.auto,
    radius: Annotated[
        float, typer.Option(help="Generated sphere radius in metres.")
    ] = 1.0,
    center: Annotated[
        str, typer.Option(help="Generated sphere center as x,y,z in metres.")
    ] = "0,0,0",
    mesh_policy: MeshPolicyOption | None = None,
    speed: Annotated[list[float] | None, typer.Option()] = None,
    alpha: Annotated[list[float] | None, typer.Option()] = None,
    threads: Annotated[list[int] | None, typer.Option()] = None,
    repeat: Annotated[int, typer.Option(help="Samples to collect for each case.")] = 1,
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
    instrument: Annotated[
        Mode, typer.Option(help="Profiling level for the solver.")
    ] = "off",
    solver_log: Annotated[
        bool, typer.Option(help="Show native solver progress and diagnostics.")
    ] = False,
    blas_threads: Annotated[
        int | None,
        typer.Option(help="Override the BLAS thread limit for factorization."),
    ] = None,
    potential_backend: Annotated[
        PotentialBackend | None,
        typer.Option(help="Legacy alias for selecting the doublet kernel."),
    ] = None,
    kernel: Annotated[
        list[str] | None,
        typer.Option(
            help="Select KIND=IMPLEMENTATION. Repeat for doublet, source, and quadrature."
        ),
    ] = None,
    surface: Annotated[
        Surface, typer.Option(help="Thick Dirichlet panels or thin wing panels.")
    ] = "thick",
    span: Annotated[float | None, typer.Option(help="Wing span in metres.")] = None,
    chord: Annotated[float | None, typer.Option(help="Wing chord in metres.")] = None,
    wake_streamwise_panels: Annotated[int | None, typer.Option(min=1)] = None,
    quadrature_order: Annotated[int | None, typer.Option(min=1, max=8)] = None,
    integration_method: IntegrationMethod | None = None,
    matrix_precision: MatrixPrecision | None = None,
    far_field_threshold: float | None = None,
    wake_length: Annotated[
        float | None, typer.Option(help="Wake length in reference chord lengths.")
    ] = None,
    wake_growth: float | None = None,
    chordwise_panels: Annotated[int | None, typer.Option(min=2)] = None,
    spanwise_panels: Annotated[
        int | None, typer.Option(min=1, help="Spanwise panels per half-wing.")
    ] = None,
    operating_alpha: Annotated[
        list[float] | None,
        typer.Option(
            help="Additional angle sharing the same factorization. Repeat for more angles."
        ),
    ] = None,
):
    """Run every combination of the selected benchmark settings.

    Repeat --panels, --method, --alpha, --speed, or --threads to vary that
    setting. Use --repeat to collect multiple samples of every combination.
    """
    from .cli_display import show_cases, show_run
    from .runner import run_case

    try:
        settings = load_config(resolve_config_path(config, baseline=baseline))
        numerics = _numerics(settings, locals())
        if instrument == "trace":
            raise ValueError("Use bench run with --capture for an explicit trace")
        if panels and target_triangles:
            raise ValueError("Pass either --panels or --target-triangles in a sweep")
        explicit_mesh = _wing_mesh_count(numerics, surface)
        if benchmark is Benchmark.sphere:
            default_counts = sorted(settings.meshes)
        elif explicit_mesh is not None:
            default_counts = [explicit_mesh]
            if len(target_triangles or panels or ()) > 1:
                raise ValueError(
                    "An explicit chordwise/spanwise mesh defines one resolution"
                )
        else:
            default_counts = [128, 512]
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
            kernels=settings.kernels.with_overrides(kernel, potential_backend),
            surface=surface,
            span=span,
            chord=chord,
            wake_streamwise_panels=wake_streamwise_panels,
            numerics=numerics,
            additional_alphas=tuple(operating_alpha or ()),
        )
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    failed = False
    completed = []
    for _ in range(repeat):
        for spec in specs:
            try:
                directory = run_case(
                    settings,
                    spec,
                    instrument=instrument,
                    quiet_solver=not solver_log,
                    blas_threads=blas_threads,
                )
                if instrument != "off":
                    show_run(directory)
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


@app.command(rich_help_panel=RUN)
def rerun(
    run_ids: Annotated[
        list[str] | None,
        typer.Argument(
            help="Run IDs or directories. Defaults to the latest rerunnable case."
        ),
    ] = None,
    repeat: Annotated[int, typer.Option(min=1)] = 1,
    config: RunConfig = None,
):
    """Repeat the latest saved case or rerun explicit cases in alternating order.

    With --config, load the solver and saved runs from that TOML. Otherwise
    each run is repeated with its recorded build mode's standard config.
    """
    from .cli_display import show_cases, show_run
    from .experiment import restore_case
    from .runner import run_case
    from .terminal import read_json

    try:
        cases = []
        directories = (
            [_artifact_run(run_id, config) for run_id in run_ids]
            if run_ids
            else [
                _artifact_run(
                    None,
                    config,
                    accepts=lambda _, data: "analysis" in data,
                    kind="run with resolved analysis settings",
                )
            ]
        )
        for directory in directories:
            manifest = read_json(directory / "manifest.json")
            baseline = manifest.get("solver_build", {}).get("mode") == "baseline"
            settings = load_config(
                config or resolve_config_path(None, baseline=baseline)
            )
            cases.append((settings, restore_case(manifest), manifest))
        completed = []
        for index in range(repeat):
            order = cases if index % 2 == 0 else reversed(cases)
            for settings, case, manifest in order:
                profile = manifest["instrumentation"]
                mode = profile["mode"]
                path = run_case(
                    settings,
                    case,
                    instrument=mode,
                    capture=profile["capture"],
                    quiet_solver=manifest["quiet_solver"],
                    blas_threads=manifest.get("requested_blas_threads"),
                    profile_counters=profile["counters"] if mode != "off" else None,
                    profile_array_stats=profile["array_statistics"]
                    if mode != "off"
                    else None,
                    profile_depth=profile["max_depth"] if mode != "off" else None,
                    profile_stages=tuple(profile["stages"]),
                )
                if mode != "off":
                    show_run(path)
                completed.append(path)
                typer.echo(path)
        show_cases(completed, title="Repeated cases")
    except (OSError, ValueError, RuntimeError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command(rich_help_panel=RESULTS)
def runs(
    limit: Annotated[int, typer.Option(min=1)] = 10,
    config: RunConfig = None,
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


@app.command(rich_help_panel=RESULTS)
def inspect(
    run_id: Annotated[
        str | None,
        typer.Argument(
            help="Run ID or directory. Defaults to the latest attempt, including failures."
        ),
    ] = None,
    config: RunConfig = None,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Inspect runs from the clean baseline config (bench-baseline.toml).",
        ),
    ] = False,
    details: Annotated[
        bool,
        typer.Option(
            help="Show profile scope durations, counters and array summaries."
        ),
    ] = False,
    interactive: Annotated[
        bool,
        typer.Option(
            "--interactive", "-i", help="Explore expandable timings in the terminal."
        ),
    ] = False,
):
    """Show timings and accuracy for a stored run, defaulting to the latest."""
    from .terminal import render_summary

    try:
        selected = resolve_config_path(config, baseline=True) if baseline else config
        if interactive:
            from .timing_explorer import explore_timings

            if details:
                raise ValueError("Choose --interactive or --details.")
            directory = _artifact_run(
                run_id,
                selected,
                accepts=_has_profile,
                kind="profiled run",
            )
            explore_timings(directory)
            return
        directory = _artifact_run(run_id, selected, include_failed=True)
        typer.echo(render_summary(directory))
        if not details:
            return

        path = directory / "raw/profile.jsonl"
        if not path.is_file():
            typer.echo(f"\nOriginal log: {directory / 'raw/benchmark.log'}")
            return
        rows = read_profile(path)
        table = call_table(rows)
        if not table.empty:
            typer.echo("\nScope durations by lane")
            typer.echo(
                table[["path", "lane", "elapsed_ms", "self_lane_ms"]].to_string(
                    index=False
                )
            )
        else:
            typer.echo("\nNo scope durations recorded.")
        counts = interaction_counts(rows)
        if counts:
            typer.echo("\nInteraction counts")
            typer.echo(counts)
        diagnostics = [row for row in rows if row["kind"] in {"array", "routine"}]
        if diagnostics:
            typer.echo("\nArray and routine records")
            for row in diagnostics:
                typer.echo(row)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


def _recent_runs(
    config: Path | None,
    *,
    include_failed: bool = False,
    accepts: Callable[[Path, dict], bool] | None = None,
) -> Iterator[Path]:
    from .terminal import read_json, run_manifests

    roots = [root.resolve() for root in _result_roots(config)]
    for manifest in run_manifests(roots):
        directory = manifest.parent
        data = read_json(manifest)
        if (include_failed or data.get("status") == "succeeded") and (
            accepts is None or accepts(directory, data)
        ):
            yield directory


def _artifact_run(
    value: str | None,
    config: Path | None,
    *,
    include_failed: bool = False,
    accepts: Callable[[Path, dict], bool] | None = None,
    kind: str = "successful run",
) -> Path:
    from .terminal import run_manifests

    if value is None:
        directory = next(
            _recent_runs(config, include_failed=include_failed, accepts=accepts), None
        )
        if directory is None:
            raise ValueError("No runs found" if include_failed else f"No {kind} found")
        return directory
    path = Path(value)
    if (path / "manifest.json").is_file():
        return path.resolve()
    if path.name != value:
        raise ValueError(f"No run manifest in {value}")
    matches = run_manifests([root.resolve() for root in _result_roots(config)], value)
    if not matches:
        raise ValueError(f"No run found: {value}")
    if len(matches) > 1:
        raise ValueError(f"Multiple runs match {value}. Pass the run directory.")
    return matches[0].parent.resolve()


def _has_profile(directory: Path, _: dict) -> bool:
    return (directory / "raw/profile.jsonl").is_file()


@app.command(rich_help_panel=RESULTS)
def compare(
    reference: Annotated[
        str | None, typer.Argument(help="Reference run ID or directory.")
    ] = None,
    candidate: Annotated[
        str | None, typer.Argument(help="Candidate run ID or directory.")
    ] = None,
    config: RunConfig = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print machine-readable comparison results.")
    ] = False,
    reference_run: Annotated[
        list[str] | None,
        typer.Option(help="Additional reference sample. Repeat to add more."),
    ] = None,
    candidate_run: Annotated[
        list[str] | None,
        typer.Option(help="Additional candidate sample. Repeat to add more."),
    ] = None,
):
    """Compare timings for the latest two successful runs or explicit samples.

    With no arguments, the newer run is the candidate. With one argument,
    it is the reference and the latest distinct run is the candidate.
    """
    from .cli_display import compare_runs

    try:
        references = [_artifact_run(run, config) for run in (reference_run or ())]
        candidates = [_artifact_run(run, config) for run in (candidate_run or ())]
        if reference is not None:
            references.insert(0, _artifact_run(reference, config))
        if candidate is not None:
            candidates.insert(0, _artifact_run(candidate, config))
        if not references or not candidates:
            recent = (
                path
                for path in _recent_runs(config)
                if path not in references and path not in candidates
            )
            if not candidates:
                if (latest := next(recent, None)) is None:
                    raise ValueError(
                        "Compare needs two distinct successful runs or explicit run directories"
                    )
                candidates.append(latest)
            if not references:
                if (previous := next(recent, None)) is None:
                    raise ValueError(
                        "Compare needs two distinct successful runs or explicit run directories"
                    )
                references.append(previous)
        compare_runs(references, candidates, json_output=json_output)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command("replay-system", hidden=True)
@app.command("replay", rich_help_panel=EXPORT)
def replay_system(run: RunArgument = None, config: RunConfig = None):
    """Verify the unit-x system with NumPy using the latest kernel_reference capture."""
    from .reference import analyze_reference

    try:
        directory = _artifact_run(
            run,
            config,
            kind="kernel_reference capture",
            accepts=lambda _, data: (
                data.get("instrumentation", {}).get("capture") == "kernel_reference"
            ),
        )
        manifest = json.loads((directory / "manifest.json").read_text())
        if manifest.get("instrumentation", {}).get("capture") != "kernel_reference":
            raise ValueError("Expected a kernel_reference run")
        raw = directory / "raw"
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


@app.command(rich_help_panel=EXPORT)
def kernel(
    run: RunArgument = None,
    output: Path = Path("runs/kernel-benchmark.json"),
    repetitions: Annotated[int, typer.Option(min=1)] = 5,
    config: Annotated[
        Path, typer.Option(help="TOML for the compiled-out benchmark build.")
    ] = DEFAULT_BASELINE_CONFIG,
    run_config: Annotated[
        Path | None, typer.Option(help="TOML for locating custom capture runs.")
    ] = None,
):
    """Time FP64 kernels using the latest kernel_pairs or kernel_reference capture.

    Requires a compiled-out build and Google Benchmark.
    """
    from .kernels import benchmark_kernels

    try:
        directory = _artifact_run(
            run,
            run_config,
            kind="kernel capture",
            accepts=lambda path, _: (path / "results/kernel_pairs.json").is_file(),
        )
        benchmark_kernels(load_config(config), directory, output, repetitions)
        typer.echo(output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command(rich_help_panel=EXPORT)
def plot(
    figure: Figure,
    output: Path | None = None,
    config: Annotated[
        Path | None,
        typer.Option(
            help="Results config. Defaults to both standard builds for runtime and workflow, and bench.toml for convergence and scaling."
        ),
    ] = None,
    baseline: Annotated[
        bool,
        typer.Option(
            "--baseline",
            help="Read runs from the clean baseline config (bench-baseline.toml).",
        ),
    ] = False,
    run_id: Annotated[
        str | None, typer.Option(help="Run ID or directory for runtime or workflow.")
    ] = None,
):
    """Save a PNG from recorded results.

    Runtime shows stage timings for the latest successful run. Workflow shows
    scope timings for the latest run with a profile. Convergence and scaling
    use the sphere run history.
    """
    from .plots import (
        convergence_plot,
        load_runs,
        runtime_plot,
        scaling_plot,
        workflow_plot,
    )
    from .terminal import read_json

    try:
        selected = resolve_config_path(config, baseline=True) if baseline else config
        match figure:
            case Figure.workflow:
                directory = _artifact_run(
                    run_id,
                    selected,
                    accepts=_has_profile,
                    kind="profiled run",
                )
                image = workflow_plot(read_profile(directory / "raw/profile.jsonl"))
            case Figure.runtime:
                directory = _artifact_run(run_id, selected)
                manifest = read_json(directory / "manifest.json")
                metrics = read_json(directory / "results/metrics.json")
                spec = manifest["spec"]
                panels = manifest.get("actual_triangles", spec["panels"])
                mode = manifest.get("instrumentation", {}).get("mode", "off")
                image = runtime_plot(
                    metrics.get("stages", []),
                    f"{spec['method'].capitalize()} · {panels:,} panels · {spec['alpha']:g}° · {mode}",
                )
            case Figure.convergence | Figure.scaling:
                if run_id is not None:
                    raise ValueError("--run-id applies to runtime and workflow figures")
                root = load_config(selected or DEFAULT_PROFILE_CONFIG).runs
                runs = load_runs(
                    root, include_instrumented=figure is Figure.convergence
                )
                image = (
                    convergence_plot(runs)
                    if figure is Figure.convergence
                    else scaling_plot(runs)
                )
        destination = output or Path(f"{figure.value}.png")
        image.savefig(destination, dpi=180)
        typer.echo(destination)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command(rich_help_panel=EXPORT)
def trace(
    run_id: RunArgument = None, output: Path | None = None, config: RunConfig = None
):
    """Export a Perfetto trace from the latest run with a structured profile."""
    from .trace import export_trace

    try:
        run = _artifact_run(run_id, config, accepts=_has_profile, kind="profiled run")
        path = export_trace(run, output or run / "trace.perfetto.json")
        typer.echo(path)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


@app.command(rich_help_panel=EXPORT)
def graph(
    run_id: RunArgument = None,
    output: Path | None = None,
    config: RunConfig = None,
    visualizer: Path | None = None,
    json_only: bool = typer.Option(
        False, help="Export Model Explorer JSON without the viewer."
    ),
):
    """Export the latest TriLinear sphere or wing dataflow to Model Explorer."""
    from .computation_graph import VISUALIZER, export_computation_graph, write_explorer
    from .report_data import Run

    try:
        run = _artifact_run(
            run_id,
            config,
            kind="TriLinear sphere or wing run",
            accepts=lambda _, data: (
                data.get("benchmark") in {"sphere", "wing"}
                and data.get("spec", {}).get("method") == "linear"
            ),
        )
        target = output or run / (
            "report.graph.json" if json_only else "report.graph.html"
        )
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


@app.command(rich_help_panel=EXPORT)
def report(
    run_id: RunArgument = None,
    output: Path | None = None,
    compare: Annotated[
        str | None,
        typer.Option(help="Add a comparison against this run ID or directory."),
    ] = None,
    config: RunConfig = None,
    depth: Annotated[
        int, typer.Option(min=0, help="Increase the report table-of-contents depth.")
    ] = 1,
):
    """Build an offline HTML report for the latest successful run.

    Includes timings, formulas, validation, and graph exports where supported.
    Requires Quarto and the reporting dependency group.
    """
    from .report import write_report

    try:
        other = _artifact_run(compare, config) if compare else None
        run = _artifact_run(
            run_id,
            config,
            accepts=lambda path, _: path != other,
            kind="distinct successful run" if other else "successful run",
        )
        typer.echo(write_report(run, output or run / "report.html", other, depth))
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
