"""Execute one isolated analysis and persist its provenance and results."""

import json
import math
import os
import platform
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pyvista as pv

from .build_identity import sha256, verify_build
from .config import Config, RunSpec
from .native import write_inputs
from .parsing import parse_log, read_panel_cp
from .profile import Capture, Mode, read_profile
from .sphere import compare_sphere


def write_json(path: Path, data: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def run_case(
    config: Config,
    spec: RunSpec,
    *,
    instrument: Mode = "off",
    capture: Capture | None = None,
) -> Path:
    if (instrument == "trace") != (capture is not None):
        raise ValueError("Trace mode requires one --capture selection")
    if capture == "matrix_before_lu" and spec.panels > 80:
        raise ValueError(
            "Full matrix capture is limited to the configured 80-panel sphere"
        )
    if spec.panels not in config.meshes:
        raise ValueError(f"No native plane asset configured for {spec.panels} panels")
    mesh = config.meshes[spec.panels]
    started = datetime.now(UTC)
    directory = config.runs / f"{started:%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    directory.mkdir(parents=True)
    inputs, raw, results = (directory / name for name in ("inputs", "raw", "results"))
    for folder in (inputs, raw, results):
        folder.mkdir()
    manifest = {
        "schema_version": 1,
        "benchmark": "sphere",
        "spec": asdict(spec),
        "family": mesh.family,
        "precision": "double",
        "instrumentation": {"mode": instrument, "capture": capture},
        "center": mesh.center,
        "status": "running",
        "started_utc": started.isoformat(),
        "host": {
            "platform": platform.platform(),
            "cpu": platform.processor(),
            "logical_cpus": os.cpu_count(),
        },
    }
    manifest_path = directory / "manifest.json"
    write_json(manifest_path, manifest)
    try:
        project_mode = mesh.project is not None
        if mesh.project is not None:
            driver = config.sphere_driver
            if driver is None or not driver.is_file():
                raise ValueError(
                    "Build the project-backed sphere driver with bash native/build-solver.sh"
                )
            command = [
                str(driver),
                str(mesh.project),
                mesh.name,
                spec.method,
                str(spec.speed),
                str(spec.alpha),
                str(spec.threads),
                str(raw),
            ]
            sources = [driver, mesh.project]
        else:
            script = write_inputs(mesh, spec, inputs, raw)
            command = [str(config.executable), "-s", str(script)]
            sources = [
                config.executable,
                mesh.plane,
                mesh.polar,
                script,
                inputs / "polar.xml",
            ]
        write_json(inputs / "spec.json", asdict(spec))
        log_path = raw / "benchmark.log"
        stdout_path = log_path if project_mode else raw / "stdout.txt"
        env = os.environ.copy()
        env["LC_ALL"] = "C"
        for key in (
            "FLOW5_PROFILE",
            "FLOW5_PROFILE_MODE",
            "FLOW5_CAPTURE",
            "LD_PRELOAD",
            "LD_AUDIT",
        ):
            env.pop(key, None)
        profile = raw / "profile.jsonl"
        if instrument != "off":
            env.update(FLOW5_PROFILE=str(profile), FLOW5_PROFILE_MODE=instrument)
            if capture:
                env["FLOW5_CAPTURE"] = capture
        env["LD_LIBRARY_PATH"] = os.pathsep.join(
            [
                *(str(path) for path in config.library_dirs),
                *filter(None, [env.get("LD_LIBRARY_PATH")]),
            ]
        )
        if project_mode:
            manifest["solver_build"] = verify_build(
                Path(command[0]), config.library_dirs, env
            )
            if instrument != "off" and manifest["solver_build"]["mode"] != "profile":
                raise ValueError("Instrumentation requires a profiling-enabled build")
        elif instrument != "off":
            raise ValueError("Instrumentation is supported through the sphere adapter")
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
                    "OMP_NUM_THREADS",
                    "OPENBLAS_NUM_THREADS",
                    "MKL_NUM_THREADS",
                )
            },
            sha256={str(path): sha256(path) for path in sources if path is not None},
        )
        write_json(manifest_path, manifest)
        start = perf_counter()
        try:
            with (
                stdout_path.open("wb") as stdout,
                (raw / "stderr.txt").open("wb") as stderr,
            ):
                process = subprocess.run(
                    command,
                    cwd=directory,
                    env=env,
                    stdout=stdout,
                    stderr=stderr,
                    timeout=config.timeout,
                    check=False,
                )
        finally:
            manifest["wall_seconds"] = perf_counter() - start
        manifest["returncode"] = process.returncode
        process.check_returncode()
        if instrument != "off":
            if not profile.is_file():
                raise ValueError(
                    "Solver produced no profile. Select a profiling-enabled flow5 build."
                )
            observations = read_profile(profile, instrument)
            if capture and not any(
                record.get("name") == capture and "file" in record
                for record in observations
            ):
                raise ValueError(f"Requested capture unavailable: {capture}")
        log = log_path.read_text(encoding="utf-8", errors="replace")
        manifest["flow5_log_header"] = next(iter(log.splitlines()), "")
        metrics = parse_log(log)
        write_json(results / "metrics.json", asdict(metrics))
        if metrics.elements != spec.panels:
            raise ValueError(
                f"Expected {spec.panels} logged elements, got {metrics.elements}"
            )
        exports = (
            list(raw.glob("pressure.txt"))
            if project_mode
            else list((raw / mesh.name / "benchmark").glob("*.txt"))
        )
        if len(exports) != 1:
            raise ValueError(
                f"Expected one operating-point export, found {len(exports)}"
            )
        export = exports[0]
        header = export.read_text(encoding="utf-8-sig").splitlines()
        for index, line in enumerate(header[:-1]):
            if line.split()[-1:] == ["VInf(m/s)"]:
                alpha, beta, _, _, speed = map(float, header[index + 1].split())
                if (
                    not math.isclose(alpha, spec.alpha, rel_tol=1e-5, abs_tol=1e-6)
                    or beta != 0
                    or not math.isclose(speed, spec.speed, rel_tol=1e-5)
                ):
                    raise ValueError(
                        "Operating point differs from the requested alpha, beta or speed"
                    )
                break
        else:
            raise ValueError("Operating-point header missing from pressure export")
        panels = read_panel_cp(export)
        if len(panels) != spec.panels:
            raise ValueError(f"Expected {spec.panels} pressure rows, got {len(panels)}")
        panels.to_csv(results / "panels.csv", index=False)

        stl = (
            raw / "mesh.stl"
            if project_mode
            else raw / "STL" / (mesh.name.replace("/", "_") + ".stl")
        )
        if stl.is_file():
            try:
                surface = pv.read(stl)
                if not isinstance(surface, pv.PolyData):
                    raise TypeError("STL reader did not return triangular surface data")
                comparison = compare_sphere(
                    panels, surface, mesh.center, spec.method, spec.alpha
                )
                comparison.to_csv(results / "sphere.csv", index=False)
                manifest["mesh"] = str(stl.relative_to(directory))
            except (OSError, ValueError, TypeError, RuntimeError) as error:
                manifest["comparison_unavailable"] = str(error)
        else:
            manifest["comparison_unavailable"] = "STL export unavailable"
        manifest["status"] = "succeeded"
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        manifest.update(status="failed", error=str(error))
        raise RuntimeError(f"{directory}: {error}") from error
    finally:
        manifest["finished_utc"] = datetime.now(UTC).isoformat()
        write_json(manifest_path, manifest)
    return directory
