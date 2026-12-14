"""Rich presentation for live runs and archived benchmark timings."""

import json
from pathlib import Path
from time import perf_counter

from rich.bar import Bar
from rich.console import Console
from rich.live import Live
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from .report_data import PHASES, Run, comparison_controls, interval_union
from .terminal import DRIVER_STAGES, PROFILE_STAGES, duration, read_json, render_summary


def run_with_display(run_case, *args, animate: bool, **kwargs):
    console = Console(stderr=True)
    if not animate or not console.is_terminal or console.is_dumb_terminal:
        return run_case(*args, **kwargs)

    progress = Progress(
        TextColumn("{task.description}"),
        BarColumn(bar_width=24),
        TimeElapsedColumn(),
        console=console,
    )
    progress.add_task("Benchmark running", total=None)
    path = None
    offset = 0
    active = {}
    finished = {}
    known = DRIVER_STAGES | PROFILE_STAGES | {"plane_task": "Solver task"}

    def follow(file: Path):
        nonlocal path
        path = file

    def render():
        nonlocal offset
        if path is not None and path.is_file():
            with path.open(encoding="utf-8") as events:
                events.seek(offset)
                while line := events.readline():
                    if not line.endswith("\n"):
                        break
                    offset = events.tell()
                    stage_id, elapsed, stage = line.strip().split(" ", 2)
                    if stage not in known:
                        continue
                    if elapsed == "-1":
                        active[stage_id] = (stage, perf_counter())
                    else:
                        active.pop(stage_id, None)
                        finished[stage] = finished.get(stage, 0) + int(elapsed)
        table = Table.grid(padding=(0, 2))
        table.add_column()
        table.add_column(justify="right")
        for stage, ns in list(finished.items())[-3:]:
            table.add_row(f"[green]✓[/] {known[stage].strip()}", duration(ns / 1e9))
        if active:
            stage, started = next(reversed(active.values()))
            approximate = perf_counter() - started
            table.add_row(f"[cyan]●[/] {known[stage].strip()}", f"~{approximate:.1f} s")
        tree = Tree(progress, hide_root=False)
        if table.row_count:
            tree.add(table)
        return tree

    with Live(
        console=console,
        get_renderable=render,
        transient=True,
        refresh_per_second=5,
        redirect_stdout=False,
        redirect_stderr=False,
    ):
        return run_case(*args, live_events=follow, **kwargs)


def _runtime_table(title: str) -> Table:
    table = Table(title=title, box=None, padding=(0, 1))
    table.add_column("Stage")
    table.add_column("Elapsed", justify="right", no_wrap=True)
    table.add_column("Share", justify="right", no_wrap=True)
    table.add_column("Runtime", min_width=8, max_width=26)
    return table


def _add_timing(table: Table, name: str, seconds: float, total: float):
    fraction = seconds / total if total else 0
    table.add_row(
        name,
        duration(seconds),
        f"{fraction:.1%}",
        Bar(1, 0, min(fraction, 1), color="cyan"),
    )


def show_run(directory: Path):
    console = Console(stderr=True)
    if not console.is_terminal:
        console.print(Text(render_summary(directory)), soft_wrap=True)
        return
    run = Run.load(directory)
    console.print(Text(render_summary(directory, include_timings=not run.scopes)))
    process, solver = (
        run.manifest.get("wall_seconds"),
        run.manifest.get("solver_seconds"),
    )
    if process and solver is not None and 0 <= solver <= process:
        table = _runtime_table("Native process wall time")
        _add_timing(table, "Solver", solver, process)
        _add_timing(table, "Outside solver", process - solver, process)
        console.print(table)
    if not solver:
        return
    rows = []
    for phase, stages in PHASES.items():
        scopes = [
            row
            for path, group in run.paths.items()
            if "plane_task" in path[:-1] and path[-1] in stages
            for row in group
        ]
        if scopes:
            rows.append((phase, interval_union(scopes) / 1e9))
    if rows:
        table = _runtime_table("Measured phases · share of solver wall time")
        for phase, seconds in sorted(rows, key=lambda row: row[1], reverse=True):
            _add_timing(table, phase, seconds, solver)
        console.print(table)


def show_cases(paths: list[Path], *, title: str):
    console = Console(stderr=True)
    manifests = [read_json(path / "manifest.json") for path in paths]
    table = Table(title=title, box=None, padding=(0, 1))
    table.add_column("Case")
    table.add_column("Backend", no_wrap=True)
    table.add_column("Solver", justify="right", no_wrap=True)
    table.add_column("Process", justify="right", no_wrap=True)
    if console.width >= 58:
        table.add_column("Scale", min_width=5, max_width=24)
    maximum = max((data.get("solver_seconds") or 0 for data in manifests), default=0)
    for data in manifests:
        spec = data["spec"]
        panels = data.get("actual_triangles", spec["panels"])
        within = data.get("solver_seconds")
        case = (
            f"{panels:,} · {spec['method']} · {spec['alpha']:g}° · {spec['threads']}T"
        )
        row = [
            case,
            data.get("potential_backend", "reference"),
            duration(within),
            duration(data.get("wall_seconds")),
        ]
        if console.width >= 58:
            row.append(
                Bar(maximum, 0, within, color="cyan")
                if maximum and within is not None
                else "—"
            )
        table.add_row(*row)
    console.print(table)


def compare_runs(reference: Path, candidate: Path, *, json_output: bool):
    a, b = Run.load(reference), Run.load(candidate)
    differences = comparison_controls(a.manifest, b.manifest)
    first, second = a.manifest.get("solver_seconds"), b.manifest.get("solver_seconds")
    speedup = first / second if not differences and first and second else None
    if json_output:
        print(
            json.dumps(
                {
                    "reference": {
                        "path": str(reference),
                        "backend": a.backend,
                        "solver_seconds": first,
                        "process_seconds": a.manifest.get("wall_seconds"),
                    },
                    "candidate": {
                        "path": str(candidate),
                        "backend": b.backend,
                        "solver_seconds": second,
                        "process_seconds": b.manifest.get("wall_seconds"),
                    },
                    "different_controls": differences,
                    "solver_speedup": speedup,
                }
            )
        )
        return
    show_cases([reference, candidate], title="Backend comparison")
    console = Console(stderr=True)
    if differences:
        console.print(
            Text("Different or unavailable controls: " + ", ".join(differences))
        )
    elif speedup is not None:
        console.print(f"Solver speedup (reference / candidate)  {speedup:.3f}×")
