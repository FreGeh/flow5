# Flow5 research reporting: investigation of established tools

**Prepared:** 13 December 2026  
**Repository:** [FreGeh/flow5, research branch](https://github.com/FreGeh/flow5/tree/research)  
**Inspected revision:** [`314933b8feb31bb8c92b0cf624c68370c9744dfa`](https://github.com/FreGeh/flow5/commit/314933b8feb31bb8c92b0cf624c68370c9744dfa)  
**Audience:** Codex and the developers of the HLRS flow5 research framework  
**Status:** Investigation and implementation decision guide; not an instruction to install every tool or an assertion that all proposals are feasible.

## 0. Executive decision

Stop expanding the bespoke report frontend. Preserve the numerical and measurement infrastructure; replace or substantially shrink its presentation layer using existing applications, standard templates, and library components. The project is a research instrument for understanding and replacing aerodynamic numerical kernels, not a frontend development project.

There are three distinct user activities:

1. **Exploratory performance analysis:** locate expensive code, drill into call paths, distinguish waiting and work, inspect threads and measured costs. Reuse an existing profiler such as Perfetto, HPCToolkit or Hotspot.
2. **Interactive numerical research:** select a measured operation, inspect the correct mathematical formulation, source, actual data, and alternative implementations. A thin Python data application using HoloViz Panel is the strongest candidate if linked selections are essential.
3. **Portable scientific reports:** share a fixed experiment or comparison, including figures, equations, numerical validation and provenance. A Quarto HTML document or dashboard is the strongest candidate if static, offline delivery is essential.

**Do not implement two competing frontends.** First test Quarto and Panel on the same small real run. If a static report with navigable sections and interactive plots is enough, select Quarto. If selecting a row must update arbitrary equations, source excerpts, kernel samples and comparison plots in a coordinated workspace, select Panel and explicitly accept a local Python server. If neither condition is met, examine the alternatives in this document before building custom components. Keep the current report as a regression fixture during evaluation.

| Role | Preferred established solution | Decision |
|---|---|---|
| Interactive research workspace | HoloViz Panel, standard template | First candidate for tightly linked views |
| Static report | Quarto, ordinary HTML or dashboard | First candidate for offline publication |
| Tables | Panel's Tabulator; Quarto's documented itables integration | Prefer framework-native widget; do not assume both provide identical trees |
| Scientific plots | Existing Matplotlib/PyVista, selectively Plotly | Reuse existing analysis functions and add only necessary interaction |
| Timeline | Perfetto | Already integrated; preserve |
| Native CPU profiling | Linux perf + Hotspot; HPCToolkit for HPC | Use rather than invent sampling profiler |
| Mathematical/API documentation | Doxygen, optionally Doxygen Awesome | Preserve existing source annotations |
| Kernel benchmark results | Google Benchmark and its comparison tool | Already used; extend workload coverage |
| Multirun analysis | pandas initially; evaluate Hatchet/Thicket as needed | Avoid new analysis framework until justified |
| Regression history | ASV as reference, optional adapter | Later, not primary report |

### Evidence and limitations

I inspected the public flow5 branch and its committed generated wing report, the original screenshot from the preceding review, profile JSONL, manifest, generator and documentation extraction code. This investigation rechecked the branch head and artifact counts. External claims are based on the official documentation, source examples and project repositories linked in each section. Visual descriptions distinguish the actual flow5 screenshot from upstream published screenshots and documented interfaces. No claim is made that every upstream demo was rendered interactively or every dependency tested locally. Upstream documentation is live and sometimes served at different versions; pin versions and commit IDs before implementing.

A small practical Plotly smoke test was performed; see section 13. Quarto, Panel, Doxygen and perf were unavailable in this execution environment, so their proposed integration remains an experiment for Codex. The original solver and its test suite were not rebuilt or executed here. The exact Q.ANT SDK and device capabilities are outside this frontend investigation.

---

## 1. Current state: facts from the repository

### 1.1 What already exists and should survive

- Native solver adapter and shared simulation path: `research/native/simulation.{h,cpp}`.
- Sphere and rectangular-wing benchmark geometries.
- Python CLI and experiment management under `research/src/flow5bench/`.
- Versioned runtime profile JSONL containing scopes, timestamps, parent IDs, logical lanes, source positions and selected diagnostics.
- Native C++ profiling scope macros and build-time removal of instrumentation.
- Structured data for actual matrix, RHS, solution, pressure and sampled kernel inputs/outputs in bounded diagnostic captures.
- Source and binary provenance, dirty-tree snapshots, Doxygen XML extraction from verified source.
- Perfetto-compatible trace export.
- Standalone Google Benchmark kernels and independent linear-system replay.
- Reference and CPU-batched thick-surface doublet potential implementations.
- Matplotlib/PyVista figures and notebooks.

Primary references: [README](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/README.md), [measurements](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/docs/measurements.md), [research Python modules](https://github.com/FreGeh/flow5/tree/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/src/flow5bench).

### 1.2 Actual report, not a mockup

[Open the published browser screenshot](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/examples/wing-report/preview.png) · [HTML source](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/examples/wing-report/report.html) · [complete fixture directory](https://github.com/FreGeh/flow5/tree/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/examples/wing-report).

![Published flow5 report screenshot](https://raw.githubusercontent.com/FreGeh/flow5/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/examples/wing-report/preview.png)

The screenshot shows a large dark-blue report header, generous padding, rounded sections and horizontal metric cards above a phase diagram. The main drill-down is a vertical tree of HTML disclosure elements. It works as an offline technical document but wastes screen area and requires repeatedly opening deeply nested sections. The source excerpts are separated near the end of the page. Timing values are difficult to compare visually because there is no sortable metric grid or conventional hotspot view.

At this revision:

| Fact | Value |
|---|---:|
| `report.py` | 595 source lines (excluding trailing newline) |
| `stage_docs.py` | 195 source lines |
| CSS | separate custom `research/report.css` |
| Published HTML | approximately 331 kB |
| Raw scope events in example | 50 |
| Aggregated displayed stage groups | 47 |
| Groups displaying missing stage documentation | 33 |
| Rendered formula images | 19 |

The example is a 128-panel TriLinear thin rectangular wing, 20 m/s, 5° angle of attack, two assembly workers and one BLAS thread. The recorded solver revision is `9200b504dc2c6c8e2c63322906f0ba3840489c7d`, not the later commit that publishes the example.

| Actual measured quantity | Value |
|---|---:|
| Process elapsed | 170.971 ms |
| Solver elapsed | 111.854 ms |
| Influence matrix | 34.467 ms |
| Wake contribution | 66.759 ms |
| LU factorization | 1.125 ms |
| Matrix worker lane 27 | 34.335 ms |
| Matrix worker lane 29 | 34.168 ms |
| Matrix worker elapsed union | 34.335 ms (rounded) |
| Matrix worker duration sum | 68.503 ms (rounded) |
| Velocity interactions | 16,384 |
| Potential interactions | 0 |
| Matrix order | 384 |
| Influence matrix storage | 1.125 MiB |

The source data show that the wake contribution is roughly 60% of solver time in this single small profiled case. The results are not a general statement about large wings or aircraft.

### 1.3 The most urgent semantic defect is independent of frontend choice

The wing's measured matrix stage groups documentation by `@stage{matrix_block}`. Multiple implementations share that label. As a result, the report describes TriUniform, the batched thick-surface path and Carley potential integrals even though this run executed the TriLinear normal-velocity path. A zero count for potential-specific branches does **not** establish that the Nintcheu-Fata mathematical procedure is never used in other velocity-related code; the current counters have limited scope. Global settings such as the manifest's `boundary_condition: dirichlet` also do not fully identify the effective operator for thin panels.

Fix this before polishing the presentation. Every displayed implementation should have explicit status: executed, available alternative, mathematical background, or unknown. Do not infer execution from a documentation tag or solely from an overall configuration flag.

### 1.4 Code boundaries to retain

[`report.py`](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/src/flow5bench/report.py) contains both valuable data logic and presentation code. Keep or extract the data logic (`_interval_union`, `_paths`, comparison compatibility, numerical summaries). Replace HTML string construction, bespoke source snippet links, custom navigation and CSS with framework functionality. [`stage_docs.py`](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/src/flow5bench/stage_docs.py) already validates historical source identity. Preserve that boundary. [`trace.py`](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/src/flow5bench/trace.py) should remain independent of the report framework.

---

## 2. Evaluation criteria and decision matrix

The purpose is not to select the most fashionable or feature-rich application. Judge each option by the amount of custom code and the correctness of the resulting research workflow.

| Criterion | Weight | Test |
|---|---:|---|
| Reuse, maintainability and minimal custom UI | 25% | Can an official template and documented components satisfy requirements? |
| Linked numerical/source exploration | 25% | Can selecting a real stage display its correct source, math and data? |
| Hierarchical performance navigation | 15% | Can users search, sort, expand and distinguish metric types? |
| Offline delivery and reproducibility | 15% | Can report be shared and rendered with network disabled? |
| Python/CLI integration | 10% | Can existing run artifacts and tests be reused without duplicating models? |
| Numerical visualization | 10% | Can pressure meshes, matrices, samples and comparison plots be shown? |

Indicative scores (1 poor, 5 strong; judgment from documented capabilities, not benchmark results):

| Candidate | Reuse | Linked | Hierarchy | Offline | Python | Plots | Weighted / 5 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Panel + standard widgets, local server | 5 | 5 | 4* | 2 | 5 | 5 | 4.40 |
| Quarto static document/dashboard | 5 | 2 | 3* | 5* | 5 | 5 | 3.95 |
| Quarto + Shiny Python server | 4 | 5 | 3* | 2 | 5 | 5 | 4.00 |
| Continue current custom HTML | 1 | 2 | 2 | 5 | 4 | 2 | 2.40 |

`*` Important qualification: the exact hierarchical table behavior and offline resources need to be tested. Panel's hierarchical DataFrame grouping is not a guaranteed equivalent to arbitrary Tabulator parent/child data. Quarto's documented Python table integration is itables, not Tabulator. Offline export does not imply arbitrary dynamic callbacks are available. These are selection scores, not measured usability. If a single-file report is a hard requirement, eliminate server-dependent solutions regardless of weighted score. If a linked detail pane is a hard requirement, a static dashboard without working linked interactions fails regardless of its score.

Dedicated profilers are not interchangeable with these frontends and should not receive a misleading aggregate score. They already perform specialized tasks far better than a generic report.

---

## 3. Candidate A: HoloViz Panel

**Role:** Python-native, locally served interactive scientific data explorer. Recommended first prototype when the user's desired workflow is repeated drill-down and linked inspection, rather than a document read from top to bottom.

### 3.1 Visual references and examples to reuse

| Actual upstream example | What to inspect and reuse |
|---|---|
| [FastListTemplate](https://panel.holoviz.org/reference/templates/FastListTemplate.html) | Default application shell, sidebar, content sizing, light/dark screenshots. Do not copy the tutorial's optional custom CSS. |
| [Build a Dashboard: wind turbines](https://panel.holoviz.org/tutorials/basic/build_dashboard.html) | Controls, data filtering, standard tables and plots in a single Python application. [Source tutorial](https://github.com/holoviz/panel/blob/main/doc/tutorials/basic/build_dashboard.md). |
| [Penguin Crossfilter](https://panel.holoviz.org/gallery/penguin_crossfilter.html) | Coordinated selection across plots, selection count and compact exploration. [Original HoloViz example](https://examples.holoviz.org/gallery/penguin_crossfilter/penguin_crossfilter.html). |
| [Build Crossfiltering Dashboard](https://panel.holoviz.org/tutorials/basic/build_crossfilter_dashboard.html) | Reusable cross-filtering and linked state patterns, especially for experiment comparisons. |
| [App gallery](https://panel.holoviz.org/gallery/index.html) | Portfolio Analyzer and VTK Interactive/Slicer examples; choose one actual gallery layout, not a new theme. |
| [Tabulator reference](https://panel.holoviz.org/reference/widgets/Tabulator.html) | Sorting, filtering, row selection, formatters, grouped tables and expandable row content. |
| [CodeEditor](https://panel.holoviz.org/reference/widgets/CodeEditor.html) and [LaTeX pane](https://panel.holoviz.org/reference/panes/LaTeX.html) | Native code and mathematical display rather than custom HTML. |

The template documentation includes screenshots of default light and dark modes. The example uses a standard header, sidebar for controls and main content composed of rows; the template already handles the surrounding application chrome. The wind turbine and penguin examples demonstrate a conventional scientific interface dominated by data, not a decorative hero area. For flow5, use the same structure with a compact run selector, metric selector, performance table and details area. Use a standard `pn.Row`, `pn.Column`, `pn.Tabs` or another documented layout. If FastListTemplate's cards waste space, try the default Bootstrap template or a plain Panel layout before writing CSS. The objective is a dense tool resembling a profiler, not a marketing dashboard.

### 3.2 How it is coded

Panel exposes Python objects for widgets, plots, layouts and templates. Python callbacks and reactive parameter bindings update the relevant components. It renders browser widgets through its supporting frontend libraries; application developers do not need to implement those widgets. Its public API evolves, so select a stable release and use the documentation matching that release.

The FastListTemplate example instantiates a standard template with sidebar controls, appends a row of plot objects to the main area and calls `.servable()`. The wind-turbine tutorial creates a data filter function and binds it to widgets. The penguin example uses HoloViews linked selections. These are the concrete reuse patterns.

Illustrative flow5 adaptation (new glue, not existing code or tested application):

```python
import panel as pn

pn.extension("tabulator", "plotly")

# Use verified data from the existing flow5bench loaders.
# table_df contains one row per aggregated call path with a stable path_id.
table = pn.widgets.Tabulator(
    table_df,
    show_index=False,
    selectable=1,
    header_filters=True,
    disabled=True,
    sizing_mode="stretch_width",
)

# This simple flat-table prototype is a baseline, not a claim that the
# wrapper supports arbitrary nested parent/child JSON automatically.
def details_for_selection(selection):
    if not selection:
        return pn.pane.Markdown("Select a measured stage.")
    path_id = table_df.iloc[selection[0]]["path_id"]
    return make_detail_view(path_id)  # standard Markdown, LaTeX, code, plot panes

selected_details = pn.bind(details_for_selection, table.param.selection)

template = pn.template.FastListTemplate(
    title="flow5 research",
    sidebar=[run_selector, metric_selector],
    main=[pn.Row(table, pn.Column(selected_details))],
)
template.servable()
```

This is a minimal sketch. Confirm selection mapping after filtering, sorting, pagination and switching runs; a stable row identity is preferable to treating a displayed row index as a permanent ID. Keep selected state per browser session, not a mutable global variable shared by multiple users. Avoid editing solver code through the report.

Run a local application using the documented `panel serve app.py --show` workflow. A future `bench explore` command can launch it after explicitly selecting the run root. Bind to localhost by default; do not expose private run artifacts to an unrestricted network server. The CLI should remain usable headlessly without importing Panel.

### 3.3 Functional fit

| Feature | Fit | Implementation |
|---|---|---|
| Run selector / filters | Strong | Standard Select, MultiChoice, TextInput widgets |
| Source / formula / input data on selection | Strong | Python binding to Markdown/LaTeX/CodeEditor and existing plotting functions |
| Sortable metric table | Strong | Tabulator |
| Arbitrary expandable call-path tree | Conditional | Test true parent-child hierarchy vs wrapper's MultiIndex grouping |
| Pressure mesh | Strong | Plotly pane or existing VTK/PyVista route |
| Matrix heatmap | Strong | Plotly/Matplotlib pane; bounded data |
| Caller/callee analysis | Data work required | Consume actual profile; Panel does not collect it |
| Comparison across many runs | Strong | DataFrame filters and reusable plotting functions |
| Offline static artifact | Limited for arbitrary Python callbacks | `save` with resources/state, or accept a local server |

### 3.4 Critical caveats

- **Tabulator wrapper is not native Tabulator.** Its documented `hierarchical=True` is based on MultiIndex grouping and aggregators. A call tree is not simply a set of sums grouped by function name. Test uneven-depth paths, repeated IDs and concurrent worker lanes. A flat searchable call-path table plus independent hierarchy plot may be better than forcing a custom tree widget.
- `row_content` and `embed_content` are useful for compact expansions, but eagerly embedding every source excerpt/matrix can bloat the application. Prefer a single selected detail pane.
- An offline local server can operate without internet, but it is not a standalone HTML file. The [embedding guide](https://panel.holoviz.org/how_to/export/embedding.html) describes exporting a bounded widget state space. Do not expect arbitrary Python callbacks to survive static export. A 47-stage × 100-run × 400-pair state space is not something to precompute blindly.
- [Save App to File](https://panel.holoviz.org/how_to/export/saving.html) documents inline resources. Test extensions, formula rendering, fonts and plot data with all network requests blocked. WebAssembly/Pyodide is an additional deployment model with package/runtime constraints; do not introduce it merely to avoid a simple local process.
- Use only the selected visualization stack. Do not add HoloViews, hvPlot, Plotly, Bokeh-specific custom plots and PyVista for every equivalent figure. Existing analysis code should determine the smallest useful set.

**Verdict:** strongest candidate for the actual interactive research explorer, with one mandatory prototype: select a real wake or matrix row, display only the executed implementation, render its formula and source, and inspect its captured input/output data using existing widgets. If this works in a small app without custom frontend code, Panel is a defensible choice.

---

## 4. Candidate B: Quarto

**Role:** scientific documents and static dashboards built from Markdown and executable Python cells. Recommended for shareable immutable run reports and experiment summaries, especially if offline HTML is important.

### 4.1 Visual and source references

| Actual example | Reuse |
|---|---|
| [Official dashboard gallery](https://quarto.org/docs/gallery/#dashboards) | Compare actual layouts before selecting one. |
| [Gapminder live dashboard](https://jjallaire.github.io/gapminder-dashboard/) | Multi-plot scientific dashboard with an interactive data table. [Source repository](https://github.com/jjallaire/gapminder-dashboard), `gapminder.qmd`. |
| [Dashboard introductory QMD example](https://quarto.org/docs/dashboards/index.html) | The documented complete minimal Python dashboard: YAML, Markdown row headings, Python figure cells. |
| [Stock Explorer](https://jjallaire.github.io/stock-explorer-dashboard/) | Compact summary values and plot expansion; avoid unnecessary hero graphics. |
| [Linked views example](https://cscheid.github.io/quarto-dashboard-ojs-examples/flights.html) | Evidence that linked client-side visualizations are possible, but uses Observable JS, external imports and a WASM/database workflow. Not a low-complexity offline Python template. |
| [HTML themes](https://quarto.org/docs/output-formats/html-themes.html) and [dashboard theming](https://quarto.org/docs/dashboards/theming.html) | Select a built-in light theme, e.g. Cosmo or default, without modifying its CSS. |

Quarto's normal HTML document can be more appropriate than its dashboard format. A normal document provides headings, a table of contents, mathematical narrative, captions and code blocks; the dashboard format provides rows/columns, cards, pages and tabs. A flow5 report need not fill the entire viewport with KPI cards. Test both using the same content and choose the simpler visual structure.

The live Gapminder report exposes plot sections and a DataFrame table. Its upstream QMD example shows how most of the layout can be expressed using section headings and executable Python cells, rather than a hand-written HTML template. The live example's remote dependencies and browser behavior are not automatically identical to an offline flow5 report.

### 4.2 How it is coded

The Quarto executable processes `.qmd` or `.ipynb` sources, executes Python at render time through its documented computational integration, and generates the HTML and assets. Layout, code formatting, navigation and themes are Quarto responsibilities. Python code should load already measured data; never rerun an expensive solver when viewing/rendering a historical report.

Minimal adapted sketch (syntax based on official docs, not a successfully rendered flow5 report):

````markdown
---
title: "flow5 experiment"
format:
  html:
    theme: cosmo
    toc: true
    embed-resources: true
    self-contained-math: true
execute:
  echo: false
params:
  run_dir: "examples/wing-report"
---

```{python}
# Load verified artifacts using flow5bench's report data adapter.
run = load_report_data(params['run_dir'])
```

## Runtime

```{python}
plot_phase_durations(run)
```

## Performance table

```{python}
from itables import show
show(run.stage_table)
```

## Numerical method

Render source-derived mathematical descriptions and verified code excerpts.

## Numerical validation

```{python}
plot_pressure(run)
```
````

For a dashboard, set `format: dashboard` with documented dashboard-specific settings and replace ordinary sections with the official page/row/column/tabset syntax. Prefer adapting the upstream template structure verbatim where its license permits; use original flow5 data and text. Parameter access varies with engine and documented parameter mechanism, so validate the precise QMD/CLI parameter usage on the pinned version instead of assuming this sketch runs unchanged.

Possible command: `quarto render report.qmd -P run_dir:PATH` after verifying parameter syntax. The existing `bench report RUN_ID` can invoke the renderer, preserving its user-facing contract. Handle an absent Quarto executable gracefully and keep analysis dependencies optional.

### 4.3 Interactivity: the actual distinction

- Plotly zoom, hover, legend interactions and built-in drill-down charts can run in browser-side JavaScript after rendering.
- Quarto's [data display documentation](https://quarto.org/docs/dashboards/data-display.html) explicitly documents `itables` for sortable/filterable pandas or Polars tables. It does not imply a built-in arbitrary call tree or a cross-component Python callback.
- [Observable JS](https://quarto.org/docs/dashboards/interactivity/observable.html) provides client-side reactive logic, but using it to implement the entire explorer would reintroduce a custom JavaScript application. Do not choose it unless a small documented example solves a real need.
- [Shiny for Python](https://quarto.org/docs/dashboards/interactivity/shiny-python/) supports server-backed interactive documents. That is a valid third option if the group already uses Shiny, but it changes the deployment model and competes with Panel. Do not add both.
- Widgets that rely on a live Jupyter kernel or server must not be advertised as working in a static HTML export without testing.

### 4.4 Offline behavior

The [HTML publishing documentation](https://quarto.org/docs/output-formats/html-publishing.html) documents `embed-resources: true` and explains that mathematical libraries are not embedded by default; `self-contained-math: true` requests their inclusion. This is worth testing before retaining the custom Matplotlib equation renderer. The latter remains a robust fallback for supported formulas, but its mathtext subset is not full LaTeX and image formulas are less selectable/searchable than text-based math. Ensure source TeX is preserved for copying.

Dynamically loaded JS modules, resources, fonts and iframes may remain external. A self-contained report may still link to raw artifacts that are not embedded. Distinguish:

- standalone HTML with embedded visual assets;
- a relocatable run directory including raw files and trace;
- a report that needs local HTTP service;
- a report that needs internet.

For DLR/HPC sharing, a relocatable directory (or zip) may be better than a huge single HTML file. The report should be usable without connecting to a third-party service. Test the actual selected format in a browser using both local file and local server viewing if needed.

**Verdict:** best portable reporting candidate, and simplest overall if linked arbitrary source/mathematics selection is not essential. Quarto plus a standard table and Plotly may already satisfy much of the original request; do not add a direct Tabulator integration unless there is a measured functional gap.

Sources: [dashboard layout](https://quarto.org/docs/dashboards/layout.html), [Python cells](https://quarto.org/docs/computations/python), [interactivity](https://quarto.org/docs/dashboards/interactivity/), [deployment](https://quarto.org/docs/dashboards/deployment.html).

---

## 5. Tabulator and itables: tables, not application frameworks

### 5.1 Native Tabulator

**Visual reference:** [official nested data example](https://www.tabulator.info/docs/6.x/tree/), [formatters](https://www.tabulator.info/docs/6.x/format/), [filtering](https://www.tabulator.info/docs/6.x/filter/), [setup options](https://www.tabulator.info/docs/6.x/options/). The official examples show conventional rows and columns, native disclosure controls for nested data, header sorting/filtering and built-in cell progress formatting. This is much closer to a profiler's data grid than a list of cards. Use one of its existing themes, not recreated styles.

**Implementation:** JavaScript data grid with a configuration object and JSON data. Native `dataTree: true` uses nested row data (default `_children` field). Built-in formatters handle numeric display/progress; header filters and sorters handle data exploration. Conceptual adaptation of the documented tree API:

```javascript
const grid = new Tabulator("#stages", {
  data: stageTree,
  dataTree: true,
  dataTreeStartExpanded: false,
  columns: [
    {title: "Stage", field: "label", headerFilter: "input"},
    {title: "Elapsed (ms)", field: "elapsed_ms", sorter: "number"},
    {title: "% solver", field: "solver_pct", formatter: "progress",
     formatterParams: {min: 0, max: 100}},
    {title: "Calls", field: "calls", sorter: "number"}
  ]
});
```

This illustrates a direct JS integration only. If using Panel, first use the documented Python widget. If using Quarto, first use its supported table integration. Only adopt direct Tabulator if true tree behavior is a requirement that cannot be handled by the selected framework's standard component. The direct JS widget still requires data adaptation and local asset packaging; avoid authoring wrappers, new themes and bespoke event handlers until justified.

**Important semantic requirements:** sort numeric values as numbers, not formatted strings; preserve ancestor context during filtering; don't sum elapsed child intervals when grouping; do not imply that progress bars add to 100%; use null for unmeasured, not zero. Test recursive paths, repeated names and differing depth. If a wrapper's grouping creates artificial hierarchy rows with inappropriate aggregators, use a flat table instead of displaying false results.

### 5.2 itables

Quarto officially documents Python `itables` (interactive DataTables-based tables) for sorting, search/filtering and extensions. This is likely sufficient for flat hotspots, run manifests and comparison tables. It is not a drop-in arbitrary tree implementation. A call-path column, indentation or breadcrumb, a separate top-down icicle for additive metrics, and source-section links may provide enough usability without any custom JS.

**Verdict:** choose exactly one primary grid component per frontend. Native Tabulator is best when true tree rows are essential and the chosen integration actually supports them. Standard itables is preferable to a custom JS dependency in a Quarto report if a flat view is enough.

---

## 6. Visualization libraries: Plotly, PyVista and Matplotlib

### 6.1 Plotly

**Visual examples:** [icicle charts](https://plotly.com/python/icicle-charts/), [heatmaps](https://plotly.com/python/heatmaps/), [3D mesh](https://plotly.com/python/3d-mesh/), [box plots](https://plotly.com/python/box-plots/), [HTML export](https://plotly.com/python/interactive-html-export/). The figures already supply axes, colorbars, hover details, zoom, legends, path navigation and export controls. Use the existing `plotly_white` or default template and consistent scientific units. Do not implement charts by constructing SVG rectangles or manual JS.

**How coded:** Python `plotly.express` or `plotly.graph_objects` constructs a figure specification consumed by Plotly.js. Figures can be displayed in Quarto or Panel or exported with `write_html`. A single simple figure can be used without any app framework.

Recommended concrete plots:

| Plot | Data | Use and constraints |
|---|---|---|
| Horizontal bar | Non-overlapping major stage intervals | Identify dominant costs immediately; separate solver and process denominators. |
| Sorted bar or table | Exclusive sampled CPU cost | Hotspots without ancestor double-counting. |
| Icicle | An additive call-path metric | Use `branchvalues="total"` only if children fit within parent; not raw cross-lane wall time. |
| Matrix heatmap | Bounded captured matrix | Original row-major matrix, exact shape, signed color scale, row/column IDs. |
| Error heatmap | Candidate minus reference matrix | Same mesh and ordering, distinguish abs/relative error. |
| Mesh3d | Mesh vertices, triangle indices, panel Cp | Use `intensitymode="cell"` for panel-averaged Cp; do not interpolate falsely. |
| 3D pair plot | Two triangles and captured quadrature points | Distinguish receiver/emitter, branch labels and physical coordinate units. |
| Log-log line/scatter | Problem size vs time/memory/error | Actual panel count and matrix dimension, not requested size alone. |
| Box/scatter | Individual repetitions | Show observations and dispersion; avoid misleading means only. |
| Accuracy-runtime scatter | Matched backend cases | Identify Pareto trade-offs, errors and runtime together. |

Example adaptation using the actual published wing phase values (not all phases):

```python
import plotly.graph_objects as go

fig = go.Figure(go.Bar(
    y=["Wake contribution", "Influence matrix", "LU factorization"],
    x=[66.759478, 34.467159, 1.124588],
    orientation="h",
))
fig.update_layout(xaxis_title="Elapsed time [ms]")
```

The exact offline rendering of this simple chart was tested in the investigation environment (section 13). Its standalone HTML was roughly 4.85 MB because it includes the Plotly JS bundle. Embedding the same bundle separately for every chart is wasteful. Use one shared local bundle through the selected framework or export a directory with shared assets; verify resource handling. For small reports without zoom requirements, Matplotlib SVG remains excellent.

### 6.2 PyVista and VTK

The repo already uses PyVista. **Start by reusing existing mesh-to-pressure association and plotting code.** VTK/PyVista provides scientific mesh rendering, scalar data at points/cells, colorbars, camera controls and mesh processing. [PyVista plotting gallery](https://docs.pyvista.org/examples/index.html) and [Plotter.export_html](https://docs.pyvista.org/api/plotting/_autosummary/pyvista.Plotter.export_html.html) are the visual/source reference. The latter documents interactive HTML scene export with the optional `trame` dependency.

```python
# Conceptual reuse of a correctly matched mesh from current flow5bench code.
mesh.cell_data["Cp"] = cp_per_triangle
plotter = pv.Plotter(off_screen=True)
plotter.add_mesh(mesh, scalars="Cp", show_edges=True)
plotter.export_html("pressure.html")  # requires compatible trame stack
```

Do not adopt a second 3D renderer for the same task unless there is a meaningful advantage. Plotly Mesh3d is relatively simple for an ordinary triangular surface with per-face scalars; PyVista is stronger if existing mesh topology utilities, clipping or scientific VTK data are needed. Compare actual file sizes and WebGL usability for the intended meshes. Static image fallback should remain available for headless systems.

### 6.3 Matplotlib

Already present; retain for static plots, SVG figures, convergence graphs, publication figures and simple formula fallback. Use existing plotting modules and return figure objects rather than writing duplicate chart code in the report. The current `_formula` uses mathtext to produce inline SVG; it catches unsupported expressions and shows TeX instead. If using Quarto or Panel, prefer their existing math renderers when verified offline; do not invent a formula rendering service.

### 6.4 Numerical data safeguards

At 5,120 TriLinear panels the dense matrix has order 15,360 and about 1.76 GiB of FP64 values. Do not export it wholesale as JSON or feed every entry to a browser. Use bounded captures, sampled/tiled views and aggregate statistics with explicit sampling labels. Keep raw exact numeric data separate from display rounding. Matrix axes must identify receiver basis vs emitter basis. Before showing a pressure mesh, verify exact mapping from exported pressure to the actual STL triangle or native mesh identity; never assume STL ordering or vertex deduplication preserves panel indexing.

**Verdict:** use existing Matplotlib/PyVista first, add Plotly selectively for real interactivity. Do not build a general charting or 3D engine.

---
## 7. Perfetto: keep the timeline as an external specialized viewer

**Role:** temporal analysis of execution, worker overlap, dependency flows, counters and eventually host/device activity. Already integrated in flow5. Do not write a second timeline component.

### Visual references and information architecture

- [Official Perfetto UI guide](https://perfetto.dev/docs/visualization/perfetto-ui): inspect the screenshots, timeline track arrangement, zoom/navigation, selection and details behavior.
- [Live viewer](https://ui.perfetto.dev/): open the existing `report.perfetto.json` from the wing fixture.
- [External trace format guide](https://perfetto.dev/docs/getting-started/other-formats): actual import examples for Chrome JSON and other profiling formats.

Perfetto is a dense time-oriented workspace. Horizontal position represents time, track position separates execution contexts, and a slice represents a duration. The user can zoom, pan, select an event or inspect its metadata instead of scrolling through repeated headings. Its purpose is chronological behavior: what happened when, and which work overlapped? It is not a substitute for an additive call-path profile or a mathematical report.

### How it is coded

The existing Python exporter maps validated JSONL scope records to Chrome Trace Event JSON. Complete duration events use `ph: "X"` with start and duration (Chrome JSON convention uses microseconds), process/thread IDs, name and arguments. Worker relationships are represented by cross-track flow events. The trace processor imports them and stores queryable structures. Keep nanosecond timing in the canonical flow5 JSONL; conversion and rounding belong only at the export boundary.

Schematic Chrome JSON event for a single scope (illustrative values, not the actual start timestamp):

```json
{
  "name": "matrix_block",
  "cat": "flow5",
  "ph": "X",
  "pid": 1,
  "tid": 27,
  "ts": 1000,
  "dur": 34335.107,
  "args": {
    "stage_id": "matrix_block",
    "implementation_id": "trilinear.velocity.reference"
  }
}
```

The native code should not need to know about the Perfetto UI. Retain `trace.py` as the adapter. The report should provide the trace artifact path and a short opening instruction. Future experiments may optionally use the native Perfetto SDK or protobuf traces for richer device/counter integration. Perfetto documents Chrome JSON as a legacy compatibility format, so regression-test it against the trace processor; do not migrate while the current output is sufficient.

Perfetto's [SQL getting-started guide](https://perfetto.dev/docs/analysis/perfetto-sql-getting-started) and [trace processor CLI reference](https://perfetto.dev/docs/reference/trace-processor-cli) show an existing route for programmatic analysis. For example:

```sql
SELECT name, COUNT(*) AS calls, SUM(dur) / 1e6 AS summed_ms
FROM slice
WHERE dur >= 0
GROUP BY name
ORDER BY summed_ms DESC;
```

Here `dur` is in nanoseconds in the processor's normalized slice table. The result is a sum of elapsed slice durations, not CPU time and not necessarily total wall-clock latency. Parent and child slices overlap. Use this query only for the explicitly labelled aggregate, not as a stage-share calculation. Add track context and source/implementation arguments where needed. For complex interval operations, investigate the processor's interval functions rather than implementing a second trace query engine.

### Integration and limits

- Current trace export already passed a repository-documented Perfetto trace processor import test. Retain and expand that automated check.
- Logical worker lanes are not automatically OS thread IDs. Add real thread/process/device IDs only when useful and record the mapping. Do not label the current lane timeline as CPU scheduling data.
- Without scheduler events, a long worker slice does not reveal whether the worker was executing, blocked or descheduled. Linux system tracing or sampling is a separate measurement.
- Device events with an independent clock require calibrated clock alignment or an explicitly separate timeline. Never silently compare raw device timestamps to the host clock.
- The [embedding API](https://perfetto.dev/docs/visualization/embedding-api-reference) supports controlled trace transfer to a viewer and explicit sharing flags. This could eliminate manual file selection later, but do not build a custom integration first. For unpublished DLR/Q.ANT data, use a verified local viewer/deployment if required, never automatically generate share links or upload traces to third-party services. The public viewer requires initial web assets unless a suitable cached/local version is available.

**Verdict:** immediate keep. Perfetto handles all timeline UI. Improve the data, not the viewer. Use a single trace export format initially and let specialized tools provide deeper capabilities.

---

## 8. Existing native profiling applications: what to copy conceptually and what to use directly

### 8.1 HPCToolkit / hpcviewer

**Role:** optimized HPC application profiling, source correlation, call-path analysis and parallel efficiency. This is the closest functional design reference for a serious flow5 performance explorer.

**Visual references:** [hpcviewer user manual](https://hpctoolkit.gitlab.io/hpctoolkit/users/hpcviewer/hpcviewer.html), especially the annotated Profile View, Top-down View, Bottom-up View, Flat View, Derived Metrics, and Trace View figures; [HPCToolkit overview](https://hpctoolkit.org/). The profile view places source/metric details in one pane and navigation/metrics in another. Rows are compact, metrics occupy aligned columns, and function context remains visible. The interface emphasizes a selected metric, source position and calling context rather than visual decoration.

**What to take from this design:**

- A single metric selector controlling the cost view.
- Top-down call paths to understand where work arises.
- Bottom-up costs to see which callers contribute to a hotspot.
- Flat function/source view to rank expensive operations regardless of call path.
- Separate inclusive/exclusive columns, with units and metric definitions.
- Source code at the selected call site/function body, not a long global list of snippets.
- Hot path/filtering and per-thread variability views when useful.

The manual explains why recursive calls cannot be handled by naively summing inclusive costs of all occurrences. Costs are reconstructed from the appropriate exclusive metric and call contexts. This is important for mathematical and hardware kernels invoked from many different stages.

**How it is coded/used:** HPCToolkit's documented workflow uses a sampling collector (`hpcrun`), program structure information (`hpcstruct` where appropriate), analysis (`hpcprof` or version-specific parallel tooling) and a performance database opened by `hpcviewer`. The project's official source repository for hpcviewer is linked from the manual. The application is a standalone viewer, not a Python report widget. Use its binaries and native data format; do not port its GUI code into flow5.

Practical first investigation:

1. Ask which version/modules are available at HLRS, and use that version's documentation rather than assuming a specific local install.
2. Build an optimized flow5 executable and libraries with suitable debug information. Preserve compiler flags and distinguish this profiling build from the published clean baseline.
3. Run a medium/large CPU case directly through the native adapter under the collector, with the same numerical configuration and thread placement.
4. Generate the performance database and open it in hpcviewer. Verify whether `computeNFIntegrals`, velocity functions, wake integration and BLAS library frames are resolved.
5. Store command, tool version, event type, sample count, artifacts and source identity alongside run metadata. Use Hatchet only if importing metrics into Python materially helps the study.

The exact invocations depend on HPCToolkit release and installed modules; do not invent commands that have not been tested. Source-level sampling estimates attribution, not exact per-call timings, and optimized code may be inlined or merged. The sample source position can have uncertainty and a missing symbol must remain unknown. HPCToolkit's support for CPU/GPU environments is not evidence that it understands Q.ANT hardware. Q.ANT-specific device work needs its own supported SDK telemetry.

**Verdict:** use for native HPC investigations and adopt its functional organization, not its desktop appearance or internal code. Its analysis can complement the explicit mathematical stages without increasing their instrumentation count.

### 8.2 Linux perf + KDAB Hotspot

**Role:** low-friction native profiling on Linux workstations. This is particularly relevant to the AMD Ryzen workstation used in the published flow5 benchmark and may be the simplest immediate hotspot workflow if permissions allow.

**Visual and source references:** [Hotspot project](https://github.com/KDAB/hotspot), [official KDAB overview](https://www.kdab.com/software-technologies/developer-tools/hotspot/), [perf-stat manual](https://man7.org/linux/man-pages/man1/perf-stat.1.html), [Linux kernel perf security documentation](https://www.kernel.org/doc/html/latest/admin-guide/perf-security.html).

Hotspot is a standalone Linux perf GUI. Its native views show ranked functions/cost, top-down and bottom-up call trees, flame graphs, timelines and source/disassembly correlation. The compact flame graph and caller/callee views are a better reference than a general dashboard. It is implemented as a native GUI and consumes profiling data; there is no need to embed it in an HTML report. The repository also documents unwinding problems and limitations relative to `perf report`.

**Data acquisition and integration:** benchmark the actual native executable, not the Python CLI's source verification, subprocess setup and report generation. Use the exact resolved driver command and environment from the manifest; do not reconstruct it incorrectly by hand. Example commands are schematic and require local permission and valid native arguments:

```bash
# Run only with supported counters and permission on the target machine.
perf stat -e task-clock,cycles,instructions,cache-misses,context-switches \
  -- /path/to/sphere-native <native-arguments>

# Sampling on an optimized, symbolized build; choose rate based on workload.
perf record -F 99 --call-graph dwarf -o perf.data \
  -- /path/to/sphere-native <native-arguments>

perf report -i perf.data
# Open perf.data in Hotspot for graphical analysis.
```

Select counter events from `perf list` for the actual CPU. Event availability, multiplexing and counter interpretation differ between CPUs. Retain event names, scaling/running percentages and permission failures. Prefer multiple seconds of native computation or a suitable repeated workload when sampling; a 112 ms solver run at 99 Hz would produce very few expected samples for short stages. Separate hardware-counter and sampling runs from clean benchmark runs.

For call-stack collection, compare frame-pointer and DWARF methods on optimized code. DWARF collection can impose substantial trace size/overhead; frame-pointer support depends on the executable and libraries. Source lines and library internals require corresponding binaries/debug information. Verify the profiler's own effects rather than assume negligible overhead.

**Specific blocker:** the flow5 measurements document that Linux perf events were denied on the original host. A report must display unavailable metrics as unavailable, not zero. Check the target cluster's profiling policy and supported modules; do not modify security sysctls or request privileged collection casually. Software counters may be available even when PMU events are not, but test them. Use a permitted environment or the existing semantic profiler if hardware sampling cannot be collected.

**Verdict:** try first for local sampling if the host permits. Use Hotspot directly. If permissions or HPC scale favor HPCToolkit, adopt that instead for the relevant environment.

### 8.3 Speedscope

**Role:** portable interactive stack/profile visualization for sampled or evented profile data. Particularly useful as a minimal reference for function-level drill-down.

**Visual/source references:** [live application](https://www.speedscope.app/), [upstream repository and screenshots](https://github.com/jlfwong/speedscope), [custom import formats](https://github.com/jlfwong/speedscope/wiki/Importing-from-custom-sources).

Three distinct existing views are useful design precedents: chronological stack view, a cost-sorted aggregated flame view, and a function table with caller/callee flame views. These views use zoom/search and a selected metric rather than cards. The interface answers the same hotspot question from several perspectives without a bespoke diagram for every function.

**Implementation:** Speedscope is an existing browser viewer with documented sampled and evented profile representations, plus support for other stack formats. A sampled representation associates frame stacks with weights; an evented representation opens/closes frames in temporal order. An exported profile must match the selected representation's semantics and units. For sampled perf output, preserve event type and weights and use an established conversion route where possible. Do not turn the cross-thread semantic hierarchy directly into a single stack by flattening timestamps, since different threads execute concurrently. A per-lane evented export could be possible, but Perfetto already covers that use case.

**Practical reuse:** If the team prefers a small web stack viewer for sampled hotspots, use a packaged Speedscope release or an existing supported import path. Retain the native viewer's own interface. A custom exporter is justifiable only if native perf/HPCToolkit conversion is missing and it answers a distinct question from Perfetto. Do not reimplement flame graphs in Quarto or Panel merely to imitate Speedscope.

**Limitations:** no aerodynamic mathematical context, limited relevance for raw device/worker dependency analysis compared with Perfetto, and costs are only meaningful with correctly collected/imported data. Verify source path availability and symbol resolution separately.

**Verdict:** optional. Perfetto's external-format guide also documents sampled stack imports; test which one viewer meets the need before maintaining two conversions.

### 8.4 Intel VTune Profiler

**Role:** reference design and optional profiler when the actual hardware and installation support it.

**Visual/source references:** [official Hotspots View](https://www.intel.com/content/www/us/en/docs/vtune-profiler/user-guide/2026-0/hotspots-view.html), [Hotspots CPU analysis](https://www.intel.com/content/www/us/en/docs/vtune-profiler/user-guide/2024-2/basic-hotspots-analysis.html), [source analysis](https://www.intel.com/content/www/us/en/docs/vtune-profiler/user-guide/2024-1/viewing-source.html). These documents illustrate a ranked hotspot summary, bottom-up analysis, source/assembly drill-down, timeline and related metrics. The source view points users at the measured hot lines rather than merely the definition of a function.

**How used:** the collector generates result data that can be inspected with the GUI or supported CLI reports. Debug symbols enable source correlation. Some advanced analyses depend on supported CPU/PMU capabilities, sampling drivers and tool version. Do not assume the Ryzen workstation or Q.ANT devices expose all Intel-specific analyses.

**What to adopt:** separate summary from hotspot and source views; sort by the metric actually measured; show the source and assembly only when the available measurements support it. Do not reproduce Intel-specific visual styling, icons or proprietary UI assets. Use its information architecture and standard components in the chosen open-source frontend if necessary.

**Verdict:** design reference, optional actual profiler on supported systems. Linux perf/HPCToolkit are better initial cross-environment choices. There is no reason to introduce VTune as a required reporting dependency.

### 8.5 KCachegrind / Callgrind (additional option)

**Role:** detailed call/cost/source inspection in a diagnostic run, not the primary timing benchmark.

[Official screenshot tour](https://kcachegrind.github.io/html/Screenshots.html), [GUI views](https://kcachegrind.github.io/html/GUIViews.html), [Callgrind format](https://kcachegrind.github.io/html/CallgrindFormat.html). The screenshot tour shows compact function lists, callers/callees, call graphs and source lines annotated with costs. It is another useful reference for how a traditional profiler avoids excessive UI decoration.

KCachegrind reads Callgrind-compatible profiling data. Valgrind Callgrind and Cachegrind collect instrumented/simulated cost data; their execution overhead can be large and their counts must not be interpreted as clean hardware execution time. For a small isolated kernel, instruction-level diagnostic cost can be valuable when PMU events are restricted, but the result is not equivalent to native cache counters. Run only a small diagnostic case, use separate artifacts, and do not compare its instrumented elapsed time to the normal benchmark.

**Verdict:** optional fallback and useful visual reference. Do not add a custom Callgrind export unless it serves a concrete use case.

---

## 9. Doxygen, Doxygen Awesome and mathematical documentation

### 9.1 What exists upstream and in flow5

Flow5 already uses Doxygen-compatible formulas such as `\f$ ... \f$`, and the research branch now defines a custom `@stage{...}` alias in [`research/Doxyfile`](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/Doxyfile). It generates XML on selected source files and extracts formulas/descriptions into `StageDoc` objects. For verified historical runs, `stage_docs.py` reconstructs source from a sealed Git revision or snapshot rather than silently using current working-tree code.

The existing approach is valuable and should not be replaced with a second mathematical database. The issue is the granularity and semantics of stage-to-function association.

### 9.2 Doxygen Awesome visual references

- [Live documentation using its own theme](https://jothepro.github.io/doxygen-awesome-css/), including the published screenshot and installation instructions.
- [OpenCV documentation](https://docs.opencv.org/5.x/) and [Zephyr documentation](https://docs.zephyrproject.org/) are listed by the theme author as examples; examine the actual project-specific Doxygen pages rather than assuming every page uses the theme.
- [Doxygen Awesome upstream source](https://github.com/jothepro/doxygen-awesome-css) and its [MIT license](https://github.com/jothepro/doxygen-awesome-css/blob/main/LICENSE).

Its normal structure is a documentation sidebar, searchable navigation, source/API sections, conventional typographic hierarchy and code highlighting. Light/dark rendering and spacing are handled by the existing theme. It modernizes Doxygen rather than requiring a separate HTML structure. This is a more appropriate style for mathematical definitions and C++ source than the current report's oversized header and repeated nested cards.

**How coded:** Doxygen generates HTML and XML from annotated C++. The theme provides CSS and optional supported JS extensions. Install a pinned compatible release by package, submodule or documented asset copying; configure the corresponding stylesheet/options in Doxygen. Do not copy the full Doxygen generated output or create a new theme. Use the existing XML extraction pipeline for runtime reports. A full API documentation build can use a separate config if needed, but start from the existing `Doxyfile` and share input/alias settings instead of duplicating them inconsistently.

[Doxygen formula docs](https://www.doxygen.nl/manual/formulas.html) describe supported inline and display math and `USE_MATHJAX` for HTML. Verify the theme/Doxygen version combination, local MathJax resources or image-based offline math, and link behavior before making themed HTML docs a dependency.

### 9.3 Correct execution-to-documentation mapping

Proposed data model (names illustrative, not mandated):

```text
Semantic stage: assembly.matrix_block
  Implementation: trilinear.velocity.reference
    Evidence: emitted implementation event / branch counters
    Doxygen member: Panel3::scalarProductDoubletVelocity
    Documentation role: executed
  Implementation: trilinear.potential.reference
    Documentation role: available alternative
  Concept: boundary integral doublet operator
    Documentation role: mathematical background
```

A semantic stage groups related work; an implementation ID identifies the actual selected code path. A scope's `std::source_location` identifies the instrumentation call site, not necessarily every callee it reaches. Record both call site and implementation identity as needed; do not claim a precise dynamic call graph from source locations alone.

Recommended minimal changes:

- Keep `@stage` for grouping. Add an implementation annotation or another lightweight explicit mapping where one stage can execute different code paths. Extend the existing Doxygen alias mechanism instead of creating parallel LaTeX files.
- Record selected implementation IDs and counts once per coarse stage or per worker block, with branch counts for mixed paths. Avoid timers or per-pair JSON events solely for documentation.
- Record known alternatives and theoretical background separately. For incomplete traces or legacy runs, label the executed implementation unknown rather than guessing.
- Include input/output definitions, mathematical symbols and units, applicability, singularity behavior, precision, assumptions and references in Doxygen comments. Distinguish equations defining an operator from a particular numerical approximation.
- Preserve the XML structure where it matters. The current `_plain`/formula extraction splits prose and formulas into separate collections; it can lose ordering, parameter-table structure, cross-references and formatting. Evaluate rendering through Doxygen's HTML or extracting richer structured content before writing more ad hoc parsing. Keep tests for formulas appearing in their correct context.
- Include the exact source identity in reports. Store run-specific doc/source content or regenerate from a verified snapshot; pin the Doxygen config, renderer and tool versions if reproducible rendering matters. Never silently use current source to explain an old run.

### 9.4 Priority documentation targets

| Actual numerical operation | Required documentation |
|---|---|
| Thin-surface TriLinear matrix assembly | Normal-velocity test integral, normal orientation, basis indexing, quadrature |
| Thick-surface TriLinear matrix assembly | Potential test integral, self jump, branch selection and normalization |
| Source RHS | Source density convention and elementary motion vectors |
| Wake assembly | Trailing-edge contribution, wake geometry and how it updates the dense matrix |
| Nintcheu-Fata / Carley | Correct domain, singular/near-plane cases, quantities actually returned |
| Surface velocity reconstruction | Node connectivity, gradient/reconstruction operation, mapping to panels |
| Pressure | Tangential velocity, normalization and difference between thin/thick pressure treatment |
| Linear solve | Matrix orientation, factorization, pivots, RHS and residual |
| Induced drag | Wake/far-field definition, assumptions, reference dimensions |

Do not derive equations from C++ using an LLM and publish them unverified. Read the upstream numerical comments and relevant papers, compare to the implementation and test representative cases. Existing documentation can itself be stale; verification against the actual code is necessary. A mathematical statement should identify whether it is exact, schematic, approximate or specific to one solver path.

**Verdict:** preserve Doxygen as the mathematical source of truth. Use Doxygen Awesome for conventional API documentation if useful; do not make Doxygen itself generate every benchmark dashboard. The report links to or reuses verified docs; it does not duplicate them.

---

## 10. Benchmark suites and multi-experiment analysis

### 10.1 Airspeed Velocity (ASV)

**Role:** performance regression history across revisions, machines and parameters. It is not a profiler and not a numerical solver frontend.

**Visual and code references:** [ASV upstream repository](https://github.com/airspeed-velocity/asv), [using ASV](https://asv.readthedocs.io/en/latest/using.html), [benchmark types](https://asv.readthedocs.io/en/stable/benchmarks.html), [Newton physics benchmark site](https://newton-physics.github.io/newton-asv/). The Newton example is a real physics project using ASV's presentation conventions. The text-accessible live page exposed the benchmark grid, benchmark list, regression section and axis/reference/commit controls; the actual interactive graphs did not render in the text retrieval, so their populated contents were not independently inspected. Use the upstream examples and a browser to evaluate the visual behavior.

The relevant interface is conventional: metric selector, parameter/machine filters, time/commit series, regression links and data points. It does not confuse the latest single run with a stable regression. ASV's data model accommodates missing observations across commits.

**How coded:** Python benchmark functions with parameter definitions; configuration records repository, environments and benchmark selection; results are stored and `asv publish` generates a static web interface. `time_*` functions time Python callables and `track_*` functions record a returned numerical metric. Flow5 already has its own native measurement and result store. Do not wrap the entire `bench run` command in a Python timer and claim it measures native solver performance. If ASV becomes useful, investigate a thin adapter using the existing persisted/native metric, without changing how simulations are measured. Validate whether a reproducible native build for each revision and the intended environment are supported by the adapter. ASV is primarily designed for Python projects, so it is not automatically a suitable build manager for flow5's C++ libraries.

**What to reuse:** commit-indexed graphs, missing-data handling, comparable environment metadata, change detection and regression workflow. For a small number of cases, pandas and Plotly already suffice; do not maintain a second run database just to obtain a similar looking report.

**Verdict:** strong later reference or optional regression tool, not required for the initial report migration.

### 10.2 Google Benchmark

**Role:** standalone numerical kernel microbenchmarks. Already implemented under [`research/benchmarks/kernel_bench.cpp`](https://github.com/FreGeh/flow5/blob/314933b8feb31bb8c92b0cf624c68370c9744dfa/research/benchmarks/kernel_bench.cpp).

**Visual/report references:** the documented console tables and comparison output rather than a dashboard. [User guide](https://github.com/google/benchmark/blob/main/docs/user_guide.md) and [comparison tools](https://github.com/google/benchmark/blob/main/docs/tools.md). Existing comparison scripts consume executables or JSON result files, produce comparative results and support a statistical test with sufficient repetitions. Reuse rather than write an equivalent comparison program first.

**How coded:** C++ `benchmark::State`, benchmark registration, repetitions, warmup/measurement controls, counters and JSON output. Isolated workloads should use captured realistic inputs and observable outputs, with setup separated from iteration timing. CPU time and real time are different metrics. For a device submission, explicit synchronization and a documented timer boundary are essential; use supported manual timing where appropriate. Measure both kernel-only and actual end-to-end costs.

**Missing flow5 use cases:** wake coupling and velocity kernels, representative near-field/regular/far-field classes, batch-size sweeps, hardware preparation/conversion/transfers, reduced precision and accuracy metrics. Do not assume current potential microbenchmarks cover a lifting wing. Use Google Benchmark's normal JSON as input to the selected report rather than creating a second benchmark framework.

### 10.3 Caliper

**Role:** established HPC instrumentation library and configurable measurement backend, not a report theme.

**References:** [official overview](https://software.llnl.gov/Caliper/), [basics and C++ examples](https://software.llnl.gov/Caliper/CaliperBasics.html), [built-in configurations](https://software.llnl.gov/Caliper/BuiltinConfigurations.html), [ConfigManager API](https://software.llnl.gov/Caliper/ConfigManagerAPI.html), [region filtering](https://software.llnl.gov/Caliper/RegionFiltering.html), [source](https://github.com/LLNL/Caliper).

Visual/output aspect: Caliper primarily produces region timing tables, traces and files for downstream analysis. Its actual reuse value is avoiding another custom profiler feature: configurable regions, supported counters, filterable collection and downstream analysis formats. It does not provide a complete math-aware flow5 web report out of the box.

A future proof-of-concept could map a subset of existing `FL5_SCOPE` boundaries to Caliper annotations using an optional build feature. Use Caliper's documented C++ RAII/annotation and runtime configuration rather than inventing custom integration abstractions prematurely. Test its `runtime-report`, region profile and trace formats on the same small case. The flow5-specific array/branch observation data should remain separate. Verify thread/context propagation explicitly: the current flow5 scopes pass parent IDs across worker lanes, which is not guaranteed to match Caliper's default representation.

Do not discard the current profiler solely to adopt a mature library. It already has validated semantic stage events, bounded captures and low overhead on the tested cases. Compare Caliper against the actual missing functionality and overhead. Keep an uninstrumented build. Avoid simultaneously integrating multiple collectors until they have a defined role.

**Verdict:** evaluate when hardware counters, region-aware profiling or HPC interoperability become a real requirement. Do not block the report migration on Caliper.

### 10.4 Hatchet and Thicket

**Role:** analysis of hierarchical performance profiles and ensembles of runs, with data processing rather than browser-widget development.

**Visual and source references:** [Hatchet analysis examples](https://github.com/llnl/hatchet/blob/develop/docs/analysis_examples.rst), [Hatchet getting started](https://github.com/hatchet/hatchet/blob/develop/docs/getting_started.rst), [Thicket user guide](https://thicket.readthedocs.io/en/latest/user_guide.html), [Thicket visualization demonstration](https://thicket.readthedocs.io/en/latest/vis_docs.html), [groupby/aggregate tutorial](https://thicket.readthedocs.io/en/latest/groupby_aggregate.html), [statistics tutorial](https://thicket.readthedocs.io/en/latest/stats-functions.html).

Hatchet represents a calling context graph together with metric data in a DataFrame. Its documented readers include HPCToolkit and Caliper data; a literal graph representation also exists in the docs. Thicket extends this style of analysis to many profiles, with run metadata, shared graph structure and aggregate statistics. Its visualization demonstration is directly relevant to the research question of how mesh size, thread count or backend affects an individual stage.

**Reuse opportunities:** import standard profiling output, filter call paths, calculate correct additive inclusive/exclusive metrics, align paths across runs, group by metadata and plot stage-level variability. This could replace custom bottom-up/caller-callee/multirun analysis code later. Do not force flow5's interval-union elapsed metric into a tool expecting additive CPU costs. If translating from JSONL, preserve original events and document each metric's algebra and grouping semantics. Verify version-specific reader support for the actual HPCToolkit database format.

**When worth adopting:** dozens to hundreds of comparable profile runs, multiple profiling tools, several architectures, and a need for call-tree alignment beyond simple pandas groupby. For five repeated runs of one sphere and a few alternative backends, pandas is adequate.

**Verdict:** high-relevance additional investigation for later HPC analysis; not a mandatory web framework dependency. Consider before writing your own generalized performance-graph analysis library.

---

## 11. Other framework alternatives worth knowing before committing

These are not a shopping list. They are alternatives to evaluate only if the primary prototypes expose a meaningful gap.

| Application | Visual/function pattern | Coding pattern and reason to consider or defer |
|---|---|---|
| Streamlit | Standard sidebar, data table, tabs, source and math, highly conventional layout | Python app with rerun/state model. Official [row-selection tutorial](https://docs.streamlit.io/develop/tutorials/elements/dataframe-row-selections) demonstrates selecting DataFrame rows and showing linked details. If a flat table is enough, it may be even simpler than Panel. Arbitrary tree grid is not established by this API; local server required. Test only if Panel's tree/selection complexity is unjustified. |
| Plotly Dash | Linked analytical views and a mature callback model | [Dash AG Grid docs](https://dash.plotly.com/dash-ag-grid/reference) and [tree data docs](https://dash.plotly.com/dash-ag-grid/enterprise-tree-data). Arbitrary AG Grid Tree Data and Master Detail are documented enterprise features requiring a license. Do not choose this stack assuming those components are free. Good alternative if a group already maintains Dash; otherwise unnecessary additional frontend stack. |
| Quarto + Shiny Python | Standard Quarto visual language with live widgets and coordinated reactive outputs | [Official interactive dashboard example](https://quarto.org/docs/dashboards/interactivity/shiny-python/). Competes with Panel as a server-backed approach, but can reuse Quarto document structure. If a team uses Shiny already, evaluate it rather than inventing callbacks. No automatic offline static behavior. |
| marimo | Reactive scientific notebook with code, Markdown, UI controls and data tables | [Official documentation](https://docs.marimo.io/) describes Python-file notebooks, dependent-cell recomputation and app deployment. [WebAssembly export](https://docs.marimo.io/guides/exporting/webassembly_html/) is a distinct option with dependency and data constraints. Particularly worth considering for exploratory scientific workflow, but don't add a second notebook ecosystem if Jupyter already works. |
| Existing Jupyter notebooks | Standard scientific narrative, cells, tables and plots | Already available under `research/notebooks/`. Reuse data loading and plotting functions. [Quarto Python support](https://quarto.org/docs/computations/python) can turn notebooks or QMD into reports. A notebook is sufficient for many one-off investigations; no need to build a dashboard for every question. |

An especially minimalist fallback is a normal Quarto HTML report, native Perfetto/Hotspot, and Doxygen docs, plus the existing Jupyter notebooks for detailed exploratory work. There is no requirement that every tool live inside one browser page. This fallback may be preferable if developing a fully linked app would delay the hardware experiments.

---

## 12. What functionality is actually missing in flow5?

The following inventory distinguishes frontend work from scientific or measurement work. The proposed UI can expose only data that actually exists; missing observations must not be replaced by visual guesses.

### 12.1 Priority table

| Priority | Feature | Existing state | Smallest useful next change | Dependency |
|---|---|---|---|---|
| P0 | Correct executed-implementation documentation | Stage-level tags, but conflated alternatives | Stable implementation identity and execution evidence; classify docs | C++ metadata + Doxygen |
| P0 | Correct timing metrics | Wall, scope intervals, same-lane self, worker sums | Explicit metric semantics, attribution and missing coverage | Python data layer |
| P0 | Report presentation replacement | Custom HTML/CSS generator | Prototype real upstream template, then migrate | Quarto or Panel |
| P0 | Independent wake/velocity investigation | Potential kernels benchmarked; wing bottleneck not isolated | Capture and benchmark actual velocity/wake workload, profile inner functions | C++ + Google Benchmark |
| P1 | Search, sort, filter, drill-down | Nested disclosure tree | Standard table/grid and selected source/math view | Selected frontend |
| P1 | Correct top-down/flat/bottom-up | Top-down semantic hierarchy only | Use dedicated sampled profiler; add semantic flat views only with valid metric | perf/HPCToolkit/Hotspot |
| P1 | Source and math together | Source snippets at bottom, limited docs | Selected read-only source excerpt, verified links, mathematical contract | Existing docs + widgets |
| P1 | Mesh/pressure/error display | Existing notebook plots, raw report links | Reuse existing mesh association and plot function | PyVista/Matplotlib/Plotly |
| P1 | Capture explorer | Samples and intermediate arrays on disk | Select actual pair/array and show values and geometry | Data adapter + standard plot |
| P1 | Comparisons with controlled variations | Suppresses deltas on broad mismatches | Explicit experiment axes and mismatch classification | Experiment model |
| P1 | Repeated measurements | Sweeps exist; no comprehensive report distributions | Per-run data and summary of matched repeats | pandas/plots |
| P1 | Accuracy-performance trade-off | Validation and timing separate | Align by input, method, baseline and error norm | Data adapter |
| P1 | Resource/measurement completeness | Matrix allocation known; hardware counters denied | Peak RSS, optional perf collection and explicit availability | Existing OS tools |
| P2 | Broader replaceable backends | Boolean selects thick potential CPU path | Typed backend boundary for chosen target, not generic plugin system | C++ API |
| P2 | Q.ANT transfer/device/accuracy metrics | Not integrated | Optional SDK backend and real capability experiment | Device access |
| P3 | Long-term performance regression | Local run manifests and sweeps | Commit-aware regression series or ASV | Only when data grows |
| P3 | Additional theoretical models/large aircraft | Limited cases | More representative workload after validating core metrics | Research-driven |

P0 means highest priority for the next implementation cycle, not necessarily a release blocker for already functioning sphere benchmarks. Wake/velocity investigation and report semantics may proceed independently of framework selection; do not wait for a perfect interface to collect useful measurements.

### 12.2 Metric semantics: do not inherit incorrect arithmetic from profiler UI examples

For a group of intervals `I_k = [start_k, end_k)`:

- `elapsed_union = length(union(I_k))`: wall-time coverage of that group, not necessarily total program runtime.
- `summed_elapsed = sum(length(I_k))`: duration accumulated across calls/lanes; can exceed the parent wall time.
- `same_lane_self = elapsed - sum(covered nested same-lane scopes)`: instrumented self elapsed, not guaranteed CPU time. It includes waits or uninstrumented work depending on the scope.
- `sampled_cpu_cost`: a statistical estimate based on sampled active execution and selected event, not equivalent to scope wall time.
- `process_elapsed`, `solver_elapsed`, `device_elapsed`, `transfer_elapsed`: different measurement boundaries.

For the actual wing sample, the two assembly workers have a total elapsed duration of approximately 68.503 ms but an elapsed union of 34.335 ms. Their enclosing matrix assembly stage is 34.467 ms. The parent self duration includes time waiting for workers, so summing parent self and worker elapsed is not an end-to-end latency metric. A tree with `parent = sum(children)` is appropriate only for a valid additive metric. Do not create a flame or icicle chart with overlapping elapsed intervals pretending they partition wall time.

Display `share_of_solver_wall = stage_union / solver_elapsed` only when the stage is within the solver interval. Setup/export stages use the process/driver interval, or label them separately. Display percentage of parent when the parent relationship and measurement type are meaningful. Do not require all percentages to sum to 100%; explicitly label overlapping paths. For a solver-level stacked bar, use disjoint phase partitions or union accounting and include unclassified/observation time. The current `PHASES` curated mapping is acceptable if documented, but it does not cover every observation or all elapsed time.

Further required tests: zero-duration events, missing profile, empty selection, recursion, repeated invocation of the same stage, independent worker lanes, nested scopes, filtered scopes, failed/incomplete trace, legacy schema and source mismatch. A reported 0 ns is not the same as not measured. Filtering should not silently change the denominator or erase unmeasured stages.

### 12.3 Recommended standard table layout

Use the hpcviewer/Hotspot information architecture in a standard grid. A stage row should be compact and display only relevant columns, with additional fields available in the selected detail view.

| Column | Meaning |
|---|---|
| Stage / call path | Human-readable hierarchy and stable ID |
| Implementation | Actual executed variant or unknown |
| Calls | Count of measured invocations, not total operations unless explicitly counted |
| Elapsed | Interval union within the selected scope |
| Self (lane) | Exclusive elapsed on same lane(s), labelled as such |
| % solver / parent | Correct denominator, separate from CPU cost |
| Worker duration | Sum of cross-lane worker intervals where applicable |
| CPU samples / cycles | Only if collected by a compatible profiler |
| Backend / precision | CPU, Q.ANT etc., effective numerical type |
| Source | Verified file/line or definition |

Search by function, stage and implementation; sort by selected metric; allow switching flat and hierarchical views. Keep one selected detail panel with tabs `Math`, `Source`, `Data`, `Calls`, `Diagnostics`. If the chosen framework cannot create an arbitrary expandable tree without custom JavaScript, a sortable flat call-path table plus existing profiler hierarchy is an acceptable first release. Do not implement fake grouping semantics.

### 12.4 Numerical data and actual panel interaction explorer

Current diagnostic captures include sample receiver/emitter geometry, branch annotations, point coordinates and influence values. The `reference.py` validation checks expected sample keys, shapes, geometry consistency and replay residuals. The capture uses deterministic row/column index offsets, which is useful for replay but is not a representative random geometric sample by default. It deliberately overrepresents self interactions in the documented small datasets.

The next explorer should read the existing structured sample data. On selection of one pair `(i,j)`:

1. Display actual receiving/emitting triangles, panel IDs, positions and normals (derive normals only with the same orientation convention, or label derived values).
2. Show the quadrature points and their observed branch labels from the capture.
3. Display the correct mathematical operator, coordinates and input/output definitions.
4. Show the three or nine output coefficients in a small ordinary table or heatmap.
5. Compare against another implementation only if the geometry, branch semantics, quadrature settings and basis ordering match.
6. Show measured kernel microbenchmark data for that dataset or clearly indicate that the pair has no individual timing. Never assign a specific time to a panel pair merely from the mean stage duration.

Additional desired quantities are not currently captured in all paths: individual potential values, receiving basis weights, stable exact sample-to-mesh mapping across configurations, near-singularity distance/shape metrics, per-branch accuracy distributions, source/wake/velocity variants. Introduce only bounded, reproducible diagnostics for a concrete experiment. Capture inputs and outputs, not every scalar operation for every panel pair. Use geometry-aware stratification when studying approximation domains, preserving self/coplanar/near/far and irregular geometry cases. Include weights/stratum population if trying to estimate whole-workload averages from sampled pairs.

### 12.5 Validate scientific results rather than display numbers under a validation heading

Current wing example shows lift and induced drag and exports, but this alone is not validation. The repository documents symmetry/refinement checks. Include actual measured check results and tolerances or label them unavailable. A sphere's analytical pressure solution validates discretization behavior for that geometry, but not the complete aircraft solver. A captured-system replay with NumPy validates the solve of the same matrix, not the physical correctness of matrix assembly.

For new backends, report at least:

- Same input mesh hash and actual numerical settings.
- Matrix/RHS comparison where feasible; exact layout and basis order.
- Scaled backward error against the **reference** system, not just the candidate's perturbed system.
- Solution, velocity and pressure errors using stated norms and sample/geometry domains.
- Aerodynamic quantities and checks relevant to the geometry.
- Precision, approximation assumptions, fallback paths and nonfinite counts.
- Error vs runtime, including all relevant transfer and conversion costs.

A backend with a lower runtime but invalid physical results is a failed experiment, not a speedup. Avoid an arbitrary universal tolerance; define tolerances from numerical reasoning and experimental objectives, then record them in the comparison. Preserve raw numbers and avoid using text-export rounding as proof of full FP64 equivalence.

### 12.6 Fair comparisons and experiment axes

The current `_comparison` suppresses percentage changes when settings differ. That is cautious but prevents legitimate intentional variation. Replace this with a small explicit comparison policy, not an unrestricted `force` toggle.

| Experiment kind | Expected intentional changes | Controls to check |
|---|---|---|
| Backend | Implementation/backend, possibly precision if explicitly part of hypothesis | Identical workload, physical method, mesh, numerical target, logging, measurement boundary, host/device context recorded |
| Strong scaling | Thread counts/affinity | Same numerical case, backend, library, resource allocation as applicable |
| Mesh convergence | Actual mesh resolution | Same geometry/conditions and comparable meshing policy, not identical mesh hash |
| Numerical precision | Arithmetic/storage precision | Same underlying input, algorithm or explicit algorithm change, reference result |
| Profiling overhead | Instrumentation mode/build | Same numerical code/settings, logging and comparable run environment |
| Revision regression | Source revision | Same workload, toolchain/library/hardware or flagged differences |

Record every mismatch, classify as intended, uncontrolled or missing. A speedup statistic must state the timing boundary and match policy. A comparison can still display results with mismatches, but should not label them a controlled speedup when uncontrolled differences remain.

For repetitions: keep individual samples; show count, median, spread (IQR or min/max as suitable), actual values and measured variability. Rotate/randomize order when practical, control affinity/thread count, separate cold start vs warm repeated execution, document hardware conditions. Use confidence intervals or established comparison statistics only with appropriate sample sizes and assumptions. Do not estimate statistical significance from one sample, and do not exclude outliers without a recorded reason. If measurements are paired/blocked, respect that design rather than mechanically choosing a test.

### 12.7 Memory, CPU utilization, operation counts and device data

This should be addressed by data collection, not styling:

| Metric | Proposed source | Caveat |
|---|---|---|
| Matrix storage bytes | Dimensions × element size or actual allocator metadata | Not peak RSS or total allocated memory |
| Peak process RSS | OS resource accounting, e.g. `/usr/bin/time -v` or controlled child resource usage | Include scope/process boundary and units; distinguish from device memory |
| Allocation profile | Existing heap profiler only if needed | Diagnostic overhead and allocation vs RSS semantics |
| Task/CPU time | OS counters or perf | Sum across threads may exceed elapsed time |
| Cycles/instructions/cache events | perf/HPCToolkit/Caliper if supported | Event semantics, permissions, multiplexing, architecture |
| Source-line hotspots | Native statistical sampling | Estimated attribution, debug symbols and sampling uncertainty |
| Branch/invocation counts | Existing C++ per-worker counters | Only instrumented branches, not automatically complete FLOP counts |
| Algorithmic FLOPs | Explicit theoretical model | Not measured instructions; FMA convention and algorithm assumptions |
| Device latency/throughput | Q.ANT SDK capability and host-side synchronization | Timing clock, batching, asynchronous work, transfer boundaries |
| Device memory/energy | Actual supported telemetry or external instrument | No invented power/energy estimates; calibration and scope |

Keep clean macrobenchmarks independent from detailed diagnostic sampling. A host timed submission that returns before device completion is not kernel execution time. Separate preparation, upload, compute, synchronization, download and postprocessing where measurable; report end-to-end elapsed with overlap correctly handled.

### 12.8 Native API and benchmark extensibility

This investigation is about reports, but future backend experiments still require clean C++ boundaries. `simulation.h` currently returns `QJsonObject`, takes an output directory, hardcodes double precision and uses a Boolean for the batched thick-surface implementation. The existing shared adapter is a useful step; avoid turning report migration into a wholesale solver rewrite.

When the first alternative hardware/approximation backend is chosen, use a typed strategy/configuration at the relevant numerical boundary, a precise batch input/output contract, documented layout/precision and explicit errors for unsupported configurations. Avoid per-scalar virtual dispatch or per-pair device submissions. Preserve the upstream reference implementation. A no-Q.ANT CPU-only build must remain fully operational. Add the actual alternative and accuracy validation before designing a broad registry or plugin ABI.

For the lifting-wing sample, prioritize measurement of `P3LinAnalysis::makeWakeMatrixBlock`, `scalarProductWake`, `Panel3::scalarProductDoubletVelocity` and `doubletBasisVelocity` and the selected callees. Use profiling to find what dominates before deciding which expressions to approximate. Do not assume the same potential path or fixed quadrature dominates all geometries.

---

## 13. Practical checks performed and what Codex still needs to test

### 13.1 Verified in this investigation

- Rechecked actual repository HEAD and extracted counts from the published HTML and profile JSONL. The fixture's manifest and code source are pinned above.
- Inspected official Quarto QMD examples, live gallery page structure, dashboard and HTML documentation; inspected Panel's documented template, crossfilter, Tabulator and export patterns; inspected the profiling and plotting documentation linked throughout this file.
- Local environment inventory: Chromium, Playwright, Node, Plotly 6.5.2, pandas 2.2.3 and Bokeh available. Quarto, Doxygen, Linux perf, Panel, PyVista and itables unavailable.
- Generated a small Plotly horizontal bar using the **actual three wing-stage timings** from the committed profile. Created self-contained HTML with the Plotly JS bundle and rendered it in Chromium via Playwright in an offline context, using `page.set_content` after the environment blocked direct `file://` navigation with `ERR_BLOCKED_BY_ADMINISTRATOR`. The SVG rendered, all three labels were present, zero page errors and zero network requests were observed. Output size: 4,846,536 bytes. This establishes that this particular self-contained chart works without network access in memory, not that every Quarto, Panel, PyVista or file-based export works.

No new source changes were made to flow5 and no new solver measurements were generated. No complete Panel or Quarto report was executed here. The exact visual appearance of each installed framework/version must be confirmed by Codex using real screenshots; do not treat web documentation text retrieval as an end-to-end browser test. The browser restriction above is an environment limitation, not evidence that file-based reports generally fail.

### 13.2 Short comparative prototype experiment

Use the same committed wing report directory and an actual captured sphere run (`kernel_reference`) for all candidates. Do not modify the solver or regenerate measurements just to test layout. If a sphere capture is unavailable, create one with the current documented command on the developer's machine. Preserve original run artifacts.

**Prototype Q (Quarto):** adapt the official Gapminder QMD structure or a plain official HTML article template. Use the existing plotting functions and an itables table. Test whether a stage-specific math/source section can be navigated with standard anchors and whether an arbitrary selected row can drive another pane without bespoke JS. If the latter is essential and unavailable, this is a reason to choose a server-backed framework, not to write a mini frontend framework inside Quarto.

**Prototype P (Panel):** adapt FastListTemplate or the wind turbine dashboard tutorial. Use standard Tabulator, a bound detail area and existing plotting functions. Test filtering/selection, actual hierarchy representation, source and equations and whether local offline operation is acceptable. If a truly portable HTML report is mandatory, test export behavior rather than claiming the dynamic local server is a static report. If the flat table prototype alone suffices, consider the documented Streamlit row-selection example as an even simpler baseline before committing.

Time-box these as small experiments. The goal is to select a framework, not to develop production-quality versions of all candidates. Use the identical visual content and metric definitions. No generated custom CSS, new JavaScript widgets, or React components in the prototypes. Copy only an upstream example whose license permits it; otherwise reproduce its documented usage with original flow5 code/data and preserve attribution.

### 13.3 Required browser acceptance checks

Use installed Chromium/Firefox and optionally Playwright; retain real screenshots from the same viewport and test data for each candidate. Suggested 1440 × 900 desktop, plus a narrower viewport around 900 × 700. Desktop is the main research target; mobile polish is not a priority.

| Test | Pass condition |
|---|---|
| First view | Directly shows run identity, important metrics, timing summary and usable stage/hotspot table; no decorative header wasting most of the viewport |
| Metric correctness | Wing influence and wake durations match raw profile; worker union and sum are separately labelled |
| Selection | Selecting matrix/wake row displays the correct executed source/math, not an unrelated potential/Carley variant |
| Filters | Search by stage/function; sorting numeric values is correct; selected identity remains correct after sorting/filtering |
| Hierarchy | Actual paths remain navigable; no fabricated group totals; unmeasured and zero remain distinct |
| Math | Actual Doxygen equations render; unsupported expressions show explicit fallback and source TeX |
| Source | Historical source excerpts resolve to verified revision or snapshot, not arbitrary local working tree |
| Numerical data | Select a bounded matrix or pair sample; values and labels match raw files |
| Validation | Analytical sphere errors or wing check status displayed honestly; missing evidence stays unavailable |
| Offline | Selected delivery contract works with network blocked; no CDN fonts, plots or scripts required |
| Portability | Moving run/report directory to a new path preserves supported links; raw artifacts accessible |
| Failure | Missing capture/docs or legacy profile does not invent data; damaged/unverified input is rejected or flagged |
| Performance | Reasonable startup/render/load on intended datasets; no huge per-stage precomputed state or duplicated JS bundle |
| Reuse | Identify exact official template and component APIs used; no duplicated core data model and minimal UI glue |

Record dependency versions, renderer command, actual browser errors, output size, screenshot path, approximate custom presentation line count, and unsupported features. Verify library license and distribution requirements for the pinned source/assets. Compare functional completeness, not screenshot aesthetics alone.

---

## 14. Recommended target implementation with minimal custom code

### 14.1 Separation of responsibilities

```text
Existing C++ flow5 + research adapter
    -> validated run manifest + profile JSONL + numerical artifacts
    -> verified source archive / Doxygen XML
                         |
                         v
          Existing Python data/validation layer
          - normalize run and metric identity
          - compute scientifically valid summaries
          - associate executed implementation and docs
          - produce DataFrames / figure inputs
                    /          |          \
                   /           |           \
     chosen standard      Perfetto trace    optional native
     report or explorer    (existing)        profiler artifacts
```

The chosen frontend is a view of the data. A Doxygen/Perfetto source link or a static plot is a valid result; every capability need not be embedded in the same page. Solver runs, measurement, collection and validation should not depend on the frontend.

Possible minimal file organization after selection (not a prescription to add all paths):

```text
research/src/flow5bench/
    profile.py               # retain raw event validation and loading
    stage_docs.py            # retain verified source and Doxygen extraction
    trace.py                 # retain Perfetto exporter
    reference.py             # retain kernel/system validation
    plots.py                 # reuse scientific plotting functions
    report_data.py           # extract only shared presentation-neutral aggregation
    report.py                # thin renderer invocation or app entry, if needed
research/reports/
    report.qmd               # OR standard Panel application, not both initially
    README.md                # upstream template link, versions, commands
```

A `report_data.py` module is only necessary if meaningful aggregation is currently intertwined with rendering. Avoid over-splitting into numerous tiny classes or creating DTOs that mirror DataFrames without adding value. Python data structures or simple typed records are sufficient. Keep source validation at existing boundaries and test the public CLI. Do not discard existing evidence and regression fixtures during migration.

### 14.2 Proposed report/explorer content

For a static report use conventional sections or dashboard pages. For a local app use standard sidebar filters, a compact performance grid and a selected detail area. Do not hand-build a navigation framework.

| Section/view | Data and presentation |
|---|---|
| Overview | Geometry, actual configuration, matrix size/storage, main physical results, solver/process time and simple stage plot |
| Performance | Searchable stage table, explicit metric type, top-down/flat data where supported; link out to Perfetto and native profilers |
| Selected operation | Executed implementation, equations, parameters, assumptions, source, calls and diagnostics |
| Numerical data | Bounded matrix/array explorer, actual panel pair and quadrature geometry, branch data |
| Validation | Analytical pressure or other documented reference, residuals, mesh plots, check status and tolerances |
| Comparison | Controlled experiment type, matching controls, repeat distribution, runtime/error trade-off, raw results |
| Provenance | Exact source/build/SDK identity, hardware, flags, capture scope, limitations, links to raw data |

Prefer density and standard components. Use the upstream theme unmodified unless an accessibility or functionality issue requires a tiny documented change. The report should look like a scientific tool: compact text, aligned numeric columns, descriptive axis labels, meaningful color, fixed units and clear handling of missing data. Avoid huge title blocks, excessive rounded cards, decorative icons, animated backgrounds, AI-generated prose embedded in reports, and per-stage bespoke illustrations. Use plots only when they help answer a question.

### 14.3 Migration sequence

1. **Fix semantics first:** create tests for the actual wing's velocity path versus the sphere's potential path, classify executed vs available docs, preserve timing algebra. Inspect existing features before adding new structures.
2. **Run the two small framework prototypes:** use real artifacts; record screenshots and acceptance results. Pick one frontend based on the hard requirement (standalone or linked workspace), not on enthusiasm for a library.
3. **Extract reusable data logic:** preserve `profile.py`, `stage_docs.py`, `trace.py`, comparison and numerical validation functions. Move presentation-neutral summaries out of the existing HTML string generator only when needed. Test with old and current runs.
4. **Replace the custom report UI:** standard template, existing table, source/math pane, basic plots. Preserve `bench report` or provide a deliberately named local explorer command; do not break scripts. Document installation as optional analysis/reporting dependencies. Retire custom CSS and obsolete HTML helpers after equivalent behavior is verified.
5. **Add critical missing research functionality:** wake/velocity measurements and actual implementation documentation; isolated captured kernel tests; numerical plots/pair viewer; controlled comparisons and repeated-run summaries. Use dedicated profiling applications for sampling and call-stack analysis.
6. **Begin the Q.ANT research pilot:** choose a kernel from measured evidence, validate an alternative on captured inputs and measure preparation, device execution, movement and accuracy. Extend the frontend only when actual new data need presentation.
7. **Defer long-term infrastructure:** broad regression dashboards, general plugin registry, custom cross-tool embedding, database server, distributed job UI, extensive refactoring. Add only when real repeated use demonstrates necessity.

No new web platform, authentication system, database, live cluster scheduler, custom source editor, or frontend component library is required for this work.

### 14.4 Dependency and licensing policy

Use pinned releases compatible with the project's Python version, `uv.lock`, C++20 toolchain and actual cluster environment. Keep runtime solver dependencies unchanged unless scientific work requires additions. A Quarto executable, native profiler or Doxygen installation is an optional toolchain dependency, not necessarily a Python package. Make missing dependencies explicit and actionable. Do not use a CDN as a hidden dependency for private/offline reports; retain versioned local assets when required.

The flow5 upstream source is GPL-3.0-or-later according to its source headers. Verify licenses of all copied templates, source snippets and redistributed assets rather than assuming public availability permits copying. Doxygen Awesome and Plotly.py explicitly publish MIT licenses in their repositories, and Speedscope identifies its MIT license; verify the exact pinned versions and their transitive assets. The small public Gapminder example repository did not visibly present a license in the retrieved repository listing, so use the official documented layout pattern or confirm permission/license before copying its actual file wholesale. Some commercial profiler interfaces and enterprise grid functionality have distinct terms; adopt their general interaction conventions, not proprietary assets or implementation code. Preserve third-party notices and scientific attribution. Do not transmit nonpublic DLR or device data to hosted examples or telemetry services.

---

## 15. Codex handoff: scope, priorities and independent judgment

Use this investigation as a starting point, not an authoritative specification. Recheck the latest repository, actual artifacts and installed versions. Some findings and framework recommendations may be incomplete, invalid on the selected version, or no longer relevant after subsequent changes. Prefer discovering a simpler existing implementation over following this plan mechanically.

**Primary objective:** turn the reporting and exploration layer into a compact, trustworthy scientific tool using standard upstream components, while retaining the numerical core and reproducible benchmarking. Do not create additional bespoke visual elements merely because a feature is mentioned in this document.

Start with the exact source references and examples in sections 3–6. Compare the practical prototypes on the same real run. Record their actual screenshots, behavior, dependencies and custom presentation code. Select the smallest architecture that passes the important acceptance tests. If an existing tool not considered here solves the problem better, explain and use it. If standard tools already meet a requirement, do not implement a replacement. Reuse source annotations, fixtures, plotting functions, trace export, native APIs and benchmark results.

Treat the user's original desire for progressively more detailed timings as a research question, not a demand to instrument every operation. Use semantic scopes for mathematical stages, existing sampling profilers for discovering unknown hot functions, kernel benchmarks for isolated costs, and independent data for accuracy. Clearly separate directly measured, aggregated, sampled, theoretically estimated and unmeasured values. Never present documentation as proof that a particular algorithm executed.

Do not proceed to a large UI rewrite before demonstrating the selected official template works. Prefer deleting unnecessary custom HTML/CSS/JavaScript over moving it into a new module. Do not generate speculative charts or claim experimental correctness without real checks. Update this document or the roadmap if verification disproves an assumption. Avoid unrelated solver refactoring or expanding to every candidate tool. Use actual builds/tests/benchmarks where necessary and report unresolved limitations.

### Definition of done for the immediate milestone

- One chosen reporting/exploration technology, justified against tested alternatives.
- The actual published wing run renders with a standard layout, clear measured runtime data and correct execution-specific mathematics.
- The sphere capture can be inspected using existing standard visualization components or a clearly linked existing tool.
- The original Perfetto export still works; native profiler integration is optional and its missing permissions are handled honestly.
- No custom design system, custom timeline, custom tree-grid implementation, or unnecessary frontend stack.
- Source, math, numerical measurements and validation are correctly associated, with unmeasured/unknown state visible.
- Automated tests cover measurement semantics, source identity, actual implementation association and chosen renderer behavior; screenshots come from real browser executions.
- CLI, baseline builds, existing numerical results and upstream compatibility are preserved.
- Next scientific experiment identified by actual profiling evidence, not by dashboard completeness.

## 16. Reference index for implementation

These are the primary sources used above, grouped by function for convenient follow-up. Prefer their version-matched documentation and examples when implementing.

| Tool | Documentation / actual example | Code / integration reference |
|---|---|---|
| Quarto | [Gallery](https://quarto.org/docs/gallery/), [Python dashboard](https://quarto.org/docs/dashboards/index.html), [Gapminder](https://jjallaire.github.io/gapminder-dashboard/) | [Gapminder QMD repository](https://github.com/jjallaire/gapminder-dashboard), [layout](https://quarto.org/docs/dashboards/layout.html), [data display](https://quarto.org/docs/dashboards/data-display.html), [offline HTML](https://quarto.org/docs/output-formats/html-publishing.html) |
| Panel | [Gallery](https://panel.holoviz.org/gallery/index.html), [FastListTemplate](https://panel.holoviz.org/reference/templates/FastListTemplate.html), [Penguin Crossfilter](https://panel.holoviz.org/gallery/penguin_crossfilter.html) | [Dashboard tutorial source](https://github.com/holoviz/panel/blob/main/doc/tutorials/basic/build_dashboard.md), [Tabulator](https://panel.holoviz.org/reference/widgets/Tabulator.html), [static state](https://panel.holoviz.org/how_to/export/embedding.html), [save](https://panel.holoviz.org/how_to/export/saving.html) |
| Tabulator | [Tree rows](https://www.tabulator.info/docs/6.x/tree/), [formatters](https://www.tabulator.info/docs/6.x/format/) | [Options](https://www.tabulator.info/docs/6.x/options/), [filtering](https://www.tabulator.info/docs/6.x/filter/) |
| Plotly | [Icicle](https://plotly.com/python/icicle-charts/), [3D mesh](https://plotly.com/python/3d-mesh/), [heatmaps](https://plotly.com/python/heatmaps/) | [HTML export](https://plotly.com/python/interactive-html-export/), [source](https://github.com/plotly/plotly.py) |
| PyVista | [Gallery](https://docs.pyvista.org/examples/index.html) | [Interactive HTML export](https://docs.pyvista.org/api/plotting/_autosummary/pyvista.Plotter.export_html.html) |
| Perfetto | [UI](https://ui.perfetto.dev/), [UI guide](https://perfetto.dev/docs/visualization/perfetto-ui) | [External formats](https://perfetto.dev/docs/getting-started/other-formats), [SQL](https://perfetto.dev/docs/analysis/perfetto-sql-getting-started), [embedding](https://perfetto.dev/docs/visualization/embedding-api-reference) |
| HPCToolkit | [hpcviewer manual and figures](https://hpctoolkit.gitlab.io/hpctoolkit/users/hpcviewer/hpcviewer.html) | [Project overview and links](https://hpctoolkit.org/) |
| Linux perf / Hotspot | [Hotspot](https://www.kdab.com/software-technologies/developer-tools/hotspot/) | [Hotspot source](https://github.com/KDAB/hotspot), [perf stat](https://man7.org/linux/man-pages/man1/perf-stat.1.html), [kernel policy](https://www.kernel.org/doc/html/latest/admin-guide/perf-security.html) |
| Speedscope | [Live app](https://www.speedscope.app/), [README and visual descriptions](https://github.com/jlfwong/speedscope) | [Custom import formats](https://github.com/jlfwong/speedscope/wiki/Importing-from-custom-sources) |
| VTune | [Hotspots](https://www.intel.com/content/www/us/en/docs/vtune-profiler/user-guide/2026-0/hotspots-view.html) | [Source analysis](https://www.intel.com/content/www/us/en/docs/vtune-profiler/user-guide/2024-1/viewing-source.html) |
| KCachegrind | [Screenshot tour](https://kcachegrind.github.io/html/Screenshots.html) | [Callgrind format](https://kcachegrind.github.io/html/CallgrindFormat.html) |
| Doxygen | [Formula syntax](https://www.doxygen.nl/manual/formulas.html), [Awesome demo](https://jothepro.github.io/doxygen-awesome-css/) | [Theme source and installation](https://github.com/jothepro/doxygen-awesome-css) |
| ASV | [Newton benchmark site](https://newton-physics.github.io/newton-asv/), [usage](https://asv.readthedocs.io/en/latest/using.html) | [Source](https://github.com/airspeed-velocity/asv), [benchmark types](https://asv.readthedocs.io/en/stable/benchmarks.html) |
| Google Benchmark | [User guide](https://github.com/google/benchmark/blob/main/docs/user_guide.md) | [Comparison tools](https://github.com/google/benchmark/blob/main/docs/tools.md) |
| Caliper | [Overview](https://software.llnl.gov/Caliper/), [basic workflow](https://software.llnl.gov/Caliper/CaliperBasics.html) | [Configurations](https://software.llnl.gov/Caliper/BuiltinConfigurations.html), [source](https://github.com/LLNL/Caliper) |
| Hatchet / Thicket | [Thicket visualization](https://thicket.readthedocs.io/en/latest/vis_docs.html), [Thicket user guide](https://thicket.readthedocs.io/en/latest/user_guide.html) | [Hatchet examples](https://github.com/llnl/hatchet/blob/develop/docs/analysis_examples.rst), [Thicket aggregation tutorial](https://thicket.readthedocs.io/en/latest/groupby_aggregate.html) |
| Streamlit / Dash / marimo | [Streamlit selection example](https://docs.streamlit.io/develop/tutorials/elements/dataframe-row-selections), [marimo docs](https://docs.marimo.io/) | [Dash tree licensing](https://dash.plotly.com/dash-ag-grid/enterprise-tree-data), [marimo WASM export](https://docs.marimo.io/guides/exporting/webassembly_html/) |

**Final decision principle:** scientific functionality is custom where necessary; presentation, navigation, plotting and profiling infrastructure are reused wherever possible. The successful outcome is not a prettier clone of the current report, but less custom code and more trustworthy, actionable numerical understanding.
