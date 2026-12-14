"""Scientific summaries shared by report views."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .profile import interaction_counts, read_profile
from .terminal import DRIVER_STAGES, PROFILE_STAGES, read_json

PHASES = {
    "Setup": (
        "initialize_gmsh",
        "load_project",
        "generate_geometry",
        "prepare_plane",
        "configure_analysis",
        "configure_task",
        "initialize_task",
    ),
    "Unit RHS": ("unit_rhs",),
    "Influence matrix": ("influence_matrix",),
    "Wake coupling": ("make_wake_panels", "wake_contribution"),
    "Linear solve": ("lu_factorization", "back_substitution"),
    "Velocities and loads": ("unit_panel_velocities", "operating_point"),
    "Export": ("export_pressure", "export_mesh"),
}


def label(stage: str) -> str:
    return DRIVER_STAGES.get(
        stage, PROFILE_STAGES.get(stage, stage.replace("_", " ").capitalize())
    ).strip()


def interval_union(rows: list[dict]) -> int:
    total = 0
    end = 0
    for start, stop in sorted(
        (r["start_ns"], r["start_ns"] + r["elapsed_ns"]) for r in rows
    ):
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    return total


@dataclass
class Run:
    folder: Path
    manifest: dict
    scopes: dict[int, dict]
    paths: dict[tuple[str, ...], list[dict]]
    diagnostics: dict[int, list[dict]]
    profile: list[dict]

    @classmethod
    def load(cls, folder: Path):
        profile = folder / "raw/profile.jsonl"
        rows = read_profile(profile) if profile.is_file() else []
        scopes = {r["id"]: r for r in rows if r["kind"] == "scope"}
        parents: dict[int, tuple[str, ...]] = {0: ()}
        paths: dict[tuple[str, ...], list[dict]] = defaultdict(list)
        diagnostics: dict[int, list[dict]] = defaultdict(list)
        for key, scope in sorted(scopes.items()):
            path = parents[scope["parent"]] + (scope.get("stage_id", scope["name"]),)
            paths[path].append(scope)
            parents[key] = path
        for row in rows:
            if row["kind"] not in {"scope", "kernel_pair"}:
                diagnostics[row["parent"]].append(row)
        return cls(
            folder,
            read_json(folder / "manifest.json"),
            scopes,
            dict(paths),
            dict(diagnostics),
            rows,
        )

    @property
    def method(self):
        return self.manifest.get("spec", {}).get("method")

    @property
    def backend(self):
        return self.manifest.get("potential_backend", "reference")

    def solver_phase_scopes(self) -> dict[str, list[dict]]:
        """Return the scopes contributing to each phase in the terminal chart."""
        return {
            phase: [
                row
                for path, group in self.paths.items()
                if "plane_task" in path[:-1] and path[-1] in stages
                for row in group
            ]
            for phase, stages in PHASES.items()
        }

    def phases(self) -> dict[str, int | None]:
        result = {}
        for title, stages in PHASES.items():
            matching = [
                r
                for r in self.scopes.values()
                if r.get("stage_id", r["name"]) in stages
            ]
            result[title] = interval_union(matching) if matching else None
        return result

    def observed_pairs(self, group: list[dict]) -> dict[str, int]:
        ids = {scope["id"] for scope in group}
        for event_id, scope in sorted(self.scopes.items()):
            if scope["parent"] in ids:
                ids.add(event_id)
        return interaction_counts(
            [row for key in ids for row in self.diagnostics.get(key, [])]
        )

    def stage_table(self) -> pd.DataFrame:
        records = []
        for path, group in self.paths.items():
            pair_counts = (
                self.observed_pairs(group)
                if path[-1] in {"matrix_block", "influence_matrix"}
                else {}
            )
            workers = [
                r
                for r in group
                if r["parent"] and self.scopes[r["parent"]]["lane"] != r["lane"]
            ]
            records.append(
                {
                    "Stage": path[-1],
                    "Call path": " / ".join(path),
                    "Calls": len(group),
                    "Elapsed union (ms)": interval_union(group) / 1e6,
                    "Same-lane self sum (ms)": sum(r["self_lane_ns"] for r in group)
                    / 1e6,
                    "Worker duration sum (ms)": sum(r["elapsed_ns"] for r in workers)
                    / 1e6
                    if workers
                    else None,
                    "Operator": operator_label(pair_counts)
                    if path[-1] in {"matrix_block", "influence_matrix"}
                    else "",
                }
            )
        return pd.DataFrame(records)

    def array(self, name: str) -> np.ndarray | None:
        files = [
            r
            for r in self.profile
            if r.get("kind") == "array" and r.get("name") == name and r.get("file")
        ]
        if len(files) != 1:
            return None
        entry = files[0]
        filename = entry["file"]
        shape = entry.get("shape", [])
        if (
            Path(filename).name != filename
            or len(shape) != 2
            or not all(isinstance(n, int) and n > 0 for n in shape)
            or shape[0] * shape[1] > 100_000
            or entry.get("dtype") not in {"float32", "float64"}
            or entry.get("layout", "row-major") != "row-major"
        ):
            raise ValueError(f"Unverified capture layout or size: {name}")
        source = self.folder / "raw" / filename
        if source.stat().st_size > 4_000_000:
            raise ValueError(f"Capture exceeds 4 MB: {name}")
        data = np.loadtxt(source, delimiter=",", ndmin=2)
        if list(data.shape) != shape or not np.isfinite(data).all():
            raise ValueError(f"Capture shape or values differ from profile: {name}")
        return data


def operator_label(counts: dict[str, int]) -> str:
    values = [
        label
        for key, label in (
            ("velocity_pairs", "Normal velocity"),
            ("potential_pairs", "Doublet potential"),
        )
        if counts.get(key, 0) > 0
    ]
    return " + ".join(values) if values else "Unknown (no recorded pair evidence)"


def comparison_controls(a: dict, b: dict) -> list[str]:
    def settings(manifest):
        build = manifest.get("solver_build", {})
        return {
            "successful run": True if manifest.get("status") == "succeeded" else None,
            "mesh": manifest.get("mesh_hash"),
            "operating point and threads": manifest.get("spec"),
            "additional angles": tuple(
                point["alpha"] for point in manifest.get("operating_points", [])[1:]
            ),
            "numerics": manifest.get("numerical_settings"),
            "instrumentation": manifest.get("instrumentation"),
            "logging": manifest.get("quiet_solver"),
            "host": manifest.get("host"),
            "build mode": build.get("mode"),
            "solver source": build.get("source_digest"),
            "adapter source": build.get("driver_sources"),
            "numerical libraries": build.get("numerical_dependencies"),
            "thread environment": {
                key: value
                for key, value in manifest["environment"].items()
                if key.startswith(("OMP_", "OPENBLAS_", "MKL_", "GOMP_"))
            }
            if manifest.get("environment") is not None
            else None,
        }

    first, second = settings(a), settings(b)
    return [
        key for key, value in first.items() if value is None or value != second[key]
    ]


def stage_documentation(run: Run, path: tuple[str, ...], source):
    """Select archived docs by operator evidence, never by a stage tag alone."""
    stage = path[-1]
    group = run.paths[path]
    docs = source.stages.get(stage, [])
    method = run.method
    settings = run.manifest.get("numerical_settings", {})
    if stage == "matrix_block":
        counters = run.observed_pairs(group)
        potential = counters.get("potential_pairs", 0) > 0
        velocity = counters.get("velocity_pairs", 0) > 0
        selected = []
        if not (potential or velocity):
            return selected
        for doc in docs:
            title = doc.title
            if method == "uniform" and "P3UniAnalysis::makeMatrixBlock" in title:
                selected.append(("Assembly source for observed operator", doc))
            elif method == "linear":
                if (
                    "P3LinAnalysis::makeMatrixBlock" in title
                    and run.backend == "reference"
                ):
                    selected.append(("Reference assembly source", doc))
                elif potential and "P3LinAnalysis::makePotentialBlock" in title:
                    selected.append(("Receiver-row assembly source", doc))
                elif (
                    potential
                    and run.backend == "cpu-batched"
                    and "makeBatchedPotentialBlock" in title
                ):
                    selected.append(("Batched assembly source", doc))
                elif potential and "scalarProductDoubletPotential" in title:
                    role = (
                        "Observed potential operator"
                        if run.backend == "reference"
                        else "Reference mathematics for batched potential"
                    )
                    selected.append((role, doc))
                elif (
                    potential
                    and counters.get("mc_basis", 0)
                    and "computeMCIntegrals" in title
                ):
                    selected.append(("Background for recorded Carley branch", doc))
        if velocity and method == "linear":
            for key, role in (
                (
                    "Panel3::scalarProductDoubletVelocity",
                    "Observed normal-velocity operator",
                ),
                (
                    "Panel3::doubletBasisVelocity",
                    "Source reference for the velocity basis",
                ),
            ):
                if key in source.members:
                    selected.append((role, source.members[key]))
        return selected

    if stage in {"wake_block", "wake_contribution"}:
        owner = (
            "P3LinAnalysis"
            if method == "linear"
            else "P3UniAnalysis"
            if method == "uniform"
            else None
        )
        return [("Stage contract", doc) for doc in docs] + [
            ("Source reference for configured wake method", doc)
            for name, doc in source.members.items()
            if owner and name == f"{owner}::makeWakeMatrixBlock"
        ]

    selected = []
    for doc in docs:
        if "P3LinAnalysis::" in doc.title and method != "linear":
            continue
        if "P3UniAnalysis::" in doc.title and method != "uniform":
            continue
        if "scalarProductSourcePotential" in doc.title:
            pair_samples = any(
                r.get("kind") == "kernel_pair" and r.get("name") == "source_potential"
                for r in run.profile
            )
            if not pair_samples:
                continue
        if (
            "P3LinAnalysis::computeOnBodyCp" in doc.title
            and settings.get("thin_surfaces") is not False
        ):
            # The archived formula describes thick surfaces only.
            from dataclasses import replace

            doc = replace(
                doc,
                paragraphs=tuple(
                    p for p in doc.paragraphs if p.startswith("The thin-surface")
                )
                if settings.get("thin_surfaces")
                else (),
                formulas=(),
            )
        selected.append(("Stage contract", doc))
    return selected
