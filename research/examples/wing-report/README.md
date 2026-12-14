# Example wing report

![Preview of the flow5 wing report](preview.png)

This report comes from an actual 128-panel thin TriLinear rectangular-wing run at 5° angle of attack and 20 m/s. Flow5 used two assembly workers and one OpenBLAS thread. The recorded solver revision is `9200b504dc2c6c8e2c63322906f0ba3840489c7d`.

The example includes the [Model Explorer graph](report.graph.html), its [graph data](report.graph.json), and [timing overlay](report.graph.timing.json). From `research/`, install and copy the pinned upstream viewer once:

```bash
npm install --no-save --package-lock=false ai-edge-model-explorer-visualizer@0.2.0
cp node_modules/ai-edge-model-explorer-visualizer/dist/main_browser.js examples/wing-report/report.graph.viewer.js
```

Open `examples/wing-report/report.graph.html` in a WebGL-capable browser. The graph works offline after setup. Open [report.html](report.html) for the numerical results and [report.perfetto.json](report.perfetto.json) in [Perfetto](https://ui.perfetto.dev/) for the worker timeline. The recorded profile, mesh, pressure export, and run manifest are included.

From `research/`, reproduce with the profiling build:

```bash
bash native/build-solver.sh profile
run=$(uv run bench run wing --panels 128 --alpha 5 --threads 2 --blas-threads 1 --instrument statistics)
uv run bench report "$run"
```
