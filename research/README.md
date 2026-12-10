# flow5 sphere benchmarks

This project runs the existing flow5 solver, preserves native outputs, and evaluates pressure and performance. It uses the independent checkout at `../flow5`.

## Setup

Install uv and build the sibling flow5 checkout. On Linux, build the small project reader and solver launcher against the same flow5 libraries. It needs a C++20 compiler and development headers for Qt 6 Core, Gmsh, and Open CASCADE.

```bash
bash native/build.sh
uv sync --group analysis
```

Set executable, library, project, and run paths in `bench.toml`. Relative paths are resolved from that file. The build script accepts an optional flow5 checkout and build directory. Rebuild the launcher after changing the flow5 build.

The stock script runner constructs its analysis list from plane XML, and the XML exporter omits STL fuselages. The launcher loads the original `sphere.fl5` and uses the public `PlaneTask` and native pressure/mesh exporters. It explicitly builds the loaded plane before solving. For XML-compatible analyses the Python runner can instead launch the configured executable with native XML. Configure a mesh with `plane` and `polar` paths in place of `project`. Rectangular wing benchmarking is a follow-on and needs its own case assets and validation.

## Run and inspect

```bash
uv run bench run sphere --panels 80 --method linear
uv run bench run sphere --panels 320 --method uniform --speed 20 --alpha 5 --threads 1
uv run bench sweep sphere --panels 80 --panels 320 --method linear --method uniform --repeat 2
uv run bench plot convergence
uv run bench plot runtime
uv run bench plot scaling
uv run --group analysis jupyter lab notebooks/sphere.ipynb
```

The panel count selects a predefined mesh. Speed is in m/s, alpha in degrees, and threads is the flow5 thread limit. Beta is fixed at zero. Sphere settings use a thick, inviscid, fixed-speed analysis in double precision. BLAS thread limits are controlled by the linked library and process environment. Keep them fixed across a scaling experiment. The 5,120-panel linear case allocates a large dense system.

Each run writes a manifest, resolved inputs, the original calculation log and native exports, plus CSV and JSON results. Failures retain their directory and diagnostic output. Wall time includes process startup and export. Matrix memory is the reported influence-matrix allocation in MiB. Stage durations retain printed zeroes and use null for recognized stages with no reported duration.

The triangle text export labels its centroid as a control point. For linear Cp the reference averages analytical pressure over the three matched vertices. For uniform Cp the solver applies one panel velocity to all three slots and the comparison uses the panel centroid. The PyVista figure attaches error to the matching STL cells. Pressure comparison is marked unavailable when exported mesh data cannot be associated uniquely.

## Checks

```bash
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run pytest
FLOW5_INTEGRATION=1 uv run pytest
```

Use the notebook for analysis across runs. Its run table lists the pressure errors, wall time, matrix size, and matrix memory for each completed case. The detailed pressure and stage figures default to the finest available zero-alpha linear case. Set `run_id` in the first code cell to inspect a different run. For a standalone stage figure, use `bench plot runtime --run-id RUN_ID`.
