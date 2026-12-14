# flow5 research benchmarks

This directory contains two benchmarks for the enclosing flow5 checkout, a sphere and a rectangular wing. Both use the same native simulation, subprocess runner and profiling controls. The adapter loads the original sphere project or generates a sphere and calls flow5's native solver and exporters.

## Setup

Build from the research worktree. On Linux this requires qmake6, make, a C++20 compiler and development headers for Qt 6 Core, Gmsh, Open CASCADE and OpenBLAS.

```bash
cd research
uv sync --locked --group analysis
bash native/build-solver.sh profile
bash native/build-solver.sh baseline
```

The two builds live in separate ignored directories. The profile build supports all modes, while the baseline compiles the instrumentation calls out. The runner verifies the recorded source trees, adapter hash and actual linked library identities before starting a project-backed simulation. Build again after changing solver or adapter source. The build script recompiles library objects before sealing them, including after edits with preserved file timestamps. Existing runs remain readable. Builds made before seal schema 3 need a rebuild. Paths and library directories are resolved relative to `bench.toml` or `bench-baseline.toml`.

The stock XML runner requires explicit plane definitions and the plane XML writer omits STL fuselages. The sphere adapter instead loads the bundled project through the public flow5 API. The wing is built with the upstream wing and section API.

## Run and inspect

Run `uv run bench` from a terminal for the guided menu. Start with **Quick start** for a small sphere with stage timings, then open **Results** to inspect the run. Use **Run a case** to choose a sphere or wing and its profiling mode, or **Run a sweep** to try both panel formulations. **Run a baseline** uses the clean build. The Results menu also offers comparison, reruns, plots, HTML reports, Perfetto traces, Model Explorer graphs, and kernel tools.

The same workflow is available directly from the shell:

```bash
uv run bench run sphere --panels 80 --instrument timing
uv run bench inspect --details
uv run bench sweep sphere --panels 80 --method linear --method uniform --instrument timing
uv run bench compare
uv run bench plot runtime
uv run bench trace
uv run --group reporting bench report
```

`bench -h` lists commands by workflow step. Use `bench COMMAND -h` or `--help` for options. Most result commands accept a run ID or directory. With no ID, `inspect` shows the latest attempt, including failures, while `report`, `rerun`, and `plot runtime` use the latest eligible successful run. `trace` and `plot workflow` look for a structured profile, `graph` looks for TriLinear data, and `replay` and `kernel` look for their corresponding captures. `compare` uses the latest two successful runs across both standard builds, with the older run as reference. Pass one run to set the reference and use the latest distinct run as candidate, or pass both explicitly.

```bash
uv run bench run sphere --panels 80 --method linear
uv run bench run sphere --target-triangles 200 --radius 1.5 --center 0.5,-0.2,0.3 --method linear
uv run bench run sphere --target-triangles 320 --source generated --mesh-policy icosahedral --method uniform
uv run bench run sphere --panels 320 --method uniform --speed 20 --alpha 5 --threads 1
uv run bench sweep sphere --panels 80 --panels 320 --method linear --method uniform --repeat 2
uv run bench sweep sphere --target-triangles 150 --target-triangles 300 --source generated --method linear
uv run bench plot convergence
uv run bench plot runtime
uv run bench plot scaling
uv run --group analysis jupyter lab notebooks/sphere.ipynb
```

By default, `--panels` selects a saved project fixture when it matches a configured mesh (`80`, `320`, `1280`, `5120`) and no custom geometry flags are passed. Passing `--target-triangles` with a non-fixture size, `--source generated`, `--radius`, `--center`, or `--mesh-policy gmsh|icosahedral` generates a parametrized sphere using flow5's native OpenCASCADE/Gmsh or icosahedral (`geom::makeSphere`) capabilities:

- **`fixture`** (`sizing_mode: exact`): loads the saved `sphere.fl5` asset (`80`, `320`, `1280`, `5120` triangles).
- **`gmsh`** (`sizing_mode: approximate`, default for generated spheres): builds an analytical sphere (`radius > 0`, finite `center`) via Gmsh OpenCASCADE and targets `target_triangles >= 20` using characteristic element size $h = \sqrt{16\pi R^2 / (\sqrt{3} N)}$. The actual triangle count is recorded alongside the requested count.
- **`icosahedral`** (`sizing_mode: exact`): uses `geom::makeSphere` and requires an exact $20 \cdot 4^k$ triangle count.

Speed is in m/s, alpha in degrees, and threads is the flow5 thread limit. Beta is fixed at zero. Sphere settings use a thick, inviscid, fixed-speed analysis in double precision. Use `--blas-threads N` with OpenBLAS to set an independent LU thread limit. Without it, flow5 uses `--threads` for both assembly and LU. The driver reports the worker pool size and reads back the BLAS limit at LU. Keep both fixed across a profiling comparison. The 5,120-panel linear case allocates a large dense system.

Each run writes a manifest, resolved inputs, the original calculation log and native exports, plus CSV and JSON results. Failures retain their directory and diagnostic output. `manifest.json` records `geometry`, `mesh_policy`, `requested_triangles`, `actual_triangles`, a deterministic SHA-256 `mesh_hash` over the solver's `TriMesh` vertices, `solver_seconds`, and `wall_seconds`. Matrix memory is the reported influence-matrix allocation in MiB. Stage durations retain printed zeroes and use null for recognized stages with no reported duration.

The triangle text export labels its centroid as a control point. For linear Cp the reference averages analytical pressure over the three matched vertices. For uniform Cp the solver applies one panel velocity to all three slots and the comparison uses the panel centroid. The PyVista figure attaches error to the matching STL cells. A native run fails validation when exported mesh data cannot be associated uniquely. The original outputs and manifest remain available.

## Primary 3D BEM benchmarks

Both reference cases use thick surfaces, FP64, TriLinear Galerkin discretization, the Dirichlet formulation, and the native reference backend. The thick potential formulation and analytical sphere connect these cases to DLR’s Galerkin panel-method research. Flow5 retains its own basis, quadrature, mesh, and wake implementation. [DLR Galerkin panel-method report](https://elib.dlr.de/219765/1/Jahresbericht_STAB-2025.pdf#page=98)

```bash
uv run bench run sphere --panels 320 --instrument statistics
uv run bench run wing --panels 288 --instrument statistics
uv run bench sweep wing --panels 128 --panels 288 --panels 512 --alpha=-5 --alpha 0 --alpha 5
uv run bench run wing --panels 288 --span 4 --chord 0.75 --wake-streamwise-panels 10
```

- **Sphere.** The default radius is 1 m and angle of attack is 0°. The pressure comparison uses the analytical potential-flow coefficient $C_p = 1 - \tfrac94\sin^2\theta$, with $\theta$ measured relative to the freestream axis. Choose a fixture, generated Gmsh mesh, or exact icosahedral refinement. The sphere has no lifting wake.
- **Wing.** The default is an unswept, untwisted rectangular NACA 0012 wing with span 6 m, chord 1 m, aspect ratio 6, and incidence 5°. Flow5 creates top and bottom panels and tip caps from its native structured mesh. Panel targets are approximate. Force coefficients use projected planform area. The panel wake uses the upstream flat-wake settings by default. `--wake-streamwise-panels` sets the number of quadrilateral strips per streamwise wake column before triangulation.
- **Alternatives.** Use `--method uniform` for constant-strength TriUniform or `--surface thin` for the wing mid-surface. The thin wing uses the normal-velocity path on its mid-panels. `--potential-backend cpu-batched` is available on either thick TriLinear geometry and replaces body doublet-potential assembly. Wake assembly uses flow5’s reference implementation with either backend.

The sphere writes the analytical comparison to `results/sphere.csv`. The wing writes mesh dimensions, wetted area, lift and induced drag to `results/wing.json`. Headless pressure exports include the upper and lower skin plus the tip caps. The native wing strip exporter supplies the skin rows, and the headless driver adds cap rows from the operating point’s Cp array. Historical thin-wing runs retain their recorded formulation and geometry. [Benchmark measurements](docs/measurements.md)

## Standalone kernel benchmarks

Build both solver modes first. Run these commands from `research/` with Google Benchmark 1.9 or later discoverable by `pkg-config`. Google Benchmark is only required by `bench kernel`.

```bash
ref=$(uv run bench run sphere --panels 80 --instrument trace --capture kernel_reference)
uv run bench replay "$ref"
uv run bench kernel "$ref" --output runs/p2-kernels-80.json

pairs=$(uv run bench run sphere --panels 1280 --instrument trace --capture kernel_pairs)
uv run bench kernel "$pairs" --output runs/p2-kernels-1280.json
```

`kernel_reference` takes an exact FP64 TriLinear sphere of at most 80 panels. It saves pair inputs and outputs, plus the post-wake matrix before LU, unit-x RHS before substitution, solved unit-x vector, surface velocities at unit freestream speed, and nodal pressure. The existing profile records describe each small CSV's shape, dtype and row-major layout. `bench replay` reads those records offline, solves the captured system with NumPy, and prints both backward errors, the condition number and solution difference.

`kernel_pairs` accepts FP64 TriLinear spheres up to 5,120 actual panels. It skips matrix and vector exports, selects at most 80 receiving rows and five emitting indices per row per kernel, and records the ordered vertices and quadrature-point branches. Both modes write `results/kernel_pairs.json`. Sampling is deterministic across worker counts and intentionally includes self interactions. The sampled branch proportions differ from the full solver workload.

`bench kernel` verifies and links the compiled-out CPU library, checks the captured outputs, and then times doublet potential, source potential, and the outer quadrature contraction on the recorded inputs. The contraction uses precomputed weights and potentials. The timing JSON contains each repetition, aggregates, batch sizes and interaction rates. The adjacent `.build.json` records source, compiler, binary and dependency identities. [P2 measurements](docs/measurements.md#p2-kernel-replay)

## Select the doublet potential backend

```bash
uv run bench run sphere --panels 320 --method linear --potential-backend cpu-batched --baseline
```

The CPU reference evaluator is the default. Kernel implementations can be selected independently on `bench run` or `bench sweep`:

```bash
uv run bench run sphere --panels 1280 --kernel doublet=cpu-batched --kernel source=cpu --kernel quadrature=cpu
```

Set defaults in the benchmark TOML:

```toml
[kernels]
doublet = "cpu"
source = "cpu"
quadrature = "cpu"
```

`cpu-batched` is available for FP64 thick TriLinear cases. It reuses quadrature data across a receiver row. The original `--potential-backend reference|cpu-batched` remains a doublet-selection alias. The manifest records all three implementations in `kernels`. Unsupported names fail explicitly.

The shared kernel contracts and equations are in [kernels.h](../flow5-lib/kernels/kernels.h). The solver supplies one receiver and its ordered emitters per call, with worker-owned scratch space reused across rows. The default CPU evaluators fuse their contraction loops to preserve their original arithmetic. An alternate contraction receives the receiver's weights and all emitter point samples as a batch. [P3 measurements](docs/measurements.md#p3-cpu-batched-doublet-potential)

### Q.ANT quadrature prototype

```bash
uv run bench run sphere --panels 80 --kernel quadrature=qant-model
```

`qant-model` is an experimental host implementation based on the Q.ANT Photonic Primer's zero-noise GEMM. It rounds the contraction inputs and output to BF16, using the existing FP64 contraction for accumulation. The matrix and solve remain in FP64. Compare pressure and solver results against `--kernel quadrature=cpu` to see the effect of quantization.

To try the same tensor layout with the actual Q.ANT SDK, use an interpreter with the toolkit wheel, NumPy, and `ml_dtypes` installed. The standalone probe calls SDK `linear_fprop` and reports the maximum absolute difference from an FP64 reference. It works with the SDK's standalone CPU build or a configured device.

```bash
python benchmarks/qant_quadrature.py --device-id 0
```

### Native Q.ANT SDK

On Linux, build the official Q.ANT Native Computing Toolkit 2.5.1 from source. Install Rust via rustup and libclang for the SDK's bindgen build. The checkout's `rust-toolchain.toml` selects the Rust version. The recursive clone supplies the SDK's pinned DLPack headers. [SDK source and installation instructions](https://github.com/Q-ANT-GmbH/qant_native_computing_toolkit) · [SDK releases](https://github.com/Q-ANT-GmbH/qant_native_computing_toolkit/releases)

```bash
git clone --branch v2.5.1 --recurse-submodules \
    https://github.com/Q-ANT-GmbH/qant_native_computing_toolkit "$PWD/../qant-sdk"
export FLOW5_QANT_SDK_ROOT="$(realpath "$PWD/../qant-sdk")"
export FLOW5_QANT_SDK_VERSION=2.5.1
export FLOW5_QANT_BACKEND=cpu-backend
(cd "$FLOW5_QANT_SDK_ROOT" && cargo build --release --no-default-features --features cpu-backend)
```

From flow5's `research` directory, with those variables exported:

```bash
bash native/build-solver.sh profile
uv run bench run sphere --panels 80 --kernel quadrature=qant-sdk --instrument timing
```

Build flow5 with `FLOW5_QANT_SDK_ROOT` unset for a build without the SDK. For physical execution, install the Q.ANT native driver, build the toolkit with `cargo build --release --no-default-features` in a separate SDK checkout, and point `FLOW5_QANT_SDK_ROOT` at that checkout with `FLOW5_QANT_BACKEND=photonic` when rebuilding flow5. The build records the supplied toolkit release version. Set `FLOW5_QANT_DEVICE` to a nonnegative SDK device ID to override device 0. flow5 checks device availability, multiplication capability and backend at runtime. Successful runs record the backend, SDK release, device ID, serial and driver information under `qant_sdk` in the manifest. The `cpu-backend` value denotes simulated execution.

`qant-sdk` packs each receiver row as features `[emitter × emitter basis, point]` and filters `[receiver basis, point]`. The SDK returns `features @ filters.T` in BF16. flow5 scatters the result into its existing receiver-major blocks. The timing scopes are `qant_input_preparation`, `qant_sdk_execution` and `qant_output_conversion`. The synchronous `linear_fprop` call includes any device transfers. The native API exposes separate upload and download calls for its preloaded-buffer path. [C API documentation](https://q-ant-gmbh.github.io/qant_native_computing_toolkit/c/) · [C++ examples](https://github.com/Q-ANT-GmbH/qant_native_computing_toolkit_examples)

For another Q.ANT kernel, add the operation in `flow5-lib/kernels/qant.cpp` and register it in the appropriate existing kernel factory. Reuse the device context and check its required capability. Pack a whole batch into page-aligned worker scratch, pass a borrowed DLPack view, and wrap the SDK-owned output in its DLPack deleter before inspecting it. Validate the output layout before scattering, add preparation, execution and conversion scopes, and profile explicit transfers for operations that use preloaded device buffers. Compare against the corresponding CPU kernel and check a multithreaded solver run before using the backend in experiments.


## Checks

```bash
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run pytest
FLOW5_INTEGRATION=1 uv run pytest
```

Use the notebook for analysis across `runs/` and `runs-baseline/`. Its run table lists the pressure errors, wall time, matrix size, and matrix memory for each completed case. The detailed pressure and stage figures default to the finest available zero-alpha linear case. Set `run_id` in the first code cell to inspect a different run. For a standalone stage figure, use `bench plot runtime --run-id RUN_ID`.


## Investigate solver work

```bash
uv run bench run sphere --panels 80 --method linear --config bench-baseline.toml
uv run bench run sphere --panels 320 --method linear --instrument timing
uv run bench run sphere --panels 320 --method linear --threads 2 --instrument statistics
uv run bench run sphere --panels 80 --method linear --instrument trace --capture matrix_before_lu
uv run bench inspect RUN_ID
uv run bench plot workflow --run-id RUN_ID
uv run --group analysis jupyter lab notebooks/workflow.ipynb
FLOW5_PROFILE_TEST=1 FLOW5_INTEGRATION=1 uv run pytest
```

Use the printed run directory name as `RUN_ID`. The baseline configuration writes to `runs-baseline/`. Standard scaling plots use runs with instrumentation off. Pass `--config bench-baseline.toml` to plot the compiled-out baseline runs on their own. Solver logs are quiet by default in every mode. Pass `--solver-log` to enable progress and native diagnostics with any instrumentation setting. In the profile build, `timing` adds scopes and LAPACK call metadata, and `statistics` also counts selected matrix interactions and summarizes observed arrays. `trace` adds a selected CSV array or a grouped kernel capture within a size limit. Supported captures are `matrix_before_lu`, `unit_rhs_x`, `source_strengths`, `doublet_strengths` and `pressure_coefficients`. The matrix capture is limited to 80 panels and occurs after wake assembly and before in-place factorization.

The profile is versioned JSONL under `raw/profile.jsonl`. Elapsed scope times use a monotonic clock. Same-lane self time subtracts nested same-lane scopes. Parent elapsed time already includes waiting for workers. Adding worker elapsed times gives accumulated worker duration, never sequential elapsed time or CPU time. The instrumented timings include observer overhead.

OpenBLAS reads its thread environment on startup. Flow5 calls its thread setter again at LU using the assembly limit or the explicit override. See the [OpenBLAS runtime variables](https://www.openmathlib.org/OpenBLAS/docs/runtime_variables/).

See the [source-linked workflow](docs/workflow.md) and [verification measurements](docs/measurements.md) for the scope of the pilot.

## Read results in the terminal

Use `uv run bench inspect --interactive` for the latest profiled run, or pass a run ID or directory. **Phases** starts with a solver overview. **Full tree** includes driver work outside the solver. Repeated stage IDs under the same logical parent appear as one row. Select a row to see invocation count, total, mean, minimum and maximum. Press Enter or click to expand the grouped hierarchy, and press `i` on a repeated stage to inspect its individual calls. Tab switches views and `q` quits.

Bars and parent percentages use the wall time covered by the calls, counting overlaps once. The total sums inclusive invocation durations, so it can exceed wall time when workers overlap. The original profile remains available in `raw/profile.jsonl`.

```bash
uv run bench run sphere --panels 320 --method linear --instrument timing
uv run bench runs --limit 5
uv run bench inspect
uv run bench inspect RUN_ID --details
uv run bench sweep sphere --panels 80 --panels 320 --method linear --instrument timing
```

A single run prints its report to stderr and its run directory to stdout, so shell scripts can capture the directory. With the standard `bench.toml`, `bench run` records timings by default. The report displays the same grouped timing tree and statistics as the explorer. Use `--instrument timing` to enable the same output in a sweep or with a custom profiling config. Use `--instrument off` to run without collecting a profile. `bench runs` lists recent baseline and profile runs. `bench inspect` shows the latest run or the supplied ID. Use `--details` for the scope tree, routine records, and array summaries. With `--solver-log`, baseline runs also display timings from the native flow5 log.

Process wall time (`wall_seconds`) covers the native subprocess, including startup, project load or geometry generation, plane preparation, solver execution and export. The native driver uses `std::chrono::steady_clock` for `solver_seconds` around `PlaneTask::run` and measures `pressure_export_seconds` and `mesh_export_seconds` separately. Per-run timings include any enabled logging and instrumentation. Artifact analysis and binary verification run outside the process timer. [Measurement protocol](docs/measurements.md)

The manifest records the effective panel and polar settings, assembly worker count, BLAS limit, numerical dependency hashes, compiler recipe, source revision and digests, CPU model and affinity, and selected environment variables. Dirty builds copy a compressed snapshot of the sealed solver and adapter source scopes into each run's `inputs/`. The recorded LU limit is the library's configured upper limit. Actual thread participation can depend on matrix size and the BLAS implementation.

## Offline solver reports and Perfetto

The thick reference examples include the computational graph, validation report, and Perfetto trace. [Unit sphere](examples/sphere-report/README.md) · [NACA 0012 wing](examples/thick-wing-report/README.md) · [Historical thin wing](examples/wing-report/README.md)

Install Quarto and the optional reporting group. Doxygen provides archived source descriptions and equations when installed. The solver and the Perfetto exporter work independently of the reporting group.

```bash
cd research
uv sync --group analysis --group reporting
uv run --group reporting bench report examples/thick-wing-report
uv run --group reporting bench report RUN_ID --compare OTHER_RUN_ID
uv run bench trace RUN_ID
```

Open the returned HTML for the timing table and numerical validation. The phase chart shows elapsed interval unions. The table labels the separate accumulated worker durations. The numerical section includes sphere pressure errors or single-run wing coefficients, and plots a bounded matrix and an actual captured interaction when available. Use `--depth 2` or higher to show a table of contents.

The report uses Quarto's standard Cosmo layout, offline itables resources and native MathML from the Doxygen equations. Historical source comes from the verified Git revision or the hashed snapshot. Documentation for a candidate implementation appears with its evidence role, and stages without pair evidence label the operator unknown. Source and timing availability are explicit. The HTML has embedded visual assets. Keep it alongside the run directory to preserve the raw artifact and trace links.

Open the adjacent `.perfetto.json` in Perfetto UI with **Open trace file** for the concurrent timeline. The source JSONL remains the canonical profile. The Perfetto worker lanes represent logical solver threads. [Perfetto import formats](https://perfetto.dev/docs/getting-started/other-formats) · [Framework evaluation](docs/reporting-evaluation.md)

### Explore the computational graph
[Viewer experiments and selection](docs/computation-graph-evaluation.md).

From `research/`, install the pinned upstream web component and generate the graph for a TriLinear sphere or wing run:

```bash
npm install --no-save --package-lock=false ai-edge-model-explorer-visualizer@0.2.0
uv run bench graph examples/thick-wing-report --output runs/wing.graph.html
```

Open the returned HTML directly in Chromium or another WebGL-capable browser. Keep its adjacent `.viewer.js` file with it. Expand a namespace to see its operations, then select an operation for equations, input and output quantities, source references, and the first recorded start. The overlay displays measured elapsed scope duration. Open Perfetto for the sequence and overlap of worker events. The graph uses mathematical dependencies, so separate branches can appear even when their measured execution is sequential.

`bench graph --json-only` writes stock Model Explorer graph and node-data files. `bench report` also exports these for supported runs, with a link to the embedded viewer when the npm bundle is installed. Quarto keeps the rendered equations, scientific plots, and numeric validation together.

### Terminal timing and comparisons

```bash
uv run bench run wing --panels 512 --threads 2 --instrument timing
uv run bench run wing --panels 512 --threads 2 --instrument timing --no-live
uv run bench sweep sphere --panels 80 --panels 320
uv run bench compare REFERENCE_RUN CANDIDATE_RUN
uv run bench compare REFERENCE_RUN CANDIDATE_RUN --json
```

Profiled runs animate on a terminal. The running-stage clock begins when the terminal reads a start event, so it is approximate. Completed times come from native scope durations. The pulse indicates activity and carries no completion estimate. The summary ranks recorded solver phases by elapsed interval union. Its process table separates solver wall time from time outside the solver in the native process. The latter includes startup, input preparation in the driver, and output processing.

Live rendering writes a separate stage sidecar and is recorded in the instrumentation settings. Use `--no-live` to compare profiled runs without this additional activity. Baseline and uninstrumented runs disable live rendering. Live output also requires a terminal on stderr. Run and sweep commands keep run paths on stdout, and comparisons provide machine-readable output with `--json`.

### Reproducible headless experiments

```bash
uv run bench run wing --chordwise-panels 4 --spanwise-panels 8 \
  --alpha=-5 --operating-alpha 0 --operating-alpha 5 --instrument statistics
uv run bench run sphere --panels 320 --quadrature-order 6 \
  --integration-method carley --matrix-precision fp32 --far-field-threshold 12
uv run bench rerun REFERENCE_RUN CANDIDATE_RUN --repeat 6
uv run bench compare REF_1 CAND_1 --reference-run REF_2 --candidate-run CAND_2 --json
```

Spanwise panels are counted per half-wing. The explicit mesh pair sets one structured resolution. `--wake-length` is a reference-chord factor and `--wake-growth` is the streamwise panel growth factor. `--wake-streamwise-panels` sets the number of quadrilateral panels per wake column. Numerical defaults are quadrature order 5, Nintcheu–Fata, an FP64 matrix, and a far-field threshold of ten maximum emitter-panel lengths. FP32 covers the matrix and linear solve. The batched body-potential backend and kernel captures require FP64.

The following optional section in `bench.toml` supplies shared defaults for the run, sweep, and menu. CLI flags override those defaults.

```toml
[numerics]
quadrature_order = 5
integration_method = "nintcheu-fata"
matrix_precision = "fp64"
far_field_threshold = 10.0
# Wing-only overrides
# wake_length = 30.0
# wake_growth = 1.1
# chordwise_panels = 4
# spanwise_panels = 8
```

Additional angles share the first angle’s freestream speed, geometry, and factorization. The first point retains the standard results paths. Additional points are indexed in the manifest and written under `results/operating-points/`. Array capture mode requires one point.

`bench rerun` restores the resolved case from a current run manifest and alternates case order on successive passes. Use a matching build configuration for timing comparisons. Repeat `--reference-run` and `--candidate-run` to compare distinct run artifacts. The comparison reports sample counts, median times and quartiles when a cohort has at least four runs. It checks matching controls before reporting a solver time ratio.

### Choose what to record

```bash
uv run bench run sphere --panels 320 --instrument timing \
  --profile-stage influence_matrix --profile-stage matrix_block \
  --profile-depth 5 --profile-counters
```

- `--profile-stage` accepts repeated exact stage IDs. `--profile-depth` limits emitted scopes by nesting depth, with the driver at depth 0. The driver root is retained. Worker and diagnostic links point to the nearest retained parent when an intermediate scope is filtered. Native timing still accounts for nested work when computing exclusive durations.
- `--profile-counters/--no-profile-counters` toggles interaction counts. `--profile-array-stats/--no-profile-array-stats` toggles non-capture array summaries. The timing preset leaves both off; statistics and trace presets enable both.
- `--instrument trace --capture ...` selects the named arrays or the bounded P2 diagnostic captures. Selected files can still be exported with array statistics disabled. Capture, profiling and clean timings should be compared with matching diagnostic and logging settings.

## Guided menu

From the `research/` directory, open the menu in an interactive terminal:

```bash
uv run bench
```

**Quick start** runs the smallest sphere with stage timings. **Configure a sphere run** displays the available meshes, methods, measurement modes and trace targets, then prompts for speed, angle and threads. Press Enter to accept a default. **Compare panel formulations** runs a small timing sweep. **Browse results** lists recent runs from both builds and opens the selected run's terminal report. **Run the compiled-out performance baseline** uses the clean build.

Use `uv run bench menu` to open the menu explicitly. Existing commands remain available for repeatable scripts. A non-interactive bare invocation prints help.

The detailed scope tree includes native project load and geometry preparation, solver initialization, assembly worker blocks, TriLinear nodal reconstruction, operating-point calculations, and pressure/STL export. The console summary shows the main stages. Use `bench inspect --details` or the menu's detailed view for the full tree. Each stage is measured once per invocation or worker block. Inner interactions and quadrature points use the existing optional counters, so timing does not put a clock in each numerical kernel call.
