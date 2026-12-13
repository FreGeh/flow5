# Flow5 research framework: implementation roadmap

## Objective

Turn the existing `research/` sphere benchmark into a small, modular research framework for aerodynamic boundary element methods and CPU/photonic algorithm-hardware co-design.

The central workflow should be:

**Understand a mathematical operation → locate its C++ implementation → measure its cost → benchmark it independently → replace its implementation → validate the numerical and end-to-end effects.**

P0 was audited in the research worktree at base revision `b3300d8cca53840308b2390f3e4d10ef2b0e8e3d`. This revision already includes generated meshes, native solver wall time and source sealing. This roadmap is an architectural proposal based on source inspection, not a report of newly executed benchmarks or an authoritative specification. Verify its factual claims, assumptions, suggested interfaces and priorities against the actual code, tools and experiments. Correct the roadmap when evidence contradicts it.

## Implementation principles

- Preserve the existing flow5 numerical implementation and keep upstream changes small, reviewable and easy to merge.
- Keep Python for the CLI, experiment orchestration, validation and reporting; keep numerical computation and hardware integration in native C++20. Continue running simulations in isolated subprocesses because flow5 uses global/static settings.
- Prefer simple functions, typed configuration, RAII, explicit ownership, non-owning views and composition. Avoid abstracting every scalar operation, general-purpose plugin frameworks, unnecessary wrappers and new numerical dependencies without a concrete reason.
- Introduce interchangeable implementations at meaningful computational boundaries, especially batches of panel interactions and linear algebra operations. Preserve a reference CPU implementation at every boundary.
- Separate clean performance runs, diagnostic profiling, numerical capture and correctness testing. Never claim that simulator timing is physical accelerator performance.
- Do not silently change numerical algorithms, precision, matrix layout, quadrature, boundary conditions, special-case handling or thread behavior during refactoring.
- Work through the phases in order. Each phase should leave the repository buildable and tested. Prefer a small working vertical slice over an incomplete general framework. Do not implement future phases speculatively.
- Before each phase, inspect adjacent code, upstream conventions, existing tools and tests for functionality that can be reused or gaps the roadmap missed. Actively test assumptions and address discovered issues that materially affect the current phase, even when not explicitly listed. Keep changes proportionate; document and defer unrelated work.
- Keep mathematical documentation alongside the numerical implementation using flow5's existing Doxygen/LaTeX conventions. Reuse existing comments and generate reports from them rather than creating a parallel formula database.

## P0. Establish a trustworthy baseline before refactoring

**Goal:** make every later performance or numerical difference attributable to a known change.

Relevant files:

- `research/native/sphere.cpp`
- `research/src/flow5bench/{runner,config,experiment,build_identity,source_seal}.py`
- `research/native/{build-solver.sh,build.sh,seal-build.py}`
- `research/docs/{workflow,measurements}.md`
- `research/FLOW5_BENCHMARK_BRIEF.md`
- `flow5-lib/analysis3d/{planetask,panelanalysis}.cpp`
- `flow5-lib/api/panel3.h`

Completed work:

- [x] Built both original configurations and passed all 21 existing tests with native integration enabled. Rebuilt both configurations after P0 and passed the expanded suite.
- [x] Kept the fixture, generated Gmsh and icosahedral paths, both triangular formulations and analytical pressure validation. Native runs require a valid pressure-to-mesh comparison.
- [x] Retained the monotonic solver wall timer and added independent pressure and STL export timers. Made diagnostic logging selectable in every profiling mode.
- [x] Recorded effective panel and polar settings, assembly worker count and the BLAS thread limit at LU. OpenBLAS supports an explicit independent override. Its default remains the assembly thread setting. The reported limit is a library setting and actual thread participation depends on the operation.
- [x] Sealed the native directory and solver source files before and after each build. Regenerated qmake recipes and built fresh objects so preserved timestamps cannot cause a stale object to be sealed. Recorded the toolchain and linked numerical dependencies, host and thread environment. Saved the scoped source snapshot for dirty runs.
- [x] Measured 80, 320 and 1,280 panel TriLinear fixtures across four rotated profiling modes with fixed logging and thread settings. The 5,120-panel observation remains historical. [P0 protocol and measurements](research/docs/measurements.md)
- [x] Updated the technical brief and fixed stale workflow source anchors.

Acceptance criteria:

- Existing tests pass, or blockers are documented with exact commands/errors.
- A clean baseline run and a profiled run of the same case can be compared using the same numerical configuration and output validation.
- Timing boundaries and effective thread settings are documented and recorded in the artifacts.
- A change to a native source file cannot accidentally produce a benchmark of an outdated binary.

Verification commands from `research/`:

```bash
uv sync --locked --group analysis
bash native/build-solver.sh profile
bash native/build-solver.sh baseline
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run pytest
FLOW5_PROFILE_TEST=1 FLOW5_INTEGRATION=1 uv run pytest
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run python benchmarks/measure_modes.py --repeat 5
```

## P1. Extract a reusable native simulation API and generalize the CLI

**Goal:** adding a new benchmark should not require duplicating the sphere driver, CLI or experiment runner.

The existing native adapter (`research/native/sphere.cpp`) already links to the real flow5 C++ libraries and calls `PlaneTask::run()`. Do not replace it with GUI automation, log scraping alone or a new numerical solver.

Tasks:

- [ ] Extract reusable simulation setup/execution/result handling from `sphere.cpp`. Keep the executable entry point thin: parse configuration, call the API, write results, return a meaningful exit status.
- [ ] Separate geometry specification, mesh policy, numerical configuration, execution configuration, instrumentation configuration and outputs. Preserve the existing frozen Python configuration model where suitable; avoid redundant competing schemas.
- [ ] Define explicit ownership and lifetime for flow5 objects, Gmsh initialization/finalization and process-global settings. Respect existing flow5 ownership conventions; do not blindly wrap globally owned objects in `unique_ptr`.
- [ ] Separate common run orchestration from sphere-specific analytical validation. Split `runner.py` only where there are clear responsibilities (execution, artifact handling, validation).
- [ ] Introduce one common native driver and one common CLI path for both the existing sphere and a second benchmark, preferably a simple rectangular wing. Validate the wing with suitable reference data/convergence checks rather than applying the sphere pressure formula.
- [ ] Preserve existing commands and result readers where practical. If changing artifact schemas, version them and provide a clear migration strategy.
- [ ] Add a small CMake build for the research-native targets if useful for modular compilation, tests and optional SDK dependencies. Import existing flow5 libraries; do not migrate the entire upstream qmake project. Keep the existing working build path until the replacement is verified.

Illustrative target API (not an existing interface):

```cpp
SimulationConfig config{/* geometry-independent settings */};
auto geometry = make_sphere(/* radius, mesh policy */);
auto result = run_simulation(geometry, config);
```

Acceptance criteria:

- Both geometries use the same common execution path and versioned artifact format.
- Existing sphere numerical results are unchanged within justified tolerances after extraction.
- A new geometry can be added primarily by implementing geometry construction and validation, without copying the entire driver.
- One simple documented CLI command remains sufficient for a standard sphere run.

## P2. Build standalone numerical kernel benchmarks and validation

**Goal:** identify what is expensive inside the solver and test numerical alternatives without repeatedly running a full aerodynamic simulation.

Start with the existing thick-surface inviscid TriLinear path, which is already instrumented and documented:

```text
PlaneTask::setLinearSolution()
  P3Analysis::makeInfluenceMatrix()
    P3LinAnalysis::makeMatrixBlock()
      Panel3::scalarProductDoubletPotential()
        Panel3::doubletBasisPotential()
          Panel3::computeNFIntegrals()  [one analytical branch]
```

Also inspect `P3LinAnalysis::makeUnitRHSBlock()` and the source-potential path. Both influence assembly and thick-surface RHS construction are quadratic in the panel count.

Tasks:

- [ ] Add native tests and microbenchmarks for panel-pair potential evaluation, source/doublet kernels and outer quadrature accumulation. Use Google Benchmark if appropriate; do not write a competing general-purpose benchmark harness.
- [ ] Capture bounded, deterministic samples of actual kernel inputs from flow5, including geometry, coordinates, branch classifications, settings and FP64 reference outputs. Include regular off-plane, near-singular, self, coplanar and far-field cases where present; add targeted tests for cases not exercised by the sphere. Do not equate every Nintcheu-Fata invocation with a near-singular interaction.
- [ ] Ensure benchmark outputs remain observable to the compiler, separate setup from execution, and report throughput, batch size, latency and variation. Compare against an appropriately optimized CPU baseline.
- [ ] Add independent tests for matrix layout, local block ordering, self terms, near-degenerate geometry, nonfinite results and relevant branch boundaries. Test both supported numerical methods when changing shared code.
- [ ] Extend the existing bounded array capture or add an explicit diagnostic snapshot facility for small reference systems (`A`, `b`, solution, velocities, pressure). Preserve original matrices/RHS before in-place factorization or substitution when needed for residuals. Use binary formats with shape/dtype/layout metadata for larger captures; enforce byte budgets and avoid capture during clean timing.
- [ ] Add relative matrix/vector errors, reference-system residual/backward error, condition estimates where practical, and final physical error metrics. Keep measurement costs separate from solver timing.

Mathematical contracts:

For TriLinear panels, `m = 3N` and the dense system is `A μ = b(σ)`. Each ordered panel pair produces a 3×3 block:

$$A_{ij}^{kl} \approx |T_i|\sum_{q=1}^Q w_q B_{ik}(x_q)\phi_{jl}(x_q).$$

Flow5 has implementation-specific signs, normalization and jump terms. The formula is schematic; the actual CPU code is the reference contract until independently validated.

Useful accuracy measures:

$$\epsilon_A = \frac{\|\widetilde A-A\|_F}{\|A\|_F},\qquad
\eta = \frac{\|b-A\widehat\mu\|}{\|A\|\|\widehat\mu\|+\|b\|}.$$

For approximate implementations, evaluate against the reference system, not only the approximated system. Use absolute-error criteria where reference values approach zero. Distinguish discretization, algorithmic and hardware errors rather than assuming they add linearly.

Acceptance criteria:

- One isolated kernel benchmark runs from a documented command using representative captured inputs, without running a full simulation.
- The isolated CPU implementation agrees with the existing flow5 implementation within justified tolerances.
- A small reference system can be replayed and checked independently of the original solver run.

## P3. Make selected numerical components interchangeable

**Goal:** enable controlled experiments with alternative algorithms or accelerator implementations without changing unrelated physics or orchestration.

Start with a single batched doublet-potential or panel-interaction interface. Do not implement a universal backend abstraction. Expand only when a second meaningful replacement requires it.

Relevant files:

- `flow5-lib/analysis3d/p3linanalysis.cpp`: `makeMatrixBlock`, `makeUnitRHSBlock`
- `flow5-lib/panels/panels/panel3.cpp`: `scalarProductDoubletPotential`, `doubletBasisPotential`, `computeNFIntegrals`
- `flow5-lib/api/panel3.h`: existing kernel methods and numerical settings
- `flow5-lib/analysis3d/panelanalysis.cpp`: `LUfactorize`, `backSubUnitRHS`, `backSubRHS`
- `flow5-lib/api/panelanalysis.h`: matrix/RHS/solution storage

Tasks:

- [ ] Extract an explicit mathematical contract for the selected kernel: input data, layout, valid domain, special cases, output, error handling and precision.
- [ ] Introduce a coarse-grained strategy boundary around a batch of interactions or a matrix tile. Keep per-scalar operations inlined/static where possible; avoid virtual dispatch and accelerator calls inside individual scalar arithmetic loops.
- [ ] Implement the reference strategy using existing flow5 code; preserve default execution and results. Do not duplicate the original algorithm into a competing source of truth.
- [ ] Add a second CPU implementation, ideally a mathematically equivalent batched implementation, to prove that replacement works before introducing an SDK.
- [ ] Make the implementation selectable from the CLI/configuration, record its identity in the manifest, and test both isolated and complete simulations. Unsupported combinations must fail clearly; no silent fallback.
- [ ] When justified by experiments, extract linear algebra behind a small factorize/solve interface. Account for all relevant solve call sites, in-place mutation, pivoting, error/status handling, precision, layout and thread controls. Preserve factorization reuse for the six elementary RHS vectors.

Illustrative boundary:

```cpp
class PotentialKernel {
public:
    virtual ~PotentialKernel() = default;
    virtual void evaluate_batch(
        std::span<const Interaction> input,
        std::span<PotentialResult> output) = 0;
};
```

This is illustrative, not a prescribed ABI. Use contiguous packed buffers or structure-of-arrays where appropriate. Accelerator transfers must not contain host object pointers. Maintain explicit ownership, constness, dimensions and layout.

**Critical LAPACK detail:** flow5 fills the matrix in row-major order and passes it to column-major Fortran LAPACK. Its current solve compensates using `trans='T'`. Do not accidentally transpose the mathematical system when replacing the backend.

Acceptance criteria:

- A single configuration change selects a different kernel implementation.
- The default reference path retains numerical equivalence and has no unacceptable measured regression.
- The alternate implementation is tested on identical inputs and through a complete sphere simulation.
- No Q.ANT dependency is required to build or run the CPU reference.

## P4. Add mathematical, source-linked performance exploration

**Goal:** automatically explore measured execution from coarse stages to finer computational details without building a custom general-purpose profiler or large frontend.

Existing infrastructure: `flow5-lib/api/researchprofile.h`, `flow5-lib/research/researchprofile.cpp`, `research/src/flow5bench/profile.py`, `terminal.py`, `plots.py`, `research/docs/workflow.md`, `research/notebooks/workflow.ipynb`.

A minimal Perfetto export can be implemented earlier (after P0) if it directly helps identify which kernel to investigate. The full report should consume the stabilized artifacts and stage contracts from P1–P3. Reuse the existing Doxygen-style mathematical comments from the beginning of numerical refactoring rather than postponing documentation until P4.

Flow5 already uses Doxygen-compatible LaTeX in source comments, for example the elementary integrals documented above `Panel3::computeMCIntegrals()` in [`panel3.cpp`](https://github.com/FreGeh/flow5/blob/7dce38ec82d3233bc2d1876ba4d19064e77a5e7d/flow5-lib/panels/panels/panel3.cpp#L364-L386). No committed Doxyfile was found in the reviewed tree; verify the current checkout and upstream documentation setup before adding one.

Tasks:

- [ ] Preserve the existing RAII scopes, monotonic clock, compile-time disabled build, thread-local counters and explicit worker-parent relationships.
- [ ] Add stable stage IDs and automatically recorded source locations (`std::source_location` in C++20, or equivalent call-site metadata). Link reports to the exact source revision; for dirty source, link to the captured snapshot or clearly indicate the limitation.
- [ ] Make timing depth/categories, counters and array capture independently configurable. Support selected stages and bounded diagnostic samples rather than tracing every panel interaction.
- [ ] Export the existing JSONL events to Perfetto-compatible Chrome Trace Event JSON (complete events with timestamps/durations in microseconds, process/thread IDs, names and arguments). Preserve concurrency and event IDs; keep the original JSONL as the canonical research data.
- [ ] Add stage aggregation and comparison, including call count, elapsed time, same-thread exclusive time and accumulated worker duration. Never sum concurrent worker durations as elapsed time or call them CPU time. Use sampling/hardware counters via existing tools such as `perf` or Caliper where available; unavailable counters must be labeled as such.
- [ ] Improve the trace writer only as needed: avoid manual unsafe JSON escaping, make output failures/incomplete traces visible, and use bounded per-thread buffering if event volume makes the existing mutex-protected output expensive. Measure instrumentation overhead before and after changes.
- [ ] Reuse or add a minimal Doxygen configuration with XML generation (`GENERATE_XML = YES`) and optional HTML documentation with MathJax (`USE_MATHJAX = YES`). Inspect existing comments and documentation tooling first. Verify the generated XML and formula representation with a small real example before designing the report integration.
- [ ] Extend existing Doxygen comments with concise mathematical meaning, inputs/outputs, equations (`\f$ ... \f$` or `\f[ ... \f]`), assumptions, complexity, references and implementation details. Use stable semantic stage IDs shared with runtime instrumentation, for example via a tested custom Doxygen alias. Allow multiple source locations/implementations per stage; do not assume that one function always corresponds to exactly one runtime stage. Do not maintain a separate YAML/JSON formula database or try to infer rigorous mathematics automatically from arbitrary C++ source.
- [ ] Extract the relevant structured documentation from Doxygen XML and join it with profiling JSONL using stable stage IDs and source identity. Keep generated documentation associated with the exact source revision/digest used for each run, including dirty-source snapshots where available. Missing or unmatched documentation must be visible, not silently replaced by current-checkout documentation.
- [ ] Add `bench report RUN_ID` to generate an offline HTML report with expandable measured stages, timings, counts, mathematical formulas rendered with MathJax/KaTeX, source links and numerical validation results. Bundle rendering assets locally if offline operation is required. Use the existing notebooks and Perfetto for detailed exploration. Add a dedicated web application only if actual research needs justify it.

Example documentation (illustrative, verify the equation and alias syntax against the implementation and generated XML):

```cpp
/**
 * @brief Computes the doublet influence block between triangular panels.
 *
 * \f[
 * A_{ij}^{kl} = |T_i| \sum_{q=1}^{Q}
 *   w_q B_{ik}(x_q) \phi_{jl}(x_q)
 * \f]
 *
 * @param DoubletPanel Emitting panel.
 * @param bSelf Whether this is a self-interaction.
 * @param sp Resulting 3x3 influence block.
 * @stage assembly.doublet_block
 */
```

Here `@stage` is a proposed custom Doxygen alias, not a built-in command. Test that it yields reliably extractable XML and that the same ID is used by the relevant profiling scope or counter metadata. Record implementation-specific signs and jump terms in the actual documentation. Doxygen comments are the source of truth for mathematical semantics; the runtime trace is the source of truth for measured execution. The report combines them without duplicating equations. A documented kernel may have counts or sampled timings rather than an individually timed scope.

Suggested report hierarchy:

```text
Simulation
  Geometry / initialization
  RHS construction
  Influence matrix assembly
    Worker blocks
    Panel interaction statistics
      Self / coplanar / far-field / analytical branches
  Wake contribution
  LU factorization
  Back substitution
  Velocity reconstruction
  Operating points and pressure
  Export
```

Show a duration only if that duration was measured at the indicated level. Counts and theoretical operation estimates are not timings.

Acceptance criteria:

- An existing run can be opened in Perfetto and an offline HTML report without rerunning the solver.
- The report connects measured stages to exact source locations and mathematical explanations extracted from Doxygen comments, including existing upstream formulas.
- A test verifies stage-ID matching, formula extraction/rendering and correct handling of missing documentation or a mismatched source identity. Changing a source formula and regenerating documentation updates the report without editing a second formula source.
- Parallel timing is represented correctly, and missing measurements are distinguished from zero duration.
- Clean baseline execution is unaffected by report generation.

## P5. Implement the first Q.ANT research experiment

**Goal:** obtain a scientifically defensible result for one numerical operation and its effect on the entire flow5 simulation.

First establish the exact NPU generation, installed SDK/API, supported operations and datatypes, batching limits, alignment/layout requirements, device timing availability and hardware access. Do not assume arbitrary scalar functions such as `log`, `sqrt`, division or `atan2` have direct SDK equivalents. Do not assume every generation supports the same primitives.

Recommended first experiment: batched evaluation or approximation of the regular off-plane doublet-potential/analytical integral path. Use the CPU reference for singular or unsupported regimes initially, but report fallback counts and costs. Preserve the distinction between branch classification and approximation suitability.

A smaller preliminary experiment is the outer quadrature accumulation: for fixed receiving panel `i`, write the 3×3 block as `A_ij = W_i P_ij`, where `W_i` is 3×Q and `P_ij` is Q×3. Concatenating potential matrices across emitting panels makes the weights reusable. Benchmark this to establish whether packing/transfer costs outweigh the small arithmetic workload.

Tasks:

- [ ] Add an optional SDK adapter implementing the P3 batch interface, gated by build configuration. Keep CPU builds SDK-free.
- [ ] Compare original FP64 CPU, optimized CPU, approximate CPU, reduced-precision CPU, SDK simulation and physical NPU where available. Do not conflate algorithmic approximation, reduced precision and analog hardware error.
- [ ] Analyze real input ranges and sensitive cases before choosing approximation functions. Establish explicit error thresholds and fallback policies; sweep batch sizes and precision/scaling policies.
- [ ] Measure preparation, packing/conversion, allocation/setup, upload, submission, device execution (when exposed), synchronization, download and postprocessing. Report end-to-end elapsed time directly; asynchronous stages may overlap. Distinguish cold versus warm/device-resident runs.
- [ ] Validate the reference-system residual and the effects on matrix entries, strengths, velocities, pressure and aerodynamic outputs. Compare at matched accuracy and mesh resolution; include CPU/GPU baselines as appropriate and available.
- [ ] Run the complete sphere simulation, then a lifting or more demanding geometry. Report failures and fallback rates, not only successful samples.

Acceptance criteria:

- One actual alternative implementation is selectable, documented and reproducibly benchmarked.
- Results include speed/accuracy tradeoffs and complete offloading overhead, not only device throughput.
- Physical hardware results are clearly distinguished from simulator/CPU results. If hardware is unavailable, deliver a validated CPU or SDK-simulation experiment and document the limitation.

## P6. Defer until justified by results

- Hybrid/mixed-precision LU, blocked matrix updates, iterative refinement and GPU comparison. Dense LU has cubic complexity and may dominate larger cases, but optical matrix multiplication alone is not a complete LU solver. Pivoting, triangular solves, conditioning and residual correction matter.
- Matrix-free, low-rank, hierarchical or fast-multipole reformulations. These may offer greater asymptotic benefit than accelerating the current dense solver, but represent separate numerical research projects.
- Full removal of flow5 global state and support for concurrent solver instances in one process.
- A custom interactive web application, database, general plugin registry, automatic symbolic derivation of formulas or comprehensive instrumentation of every flow5 analysis mode.

## Current baseline and research motivation

The existing documentation reports a historical 5120-panel TriLinear CPU case:

| Stage | Elapsed time |
|---|---:|
| LU factorization | 35.013 s |
| Influence matrix assembly | 16.529 s |
| Remaining process execution | 7.172 s |
| Total | 58.714 s |

These are previously documented single-run observations, not verified new results. Reproduce before using them to make speedup claims. The current 80-panel overhead pilot also does not establish an overhead bound for larger runs.

For dense TriLinear assembly, matrix storage is `72 N²` bytes in FP64, assembly is `O(N²)`, and LU is `O(N³)`. At 5120 panels the matrix alone is 1800 MiB; this is not peak process memory. Measure real memory and runtime before choosing optimization targets. Accelerating a small fraction of a workload cannot yield an arbitrary end-to-end speedup (Amdahl's law).

## Desired CLI (incremental target, not a mandatory redesign)

```bash
# Preserve current basic usage
uv run bench run sphere --panels 320 --method linear
uv run bench sweep sphere --panels 80 --panels 320 --repeat 3
uv run bench inspect RUN_ID --details

# Add only as corresponding phases are implemented
uv run bench run wing --panels 320
uv run bench kernel doublet-potential --samples 100000
uv run bench run sphere --potential-backend cpu-batched
uv run bench compare RUN_A RUN_B
uv run bench trace RUN_ID
uv run bench report RUN_ID
uv run bench run sphere --potential-backend qant
```

Use a common typed experiment configuration with independently selectable geometry, numerical method, implementation, precision, threads, profiling and capture settings. Avoid a single global backend switch that prevents hybrid configurations. Exact CLI spelling may be adapted to fit the existing Typer conventions.

## Codex execution instructions

1. Inspect the current checkout and reconcile this roadmap with existing code. Treat every claim and design suggestion as provisional until checked. Identify already implemented items, current test failures, dependency constraints and overlooked capabilities. Read adjacent source, upstream documentation and established library/tool documentation where relevant; reuse existing mechanisms (such as flow5's Doxygen mathematics) instead of duplicating them.
2. Start with the earliest incomplete phase, normally P0. Implement and verify one coherent phase at a time; do not attempt all phases in one massive diff. Actively run builds, tests, small experiments and negative cases to challenge assumptions. Fix relevant omissions or flawed proposals discovered during the phase, even if not listed, and update the roadmap with the evidence and rationale. If a phase depends on unavailable hardware, continue with reference CPU work where appropriate and document the blocker.
3. For each phase, provide a short summary of files changed, design decisions, tests run and their actual results, observed numerical differences, and remaining limitations. Update relevant documentation and preserve historical artifact readability.
4. Do not fabricate benchmark results, replace unavailable measurements with estimates without labeling them, or introduce unrelated cleanup. Avoid committing generated binaries, large captures and machine-specific run outputs.
5. Prioritize a small, validated and replaceable numerical component over a polished frontend. The completion criterion is scientific usefulness, not the number of abstractions or features implemented.

## References and existing documentation

- [Reviewed branch snapshot](https://github.com/FreGeh/flow5/tree/7dce38ec82d3233bc2d1876ba4d19064e77a5e7d)
- `research/README.md`, `research/docs/workflow.md`, `research/docs/measurements.md`
- [Perfetto](https://perfetto.dev/), [Google Benchmark](https://github.com/google/benchmark), [Caliper](https://software.llnl.gov/Caliper/)
- [Doxygen mathematical formulas](https://www.doxygen.nl/manual/formulas.html), [configuration reference](https://www.doxygen.nl/manual/config.html)
- [Q.ANT Native Computing Toolkit](https://github.com/Q-ANT-GmbH/qant_native_computing_toolkit) (verify the installed version and hardware capabilities)
- Bock, *Towards a 3D Galerkin-Type High-Order Panel Method: A 2D Prototype*, 2021, [DOI](https://doi.org/10.1007/978-3-030-79561-0_55).
- Hartmann et al., *Treatment of Singular Integrals for Boundary Element Methods in Hydro- and Aerodynamics: A Short Review*, OMAE 2025.
- Dölz et al., *Bembel: The fast isogeometric boundary element C++ library for Laplace, Helmholtz, and electric wave equation*, 2020, [DOI](https://doi.org/10.1016/j.softx.2020.100476).
