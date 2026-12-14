"""Render a portable Quarto report from stored flow5 measurements."""

import hashlib
import math
import os
import shutil
import subprocess
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import numpy as np
import pandas as pd

from .report_data import (
    PHASES,
    Run,
    comparison_controls,
    interval_union,
    label,
    operator_label,
    stage_documentation,
)
from .stage_docs import documentation
from .terminal import duration, read_json
from .trace import export_trace


def _anchor(path: tuple[str, ...]) -> str:
    return "stage-" + hashlib.sha256("/".join(path).encode()).hexdigest()[:12]


def _md(value: object) -> str:
    text = escape(str(value).replace("\n", " "))
    for token in ("\\", "`", "*", "_", "[", "]", "|", "$"):
        if token == "|":
            text = text.replace(token, "&#124;")
        else:
            text = text.replace(token, "\\" + token)
    return text


def _table(headers, rows) -> str:
    return "\n".join(
        [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        + ["| " + " | ".join(_md(value) for value in row) + " |" for row in rows]
    )


def _facts(fields: dict) -> str:
    return _table(("Measure", "Value"), fields.items())


def _asset(path: Path, output: Path, text: str | None = None) -> str:
    url = quote(os.path.relpath(path.resolve(), output.parent), safe="/")
    return f"[{_md(text or path.name)}]({url})"


def _elapsed(ns: int | None) -> str:
    return "Unmeasured" if ns is None else duration(ns / 1e9)


def _math(tex: str) -> str:
    value = tex.strip()
    for start, stop in ((r"\[", r"\]"), (r"\(", r"\)"), ("$", "$")):
        if value.startswith(start) and value.endswith(stop):
            value = value[len(start) : -len(stop)].strip()
            break
    return "$$\n" + value + "\n$$"


def _source_link(
    run: Path, output: Path, files: dict, file: str, line: int, revision: str | None
) -> str:
    name = f"{file}:{line}"
    raw = files.get(file)
    if raw is None or not 1 <= line <= len(raw.splitlines()):
        return f"{_md(name)} · verified source unavailable"
    if revision:
        path = quote(file, safe="/")
        return f"[{_md(name)}](https://github.com/FreGeh/flow5/blob/{revision}/{path}#L{line})"
    return f"{_md(name)} · " + _asset(
        run / "inputs/build-sources.tar.gz", output, "Verified source archive"
    )


def _workflow(data: Run) -> str:
    groups = {
        "Preparation": [
            ("Prepare geometry and panels", PHASES["Setup"] + ("make_wake_panels",))
        ],
        "System assembly": [
            ("Build the right-hand side", ("unit_rhs",)),
            ("Assemble the influence matrix", ("influence_matrix",)),
            ("Apply the wake contribution", ("wake_contribution",)),
        ],
        "Solution": [
            ("Factor and solve the linear system", PHASES["Linear solve"]),
            ("Compute pressure and loads", PHASES["Velocities and loads"]),
        ],
        "Output": [("Export results", PHASES["Export"])],
    }
    graph = [
        "digraph workflow {",
        'graph [rankdir=TB, bgcolor="transparent", ranksep=0.25, nodesep=0.16, fontname="Helvetica", fontsize=12, fontcolor="#455468", labeljust=l];',
        'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=12, color="#bac6ce", margin="0.18,0.10", width=3.8];',
        'edge [color="#82909e", arrowsize=0.65];',
    ]
    # Use one common denominator including setup and export.
    total = interval_union(list(data.scopes.values()))
    previous = None
    fallback = []
    for group_index, (group, steps) in enumerate(groups.items()):
        graph.append(
            f'subgraph cluster_{group_index} {{ label="{group}"; style="rounded,filled"; fillcolor="#f5f7f9"; color="#d3dbe1"; margin=12;'
        )
        for title, stages in steps:
            paths = [
                path for stage in stages for path in data.paths if path[-1] == stage
            ]
            if not paths:
                continue
            rows = [row for path in paths for row in data.paths[path]]
            ns = interval_union(rows)
            share = ns / total if total else 0
            fill = (
                "#f4a261"
                if share >= 0.25
                else "#ffe1ae"
                if share >= 0.05
                else "#f9fcff"
            )
            timing = f"{_elapsed(ns)} · {share:.1%}"
            node = f"n{len(fallback)}"
            anchor = _anchor(paths[0])
            label_html = f'<B>{title}</B><BR/><FONT POINT-SIZE="11">{timing}</FONT>'
            graph.append(
                f'{node} [label=<{label_html}>, fillcolor="{fill}", URL="#{anchor}", tooltip="{title}"];'
            )
            if previous:
                graph.append(f"{previous} -> {node};")
            previous = node
            fallback.append(f"- [{title}](#{anchor}) · {timing}")
            parents = {row["id"] for row in rows}
            workers = [
                row
                for row in data.scopes.values()
                if row["parent"] in parents
                and row["lane"] != data.scopes[row["parent"]]["lane"]
                and row["elapsed_ns"] > 0
            ]
            lanes = sorted({row["lane"] for row in workers})
            if len(lanes) < 2:
                continue
            # Sweep half-open intervals to count distinct simultaneously active lanes.
            active = {}
            peak = 0
            events = sorted(
                (t, delta, row["lane"])
                for row in workers
                for t, delta in (
                    (row["start_ns"], 1),
                    (row["start_ns"] + row["elapsed_ns"], -1),
                )
            )
            for _, delta, lane in events:
                active[lane] = active.get(lane, 0) + delta
                if not active[lane]:
                    del active[lane]
                peak = max(peak, len(active))
            if peak < 2:
                continue
            # A compact row inside the stage shows measured worker activity.
            cells = []
            if len(lanes) <= 3:
                for lane in lanes:
                    elapsed = interval_union(
                        [row for row in workers if row["lane"] == lane]
                    )
                    cells.append(
                        f'<TD BGCOLOR="#e0edf3">Lane {lane}<BR/>{_elapsed(elapsed)}</TD>'
                    )
            else:
                cells.append(f'<TD BGCOLOR="#e0edf3">{len(lanes)} recorded lanes</TD>')
            panel = f'<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="3" CELLPADDING="4"><TR><TD COLSPAN="{len(cells)}">Peak parallel lanes · {peak}</TD></TR><TR>{"".join(cells)}</TR></TABLE>'
            graph.append(
                f'{node}_workers [shape=plain, width=0, fontsize=10, style="", label=<{panel}>];'
            )
            graph.append(
                f"{node} -> {node}_workers [style=dotted, arrowhead=none, constraint=false];"
            )
            graph.append(f"{{ rank=same; {node}; {node}_workers; }}")
            fallback[-1] += f" · peak parallel lanes {peak}"
        graph.append("}")
    if not fallback:
        return "No workflow stages were recorded for this run."
    legend = "Each step shows elapsed time and its share of the recorded workflow. Amber marks 5% or more, orange 25% or more. Parallel lane times overlap within their step."
    if dot := shutil.which("dot"):
        result = subprocess.run(
            [dot, "-Tsvg"],
            input="\n".join([*graph, "}"]),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and "<svg " in result.stdout:
            svg = result.stdout[result.stdout.index("<svg ") :]
            return (
                legend
                + '\n\n```{=html}\n<div class="overflow-auto">'
                + svg
                + "</div>\n```"
            )
    return legend + "\n\n" + "\n".join(fallback)


def _details(data: Run, docs, output: Path) -> list[str]:
    build = data.manifest.get("solver_build", {})
    revision = (
        build.get("revision")
        if docs.identity.startswith("Verified Git revision ")
        else None
    )
    content = ["## Stage details"]
    for path, group in data.paths.items():
        name = path[-1]
        content += [
            f"### {_md(label(name))} {{#{_anchor(path)}}}",
            _md(" / ".join(path)),
        ]
        counts = (
            data.observed_pairs(group)
            if name in {"influence_matrix", "matrix_block"}
            else {}
        )
        if name in {"influence_matrix", "matrix_block"}:
            content.append(f"**Recorded operator:** {_md(operator_label(counts))}")
        workers = [
            r
            for r in group
            if r["parent"] and data.scopes[r["parent"]]["lane"] != r["lane"]
        ]
        content.append(
            _facts(
                {
                    "Calls": len(group),
                    "Elapsed union": _elapsed(interval_union(group)),
                    "Same-lane self sum": _elapsed(
                        sum(r["self_lane_ns"] for r in group)
                    ),
                    "Worker duration sum": _elapsed(
                        sum(r["elapsed_ns"] for r in workers)
                    )
                    if workers
                    else "Unmeasured",
                }
            )
        )
        located = {
            (r["file"], r["line"]) for r in group if r.get("file") and r.get("line")
        }
        selected = stage_documentation(data, path, docs)
        if selected:
            for role, doc in selected:
                content += [
                    f"**{_md(role)} · {_md(doc.title)}**",
                    *(_md(p) for p in doc.paragraphs),
                    *(_math(eq) for eq in doc.formulas),
                    _source_link(
                        data.folder, output, docs.files, doc.file, doc.line, revision
                    ),
                ]
        else:
            content.append(
                "No execution-specific mathematical documentation for this recorded stage."
            )
        if located:
            links = [
                _source_link(data.folder, output, docs.files, file, line, revision)
                for file, line in sorted(located)
            ]
            content.append("Instrumentation · " + " · ".join(links))
        files = {
            file
            for row in group
            for diagnostic in data.diagnostics.get(row["id"], [])
            if (file := diagnostic.get("file")) and Path(file).name == file
        }
        if files:
            content.append(
                "Captured data · "
                + " · ".join(
                    _asset(data.folder / "raw" / file, output) for file in sorted(files)
                )
            )
    return content if data.paths else []


def _validation(data: Run, workspace: Path, output: Path) -> list[str]:
    import matplotlib.pyplot as plt

    from .plots import pressure_plot

    content = ["## Numerical results"]
    folder = data.folder / "results"
    sphere = folder / "sphere.csv"
    wing = folder / "wing.json"
    if sphere.is_file():
        frame = pd.read_csv(sphere)
        rms = math.sqrt(float(np.average(frame["error"] ** 2, weights=frame["area"])))
        content.append(
            _facts(
                {
                    "Area-weighted sphere Cp RMS error": f"{rms:.6g}",
                    "Maximum absolute Cp error": f"{frame['error'].abs().max():.6g}",
                }
            )
        )
        figure = pressure_plot(frame)
        figure.savefig(workspace / "pressure.svg")
        plt.close(figure)
        content += [
            '![Pressure coefficient against the analytical sphere reference](pressure.svg){fig-alt="Pressure coefficient against the analytical sphere reference"}',
            _asset(sphere, output),
        ]
    elif wing.is_file():
        content += [
            _facts(read_json(wing)),
            "This run records lift and induced drag at one operating point. Symmetry and refinement require a series of wing runs.",
            _asset(wing, output),
        ]
    else:
        content.append(
            _md(
                data.manifest.get("comparison_unavailable")
                or "No physical comparison was recorded."
            )
        )

    replay = folder / "system_replay.json"
    if replay.is_file():
        content += [
            "### Captured unit-x solve",
            _facts(read_json(replay)),
            _asset(replay, output),
        ]

    kernel = folder / "kernel_pairs.json"
    if kernel.is_file():
        capture = read_json(kernel)
        samples = capture["samples"]
        branches = capture["branch_counts"]
        content += [
            "### Captured interactions",
            f"{len(samples)} deterministic samples. Individual interactions have no duration measurement.",
            _facts(branches),
            _asset(kernel, output),
        ]
        sample = next(
            (
                pair
                for pair in samples
                if pair.get("name") == "doublet_potential" and not pair["self"]
            ),
            None,
        )
        if sample:
            receiver = np.asarray(sample["receiver"])
            emitter = np.asarray(sample["emitter"])
            quadrature = np.asarray([point["point"] for point in sample["branches"]])
            figure = plt.figure(figsize=(6, 4), layout="constrained")
            axis = figure.add_subplot(projection="3d")
            for triangle, name in ((receiver, "Receiver"), (emitter, "Emitter")):
                axis.plot(*triangle[[0, 1, 2, 0]].T, label=name)
            axis.scatter(*quadrature.T, label="Quadrature")
            axis.set(xlabel="x (m)", ylabel="y (m)", zlabel="z (m)")
            axis.legend()
            figure.savefig(workspace / "pair.svg")
            plt.close(figure)
            content += [
                f"#### Captured pair {sample['row']} → {sample['column']}",
                '![Receiving and emitting triangles with recorded quadrature locations](pair.svg){fig-alt="Receiving and emitting triangles with recorded quadrature locations"}',
                _table(
                    ("Quadrature point", "Observed branch"),
                    [
                        (index, point["name"])
                        for index, point in enumerate(sample["branches"])
                    ],
                ),
                _table(
                    ("Receiver basis", "Emitter 0", "Emitter 1", "Emitter 2"),
                    [
                        (index, *(f"{value:.8g}" for value in row))
                        for index, row in enumerate(
                            np.asarray(sample["values"]).reshape(3, 3)
                        )
                    ],
                ),
            ]
    matrix = data.array("matrix_before_lu")
    if matrix is not None:
        figure, axis = plt.subplots(figsize=(7, 4), layout="constrained")
        scale = np.max(np.abs(matrix))
        image = axis.imshow(
            matrix,
            cmap="RdBu_r",
            vmin=-scale,
            vmax=scale,
            interpolation="nearest",
            aspect="auto",
        )
        axis.set(xlabel="Emitter coefficient index", ylabel="Receiver equation index")
        figure.colorbar(image, ax=axis, label="Influence coefficient")
        figure.savefig(workspace / "matrix.svg")
        plt.close(figure)
        content += [
            '![Captured row-major influence matrix before LU](matrix.svg){fig-alt="Captured row-major influence matrix before LU"}'
        ]
    for file in ("results/panels.csv", "raw/pressure.txt", "raw/mesh.stl"):
        if (data.folder / file).is_file():
            content.append(_asset(data.folder / file, output))
    return content


def _compare(first: Run, other: Run) -> list[str]:
    a, b = first.manifest, other.manifest
    differences = comparison_controls(a, b)
    content = [
        "## Run comparison",
        f"{_md(first.folder.name)} ({_md(first.backend)}) and {_md(other.folder.name)} ({_md(other.backend)}).",
    ]
    if differences:
        content.append(
            "Different or unavailable controls: " + _md(", ".join(differences)) + "."
        )
    else:
        content.append("Recorded comparison controls match.")
    rows = []
    for metric, field in (("Process", "wall_seconds"), ("Solver", "solver_seconds")):
        x, y = a.get(field), b.get(field)
        change = (
            f"{(y / x - 1):+.1%}" if not differences and x and y is not None else "—"
        )
        rows.append((metric, duration(x), duration(y), change))
    content.append(
        _table(("Timing boundary", "Selected", "Comparison", "Change"), rows)
    )
    first_phases, other_phases = first.phases(), other.phases()
    content.append(
        _table(
            ("Measured phase", "Selected", "Comparison"),
            [
                (phase, _elapsed(ns), _elapsed(other_phases[phase]))
                for phase, ns in first_phases.items()
            ],
        )
    )
    paths = sorted(first.paths.keys() | other.paths.keys())
    if paths:
        content += [
            '::: {.callout-note collapse="true"}',
            "### Stage-by-stage timing",
            _table(
                ("Call path", "Selected elapsed union", "Comparison elapsed union"),
                [
                    (
                        " / ".join(path),
                        _elapsed(interval_union(first.paths[path]))
                        if path in first.paths
                        else "Unmeasured",
                        _elapsed(interval_union(other.paths[path]))
                        if path in other.paths
                        else "Unmeasured",
                    )
                    for path in paths
                ],
            ),
            ":::",
        ]
    if a.get("mesh_hash") and a["mesh_hash"] == b.get("mesh_hash"):
        files = [run.folder / "results/panels.csv" for run in (first, other)]
        if all(path.is_file() for path in files):
            frames = [
                pd.read_csv(path).set_index(["component", "panel"]).sort_index()
                for path in files
            ]
            base, candidate = frames
            if base.index.is_unique and base.index.equals(candidate.index):
                content.append(
                    _facts(
                        {
                            "Maximum |exported Cp difference|": f"{(base['cp'] - candidate['cp']).abs().max():.6g}"
                        }
                    )
                )
        reference_matrix = first.array("matrix_before_lu")
        rhs = first.array("unit_rhs_x")
        candidate = other.array("unit_solution_x")
        # A controlled backend comparison evaluates the candidate against the selected reference system.
        if (
            not differences
            and first.backend == "reference"
            and reference_matrix is not None
            and rhs is not None
            and candidate is not None
        ):
            from .reference import backward_error

            values = {
                "Candidate backward error against selected reference system": f"{backward_error(reference_matrix, rhs.ravel(), candidate.ravel()):.3g}"
            }
            candidate_matrix = other.array("matrix_before_lu")
            if (
                candidate_matrix is not None
                and candidate_matrix.shape == reference_matrix.shape
            ):
                delta = np.linalg.norm(candidate_matrix - reference_matrix)
                norm = np.linalg.norm(reference_matrix)
                label = (
                    "Relative matrix Frobenius difference"
                    if norm
                    else "Absolute matrix Frobenius difference"
                )
                values[label] = f"{delta / norm if norm else delta:.3g}"
            content.append(_facts(values))
    return content


def write_report(
    run: Path, output: Path, compare: Path | None = None, depth: int = 1
) -> Path:
    if shutil.which("quarto") is None:
        raise ValueError("Install Quarto to render HTML reports")
    try:
        from itables import options, to_html_datatable
        from itables.javascript import generate_init_offline_itables_html
    except ImportError as error:
        raise ValueError(
            "Install the reporting group with uv sync --group reporting"
        ) from error

    data = Run.load(run)
    output = output.resolve()
    if output.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("Report output must be an HTML filename")
    docs = documentation(run, data.manifest)
    setup = data.manifest.get("spec", {})
    if data.scopes:
        trace = export_trace(run, output.with_suffix(".perfetto.json"))
        assets = [
            _asset(trace, output, "Perfetto trace"),
            _asset(run / "raw/profile.jsonl", output, "Original JSONL"),
        ]
    else:
        assets = ["No structured trace was recorded."]
    with TemporaryDirectory(prefix="flow5-quarto-") as directory:
        workspace = Path(directory)
        content = [
            (
                f'---\ntitle: "flow5 simulation report"\nformat:\n  html:\n    theme: cosmo\n    toc: {"true" if depth > 1 else "false"}\n'
                f"    toc-depth: {max(1, min(3, depth + 1))}\n    embed-resources: true\n    html-math-method: mathml\n    page-layout: full\n---"
            ),
            (
                f"**{_md(data.manifest.get('benchmark', 'flow5'))} · {_md(data.method or 'method unavailable')} · {_md(data.backend)}**  "
                f"\n{_md(run.name)} · {_md(data.manifest.get('status', 'unknown'))}"
            ),
            (
                f"**{_md(data.manifest.get('actual_triangles', setup.get('panels', 'Unmeasured')))} panels** · "
                f"**{duration(data.manifest.get('solver_seconds'))}** solver elapsed · "
                f"**{duration(data.manifest.get('wall_seconds'))}** process elapsed"
            ),
        ]
        links = ["[Timings](#performance)", "[Numerical results](#numerical-results)"]
        if compare:
            links.append("[Backend comparison](#run-comparison)")
        if data.scopes:
            links.append(assets[0])
        content += [
            " · ".join(links),
            "## Calculation workflow",
            _workflow(data),
        ]
        content.append("## Performance")
        metrics = run / "results/metrics.json"
        if metrics.is_file():
            observed = read_json(metrics)
            order = observed.get("matrix_size")
            memory = observed.get("influence_matrix_memory_mib")
            if order is not None and memory is not None:
                content.append(
                    f"Matrix order {order:,} · {memory:.3g} MiB influence matrix storage"
                )
        if data.scopes:
            import matplotlib.pyplot as plt

            from .plots import runtime_plot

            phases = [
                {"name": phase, "seconds": ns / 1e9 if ns is not None else None}
                for phase, ns in data.phases().items()
            ]
            figure = runtime_plot(phases, "Measured workflow phases")
            figure.set_size_inches(7.4, 2.8)
            figure.savefig(workspace / "phases.svg")
            plt.close(figure)
            content += [
                "Elapsed union counts overlap once within a stage. Same-lane self and worker sums are accumulated durations. Use Perfetto for the concurrent timeline.",
            ]
            frame = data.stage_table().round(6)
            frame["Stage"] = [
                f'<a href="#{_anchor(path)}">{escape(label(path[-1]))}</a>'
                for path in data.paths
            ]
            frame["Call path"] = frame.pop("Call path")
            for name in ("Call path", "Operator"):
                frame[name] = frame[name].map(escape)
            frame = frame.sort_values(
                "Elapsed union (ms)", ascending=False
            ).reset_index(drop=True)
            table = to_html_datatable(
                frame,
                connected=False,
                allow_html=True,
                showIndex=False,
                scrollX=True,
                pageLength=10,
                display_logo_when_loading=False,
            )
            initializer = generate_init_offline_itables_html(options.dt_bundle)
            content.append("```{=html}\n" + initializer + "\n" + table + "\n```")
            content += [
                "### Workflow phases",
                '![Elapsed union within each measured phase; unmeasured phases are labelled](phases.svg){fig-alt="Elapsed union within each measured phase; unmeasured phases are labelled"}',
            ]
        else:
            content += [
                "No structured trace was recorded. Individual phase durations are unmeasured.",
            ]
        content += _validation(data, workspace, output)
        if compare:
            content += _compare(data, Run.load(compare))
        content += _details(data, docs, output)
        content += [
            "## Provenance",
            _md(docs.identity),
            _md(docs.notice),
            " · ".join(assets[1:] if data.scopes else assets),
            _facts(setup),
            _facts(data.manifest.get("numerical_settings", {})),
            _asset(run / "manifest.json", output, "Run manifest"),
        ]
        qmd = workspace / "report.qmd"
        qmd.write_text("\n\n".join(content) + "\n", encoding="utf-8")
        result = subprocess.run(
            ["quarto", "render", str(qmd)],
            cwd=workspace,
            capture_output=True,
            text=True,
            check=False,
        )
        html = workspace / "report.html"
        if result.returncode or not html.is_file():
            raise ValueError(
                f"Quarto could not render the report: {result.stderr.strip()}"
            )
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(html, output)
    return output
