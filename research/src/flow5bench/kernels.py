"""Build and time the optional standalone CPU kernel benchmark."""

import fcntl
import json
import os
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .build_identity import sha256, verify_build
from .config import Config


def benchmark_kernels(
    config: Config, run: Path, output: Path, repetitions: int
) -> None:
    driver = config.sphere_driver
    if driver is None:
        raise ValueError(
            "Configure the compiled-out sphere_driver for kernel benchmarks"
        )
    capture = run / "results/kernel_pairs.json"
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["status"] != "succeeded" or not capture.is_file():
        raise ValueError(
            "Expected a successful run with a kernel_reference or kernel_pairs capture"
        )

    root = Path(__file__).resolve().parents[3]
    source = root / "research/benchmarks/kernel_bench.cpp"
    env = os.environ.copy()
    for key in ("LD_PRELOAD", "LD_AUDIT"):
        env.pop(key, None)
    env.update(
        LC_ALL="C", LD_LIBRARY_PATH=os.pathsep.join(map(str, config.library_dirs))
    )
    compiler = os.environ.get("CXX", "g++")
    flags = subprocess.run(
        ["pkg-config", "--cflags", "--libs", "benchmark", "Qt6Core"],
        text=True,
        capture_output=True,
        check=False,
    )
    if flags.returncode:
        raise ValueError(
            f"Kernel benchmark requires Google Benchmark and Qt6Core. {flags.stderr.strip()}"
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = output.with_suffix(".build.json")
    if metadata_path == output:
        raise ValueError("Choose an output path distinct from the build metadata")
    lock = os.open(driver.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_SH)
        build = verify_build(driver, config.library_dirs, env)
        if build["mode"] != "baseline":
            raise ValueError("Kernel timing requires the compiled-out baseline build")
        if build["source_digest"] != manifest["solver_build"]["source_digest"]:
            raise ValueError("Kernel capture and baseline solver sources differ")
        if (
            build["numerical_dependencies"]
            != manifest["solver_build"]["numerical_dependencies"]
        ):
            raise ValueError(
                "Kernel capture and baseline numerical dependencies differ"
            )
        with TemporaryDirectory(prefix="flow5-kernels-") as directory:
            binary = Path(directory) / "kernel-bench"
            command = [
                compiler,
                "-std=c++20",
                "-O2",
                "-fPIC",
                f"-I{root / 'flow5-lib/api'}",
                f"-I{root / 'flow5-lib/kernels'}",
                "-I/usr/include/opencascade",
                str(source),
                "-o",
                str(binary),
                f"-L{driver.parent / 'flow5-lib'}",
                f"-Wl,-rpath-link,{driver.parent / 'XFoil-lib'}",
                "-lflow5-lib",
                *shlex.split(flags.stdout),
            ]
            subprocess.run(command, env=env, check=True)
            result = Path(directory) / "measurements.json"
            subprocess.run(
                [
                    str(binary),
                    str(capture),
                    "--benchmark_min_time=0.1s",
                    f"--benchmark_repetitions={repetitions}",
                    "--benchmark_enable_random_interleaving=true",
                    f"--benchmark_out={result}",
                    "--benchmark_out_format=json",
                ],
                env=env,
                check=True,
            )
            output.write_bytes(result.read_bytes())
            metadata_path.write_text(
                json.dumps(
                    {
                        "capture": str(run.resolve()),
                        "capture_sha256": sha256(capture),
                        "benchmark_source_sha256": sha256(source),
                        "quadrature_interface_sha256": sha256(
                            root / "flow5-lib/kernels/kernels.h"
                        ),
                        "benchmark_binary_sha256": sha256(binary),
                        "compiler": subprocess.check_output(
                            [compiler, "--version"], text=True
                        ).strip(),
                        "compiler_command": command,
                        "google_benchmark": subprocess.check_output(
                            ["pkg-config", "--modversion", "benchmark"], text=True
                        ).strip(),
                        "solver_build": build,
                    },
                    indent=2,
                )
                + "\n"
            )
    finally:
        os.close(lock)
