# Verification measurements

The sphere adapter was built against two local library trees. The baseline has no profiling symbols. The profile tree supports off, timing, statistics, and trace. Both use the same committed solver source and local OpenBLAS toolchain.

## Numerical equivalence

At 80 TriLinear panels the exported comparison CSVs were byte-identical across the compiled-out baseline and all four runtime modes. This establishes equivalence at the native export precision. At 320 TriLinear panels with two flow5 threads, the parsed baseline and statistics outputs matched within absolute and relative tolerances of 1e-12 applied to the exported numbers. The 320-panel statistics run contained two distinct matrix worker lanes. Its counts summed to 102,400 ordered interactions. Scope identifiers, parent links, and interval containment were validated. The matrix captured at 80 panels had shape 240 × 240, with no nonfinite entries. Its independently recalculated mean matched the summary.

## Overhead pilot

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
