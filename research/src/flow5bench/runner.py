"""Execute one isolated analysis and persist its provenance and results."""

import fcntl
import json
import math
import os
import platform
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Timer
from time import perf_counter
from typing import Any, BinaryIO
from uuid import uuid4

import numpy as np
import pyvista as pv

from .build_identity import sha256, verify_build
from .config import CaseSpec, Config, Mesh, Numerics, RunSpec
from .native import write_inputs
from .parsing import parse_log, read_panel_cp
from .profile import Capture, Mode, read_profile
from .reference import analyze_reference, kernel_pairs
from .sphere import compare_sphere
from .wing import validate_wing


def write_json(path: Path, data: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _wait_for_solver(
    command: list[str],
    *,
    directory: Path,
    env: dict[str, str],
    stdout: BinaryIO,
    stderr: BinaryIO,
    timeout: float,
) -> int:
    # POSIX Popen.wait(timeout=...) polls with up to 50 ms between checks.
    # A watchdog preserves the timeout while the process wait remains blocking.
    with subprocess.Popen(
        command, cwd=directory, env=env, stdout=stdout, stderr=stderr
    ) as process:
        timed_out = False

        def expire() -> None:
            nonlocal timed_out
            if process.poll() is None:
                timed_out = True
                process.kill()

        watchdog = Timer(timeout, expire)
        watchdog.start()
        try:
            returncode = process.wait()
        except BaseException:
            process.kill()
            raise
        finally:
            watchdog.cancel()
            watchdog.join()
        if timed_out:
            raise subprocess.TimeoutExpired(command, timeout)
        return returncode


def _read_operating_pressure(path: Path, alpha: float, speed: float, count: int):
    header = path.read_text(encoding="utf-8-sig").splitlines()
    for index, line in enumerate(header[:-1]):
        if line.split()[-1:] == ["VInf(m/s)"]:
            actual_alpha, beta, _, _, actual_speed = map(
                float, header[index + 1].split()
            )
            if (
                not math.isclose(actual_alpha, alpha, rel_tol=1e-5, abs_tol=1e-6)
                or beta != 0
                or not math.isclose(actual_speed, speed, rel_tol=1e-5)
            ):
                raise ValueError(
                    "Operating point differs from the requested alpha, beta or speed"
                )
            break
    else:
        raise ValueError("Operating-point header missing from pressure export")
    panels = read_panel_cp(path)
    if len(panels) != count:
        raise ValueError(f"Expected {count} pressure rows, got {len(panels)}")
    if set(panels["panel"]) != set(range(count)):
        raise ValueError("Pressure panel IDs do not cover the solver mesh")
    return panels


def run_case(
    config: Config,
    spec: RunSpec | CaseSpec,
    *,
    instrument: Mode = "off",
    capture: Capture | None = None,
    quiet_solver: bool = True,
    blas_threads: int | None = None,
    profile_counters: bool | None = None,
    profile_array_stats: bool | None = None,
    profile_depth: int | None = None,
    profile_stages: tuple[str, ...] = (),
    live_events: Callable[[Path], None] | None = None,
) -> Path:
    case = spec if isinstance(spec, CaseSpec) else spec.to_case_spec()
    if isinstance(spec, RunSpec):
        selection = config.kernels
        if spec.potential_backend != "reference":
            selection = selection.with_overrides(legacy=spec.potential_backend)
        case = replace(
            case,
            analysis=replace(
                case.analysis, numerics=config.numerics, kernels=selection
            ),
        )
    kernels = asdict(case.analysis.selected_kernels)
    numerics = case.analysis.numerics
    alphas = case.analysis.alphas
    if len(alphas) > 1 and instrument == "trace":
        raise ValueError("Trace captures require one operating point")
    if (
        capture in {"kernel_pairs", "kernel_reference"}
        and numerics.matrix_precision != "fp64"
    ):
        raise ValueError("Kernel captures require FP64")
    if capture in {"kernel_pairs", "kernel_reference"} and (
        kernels["doublet"] not in {"cpu", "cpu-batched"}
        or kernels["source"] != "cpu"
        or kernels["quadrature"] != "cpu"
    ):
        raise ValueError(
            "Kernel captures require CPU source and quadrature and CPU or CPU-batched doublet"
        )
    if blas_threads is not None and blas_threads < 1:
        raise ValueError("BLAS thread limit must be positive")
    if instrument == "off" and (
        profile_counters is not None
        or profile_array_stats is not None
        or profile_depth is not None
        or profile_stages
    ):
        raise ValueError("Profile controls require timing, statistics or trace mode")
    if profile_depth is not None and not 0 <= profile_depth <= 100:
        raise ValueError("Profile depth must be between 0 and 100")
    if any(not re.fullmatch(r"[a-z][a-z0-9_.-]*", stage) for stage in profile_stages):
        raise ValueError("Profile stage filters must be literal stage IDs")
    if (instrument == "trace") != (capture is not None):
        raise ValueError("Trace mode requires one --capture selection")
    if (
        capture == "matrix_before_lu"
        and case.mesh.sizing_mode == "exact"
        and case.mesh.target_triangles > 80
    ):
        raise ValueError("Full matrix capture is limited to at most 80 triangles")

    if capture == "kernel_reference" and (
        case.geometry.kind != "sphere"
        or case.analysis.method != "linear"
        or case.mesh.sizing_mode != "exact"
        or case.mesh.target_triangles > 80
    ):
        raise ValueError(
            "Kernel reference requires an exact TriLinear sphere of at most 80 panels"
        )

    if capture == "kernel_pairs" and (
        case.analysis.surface != "thick"
        or case.analysis.method != "linear"
        or case.mesh.target_triangles > 5120
    ):
        raise ValueError("Kernel pairs require thick TriLinear panels, limited to 5120")

    mesh: Mesh | None = None
    if case.geometry.kind == "sphere" and case.geometry.source == "fixture":
        if case.mesh.target_triangles not in config.meshes:
            raise ValueError(
                f"No native plane asset configured for {case.mesh.target_triangles} panels"
            )
        mesh = config.meshes[case.mesh.target_triangles]
        family = mesh.family
        center = tuple(mesh.center)
    elif case.geometry.kind == "wing":
        geometry = case.geometry
        family = f"wing-structured-{case.analysis.surface}-{geometry.span:g}x{geometry.chord:g}"
        if case.analysis.wake_streamwise_panels is not None:
            family += f"-wake{case.analysis.wake_streamwise_panels}"
        if numerics.chordwise_panels is not None:
            family += f"-{numerics.chordwise_panels}x{numerics.spanwise_panels}"
        center = None
    else:
        family = f"sphere-{case.mesh.policy}"
        center = case.geometry.center

    started = datetime.now(UTC)
    directory = config.runs / f"{started:%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    directory.mkdir(parents=True)
    inputs, raw, results = (directory / name for name in ("inputs", "raw", "results"))
    for folder in (inputs, raw, results):
        folder.mkdir()

    manifest: dict[str, object] = {
        "schema_version": 2,
        "benchmark": case.geometry.kind,
        "spec": case.to_legacy_spec_dict(),
        "analysis": asdict(case.analysis),
        "geometry": asdict(case.geometry),
        "mesh_policy": asdict(case.mesh),
        "requested_triangles": case.mesh.target_triangles,
        "family": family,
        "precision": "double" if numerics.matrix_precision == "fp64" else "single",
        "surface": case.analysis.surface,
        "requested_wake_streamwise_panels": case.analysis.wake_streamwise_panels,
        "requested_blas_threads": blas_threads,
        "potential_backend": case.analysis.potential_backend,
        "kernels": kernels,
        "instrumentation": {
            "mode": instrument,
            "capture": capture,
            "max_depth": profile_depth,
            "stages": list(profile_stages),
            **(
                {"live_events": True}
                if live_events is not None and instrument != "off"
                else {}
            ),
            "counters": profile_counters
            if profile_counters is not None
            else instrument in {"statistics", "trace"},
            "array_statistics": profile_array_stats
            if profile_array_stats is not None
            else instrument in {"statistics", "trace"},
        },
        "quiet_solver": quiet_solver,
        "center": list(center) if center is not None else None,
        "status": "running",
        "started_utc": started.isoformat(),
        "host": {
            "platform": platform.platform(),
            "cpu": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "affinity": sorted(os.sched_getaffinity(0)),
            "cpu_model": next(
                (
                    line.partition(":")[2].strip()
                    for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")
                ),
                None,
            ),
        },
    }
    manifest_path = directory / "manifest.json"
    write_json(manifest_path, manifest)

    build_lock = None
    try:
        driver_mode = case.geometry.source == "generated" or (
            mesh is not None and mesh.project is not None
        )
        sources: list[Path | None]
        if driver_mode:
            driver = config.sphere_driver
            if driver is None or not driver.is_file():
                raise ValueError(
                    "Build the native benchmark driver with bash native/build-solver.sh"
                )
            if case.geometry.source == "fixture":
                assert mesh is not None and mesh.project is not None
                command = [
                    str(driver),
                    "--source",
                    "fixture",
                    "--project",
                    str(mesh.project),
                    "--plane",
                    mesh.name,
                ]
                sources = [driver, mesh.project]
            else:
                command = [
                    str(driver),
                    "--source",
                    "generated",
                    "--geometry",
                    case.geometry.kind,
                    "--mesh-policy",
                    case.mesh.policy,
                    "--target-triangles",
                    str(case.mesh.target_triangles),
                ]
                if case.geometry.kind == "sphere":
                    command.extend(
                        [
                            "--radius",
                            str(case.geometry.radius),
                            "--center",
                            ",".join(map(str, case.geometry.center)),
                        ]
                    )
                else:
                    command.extend(
                        [
                            "--span",
                            str(case.geometry.span),
                            "--chord",
                            str(case.geometry.chord),
                        ]
                    )
                sources = [driver]
            command.extend(
                [
                    "--method",
                    case.analysis.method,
                    "--speed",
                    str(case.analysis.speed),
                    "--alpha",
                    str(case.analysis.alpha),
                    "--threads",
                    str(case.analysis.threads),
                    "--output",
                    str(raw),
                ]
            )
            for kind, implementation in kernels.items():
                command.extend(["--kernel", f"{kind}={implementation}"])
            command.extend(numerics.native_arguments(wing=case.geometry.kind == "wing"))
            for alpha in alphas[1:]:
                command.extend(["--operating-alpha", str(alpha)])
            if case.analysis.surface == "thin":
                command.append("--thin")
            if case.analysis.wake_streamwise_panels is not None:
                command.extend(
                    [
                        "--wake-streamwise-panels",
                        str(case.analysis.wake_streamwise_panels),
                    ]
                )
            if blas_threads is not None:
                command.extend(["--blas-threads", str(blas_threads)])
            if quiet_solver:
                command.append("--quiet")
        else:
            if numerics != Numerics() or len(alphas) > 1:
                raise ValueError(
                    "Runtime numerical options and angle series require the native benchmark driver"
                )
            if any(name != "cpu" for name in kernels.values()):
                raise ValueError(
                    "Alternate kernels require the native benchmark driver"
                )
            assert mesh is not None
            legacy_spec = RunSpec(
                case.mesh.target_triangles,
                case.analysis.method,
                case.analysis.speed,
                case.analysis.alpha,
                case.analysis.threads,
            )
            script = write_inputs(mesh, legacy_spec, inputs, raw)
            command = [str(config.executable), "-s", str(script)]
            sources = [
                config.executable,
                mesh.plane,
                mesh.polar,
                script,
                inputs / "polar.xml",
            ]

        write_json(
            inputs / "spec.json",
            {
                **case.to_legacy_spec_dict(),
                "potential_backend": case.analysis.potential_backend,
                "surface": case.analysis.surface,
                "wake_streamwise_panels": case.analysis.wake_streamwise_panels,
                "analysis": asdict(case.analysis),
                "geometry": asdict(case.geometry),
                "mesh_policy": asdict(case.mesh),
            },
        )
        log_path = raw / "benchmark.log"
        stdout_path = log_path if driver_mode else raw / "stdout.txt"
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        for key in (
            "FLOW5_PROFILE",
            "FLOW5_PROFILE_LIVE",
            "FLOW5_PROFILE_MODE",
            "FLOW5_CAPTURE",
            "FLOW5_PROFILE_COUNTERS",
            "FLOW5_PROFILE_ARRAY_STATS",
            "FLOW5_PROFILE_DEPTH",
            "FLOW5_PROFILE_STAGES",
            "LD_PRELOAD",
            "LD_AUDIT",
        ):
            env.pop(key, None)
        profile = raw / "profile.jsonl"
        if instrument != "off":
            env.update(FLOW5_PROFILE=str(profile), FLOW5_PROFILE_MODE=instrument)
            if capture:
                env["FLOW5_CAPTURE"] = capture
            if profile_counters is not None:
                env["FLOW5_PROFILE_COUNTERS"] = str(int(profile_counters))
            if profile_array_stats is not None:
                env["FLOW5_PROFILE_ARRAY_STATS"] = str(int(profile_array_stats))
            if profile_depth is not None:
                env["FLOW5_PROFILE_DEPTH"] = str(profile_depth)
            if profile_stages:
                env["FLOW5_PROFILE_STAGES"] = ",".join(profile_stages)
        env["LD_LIBRARY_PATH"] = os.pathsep.join(
            [
                *(str(path) for path in config.library_dirs),
                *filter(None, [env.get("LD_LIBRARY_PATH")]),
            ]
        )
        if driver_mode:
            driver_path = Path(command[0])
            build_lock = os.open(driver_path.parent, os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(build_lock, fcntl.LOCK_SH)
            solver_build = verify_build(driver_path, config.library_dirs, env)
            manifest["solver_build"] = solver_build
            if "source_snapshot_sha256" in solver_build:
                snapshot = inputs / "build-sources.tar.gz"
                shutil.copyfile(Path(command[0]).parent / snapshot.name, snapshot)
                if sha256(snapshot) != solver_build["source_snapshot_sha256"]:
                    raise ValueError("Build source snapshot differs from its seal")
            if instrument != "off" and solver_build["mode"] != "profile":
                raise ValueError("Instrumentation requires a profiling-enabled build")
        elif blas_threads is not None:
            raise ValueError("A BLAS thread override requires the native adapter")
        elif instrument != "off":
            raise ValueError("Instrumentation is supported through the native adapter")
        package = Path(__file__).parent
        libraries = [
            library
            for folder in config.library_dirs
            for library in folder.glob("*.so.1")
        ]
        sources.extend([*package.glob("*.py"), *libraries])
        lockfile = package.parent.parent / "uv.lock"
        if lockfile.is_file():
            sources.append(lockfile)
        manifest.update(
            command=command,
            cwd=str(directory),
            environment={
                key: env.get(key)
                for key in (
                    "LC_ALL",
                    "QT_QPA_PLATFORM",
                    "LD_LIBRARY_PATH",
                    "FLOW5_QANT_DEVICE",
                    "OMP_NUM_THREADS",
                    "OMP_PROC_BIND",
                    "OMP_PLACES",
                    "GOMP_CPU_AFFINITY",
                    "OPENBLAS_NUM_THREADS",
                    "OPENBLAS_DEFAULT_NUM_THREADS",
                    "OPENBLAS_CORETYPE",
                    "OPENBLAS_MAIN_FREE",
                    "MKL_NUM_THREADS",
                )
            },
            sha256={str(path): sha256(path) for path in sources if path is not None},
        )
        write_json(manifest_path, manifest)
        if live_events is not None and instrument != "off":
            live_path = raw / "live-stages.txt"
            env["FLOW5_PROFILE_LIVE"] = str(live_path)
            live_events(live_path)
        start = perf_counter()
        try:
            with (
                stdout_path.open("wb") as stdout,
                (raw / "stderr.txt").open("wb") as stderr,
            ):
                returncode = _wait_for_solver(
                    command,
                    directory=directory,
                    env=env,
                    stdout=stdout,
                    stderr=stderr,
                    timeout=config.timeout,
                )
        finally:
            manifest["wall_seconds"] = perf_counter() - start
        if build_lock is not None:
            os.close(build_lock)
            build_lock = None
        manifest["returncode"] = returncode
        if returncode:
            stderr = (
                (raw / "stderr.txt").read_text(errors="replace").strip().splitlines()
            )
            if stderr:
                raise ValueError(
                    f"Native solver exited with status {returncode}: {stderr[-1]}"
                )
            raise subprocess.CalledProcessError(returncode, command)

        observations = []
        if instrument != "off":
            if not profile.is_file():
                raise ValueError(
                    "Solver produced no profile. Select a profiling-enabled flow5 build."
                )
            observations = read_profile(profile, instrument)
            if (
                capture
                and capture not in {"kernel_reference", "kernel_pairs"}
                and not any(
                    record.get("name") == capture and "file" in record
                    for record in observations
                )
            ):
                raise ValueError(f"Requested capture unavailable: {capture}")

        summary_path = raw / "driver_summary.json"
        driver_summary: dict[str, Any] = (
            json.loads(summary_path.read_text(encoding="utf-8"))
            if summary_path.is_file()
            else {}
        )
        for field in (
            "solver_seconds",
            "qant_sdk",
            "pressure_export_seconds",
            "mesh_export_seconds",
            "numerical_settings",
            "aerodynamics",
        ):
            if field in driver_summary:
                manifest[field] = driver_summary[field]
        if driver_mode:
            if driver_summary.get("kernels") != kernels:
                raise ValueError("Driver used different kernel implementations")
            if kernels["quadrature"] == "qant-sdk" and not isinstance(
                driver_summary.get("qant_sdk"), dict
            ):
                raise ValueError("Driver summary lacks Q.ANT SDK device metadata")
            if (
                driver_summary.get("potential_backend")
                != case.analysis.potential_backend
            ):
                raise ValueError("Driver used a different doublet potential backend")
            numerical = driver_summary.get("numerical_settings")
            if not isinstance(numerical, dict):
                raise ValueError("Driver summary lacks effective numerical settings")
            if numerical["assembly_threads"] != case.analysis.threads:
                raise ValueError("Assembly worker count differs from the request")
            if (
                blas_threads is not None
                and numerical["lu_thread_limit"] != blas_threads
            ):
                raise ValueError(
                    f"OpenBLAS applied thread limit {numerical['lu_thread_limit']}, "
                    f"requested {blas_threads}"
                )
            if (
                numerical["boundary_condition"] != "dirichlet"
                or numerical["precision"] != manifest["precision"]
                or numerical["thin_surfaces"] != (case.analysis.surface == "thin")
            ):
                raise ValueError(
                    "Driver used a different boundary condition, precision or surface formulation"
                )
            if (
                case.analysis.wake_streamwise_panels is not None
                and numerical.get("wake_streamwise_panels")
                != case.analysis.wake_streamwise_panels
            ):
                raise ValueError(
                    "Driver used a different streamwise wake discretization"
                )
            requested_numerical = {
                "quadrature_order": numerics.quadrature_order,
                "integral_method": numerics.integration_method,
                "far_field_panel_lengths": numerics.far_field_threshold,
            }
            if case.geometry.kind == "wing":
                requested_numerical.update(
                    wake_length_factor=numerics.wake_length,
                    wake_panel_growth=numerics.wake_growth,
                )
            if any(
                numerical.get(key) != value
                for key, value in requested_numerical.items()
            ):
                raise ValueError(
                    "Driver used different quadrature, integration or wake settings"
                )
        if "mesh_hash" in driver_summary:
            manifest["mesh_hash"] = driver_summary["mesh_hash"]

        log = log_path.read_text(encoding="utf-8", errors="replace")
        manifest["flow5_log_header"] = next(iter(log.splitlines()), "")
        metrics = parse_log(log)
        if metrics.elements is None and "actual_triangles" in driver_summary:
            metrics.elements = int(driver_summary["actual_triangles"])  # type: ignore[arg-type]
        if metrics.matrix_size is None and "matrix_size" in driver_summary:
            metrics.matrix_size = int(driver_summary["matrix_size"])  # type: ignore[arg-type]
        if (
            metrics.influence_matrix_memory_mib is None
            and "influence_matrix_memory_mib" in driver_summary
        ):
            metrics.influence_matrix_memory_mib = float(
                driver_summary["influence_matrix_memory_mib"]  # type: ignore[arg-type]
            )
        write_json(results / "metrics.json", asdict(metrics))

        actual_triangles = (
            int(driver_summary["actual_triangles"])  # type: ignore[arg-type]
            if "actual_triangles" in driver_summary
            else metrics.elements
        )
        if actual_triangles is None or actual_triangles < 1:
            raise ValueError("Solver reported no surface triangles")
        manifest["actual_triangles"] = actual_triangles
        if (
            case.mesh.sizing_mode == "exact"
            and actual_triangles != case.mesh.target_triangles
        ):
            raise ValueError(
                f"Expected {case.mesh.target_triangles} triangles, got {actual_triangles}"
            )
        if capture == "matrix_before_lu" and actual_triangles > 80:
            raise ValueError("Full matrix capture is limited to at most 80 triangles")
        if metrics.elements != actual_triangles:
            raise ValueError(
                f"Expected {actual_triangles} logged elements, got {metrics.elements}"
            )

        if driver_mode:
            exports = list(raw.glob("pressure.txt"))
        else:
            assert mesh is not None
            exports = list((raw / mesh.name / "benchmark").glob("*.txt"))
        if len(exports) != 1:
            raise ValueError(
                f"Expected one operating-point export, found {len(exports)}"
            )
        operating_points = driver_summary.get("operating_points", [])
        if driver_mode and [point.get("alpha") for point in operating_points] != list(
            alphas
        ):
            raise ValueError("Driver returned different operating angles")
        manifest["pressure_panels"] = actual_triangles
        if driver_mode and driver_summary.get("pressure_panels") != actual_triangles:
            raise ValueError("Native pressure export does not cover the solver mesh")
        panels = _read_operating_pressure(
            exports[0], alphas[0], case.analysis.speed, actual_triangles
        )
        panels.to_csv(results / "panels.csv", index=False)

        if driver_mode:
            stl = raw / "mesh.stl"
        else:
            assert mesh is not None
            stl = raw / "STL" / (mesh.name.replace("/", "_") + ".stl")
        if stl.is_file():
            try:
                surface = pv.read(stl)
                if not isinstance(surface, pv.PolyData):
                    raise TypeError("STL reader did not return triangular surface data")
                if case.geometry.kind == "sphere":
                    assert center is not None
                    comparison = compare_sphere(
                        panels,
                        surface,
                        center,
                        case.analysis.method,
                        case.analysis.alpha,
                    )
                    comparison.to_csv(results / "sphere.csv", index=False)
                else:
                    write_json(
                        results / "wing.json",
                        validate_wing(
                            surface,
                            actual_triangles,
                            driver_summary.get("aerodynamics"),
                            geometry=case.geometry,
                            thick=case.analysis.surface == "thick",
                        ),
                    )
                if driver_mode:
                    point_records = []
                    for index, point in enumerate(operating_points):
                        point_dir = results
                        if index:
                            point_dir = results / "operating-points" / str(index)
                            point_dir.mkdir(parents=True)
                            filename = f"pressure-{index}.txt"
                            point_panels = _read_operating_pressure(
                                raw / filename,
                                alphas[index],
                                case.analysis.speed,
                                actual_triangles,
                            )
                            point_panels.to_csv(point_dir / "panels.csv", index=False)
                            if case.geometry.kind == "sphere":
                                assert center is not None
                                compare_sphere(
                                    point_panels,
                                    surface,
                                    center,
                                    case.analysis.method,
                                    alphas[index],
                                ).to_csv(point_dir / "sphere.csv", index=False)
                            else:
                                write_json(
                                    point_dir / "wing.json",
                                    validate_wing(
                                        surface,
                                        actual_triangles,
                                        point["aerodynamics"],
                                        geometry=case.geometry,
                                        thick=case.analysis.surface == "thick",
                                    ),
                                )
                        point_records.append(
                            {**point, "results": str(point_dir.relative_to(directory))}
                        )
                    manifest["operating_points"] = point_records
                manifest["mesh"] = str(stl.relative_to(directory))
            except (OSError, ValueError, TypeError, RuntimeError) as error:
                manifest["comparison_unavailable"] = str(error)
        else:
            manifest["comparison_unavailable"] = "STL export unavailable"
        if driver_mode and "comparison_unavailable" in manifest:
            raise ValueError(
                f"{case.geometry.kind.capitalize()} validation unavailable: {manifest['comparison_unavailable']}"
            )
        if capture == "kernel_reference":
            reference, checks = analyze_reference(
                raw,
                observations,
                actual_triangles,
                driver_summary["numerical_settings"],
            )
            write_json(results / "kernel_pairs.json", reference)
            write_json(results / "system_replay.json", checks)
        elif capture == "kernel_pairs":
            samples = kernel_pairs(
                observations, actual_triangles, driver_summary["numerical_settings"]
            )
            write_json(results / "kernel_pairs.json", samples)
        manifest["status"] = "succeeded"
    except (
        OSError,
        ValueError,
        np.linalg.LinAlgError,
        subprocess.SubprocessError,
    ) as error:
        manifest.update(status="failed", error=str(error))
        raise RuntimeError(f"{directory}: {error}") from error
    finally:
        if build_lock is not None:
            os.close(build_lock)
        manifest["finished_utc"] = datetime.now(UTC).isoformat()
        write_json(manifest_path, manifest)
    return directory
