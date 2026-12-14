# Example wing report

![Preview of the flow5 wing report](preview.png)

This report comes from an actual 128-panel TriLinear rectangular-wing run at 5° angle of attack and 20 m/s. Flow5 used two assembly workers and one OpenBLAS thread. The recorded solver revision is `9200b504dc2c6c8e2c63322906f0ba3840489c7d`.

Open [report.html](report.html) from a local checkout to use the clickable workflow, stage timings, formulas, and source links. Open [report.perfetto.json](report.perfetto.json) in [Perfetto](https://ui.perfetto.dev/) to inspect the worker timeline. The profile and mesh are included alongside the report, along with the pressure export with trailing whitespace trimmed. The example manifest retains the run settings and source and binary hashes. Machine-local paths and build commands were omitted from the published copy.

From `research/`, reproduce with the profiling build:

```bash
bash native/build-solver.sh profile
run=$(uv run bench run wing --panels 128 --alpha 5 --threads 2 --blas-threads 1 --instrument statistics)
uv run bench report "$run"
```
