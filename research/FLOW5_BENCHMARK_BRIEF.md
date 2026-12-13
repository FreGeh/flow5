# flow5 Sphere Benchmark — Technical Brief

This brief describes what the tool can do today, how to demonstrate it, and what the current results support. It can be shared with a supervisor or given to ChatGPT for analysis.

## 1. Purpose

The tool automates reproducible benchmarks of **flow5, a C++ aerodynamic boundary-element solver**. It runs the existing solver, captures its native results and performance logs, and checks its surface-pressure predictions against the analytical potential-flow solution for a sphere.

The sphere provides a known reference for assessing numerical accuracy. Its predefined meshes let us measure how computational cost grows as the problem gets larger. This establishes a baseline for future photonic acceleration research. All reported measurements come from the existing CPU solver.

## 2. What the tool supports

| Capability | Current support |
|---|---|
| Geometry | Saved 80, 320, 1,280 and 5,120-panel meshes, plus generated Gmsh and icosahedral spheres |
| Panel formulations | Triangular linear and triangular uniform |
| Operating conditions | Configurable freestream speed in m/s and angle of attack in degrees. Fixed-speed, inviscid, thick-surface analysis with zero sideslip |
| Execution controls | Configurable assembly worker count and independent OpenBLAS LU limit. The solver records both effective values |
| Experiment design | Single cases, sequential Cartesian sweeps, and repeated measurements |
| Numerical outputs | Pressure coefficient \(C_p\), panel coordinates, normals, areas, and an STL mesh |
| Performance outputs | Process, solver and export elapsed time, optional stage profiling, element count, matrix dimension and influence-matrix memory |
| Analysis | Pressure comparison, spatial error, mesh convergence, runtime breakdown, and runtime and memory scaling |

Configuration lives in [bench.toml](bench.toml). The primary analysis interface is the [sphere notebook](notebooks/sphere.ipynb).

## 3. Commands and the question each answers

Run these commands from the research worktree’s `research/` directory. First build the two solver modes and install the locked Python environment. [Setup instructions](README.md)

```bash
bash native/build-solver.sh profile
bash native/build-solver.sh baseline
uv sync --locked --group analysis
```

### A. What does flow5 give us for one operating point?

```bash
uv run bench run sphere \
  --panels 320 --method linear --speed 20 --alpha 0 --threads 1 --instrument timing
```

The command prints the run directory. Open `raw/profile.jsonl` or run `bench inspect RUN_ID --details` to inspect measured stages and `results/sphere.csv` to trace each pressure prediction to its analytical reference and error. This is the best first live demonstration.

### B. How do mesh resolution and panel formulation affect accuracy?

```bash
uv run bench sweep sphere \
  --panels 80 --panels 320 \
  --method linear --method uniform \
  --speed 20 --alpha 0 --threads 1 --repeat 3
```

This runs **12 simulations** across four configurations. Area-weighted RMS measures typical surface error, while maximum absolute error captures the worst reported panel. The repeats also provide a first look at timing variability.

### C. How do accuracy, runtime, and memory scale across the full mesh family?

```bash
uv run bench sweep sphere \
  --panels 80 --panels 320 --panels 1280 --panels 5120 \
  --method linear --speed 20 --alpha 0 --threads 1
```

This is the main refinement experiment. The historical 5,120-panel case took about one minute on the measured host and reported 1,800 MiB of influence-matrix memory. The notebook can show that saved result immediately during a presentation.

### D. Does a change in flow direction preserve the expected sphere behavior?

```bash
uv run bench sweep sphere \
  --panels 320 --method uniform \
  --speed 20 --alpha 0 --alpha 5 --threads 1
```

A sphere is rotationally symmetric. Changing angle of attack rotates the reference pressure distribution relative to the mesh. This checks how the discrete solution behaves under that rotation.

### E. Which thread settings affect end-to-end performance?

```bash
uv run bench sweep sphere \
  --panels 1280 --method linear --speed 20 --alpha 0 \
  --threads 1 --threads 2 --threads 4 --blas-threads 1 --repeat 3
```

This sweep varies the flow5 worker count at a fixed OpenBLAS LU limit. To vary LU separately, repeat the same case with different `--blas-threads` values and compare the effective limits in the manifests.

### F. How do I review or present the outputs?

```bash
uv run --group analysis jupyter lab notebooks/sphere.ipynb

uv run bench plot convergence --output convergence.png
uv run bench plot scaling --output scaling.png
uv run bench plot runtime --output runtime.png
```

Use the **notebook** for exploration. It lists completed runs and shows the pressure overlay, PyVista spatial error, convergence, stage timings, and scaling. It defaults to the finest available zero-angle linear case for detailed views. Set `run_id` in the notebook to inspect a different case.

Use the **CLI plots** for standalone figures. `plot runtime` uses the latest completed run by default. To reproduce the saved 5,120-panel stage breakdown:

```bash
uv run bench plot runtime \
  --run-id 20261210T154932Z-f535f20b12cd \
  --output runtime-5120.png
```

The run-specific command requires the saved run directory. A fresh sweep produces new run IDs.

## 4. How the tool works

1. **Native solver integration.** A small C++ adapter loads the existing `sphere.fl5` project and calls flow5’s public analysis and export APIs. This preserves the STL fuselage geometry from the project. Python handles configuration, subprocess execution, sweeps, parsing, and analysis. The solver’s numerical source remains untouched.
2. **Pressure validation.** The sphere reference is \(C_p=1-\tfrac94\sin^2\theta\), where \(\theta\) is the angle between the radial direction and the freestream axis. Flow5’s triangular pressure export reports one value per panel. For linear panels, the reference averages analytical \(C_p\) at the three matched vertices. For uniform panels, it evaluates the reference at the panel centroid. The comparison uses the exported STL and verifies the pressure-to-triangle correspondence.
3. **Error analysis.** The tool computes numerical minus analytical \(C_p\) per panel. It uses NumPy and pandas for area-weighted RMS and maximum absolute error, Matplotlib for 2D figures, and PyVista for signed error on the actual mesh.
4. **Performance measurement.** The tool parses flow5’s reported stage durations, including influence matrix assembly, LU factorization, and back substitution when reported. Python measures full process elapsed time, while the adapter measures solver and export elapsed time independently. Native logging is selectable independently of profiling. A reported `0.000 s` and an unreported duration remain distinguishable. Memory is the solver-reported influence-matrix allocation in MiB. Peak process memory would require a separate measurement.
5. **Reproducibility.** Each run has its own `manifest.json`, `inputs/`, `raw/`, and `results/`. The manifest records the requested settings, command, input and binary hashes, relevant thread environment, host information, and run status. The raw log and exports remain available for independent checking. Failed runs retain their diagnostics.

## 5. Historical saved runs

The table and observations below predate P0. The repeated P0 measurements and their operating conditions are documented separately. [Verification measurements](docs/measurements.md)

For the **zero-angle linear series at 20 m/s**:

| Surface panels | Matrix dimension | Area-weighted RMS \(C_p\) error | Maximum absolute \(C_p\) error | Matrix memory |
|---:|---:|---:|---:|---:|
| 80 | 240 | 0.06638 | 0.08897 | 0.44 MiB |
| 320 | 960 | 0.01678 | 0.03069 | 7.03 MiB |
| 1,280 | 3,840 | 0.00607 | 0.01612 | 112.50 MiB |
| 5,120 | 15,360 | 0.00217 | 0.00815 | 1,800.00 MiB |

- **Accuracy improved with refinement.** Area-weighted RMS error fell by about **31×** between 80 and 5,120 panels. [Convergence figure](runs/figures/convergence.png)
- **The formulation comparison depends on the metric.** At 320 panels and zero angle, uniform had slightly lower RMS error than linear, approximately **0.01536 vs. 0.01678**. Linear had lower maximum error, approximately **0.03069 vs. 0.05026**. The saved uniform series covers two mesh sizes.
- **The largest run identifies the first performance targets.** It took **58.7 s** end to end. Flow5 reported **35.0 s in LU factorization** and **16.5 s in influence matrix assembly**. Together, those stages accounted for about **88%** of wall time in that run. The two largest linear configurations each have one saved observation, so performance variability at those sizes remains unmeasured. [Runtime breakdown](runs/figures/runtime.png) · [Scaling figure](runs/figures/scaling.png)

The shared driver also runs a thin rectangular wing with independent lift, induced-drag and mesh-refinement checks. [Wing benchmark](README.md#rectangular-wing) The figures and logs provide a CPU baseline for assessing which numerical stage to investigate and what accuracy a future acceleration experiment would need to preserve.

## 6. Prompt to give ChatGPT with this brief

> Analyze this flow5 benchmarking workflow and the reported sphere results as a research baseline for photonic acceleration. Separate observations supported by the saved runs from hypotheses that require additional measurements. Explain what the RMS and maximum errors imply about the panel formulations, assess what can be inferred from the runtime breakdown and matrix-memory scaling, and propose the smallest next set of experiments that would make an acceleration study credible. Identify which raw files you would inspect to verify each claim. Treat the finest-mesh timing as a single observation and distinguish influence-matrix memory from peak process memory.
