# Thick rectangular NACA 0012 wing reference

![Model Explorer preview](preview.png)

The 268-triangle example uses FP64 TriLinear Dirichlet panels with the reference backend, two assembly threads, and one OpenBLAS thread. Open [report.html](report.html) for the numerical checks or [report.perfetto.json](report.perfetto.json) in Perfetto for the execution timeline. The sealed source snapshot accompanies the run.

To open [report.graph.html](report.graph.html) offline, install the pinned Model Explorer component from `research/` and place its bundle beside the graph:

```bash
npm install --no-save --package-lock=false ai-edge-model-explorer-visualizer@0.2.0
cp node_modules/ai-edge-model-explorer-visualizer/dist/main_browser.js examples/thick-wing-report/report.graph.viewer.js
```

Reproduce from `research/` with the profile build:

```bash
bash native/build-solver.sh profile
uv run bench run wing --panels 288 --threads 2 --blas-threads 1 --instrument statistics --no-live
```
