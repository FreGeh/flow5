"""Offline flow5 report composed from sealed sources and persisted run artifacts."""

import base64
import csv
import hashlib
import io
import json
import math
import os
from collections import defaultdict
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import quote

from .profile import interaction_counts, read_profile
from .stage_docs import ROOT, SourceDocs, documentation
from .terminal import DRIVER_STAGES, PROFILE_STAGES, duration
from .trace import export_trace

PHASES = (
    (
        "Setup",
        (
            "initialize_gmsh",
            "load_project",
            "generate_geometry",
            "prepare_plane",
            "configure_analysis",
            "configure_task",
            "initialize_task",
        ),
    ),
    ("Unit RHS", ("unit_rhs",)),
    ("Influence matrix", ("influence_matrix",)),
    ("Wake coupling", ("make_wake_panels", "wake_contribution")),
    ("Linear solve", ("lu_factorization", "back_substitution")),
    ("Velocities & loads", ("unit_panel_velocities", "operating_point")),
    ("Export", ("export_pressure", "export_mesh")),
)

LABELS = {
    **DRIVER_STAGES,
    **PROFILE_STAGES,
    "load_project": "Load project",
    "generate_geometry": "Generate geometry",
}
UNMEASURED = "Unmeasured"


def _text(value: object) -> str:
    return escape(str(value))


def _label(stage: str) -> str:
    return LABELS.get(stage, stage.replace("_", " ").capitalize()).strip()


def _id(prefix: str, value: str) -> str:
    return prefix + hashlib.sha256(value.encode()).hexdigest()[:16]


def _relative(path: Path, output: Path) -> str:
    return quote(os.path.relpath(path.resolve(), output.parent.resolve()), safe="/")


def _link(path: Path, output: Path, label: str) -> str:
    return f'<a href="{_relative(path, output)}">{_text(label)}</a>'


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _interval_union(rows: list[dict]) -> int:
    end = total = 0
    for start, stop in sorted(
        (r["start_ns"], r["start_ns"] + r["elapsed_ns"]) for r in rows
    ):
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    return total


def _ms(ns: int | None) -> str:
    return UNMEASURED if ns is None else duration(ns / 1e9)


def _paths(
    rows: list[dict],
) -> tuple[dict[tuple[str, ...], list[dict]], dict[int, dict]]:
    scopes = {r["id"]: r for r in rows if r["kind"] == "scope"}
    ancestors: dict[int, tuple[str, ...]] = {0: ()}
    buckets: dict[tuple[str, ...], list[dict]] = defaultdict(list)
    for row in sorted(scopes.values(), key=lambda r: r["id"]):
        chain = ancestors[row["parent"]] + (row.get("stage_id", row["name"]),)
        buckets[chain].append(row)
        ancestors[row["id"]] = chain
    return dict(buckets), scopes


@lru_cache(maxsize=256)
def _formula(tex: str) -> str:
    """Render supported Doxygen LaTeX into a self-contained accessible SVG."""
    from matplotlib.mathtext import math_to_image

    compact = " ".join(tex.split())
    for start, stop in (("\\[", "\\]"), ("\\(", "\\)"), ("$", "$")):
        if compact.startswith(start) and compact.endswith(stop):
            compact = compact[len(start) : -len(stop)].strip()
            break
    buffer = io.BytesIO()
    try:
        math_to_image(f"${compact}$", buffer, format="svg", dpi=150)
    except ValueError:
        return f'<pre class="formula">{_text(tex)}</pre>'
    image = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f'<img class="formula" src="data:image/svg+xml;base64,{image}" alt="{_text(compact)}">'


class SourceLinks:
    def __init__(self, docs: SourceDocs):
        self.docs = docs
        self.snippets: dict[tuple[str, int], str] = {}

    def add(self, file: str, line: int) -> str:
        label = f"{file}:{line}"
        raw = self.docs.files.get(file)
        if raw is None:
            return f'<span class="muted">{_text(label)} · source unavailable</span>'
        key = (file, line)
        anchor = _id("source-", label)
        if key not in self.snippets:
            lines = raw.decode("utf-8", errors="replace").splitlines()
            start = max(1, line - 5)
            stop = min(len(lines), line + 8)
            if start > stop:
                return f'<span class="muted">{_text(label)} · line unavailable</span>'
            body = "\n".join(
                f'<span class="{"hit" if number == line else "source-line"}">{number:>5}  {_text(lines[number - 1])}</span>'
                for number in range(start, stop + 1)
            )
            self.snippets[key] = (
                f'<details id="{anchor}"><summary>{_text(label)}</summary><pre>{body}</pre></details>'
            )
        return f'<a class="source" href="#{anchor}">{_text(label)}</a>'


def _table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    return (
        '<div class="table-wrap"><table><thead><tr>'
        + "".join(f'<th scope="col">{_text(header)}</th>' for header in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>"
            for row in rows
        )
        + "</tbody></table></div>"
    )


def _facts(mapping: dict) -> str:
    return (
        '<dl class="facts">'
        + "".join(
            f"<dt>{_text(str(key).replace('_', ' '))}</dt><dd>{_text(value)}</dd>"
            for key, value in mapping.items()
        )
        + "</dl>"
    )


def _math_docs(stage: str, links: SourceLinks) -> str:
    entries = links.docs.stages.get(stage, [])
    if not entries:
        return '<p class="muted">No stage documentation for this source revision.</p>'
    parts = []
    for doc in entries:
        text = "".join(f"<p>{_text(paragraph)}</p>" for paragraph in doc.paragraphs)
        equations = "".join(_formula(value) for value in doc.formulas)
        parts.append(
            f'<details class="math"><summary>{_text(doc.title)}</summary>'
            f'<div class="detail-body">{links.add(doc.file, doc.line)}{text}{equations}</div></details>'
        )
    return (
        '<div class="math-list"><h4>Implementation and mathematics</h4>'
        + "".join(parts)
        + "</div>"
    )


def _details(
    rows: list[dict],
    links: SourceLinks,
    run: Path,
    output: Path,
    depth: int,
) -> tuple[str, dict[tuple[str, ...], list[dict]]]:
    buckets, scopes = _paths(rows)
    children: dict[tuple[str, ...], list[tuple[str, ...]]] = defaultdict(list)
    for chain in buckets:
        children[chain[:-1]].append(chain)
    diagnostics: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        if row["kind"] not in {"scope", "kernel_pair"}:
            diagnostics[row["parent"]].append(row)

    def render(chain: tuple[str, ...]) -> str:
        group = buckets[chain]
        elapsed = _interval_union(group)
        self_ns = sum(r["self_lane_ns"] for r in group)
        worker_ns = sum(
            r["elapsed_ns"]
            for r in group
            if r["parent"] and scopes[r["parent"]]["lane"] != r["lane"]
        )
        call_rows = []
        events = []
        for row in group:
            link = (
                links.add(row["file"], row["line"])
                if row.get("file") and row.get("line")
                else "Call-site unavailable"
            )
            call_rows.append(
                (
                    f"#{row['id']}",
                    _text(row["lane"]),
                    _ms(row["elapsed_ns"]),
                    _ms(row["self_lane_ns"]),
                    link,
                )
            )
            for event in diagnostics[row["id"]]:
                details = {
                    k: v
                    for k, v in event.items()
                    if k not in {"kind", "parent", "file"}
                }
                filename = event.get("file")
                asset = ""
                if filename and Path(filename).name == filename:
                    asset = " · " + _link(run / "raw" / filename, output, filename)
                events.append(
                    f"<li><strong>{_text(event['kind'])}</strong> · #{row['id']} "
                    f"<code>{_text(json.dumps(details, ensure_ascii=False))}</code>{asset}</li>"
                )
        diagnostics_html = (
            '<details><summary>Diagnostics and artifacts</summary><ul class="diagnostics">'
            + "".join(events)
            + "</ul></details>"
            if events
            else ""
        )
        timing = _facts(
            {
                "Calls": len(group),
                "Elapsed union": _ms(elapsed),
                "Exclusive duration summed across lanes": _ms(self_ns),
                "Cross-lane worker duration": _ms(worker_ns) if worker_ns else "—",
            }
        )
        opened = " open" if len(chain) <= depth else ""
        anchor = _id("scope-", "/".join(chain))
        return (
            f'<details class="stage" id="{anchor}"{opened}><summary><span>{_text(_label(chain[-1]))}'
            f" <small>{_text(chain[-1])}</small></span><strong>{_ms(elapsed)}</strong></summary>"
            '<div class="detail-body">'
            + timing
            + _math_docs(chain[-1], links)
            + "<details><summary>Calls, lanes and source locations</summary>"
            + _table(
                ("Event", "Lane", "Elapsed", "Same-lane self", "Call site"), call_rows
            )
            + "</details>"
            + diagnostics_html
            + "".join(render(child) for child in children[chain])
            + "</div></details>"
        )

    return "".join(render(root) for root in children[()]), buckets


def _comparison(
    before: dict, after: dict, first: list[dict], second: list[dict], label: str
) -> str:
    checks = (
        ("mesh", before.get("mesh_hash"), after.get("mesh_hash")),
        ("case settings", before.get("spec"), after.get("spec")),
        (
            "numerical settings",
            before.get("numerical_settings"),
            after.get("numerical_settings"),
        ),
        (
            "instrumentation",
            before.get("instrumentation"),
            after.get("instrumentation"),
        ),
        ("logging", before.get("quiet_solver"), after.get("quiet_solver")),
        ("host", before.get("host"), after.get("host")),
        (
            "build mode",
            before.get("solver_build", {}).get("mode"),
            after.get("solver_build", {}).get("mode"),
        ),
        (
            "solver source",
            before.get("solver_build", {}).get("source_digest"),
            after.get("solver_build", {}).get("source_digest"),
        ),
        (
            "numerical libraries",
            before.get("solver_build", {}).get("numerical_dependencies"),
            after.get("solver_build", {}).get("numerical_dependencies"),
        ),
    )
    differences = [name for name, a, b in checks if a != b or a is None]
    status = (
        "Matched comparison settings"
        if not differences
        else "Different or unavailable settings · " + ", ".join(differences)
    )
    rows: list[tuple[str, ...]] = []

    def add(label: str, a: int | None, b: int | None):
        change = (
            f"{(b / a - 1) * 100:+.1f}%"
            if not differences and a and b is not None
            else "—"
        )
        rows.append((_text(label), _ms(a), _ms(b), change))

    for field in ("wall_seconds", "solver_seconds"):
        a, b = before.get(field), after.get(field)
        add(
            "Process elapsed" if field == "wall_seconds" else "Solver elapsed",
            round(a * 1e9) if a is not None else None,
            round(b * 1e9) if b is not None else None,
        )
    a_paths, _ = _paths(first)
    b_paths, _ = _paths(second)
    for path in sorted(a_paths.keys() | b_paths.keys()):
        add(
            " / ".join(path),
            _interval_union(a_paths[path]) if path in a_paths else None,
            _interval_union(b_paths[path]) if path in b_paths else None,
        )
    return (
        '<section id="comparison"><h2>Run comparison</h2>'
        f"<p>Selected run versus <code>{_text(label)}</code>. {_text(status)}.</p>"
        + _table(
            ("Elapsed time", "Selected", "Comparison", "Change vs. selected"), rows[:2]
        )
        + (
            "<details><summary>Stage-by-stage comparison</summary>"
            + _table(
                ("Stage", "Selected", "Comparison", "Change vs. selected"), rows[2:]
            )
            + "</details>"
            if len(rows) > 2
            else ""
        )
        + "</section>"
    )


def _compare_outputs(run: Path, other: Path, before: dict, after: dict) -> str:
    fields: dict[str, object] = {}
    if before.get("mesh_hash") and before["mesh_hash"] == after.get("mesh_hash"):

        def pressure(directory: Path) -> dict[tuple[str, str], float]:
            path = directory / "results/panels.csv"
            if not path.is_file():
                return {}
            with path.open(newline="") as stream:
                return {
                    (r["component"], r["panel"]): float(r["cp"])
                    for r in csv.DictReader(stream)
                }

        a, b = pressure(run), pressure(other)
        if a and a.keys() == b.keys():
            fields["Maximum |exported Cp difference|"] = (
                f"{max(abs(a[k] - b[k]) for k in a):.6g}"
            )
    for directory, label in ((run, "Selected"), (other, "Comparison")):
        wing = directory / "results/wing.json"
        if wing.is_file():
            metrics = _json(wing)
            fields[f"{label} wing CL / CDi"] = (
                f"{metrics['cl']:.6g} / {metrics['cdi']:.6g}"
            )
        replay = directory / "results/system_replay.json"
        if replay.is_file():
            fields[f"{label} unit-x backward error"] = (
                f"{_json(replay)['flow5_backward_error_inf']:.3g}"
            )
    return _facts(fields) if fields else ""


def _numerics(run: Path, manifest: dict, output: Path) -> str:
    summary = {}
    sphere = run / "results/sphere.csv"
    if sphere.is_file():
        with sphere.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        if rows:
            area = sum(float(r["area"]) for r in rows)
            summary["Sphere area-weighted Cp RMS"] = (
                f"{math.sqrt(sum(float(r['area']) * float(r['error']) ** 2 for r in rows) / area):.6g}"
            )
            summary["Sphere maximum |Cp error|"] = (
                f"{max(abs(float(r['error'])) for r in rows):.6g}"
            )
    wing = run / "results/wing.json"
    if wing.is_file():
        summary.update(_json(wing))
    replay = run / "results/system_replay.json"
    kernel = run / "results/kernel_pairs.json"
    artifacts = [
        sphere,
        wing,
        replay,
        kernel,
        run / "results/panels.csv",
        run / "raw/pressure.txt",
        run / "raw/mesh.stl",
    ]
    problems = manifest.get("comparison_unavailable") or manifest.get("error")
    return (
        '<section id="validation"><h2>Numerical validation</h2>'
        + (
            _facts(summary)
            if summary
            else f"<p>{_text(problems or 'No physics comparison was recorded.')}</p>"
        )
        + (
            "<details><summary>Reference-system replay</summary>"
            + _facts(_json(replay))
            + "</details>"
            if replay.is_file()
            else ""
        )
        + (
            "<details><summary>Captured kernel branch counts</summary>"
            + _facts(_json(kernel)["branch_counts"])
            + "</details>"
            if kernel.is_file()
            else ""
        )
        + '<p class="links">'
        + " ".join(
            _link(path, output, path.name) for path in artifacts if path.is_file()
        )
        + "</p></section>"
    )


def write_report(
    run: Path, output: Path, compare: Path | None = None, depth: int = 1
) -> Path:
    manifest = _json(run / "manifest.json")
    profile = run / "raw/profile.jsonl"
    rows = read_profile(profile) if profile.is_file() else []
    output = output.resolve()
    if output.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("Report output must be an HTML filename")
    docs = documentation(run, manifest)
    links = SourceLinks(docs)
    details, buckets = _details(rows, links, run, output, depth)
    raw_scopes = [r for r in rows if r["kind"] == "scope"]
    diagram = []
    for label, stages in PHASES:
        measured = [r for r in raw_scopes if r.get("stage_id", r["name"]) in stages]
        primary = next((path for path in buckets if path[-1] in stages), ())
        href = "#" + _id("scope-", "/".join(primary)) if primary else "#stages"
        cls = "measured" if measured else "unmeasured"
        elapsed = _ms(_interval_union(measured) if measured else None)
        diagram.append(
            f'<li class="{cls}"><a href="{href}"><span>{_text(label)}</span><strong>{elapsed}</strong></a></li>'
        )
    trace_links = ""
    if rows:
        trace = export_trace(run, output.with_suffix(".perfetto.json"))
        trace_links = (
            _link(trace, output, "Download Perfetto trace")
            + ' <a href="https://ui.perfetto.dev/" target="_blank" rel="noopener">Open Perfetto</a>'
        )
    counts = interaction_counts(rows)
    counters = (
        _facts(counts)
        if counts
        else '<p class="muted">Interaction counts were not collected.</p>'
    )
    setup = manifest.get("spec", {})
    badge = " · ".join(
        str(x)
        for x in (
            manifest.get("benchmark", "flow5"),
            setup.get("method", "unknown"),
            manifest.get("potential_backend", "reference"),
            manifest.get("status", "unknown"),
        )
    )
    metrics = {
        "Panels": manifest.get("actual_triangles", setup.get("panels", "unreported")),
        "Process elapsed": duration(manifest.get("wall_seconds")),
        "Solver elapsed": duration(manifest.get("solver_seconds")),
        "Pressure export": duration(manifest.get("pressure_export_seconds")),
        "STL export": duration(manifest.get("mesh_export_seconds")),
    }
    cards = "".join(
        f"<div><dt>{_text(label)}</dt><dd>{_text(value)}</dd></div>"
        for label, value in metrics.items()
    )
    controls = (
        '<div class="controls"><button type="button" id="expand-stages">Expand stages</button>'
        '<button type="button" id="collapse-stages">Collapse stages</button></div>'
        if details
        else ""
    )
    comparison = ""
    if compare:
        other = compare / "raw/profile.jsonl"
        other_manifest = _json(compare / "manifest.json")
        comparison = (
            _comparison(
                manifest,
                other_manifest,
                rows,
                read_profile(other) if other.is_file() else [],
                compare.name,
            ).removesuffix("</section>")
            + _compare_outputs(run, compare, manifest, other_manifest)
            + "</section>"
        )
    documented = set(docs.stages) - {chain[-1] for chain in buckets}
    concepts = "".join(
        f'<details id="{_id("concept-", stage)}"><summary>{_text(_label(stage))}</summary>'
        f'<div class="detail-body">{_math_docs(stage, links)}</div></details>'
        for stage in sorted(documented)
    )
    notice = f'<p class="notice">{_text(docs.notice)}</p>' if docs.notice else ""
    sources = "".join(links.snippets.values())
    css = (ROOT / "research/report.css").read_text()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>flow5 · {_text(run.name)}</title><style>{css}</style>
<body><main>
<header><p class="brand">flow5 research</p><h1>Simulation report</h1>
<p class="subtitle">{_text(badge)} · {_text(run.name)}</p><p class="links">{trace_links}</p></header>
<nav aria-label="Report sections"><a href="#workflow">Workflow</a><a href="#stages">Stages</a>
<a href="#validation">Validation</a>{'<a href="#comparison">Comparison</a>' if compare else ""}
<a href="#provenance">Provenance</a></nav>
<section id="workflow"><h2>Solver workflow</h2>
<dl class="metrics">{cards}</dl>
<ol class="flow">{"".join(diagram)}</ol>
<p class="muted">Phase durations are unions of measured intervals. Worker intervals can overlap.
Exclusive and accumulated worker durations are elapsed measurements. Hardware counters are unavailable in this report.</p>
</section>
<section id="stages"><h2>Measured stages</h2>{controls}
{details or "<p>This run has no structured trace. Overall solver and export durations are shown when recorded.</p>"}
{("<h3>Documented stages without measurements</h3>" + concepts) if concepts else ""}
<details><summary>Interaction counts across measured scopes</summary>{counters}</details>
</section>
{_numerics(run, manifest, output)}{comparison}
<section id="provenance"><h2>Provenance and source</h2><p>{_text(docs.identity)}</p>{notice}
<details><summary>Operating point and effective settings</summary>{_facts(setup)}
{_facts(manifest.get("numerical_settings", {}))}{_facts(manifest.get("instrumentation", {}))}</details>
<p class="links">{_link(run / "manifest.json", output, "Run manifest")}
{_link(profile, output, "Original JSONL") if rows else ""}</p>
<details id="source-snippets"><summary>Verified source excerpts</summary>{sources or "<p>No verified source excerpts for this run.</p>"}</details>
</section></main>
<script>
function expandAnchor() {{
  const target = document.getElementById(location.hash.slice(1));
  if (!target) return;
  for (let node = target; node; node = node.parentElement)
    if (node.tagName === "DETAILS") node.open = true;
  target.scrollIntoView();
}}
for (const [id, open] of [["expand-stages", true], ["collapse-stages", false]]) {{
  document.getElementById(id)?.addEventListener("click", () => {{
    document.querySelectorAll("details.stage").forEach(stage => stage.open = open);
  }});
}}
addEventListener("hashchange", expandAnchor);
expandAnchor();
</script></body></html>""",
        encoding="utf-8",
    )
    return output
