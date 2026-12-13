# Executed workflow for the inviscid sphere

The native adapter loads the saved flow5 project, selects a named plane, prepares its thick-surface mesh, and calls `PlaneTask::run` for one Type 1 operating point. The path below is specific to the tested TriLinear sphere. Uniform panels share the orchestration and use a different matrix and velocity implementation. [Sphere adapter](../native/sphere.cpp) · [Task implementation](../../flow5-lib/analysis3d/planetask.cpp) · [Uniform implementation](../../flow5-lib/analysis3d/p3unianalysis.cpp)

```mermaid
flowchart TD
    G[Load project and prepare geometry] --> I[Initialize task and connect mesh]
    I --> R[Build unit RHS vectors]
    R --> A[Assemble influence matrix in row blocks]
    A --> W[Apply wake contribution]
    W --> L[Factorize in place with GETRF]
    L --> B[Solve six elementary RHS with GETRS]
    B --> V[Reconstruct unit velocity fields]
    V --> O[For each active operating point]
    O --> P[Combine source and doublet strengths and reconstruct velocity]
    P --> C[Calculate Cp and aerodynamic results]
    C --> O
```

## Mathematical problem and source path

The inviscid model solves an exterior potential-flow boundary-value problem. The disturbance potential satisfies Laplace's equation away from singularity surfaces. The boundary treatment uses sources and doublets to represent the flow around the impermeable body. The thick-surface Dirichlet route tested here uses the internal-face doublet potential and prescribed source strengths. The implementation uses its own signs and kernel normalization. In schematic form it assembles a dense linear system `A μ = b(σ)` for the unknown doublet coefficients. A triangular linear panel supplies three basis functions. With `N` panels in these sphere runs, the system order `m = 3N`. The code fills row-major `A`; Fortran LAPACK interprets the storage in column-major order, and GETRS uses `trans='T'`. [Assembly and RHS](../../flow5-lib/analysis3d/p3linanalysis.cpp#L62) · [LAPACK calls](../../flow5-lib/analysis3d/panelanalysis.cpp#L214)

| Frequency | Source location | Inputs, outputs and computational purpose |
|---|---|---|
| Before task | `main`, native `sphere.cpp` | Saved project, named plane and polar settings → `PlaneXfl` and prepared triangle geometry. The structured native-driver scope records project load and plane preparation separately from the solver task. It also records pressure and STL export after the task. |
| Once | `PlaneTask::initializeTask` | Restores the mesh, configures the triangular implementation, connects panels and allocates analysis arrays. TriLinear uses three basis entries per panel. The native log reports panels, order and matrix allocation. |
| Once | `PlaneTask::T123458Loop` → `makeWakePanels` → `setLinearSolution` | Sets up the wake reference and snapshots panels. The sphere reaches the wake contribution call, with no trailing-edge wake panels expected for this asset. The native log measures execution of the call. |
| Once | `P3LinAnalysis::makeUnitRHSBlock` | Forms six double vectors of length `m` for unit translation and rotation. Thick Dirichlet rows accumulate `-σ_k SP_{ik}`, where `SP` is the source-potential scalar product with three test bases. The nested panel loops give quadratic work on this path. |
| Once | `P3Analysis::makeInfluenceMatrix` → `P3LinAnalysis::makeMatrixBlock` | Evaluates every ordered panel pair, writes a 3×3 block to `m_aijd` (double) or `m_aijf` (float). Dense output storage and the number of pair evaluations are quadratic. Blocks operate on disjoint rows. RHS, influence matrix, and wake workers each have a child scope. The parent records elapsed time through the worker joins. |
| Once | `PanelAnalysis::LUfactorize` | `dgetrf` for the configured double-precision sphere. Factors the modified influence matrix in place and writes pivot indices. Leading dense LU cost is approximately `2m³/3` FLOPs, a theoretical estimate. |
| Once | `PanelAnalysis::backSubUnitRHS` and TriLinear override | Six `dgetrs` calls with one RHS each in the observed scope, using the existing factors and pivots. Each solve is quadratic in `m`. The TriLinear override retains vertex-form elementary fields. |
| Once | `P3LinAnalysis::makeLocalVelocities`, `makeNodeDoubletSurfaceVelocity` | Uses elementary solutions and node connectivity to reconstruct the three unit surface-velocity fields. Output uses `Vector3d` fields. The original sphere log prints completion without a duration for this stage. |
| Per active point | `makeSourceStrengths`, `P3LinAnalysis::makeUnitDoubletStrengths` | Forms source strengths and combines elementary doublet solutions. For zero sideslip the combination uses `cos(alpha) μx + sin(alpha) μz`. Doublets have three values per panel. |
| Per active point | `computeInducedForces`, `computeInducedDrag`, `combineLocalVelocities` | Uses the point's freestream direction and strengths, evaluates the far-field contributions where applicable, and combines unit surface velocities. |
| Per active point | `P3LinAnalysis::computeOnBodyCp` | Projects velocity onto the local tangent plane using vertex normals. For the thick surface, `Cp = 1 - |V_t|² / V∞²`. It produces three Cp entries per panel. The text exporter reports the average of those entries. |
| Per active point | `scaleResultsToSpeed`, `PlaneTask::computePlane`, `storePOpp` | Applies the operating-point speed, builds and stores `PlaneOpp`, and computes aerodynamic output. Stability derivatives are disabled in the benchmark. |

Start with [`initializeTask`](../../flow5-lib/analysis3d/planetask.cpp#L140), [`T123458Loop`](../../flow5-lib/analysis3d/planetask.cpp#L2163), and [`setLinearSolution`](../../flow5-lib/analysis3d/planetask.cpp#L3213). Follow [`makeUnitRHSBlock`](../../flow5-lib/analysis3d/p3linanalysis.cpp#L824), [`makeInfluenceMatrix`](../../flow5-lib/analysis3d/p3analysis.cpp#L1271), [`makeMatrixBlock`](../../flow5-lib/analysis3d/p3linanalysis.cpp#L62), [velocity reconstruction](../../flow5-lib/analysis3d/p3linanalysis.cpp#L612), and [the operating-point exporter](../../flow5-lib/objects3d/analysis3d/planeopp.cpp#L1335).

## TriLinear assembly pilot

For each receiving panel and emitting panel, the assembly selects the potential or normal-velocity path according to the boundary condition. The tested sphere selects the potential path. At each outer Gaussian quadrature point `q`, the potential path evaluates three emitting basis potentials `φ_l(q)`. It accumulates the nine entries `w(q) φ_l(q) B_k(q)` and scales the sums by the receiving panel area. That accumulation comprises **18 multiplications and 9 additions per quadrature point** in the source expression, plus 9 final area multiplications per panel pair. These are algorithm-level arithmetic counts for the accumulation alone. Coordinate transforms, basis evaluation, nested integration, and compiler contraction are outside that count. [Scalar product](../../flow5-lib/panels/panels/panel3.cpp#L2393)

The optional CPU-batched strategy receives an initialized receiver and an ordered span of emitting triangles. It returns one FP64 row-major 3 × 3 block per emitter. Block entry `3*k+l` is written to matrix row `3*i+k` and column `3*j+l` for receiver `i` and emitter `j`. The self index selects the internal-face jump. The CPU batch reuses the receiver transform and `w_q B_k(x_q)` across emitters, then applies the receiving area. Flow5's potential evaluator supplies the existing branch behavior. Batched assembly checks all nine outputs per pair for finiteness and rejects unsupported surface, precision, and reflection settings. LAPACK still receives the resulting matrix and six elementary RHS vectors through the existing calls.


`Panel3::doubletBasisPotential` maps the field point into local coordinates and routes it to the self term, coplanar zero, existing far-field approximation, or the Nintcheu-Fata / alternate analytical integral branch. The self term uses the internal-face jump `2π B_l(q)`. The far-field branch already in flow5 uses a multiple of `-z/r³`. The observed off-plane Nintcheu-Fata route evaluates geometric dot products, square roots, division, logarithms and inverse trigonometric functions. The code includes safeguards for edge and near-coplanar evaluations. The pilot counts branch invocations rather than labeling all nonself pairs as near-singular or claiming a transcendental count. [Potential branches](../../flow5-lib/panels/panels/panel3.cpp#L2015) · [Nintcheu-Fata integral](../../flow5-lib/panels/panels/panel3.cpp#L962) · [Stable logarithm](../../flow5-lib/panels/panels/panel3.cpp#L564)

Observed with the project settings:

| Panels | Potential panel pairs | Self basis invocations | Off-plane Nintcheu-Fata basis invocations | Matrix shape |
|---:|---:|---:|---:|---|
| 80 | 6,400 | 560 | 44,240 | 240 × 240 |
| 320 | 102,400 | 2,240 | 714,560 | 960 × 960 |

Both runs counted seven basis invocations per potential pair. The 320-panel result used two assembly worker lanes. No far-field, coplanar, alternate-integral, reflected or velocity interactions were counted for these samples. Parallel blocks and independent pair integrals are candidate units for later batching studies. Any batching proposal must preserve branch semantics and demonstrate a numerical error budget.

For an error-propagation study, the first-order relation is `δμ ≈ A⁻¹(δb - δA μ)`. The velocity reconstruction and tangential projection then feed the quadratic Cp map. The exported data allow inspection of coefficients at boundaries between the stages. Conditioning, solve residuals and controlled perturbations remain separate experiments.

The uninstrumented 5,120-panel reference recorded 16.529 s for influence assembly, 35.013 s for LU, and 58.714 s end to end. These are prior standalone measurements of one case. See [measurements.md](measurements.md) for the migrated setup. A GDB breakpoint confirmed the worker call chain from `P3LinAnalysis::makeMatrixBlock` through `Panel3::scalarProductDoubletPotential` to `Panel3::doubletBasisPotential`. Linux perf events remain unavailable on this host. The source walk, native logs, and instrumented scopes establish the remaining workflow.
