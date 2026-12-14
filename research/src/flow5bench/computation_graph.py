"""TriLinear benchmark data dependencies and Model Explorer export."""

import json
import os
import shutil
from html import escape
from pathlib import Path
from urllib.parse import quote

from .report_data import Run, interval_union, operator_label, stage_documentation
from .stage_docs import documentation
from .terminal import read_json

# Inputs identify the producer and its output port. This is the numerical DAG.
# The trace supplies measurements independently of these edges.
OPERATIONS = (
    (
        "mesh",
        "Panel geometry",
        "",
        (),
        ("Panel geometry and normals",),
        (),
        "Geometry, mesh and boundary conditions from the run manifest.",
    ),
    (
        "rhs",
        "Unit right-hand sides",
        "",
        ("mesh",),
        ("B · unit motion right-hand sides",),
        ("unit_rhs",),
        "Build independent boundary-condition vectors for the unit motions.",
    ),
    (
        "pairs",
        "Evaluate panel pairs",
        "Influence matrix",
        ("mesh",),
        ("Weighted panel interactions",),
        ("matrix_block",),
        "Evaluate the panel interaction operator in row blocks.",
    ),
    (
        "body",
        "Assemble body matrix",
        "Influence matrix",
        ("pairs",),
        ("A_body · body influence matrix",),
        ("influence_matrix",),
        "Place weighted interactions into matrix rows. Timing covers the enclosing assembly scope.",
    ),
    (
        "wake_mesh",
        "Wake geometry",
        "",
        ("mesh",),
        ("Wake panels and trailing-edge connectivity",),
        ("make_wake_panels",),
        "Construct wake geometry from the trailing edge.",
    ),
    (
        "wake",
        "Add wake influence",
        "Influence matrix",
        ("body", "wake_mesh"),
        ("A · post-wake matrix",),
        ("wake_contribution",),
        "A = A_body + A_wake",
    ),
    (
        "lu",
        "Pivoted LU factorization",
        "Linear system",
        ("wake",),
        ("LU factors and pivots",),
        ("lu_factorization",),
        "P A = L U",
    ),
    (
        "solve",
        "Solve unit systems",
        "Linear system",
        ("lu", "rhs"),
        ("X · elementary strengths",),
        ("back_substitution",),
        "A X = B",
    ),
    (
        "velocity",
        "Reconstruct unit velocities",
        "Aerodynamics",
        ("mesh", "solve"),
        ("Unit panel velocities",),
        ("unit_panel_velocities",),
        "Compute local panel velocities induced by the elementary solutions.",
    ),
    (
        "loads",
        "Evaluate operating point",
        "Aerodynamics",
        ("solve", "velocity", "mesh"),
        ("Pressure and loads",),
        ("operating_point",),
        "Combine unit solutions at the specified operating condition and compute pressure and loads.",
    ),
    (
        "pressure",
        "Pressure results",
        "",
        ("loads",),
        ("Panel Cp",),
        ("export_pressure",),
        "Export panel pressures for validation.",
    ),
)


VISUALIZER = Path("node_modules/ai-edge-model-explorer-visualizer/dist/main_browser.js")


def supports_graph(run: Run) -> bool:
    return (
        run.manifest.get("benchmark") in {"sphere", "wing"} and run.method == "linear"
    )


def computation_graph(run: Run, docs=None) -> tuple[dict, dict]:
    """Build the conceptual TriLinear graph and the independent timing overlay."""
    benchmark = run.manifest.get("benchmark")
    if not supports_graph(run):
        raise ValueError(
            "The computational graph supports TriLinear sphere and wing runs"
        )
    if docs is None:
        docs = documentation(run.folder, run.manifest)
    results = {}
    nodes = []
    quantities = {op[0]: op[4][0] for op in OPERATIONS}
    metrics_file = run.folder / "results/metrics.json"
    metrics = read_json(metrics_file) if metrics_file.is_file() else {}
    first_start = min((row["start_ns"] for row in run.scopes.values()), default=0)
    for key, title, namespace, inputs, outputs, stages, equation in OPERATIONS:
        if benchmark == "sphere":
            if key in {"wake_mesh", "wake"}:
                continue
            if key == "lu":
                inputs = ("body",)
        paths = [path for path in run.paths if path[-1] in stages]
        rows = [row for path in paths for row in run.paths[path]]
        attrs = {"Operation": equation}
        if rows and key != "pairs":
            elapsed = interval_union(rows) / 1e6
            results[key] = {"value": elapsed}
            attrs["Observed elapsed"] = f"{elapsed:.6g} ms"
            attrs["First recorded start"] = (
                f"{(min(row['start_ns'] for row in rows) - first_start) / 1e6:.6g} ms from first scope"
            )
            attrs["Stage"] = ", ".join(stages)
        else:
            attrs["Observed elapsed"] = "Unmeasured in this run"
        if key == "pairs":
            attrs["Observed elapsed"] = (
                "Unmeasured individually. Matrix worker scopes include evaluation and assembly."
            )
            attrs["Recorded operator"] = operator_label(run.observed_pairs(rows))
        if key in {"body", "wake", "lu", "solve", "rhs"} and (
            order := metrics.get("matrix_size")
        ):
            attrs["System dimension"] = str(order)
        for path in paths:
            for role, doc in stage_documentation(run, path, docs):
                attrs[f"{role} · {doc.title}"] = "\n".join(
                    (*doc.paragraphs, *doc.formulas)
                )
                location = f"{doc.file}:{doc.line}"
                if docs.identity.startswith("Verified Git revision "):
                    revision = run.manifest["solver_build"]["revision"]
                    location = f"https://github.com/FreGeh/flow5/blob/{revision}/{doc.file}#L{doc.line}"
                attrs[f"Source · {doc.title}"] = location
        nodes.append(
            {
                "id": key,
                "label": title,
                "namespace": namespace,
                "attrs": [{"key": k, "value": v} for k, v in attrs.items()],
                "incomingEdges": [
                    {
                        "sourceNodeId": parent,
                        "sourceNodeOutputId": "0",
                        "targetNodeInputId": str(i),
                    }
                    for i, parent in enumerate(inputs)
                ],
                "inputsMetadata": [
                    {
                        "id": str(i),
                        "attrs": [{"key": "Quantity", "value": quantities[parent]}],
                    }
                    for i, parent in enumerate(inputs)
                ],
                "outputsMetadata": [
                    {"id": "0", "attrs": [{"key": "Quantity", "value": outputs[0]}]}
                ],
            }
        )
    graph_id = f"{benchmark} · {run.backend}"
    return {"id": graph_id, "nodes": nodes}, {
        graph_id: {
            "results": results,
            "gradient": [
                {"stop": 0, "bgColor": "#f7fbff"},
                {"stop": 1, "bgColor": "#9ecae1"},
            ],
        }
    }


def export_computation_graph(run: Run, output: Path, docs=None) -> tuple[Path, Path]:
    graph, data = computation_graph(run, docs)
    output.parent.mkdir(parents=True, exist_ok=True)
    timing = output.with_name(f"{output.stem}.timing.json")
    output.write_text(json.dumps([graph], ensure_ascii=False, indent=2) + "\n")
    timing.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return output, timing


def write_explorer(
    graph_path: Path,
    timing_path: Path,
    output: Path,
    bundle: Path,
    report: Path | None = None,
    trace: Path | None = None,
) -> Path:
    """Host the upstream custom element with local graph and overlay data."""
    if not bundle.is_file():
        raise ValueError(
            "Install ai-edge-model-explorer-visualizer@0.2.0 locally or pass --visualizer"
        )
    collection = [{"label": "flow5", "graphs": json.loads(graph_path.read_text())}]
    timings = json.loads(timing_path.read_text())
    output.parent.mkdir(parents=True, exist_ok=True)
    asset = output.with_name(f"{output.stem}.viewer.js")
    if bundle.resolve() != asset.resolve():
        shutil.copyfile(bundle, asset)

    def json_script(value: object) -> str:
        return json.dumps(value).replace("<", r"\u003c")

    links = []
    for path, label in ((report, "Numerical report"), (trace, "Perfetto trace")):
        if path is not None:
            href = quote(
                os.path.relpath(path.resolve(), output.parent.resolve()), safe="/"
            )
            links.append(f'<a href="{href}">{label}</a>')
    nav = " · ".join(
        ["Edges show data dependencies. Timings are profiled scope durations.", *links]
    )
    output.write_text(
        f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>flow5 computational graph</title>
<script src="{escape(quote(asset.name))}"></script>
<body style="margin:0;display:grid;grid-template-rows:auto minmax(0,1fr);height:100dvh;font:14px system-ui">
<nav style="padding:6px 12px">{nav}</nav>
<script>
const viewer = document.createElement('model-explorer-visualizer');
viewer.graphCollections = {json_script(collection)};
viewer.config = {{hideNodeDataInInfoPanel: true}};
viewer.addEventListener('modelGraphProcessed', () => {{
  viewer.addNodeDataProviderDataWithGraphIndex('Observed scope elapsed (ms)', {json_script(timings)});
}}, {{once: true}});
document.body.appendChild(viewer);
</script>
</body></html>
""",
        encoding="utf-8",
    )
    return output
