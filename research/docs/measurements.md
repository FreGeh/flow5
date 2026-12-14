# Verification measurements

## P0 baseline

The research worktree was built at base revision `b3300d8cca53840308b2390f3e4d10ef2b0e8e3d` with the P0 changes. The runs used GCC 15.2.0, Qt 6.10.2, pthread OpenBLAS 0.3.32, and an AMD Ryzen 7 7840HS. Each fixture was measured at 20 m/s and zero alpha and beta with one assembly worker, an OpenBLAS LU limit of one, and quiet solver logging in every mode. Effective settings were FP64, Dirichlet, inviscid thick surfaces, vorton wake disabled, Panel3 quadrature order 5, Nintcheu–Fata enabled, and a far-field threshold of 10 panel lengths where the kernel enables that approximation.

Each repeat used a fresh process. Four modes ran sequentially in rotated order, with five repetitions per size. CPU frequency and operating-system caches were left at their normal settings. The measurements do not distinguish cold caches from warm caches. The 5,120-panel case was left out of the repeated sweep to keep the runtime and memory requirements bounded.

- **Solver** measures elapsed time around `PlaneTask::run()` using a native monotonic clock. It includes any enabled logging, instrumentation and worker waits.
- **Process** measures startup through child termination from Python and includes setup, solver execution and export. The first P0 pilot exposed roughly 50 ms steps from POSIX subprocess timeout polling. The runner now waits for child exit without polling, with a separate timeout watchdog. The results below come from the repeated sweep with that change. [Python subprocess wait documentation](https://docs.python.org/3.13/library/subprocess.html#subprocess.Popen.wait)
- **Export** measures pressure serialization and write and the STL writer separately, with native monotonic clocks. Process time also includes driver setup and teardown. Binary and library checks, Python result parsing, and analytical comparisons occur outside the process timer.

| Panels | Mode | Solver median [min–max], s | Process median [min–max], s | Median pressure / STL export, ms |
|---:|---|---:|---:|---:|
| 80 | compiled-out | 0.0220 [0.0215–0.0223] | 0.4626 [0.4523–0.4699] | 0.273 / 0.064 |
| 80 | profile-off | 0.0231 [0.0225–0.0233] | 0.4567 [0.4505–0.4847] | 0.286 / 0.061 |
| 80 | timing | 0.0226 [0.0214–0.0243] | 0.4585 [0.4530–0.4662] | 0.252 / 0.056 |
| 80 | statistics | 0.0237 [0.0218–0.0246] | 0.4581 [0.4516–0.4669] | 0.264 / 0.061 |
| 320 | compiled-out | 0.3194 [0.3161–0.3306] | 0.7600 [0.7517–0.7638] | 0.587 / 0.116 |
| 320 | profile-off | 0.3195 [0.3159–0.3271] | 0.7631 [0.7493–0.7699] | 0.552 / 0.113 |
| 320 | timing | 0.3203 [0.3108–0.3226] | 0.7505 [0.7419–0.7659] | 0.546 / 0.115 |
| 320 | statistics | 0.3256 [0.3228–0.3275] | 0.7585 [0.7577–0.7682] | 0.540 / 0.113 |
| 1,280 | compiled-out | 4.0364 [3.9837–4.0593] | 4.4993 [4.4307–4.5392] | 1.776 / 0.317 |
| 1,280 | profile-off | 4.0524 [4.0281–4.0617] | 4.5125 [4.4855–4.5182] | 1.655 / 0.299 |
| 1,280 | timing | 4.0390 [4.0250–4.1331] | 4.4866 [4.4823–4.5879] | 1.659 / 0.302 |
| 1,280 | statistics | 4.0953 [4.0758–4.1029] | 4.5491 [4.5300–4.5744] | 1.654 / 0.300 |

At 1,280 panels, timing and statistics changed the median solver elapsed time by -0.3% and +1.1% relative to runtime-off in the same profiling build. The runtime-off median was 0.4% higher than the compiled-out median. These are observations on this host and workload. The differences include run-to-run and build effects.

Individual solver observations in run order, in seconds:

| Panels | Mode | Repeat 1 | Repeat 2 | Repeat 3 | Repeat 4 | Repeat 5 |
|---:|---|---:|---:|---:|---:|---:|
| 80 | compiled-out | 0.0221 | 0.0220 | 0.0215 | 0.0223 | 0.0220 |
| 80 | profile-off | 0.0226 | 0.0233 | 0.0225 | 0.0231 | 0.0233 |
| 80 | timing | 0.0227 | 0.0243 | 0.0216 | 0.0214 | 0.0226 |
| 80 | statistics | 0.0218 | 0.0246 | 0.0237 | 0.0232 | 0.0241 |
| 320 | compiled-out | 0.3194 | 0.3306 | 0.3168 | 0.3161 | 0.3198 |
| 320 | profile-off | 0.3159 | 0.3271 | 0.3187 | 0.3269 | 0.3195 |
| 320 | timing | 0.3200 | 0.3203 | 0.3222 | 0.3108 | 0.3226 |
| 320 | statistics | 0.3275 | 0.3228 | 0.3256 | 0.3241 | 0.3269 |
| 1,280 | compiled-out | 3.9837 | 4.0593 | 4.0280 | 4.0373 | 4.0364 |
| 1,280 | profile-off | 4.0485 | 4.0281 | 4.0617 | 4.0534 | 4.0524 |
| 1,280 | timing | 4.0559 | 4.0265 | 4.0250 | 4.1331 | 4.0390 |
| 1,280 | statistics | 4.0758 | 4.0953 | 4.1029 | 4.0925 | 4.0965 |

The 60-row [local observation CSV](../runs/p0-mode-overhead-verified.csv) records the individual process, solver and export times, pressure errors, and run directories. Each manifest includes the source snapshot hash, effective numerical settings, compiler commands and linked-library identities. Reproduce the sweep from `research/`:

```bash
bash native/build-solver.sh baseline
bash native/build-solver.sh profile
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run python benchmarks/measure_modes.py \
  --repeat 5 --output runs/p0-mode-overhead-verified.csv
FLOW5_PROFILE_TEST=1 FLOW5_INTEGRATION=1 uv run pytest
```

### Pressure verification

Within each size, all 20 runs had the same solver mesh hash and byte-identical analytical comparison CSVs. The pressure equivalence is at native export precision. Separate before-and-after checks matched mesh and pressure comparison files for both 320-panel fixtures, a translated Gmsh TriLinear sphere (214 actual panels), and a 320-panel generated icosahedral TriUniform sphere.

| Panels | Area-weighted RMS Cp error | Maximum absolute Cp error |
|---:|---:|---:|
| 80 | 0.066384 | 0.088967 |
| 320 | 0.016782 | 0.030688 |
| 1,280 | 0.006071 | 0.016120 |

## P1 shared driver and wing

The shared driver matched the P0 mesh hash and pressure comparison CSV byte for byte for both 320-panel fixtures, the 214-panel translated Gmsh TriLinear sphere, and the 320-panel generated icosahedral TriUniform sphere. These checks cover native export precision.

In a post-extraction spot check, the median solver time over three quiet, one-thread compiled-out sphere runs was 0.3204 s at 320 panels and 3.9954 s at 1,280 panels. The corresponding P0 medians over five runs were 0.3194 s and 4.0364 s. Process medians were 0.7717 s and 4.4662 s in P1, compared with 0.7600 s and 4.4993 s in P0. These measurements came from separate sessions on the same host.

The following wing runs used the compiled-out build, one assembly worker, one BLAS thread, and 20 m/s. All cases used the same thin planform and inviscid wake model used by the wing CLI.

| Method | Triangles | CL at 0° | CL at −5° | CL at +5° | CDi at +5° |
|---|---:|---:|---:|---:|---:|
| TriLinear | 128 | −0.00002088 | −0.381497 | 0.381455 | 0.00715843 |
| TriLinear | 288 | −0.00001196 | −0.375468 | 0.375444 | 0.00715028 |
| TriLinear | 512 | −0.00001040 | −0.372897 | 0.372876 | 0.00716761 |
| TriUniform | 128 | −0.00002975 | −0.396066 | 0.396007 | 0.00810830 |
| TriUniform | 288 | −0.00001513 | −0.388679 | 0.388649 | 0.00797152 |
| TriUniform | 512 | −0.00001268 | −0.384602 | 0.384576 | 0.00788132 |

At each resolution and for both methods, the magnitude of zero-angle lift and the sum of the ±5° lift coefficients were below 0.0001. Induced drag at ±5° agreed within 0.1% and remained positive. The 288-to-512-panel lift change at +5° was smaller than the 128-to-288-panel change for both methods. This checks symmetry and refinement consistency for the selected wing. An independent coefficient reference and an asymptotic convergence rate remain unestablished.

## P2 kernel replay

The 80-panel TriLinear fixture supplied a 240 × 240 FP64 system. Every sampled doublet block matched its row-major matrix entries exactly. Replaying all 400 doublet blocks and 400 source blocks per dataset through the compiled-out production kernels also matched the captured outputs exactly. The standalone contraction matched within a maximum absolute error of 8.33 × 10⁻¹⁷ for 80 panels and 1.04 × 10⁻¹⁷ for 1,280 panels.

| Unit-x system metric | Result |
|---|---:|
| Flow5 normalized infinity-norm backward error | 1.19 × 10⁻¹⁶ |
| Independent NumPy backward error | 2.78 × 10⁻¹⁶ |
| Relative solution difference, 2-norm | 1.30 × 10⁻¹⁵ |
| Matrix condition number, 2-norm | 9.15 |

The 80-panel set contained 560 self quadrature evaluations and 2,240 Nintcheu–Fata doublet evaluations. The 1,280-panel set contained 560 self, 2,030 Nintcheu–Fata and 210 far-field doublet evaluations. The source RHS path calls the N4023 source-potential kernel. Its larger set contained 560 in-plane, 2,030 off-plane and 210 far-field evaluations. Targeted checks separately exercise the coplanar and near-plane doublet behavior, both analytical doublet modes, and the far-field thresholds.

The measurements below are medians of five randomly interleaved repetitions on the P0 host with GCC 15.2, Google Benchmark 1.9.4 and the compiled-out build. CPU time is expressed per interaction, including the benchmark iteration's dispatch and output barrier. The contraction measurement starts after precomputing weights and potentials, so it excludes point transformation and potential evaluation.

| Sphere panels | Kernel | Single pair, ns | Batch of 64, ns/pair | Batch CV |
|---:|---|---:|---:|---:|
| 80 | doublet potential | 1746.4 | 1760.9 | 1.31% |
| 80 | source potential | 599.7 | 597.9 | 1.21% |
| 80 | outer quadrature | 22.5 | 22.6 | 0.51% |
| 1,280 | doublet potential | 1601.7 | 1605.4 | 0.72% |
| 1,280 | source potential | 547.1 | 547.3 | 0.76% |
| 1,280 | outer quadrature | 22.7 | 22.4 | 1.16% |

These timings describe the selected interaction sets. In particular, sampling one self pair per receiving row overrepresents self interactions relative to a full dense assembly. The outer contraction is small in these CPU measurements. End-to-end accelerator comparisons will need to include potential evaluation, preparation, batching and data movement.

Use the [standalone benchmark commands](../README.md#standalone-kernel-benchmarks) to reproduce the captures and timing JSON.

## P3 CPU-batched doublet potential

The 80-panel, 5° TriLinear diagnostic compared both backends using the same mesh and elementary RHS. The batched matrix relative Frobenius difference was `1.022e-16`. Applying the batched solution to the **reference** matrix and RHS gave a normalized infinity-norm backward error of `1.190e-16`. The maximum absolute nodal pressure difference was `8.882e-16`.

The standalone test compared all nine entries of each batched block to the reference CPU implementation on 400 captured pairs from the 80-panel sphere. Both isolated row timings used the same five emitters per row, with five randomly interleaved repetitions.

| Isolated row strategy | Median CPU time per pair, ns |
|---|---:|
| reference | 1736.4 |
| batched | 1638.7 |

Full-solver timings used the compiled-out build, 20 m/s at 5°, one flow5 worker and one OpenBLAS thread, and quiet logging. Four fresh processes per backend ran in alternating order at each size.

| Panels | Backend | Solver median [min–max], s | Process median, s | Largest exported Cp difference |
|---:|---|---:|---:|---:|
| 320 | reference | 0.3129 [0.3101–0.3188] | 0.7630 | 0 |
| 320 | cpu-batched | 0.3022 [0.3019–0.3044] | 0.7568 | 0 |
| 1,280 | reference | 3.9988 [3.9680–4.0326] | 4.4778 | 0 |
| 1,280 | cpu-batched | 3.7601 [3.7294–3.8053] | 4.2349 | 0 |

The observations are for the CPU implementations on the P0 host. The full-solver result includes the source RHS, factorization and postprocessing costs. The [local timing observations](../runs/p3-backend-observations.csv) retain individual timings and run IDs.

## P4 report verification

Generated offline reports for the reference and batched 80-panel sphere, the 128-panel lifting wing, a compiled-out baseline, and a saved pre-P4 run. Tested both desktop and narrow viewport layouts in Chromium with network access disabled. The Doxygen XML check recovered the upstream Carley integral formulas and the TriLinear block equation from C++ comments. Changing a source formula in the test changed the rendered report, and a tampered snapshot produced an explicit source warning.

Perfetto Trace Processor v59.1 imported the reference sphere trace with 51 slices, seven tracks and six worker flow links. The independent timeline tracks come from the profiler's logical lane IDs. Hardware event collection was unavailable under the host's Linux perf permissions.

### Timing spot check

The reference 320-panel sphere ran at 20 m/s and 0° with one assembly worker, one OpenBLAS thread and quiet logging. Five repetitions per mode ran in rotated order. All pressure comparison CSVs matched. Times below are solver elapsed time in seconds.

| Mode | P4 median [min–max], s | Historical P0 median, s |
|---|---:|---:|
| Compiled out | 0.3178 [0.3156–0.3181] | 0.3194 |
| Profile build, off | 0.3203 [0.3117–0.3225] | 0.3195 |
| Timing | 0.3191 [0.3122–0.3234] | 0.3203 |
| Statistics | 0.3279 [0.3224–0.3323] | 0.3256 |

In the P4 session the timing median lay within the profile-off run range. Statistics were about 2.4% higher by median than profile-off in that session. The P0 observations came from a separate session and an earlier source revision, so differences between columns cannot isolate source-location overhead. Report generation runs after the simulation and outside the solver and process timers. The [local timing observations](../runs/p4-mode-overhead.csv) include the individual timings and run IDs.

## Historical measurements

The observations below predate P0. The historical process times used timeout polling and the instrumented runs enabled diagnostic logging.

The sphere adapter was built against two local library trees. The baseline has no profiling symbols. The profile tree supports off, timing, statistics, and trace. Both use the same committed solver source and local OpenBLAS toolchain.

### Numerical equivalence

At 80 TriLinear panels the exported comparison CSVs were byte-identical across the compiled-out baseline and all four runtime modes. This establishes equivalence at the native export precision. At 320 TriLinear panels with two flow5 threads, the parsed baseline and statistics outputs matched within absolute and relative tolerances of 1e-12 applied to the exported numbers. The 320-panel statistics run contained two distinct matrix worker lanes. Its counts summed to 102,400 ordered interactions. Scope identifiers, parent links, and interval containment were validated. The matrix captured at 80 panels had shape 240 × 240, with no nonfinite entries. Its independently recalculated mean matched the summary.

### 80-panel overhead pilot

The workload was the 80-panel linear sphere, one flow5 thread, with five repetitions in rotated mode order. Process wall time (`wall_seconds`) was measured from subprocess start through completion, excluding library identity checks. This includes process startup, project load or geometry generation, plane preparation, solver execution and export. Clean solver wall time (`solver_seconds`) is measured separately with one outer monotonic clock (`std::chrono::steady_clock`) around `PlaneTask::run`, with `task.outputToStdIO(false)` and no stage tracking or export inside that interval when instrumentation is `off` or compiled out.

| Mode | Minimum (s) | Median (s) | Maximum (s) |
|---|---:|---:|---:|
| Compiled out | 0.6161 | 0.6165 | 1.5198 |
| Profile build, off | 0.6158 | 0.6161 | 1.1685 |
| Timing | 0.6159 | 0.6162 | 0.8168 |
| Statistics | 0.6156 | 0.6164 | 0.6661 |
| Trace, matrix | 0.6162 | 0.6164 | 0.6664 |

The medians are within one millisecond under these conditions. Process overhead, scheduler variation and the coarse wall-time observation prevent attribution of those small differences to instrumentation. This pilot does not bound profiling overhead on larger, matrix-dominated cases. Compare timing and statistics at larger sizes with alternating mode order and a quiet host. Examine solver-only timing along with total elapsed time.

```bash
OPENBLAS_NUM_THREADS=1 uv run python benchmarks/measure_modes.py --repeat 5
FLOW5_PROFILE_TEST=1 FLOW5_INTEGRATION=1 uv run pytest
```

The overhead script saves run IDs and individual wall times in an ignored result CSV. The source walk and native log in [workflow.md](workflow.md) describe what the timings cover. GDB confirmed the TriLinear matrix worker call chain in an 80-panel sphere run. Linux perf events were still denied by the host. No hardware counters are reported.

## Thick reference benchmarks

These runs used the reference FP64 Dirichlet formulation, native integration settings, statistics instrumentation, and one OpenBLAS thread. The sphere study used the supplied unit-sphere fixtures. The measured pressure error is the area-weighted RMS difference from the analytical pressure coefficient.

| Sphere triangles | TriLinear Cp RMS | TriUniform Cp RMS |
|---:|---:|---:|
| 80 | 0.066384 | 0.046405 |
| 320 | 0.016782 | 0.015357 |
| 1,280 | 0.006071 | 0.005394 |

The TriLinear wing study used span 6 m, chord 1 m, and the native flat wake with five streamwise quadrilateral panels per wake column. Refinement reduced the change in lift at 5°. Reversing incidence reversed the lift, with a residual asymmetry of about 0.002 in the sum of the two lift coefficients. Zero-incidence lift was about 0.001 over these meshes.

| Wing triangles including tips | CL at −5° | CL at 0° | CL at 5° | CDi at 5° |
|---:|---:|---:|---:|---:|
| 152 | −0.412210 | 0.000964 | 0.414127 | 0.008374 |
| 268 | −0.400389 | 0.001033 | 0.402443 | 0.008098 |
| 596 | −0.393229 | 0.001039 | 0.395293 | 0.008015 |

The 268-triangle reference wing exported 256 skin pressure rows. Matrix statistics recorded 71,824 body potential pairs and attributed separate worker scopes to wake assembly. The batched body-potential backend reproduced the reference lift and drag to floating-point roundoff. A custom 4 m × 0.75 m wing ran with ten streamwise wake panels and produced a bounded body-interaction capture. The wing measurements establish mesh, symmetry, refinement, and backend checks for the inviscid model. The sphere supplies the analytical validation.

## Headless angle series and kernel replay

The 268-triangle thick wing used one LU factorization for the −5°, 0° and +5° cases. The three pressure CSVs matched the corresponding separate-run CSVs byte for byte. The full exports contained 256 skin rows and 12 tip-cap rows at each angle.

| Symmetry check on the 268-triangle mesh | CL at 0° | CL(−5°) + CL(+5°) |
|---|---:|---:|
| Reference settings | 0.00103315 | 0.00205420 |
| Quadrature order 7 | 0.00100110 | 0.00199065 |
| Ten wake panels, length factor 40, growth 1.05 | 0.00103342 | 0.00205477 |

All 268 triangle centroids matched on spanwise reflection within 1 µm. On thickness reflection, 260 matched and eight tip-cap triangles lacked a matching centroid. The wake changes hardly moved the lift residual and increased quadrature reduced it slightly. The cap triangulation is a concrete source of discrete asymmetry. This experiment does not isolate its contribution to lift.

A sixth-order Carley capture from the thick wing replayed 380 doublet and 380 source interactions with zero difference in the direct CPU evaluations. The separately benchmarked outer-product contraction agreed within 8.33 × 10⁻¹⁷ absolute. The batched body blocks agreed within 4.17 × 10⁻¹⁷ absolute. The contraction interface accepts preweighted receiver basis values and emitter potentials in matching quadrature-point order, and returns a receiver-major block. Geometry transforms, analytic potential evaluation and data transfer sit outside that timing boundary.

In six alternating solver runs per backend on the 80-triangle sphere, the reference median was 13.364 ms with quartiles 12.983–13.650 ms. The batched median was 13.495 ms with quartiles 13.321–13.671 ms. These cohorts overlap.

### Kernel dispatch refactor check

The dispatch refactor was checked on the bundled 320-panel sphere with one solver
thread, thick TriLinear panels, FP64, and the same numerical settings. Each
median below uses five runs before and five runs after the refactor on the same
host. Values are solver wall time in milliseconds.

| Build and mode | Doublet kernel | Before | After | Change |
| --- | --- | ---: | ---: | ---: |
| Baseline, instrumentation off | CPU | 316.73 | 321.06 | +1.4% |
| Baseline, instrumentation off | CPU batched | 304.04 | 303.37 | −0.2% |
| Profile, timing | CPU | 332.22 | 320.02 | −3.7% |
| Profile, timing | CPU batched | 308.10 | 312.97 | +1.6% |

All exported sphere pressure values matched exactly between the corresponding
pre-refactor and post-refactor runs. The timings are short local samples with
normal run-to-run variation.
