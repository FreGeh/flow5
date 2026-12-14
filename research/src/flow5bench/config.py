"""Resolve benchmark inputs relative to the machine configuration."""

import math
import re
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

Surface = Literal["thick", "thin"]
Method = Literal["linear", "uniform"]
PotentialBackend = Literal["reference", "cpu-batched"]
Source = Literal["fixture", "generated"]
MeshPolicyKind = Literal["fixture", "gmsh", "icosahedral", "structured"]
SizingMode = Literal["exact", "approximate"]


def is_icosahedral_count(count: int) -> bool:
    """Return True if count equals 20 * 4^k for a non-negative integer k."""
    if count < 20 or count % 20 != 0:
        return False
    ratio = count // 20
    while ratio > 1:
        if ratio % 4 != 0:
            return False
        ratio //= 4
    return True


def default_sizing_mode(policy: MeshPolicyKind) -> SizingMode:
    """Return whether a mesh policy targets an approximate or exact triangle count."""
    return "approximate" if policy in {"gmsh", "structured"} else "exact"


@dataclass(frozen=True)
class SphereGeometry:
    """Parametric sphere geometry independent of meshing and solver settings."""

    kind: Literal["sphere"] = "sphere"
    source: Source = "fixture"
    radius: float = 1.0
    center: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self):
        if not math.isfinite(self.radius) or self.radius <= 0:
            raise ValueError("Sphere radius must be positive and finite")
        if len(self.center) != 3 or not all(map(math.isfinite, self.center)):
            raise ValueError("Sphere center must have three finite coordinates")


@dataclass(frozen=True)
class WingGeometry:
    """Rectangular wing with a symmetric NACA 0012 section."""

    kind: Literal["wing"] = "wing"
    source: Literal["generated"] = "generated"
    span: float = 6.0
    chord: float = 1.0

    def __post_init__(self):
        if not all(math.isfinite(x) and x > 0 for x in (self.span, self.chord)):
            raise ValueError("Wing span and chord must be positive and finite")


@dataclass(frozen=True)
class MeshPolicy:
    """Meshing policy and target sizing independent of geometry and analysis."""

    policy: MeshPolicyKind = "fixture"
    target_triangles: int = 80
    sizing_mode: SizingMode = "exact"

    def __post_init__(self):
        if self.target_triangles < 1:
            raise ValueError("Target triangle count must be positive")
        expected = default_sizing_mode(self.policy)
        if self.sizing_mode != expected:
            raise ValueError(
                f"Mesh policy '{self.policy}' requires sizing_mode='{expected}'"
            )
        if self.policy == "structured" and self.target_triangles < 32:
            raise ValueError("Wing requires at least 32 target triangles")
        if self.policy in {"gmsh", "icosahedral"} and self.target_triangles < 20:
            raise ValueError("Generated sphere requires at least 20 target triangles")
        if self.policy == "icosahedral" and not is_icosahedral_count(
            self.target_triangles
        ):
            raise ValueError(
                "Icosahedral mesh policy requires exact 20 * 4^k target triangles"
            )


IntegrationMethod = Literal["nintcheu-fata", "carley"]
MatrixPrecision = Literal["fp64", "fp32"]


@dataclass(frozen=True)
class Numerics:
    """Runtime settings shared by configuration, CLI and the native driver."""

    quadrature_order: int = 5
    integration_method: IntegrationMethod = "nintcheu-fata"
    matrix_precision: MatrixPrecision = "fp64"
    far_field_threshold: float = 10.0
    wake_length: float = 30.0
    wake_growth: float = 1.1
    chordwise_panels: int | None = None
    spanwise_panels: int | None = None

    def __post_init__(self):
        if (
            not isinstance(self.quadrature_order, int)
            or not 1 <= self.quadrature_order <= 8
        ):
            raise ValueError("Quadrature order must be an integer from 1 to 8")
        if self.integration_method not in {"nintcheu-fata", "carley"}:
            raise ValueError("Unknown doublet integration method")
        if self.matrix_precision not in {"fp64", "fp32"}:
            raise ValueError("Unknown matrix precision")
        if not all(
            math.isfinite(x) and x > 0
            for x in (self.far_field_threshold, self.wake_length, self.wake_growth)
        ):
            raise ValueError(
                "Far-field threshold and wake factors must be positive and finite"
            )
        if (self.chordwise_panels is None) != (self.spanwise_panels is None):
            raise ValueError("Set both chordwise and spanwise panel counts")
        if self.chordwise_panels is not None and (
            not isinstance(self.chordwise_panels, int)
            or self.chordwise_panels < 2
            or not isinstance(self.spanwise_panels, int)
            or self.spanwise_panels < 1
        ):
            raise ValueError(
                "Expected at least two chordwise and one spanwise panel per half-wing"
            )

    def native_arguments(self, *, wing: bool) -> list[str]:
        values = {
            "quadrature-order": self.quadrature_order,
            "integration-method": self.integration_method,
            "matrix-precision": self.matrix_precision,
            "far-field-threshold": self.far_field_threshold,
        }
        if wing:
            values.update(
                {"wake-length": self.wake_length, "wake-growth": self.wake_growth}
            )
            if self.chordwise_panels is not None:
                values.update(
                    {
                        "chordwise-panels": self.chordwise_panels,
                        "spanwise-panels": self.spanwise_panels,
                    }
                )
        return [
            part for key, value in values.items() for part in (f"--{key}", str(value))
        ]


@dataclass(frozen=True)
class KernelSelection:
    """Implementation names passed to the native kernel registry."""

    doublet: str = "cpu"
    source: str = "cpu"
    quadrature: str = "cpu"

    def __post_init__(self):
        for kind in ("doublet", "source", "quadrature"):
            name = getattr(self, kind)
            if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", name):
                raise ValueError(f"Invalid {kind} kernel name: {name!r}")

    def with_overrides(
        self, overrides: list[str] | None = None, legacy: PotentialBackend | None = None
    ) -> "KernelSelection":
        choices = {}
        for override in overrides or ():
            kind, separator, name = override.partition("=")
            if not separator or kind not in {"doublet", "source", "quadrature"}:
                raise ValueError(
                    f"Expected --kernel KIND=IMPLEMENTATION, got {override!r}"
                )
            if kind in choices:
                raise ValueError(f"Select the {kind} kernel only once")
            choices[kind] = name
        if legacy is not None:
            doublet = "cpu" if legacy == "reference" else legacy
            if "doublet" in choices and choices["doublet"] != doublet:
                raise ValueError("--potential-backend and --kernel doublet disagree")
            choices["doublet"] = doublet
        return replace(self, **choices)


@dataclass(frozen=True)
class AnalysisConfig:
    """Solver formulation and operating-point configuration."""

    method: Method
    speed: float = 20.0
    alpha: float = 0.0
    threads: int = 1
    potential_backend: str = "reference"
    surface: Surface = "thick"
    wake_streamwise_panels: int | None = None
    numerics: Numerics = Numerics()
    additional_alphas: tuple[float, ...] = ()
    kernels: KernelSelection | None = None

    @property
    def selected_kernels(self) -> KernelSelection:
        return self.kernels or KernelSelection(
            doublet="cpu"
            if self.potential_backend == "reference"
            else self.potential_backend
        )

    @property
    def alphas(self) -> tuple[float, ...]:
        return (self.alpha, *self.additional_alphas)

    def __post_init__(self):
        if not all(map(math.isfinite, self.alphas)) or len(set(self.alphas)) != len(
            self.alphas
        ):
            raise ValueError("Operating angles must be finite and distinct")
        if self.surface not in {"thick", "thin"}:
            raise ValueError("Unknown surface formulation")
        if self.wake_streamwise_panels is not None and self.wake_streamwise_panels < 1:
            raise ValueError("Wake panel count must be positive")
        selection = self.selected_kernels
        backend = "reference" if selection.doublet == "cpu" else selection.doublet
        object.__setattr__(self, "kernels", selection)
        object.__setattr__(self, "potential_backend", backend)
        if self.threads < 1:
            raise ValueError("Panel count and thread limit must be positive")
        if (
            not math.isfinite(self.speed)
            or self.speed <= 0
            or not math.isfinite(self.alpha)
        ):
            raise ValueError("Expected finite alpha and positive finite speed")


@dataclass(frozen=True)
class CaseSpec:
    """Resolved benchmark case separating geometry, mesh policy, and analysis."""

    geometry: SphereGeometry | WingGeometry
    mesh: MeshPolicy
    analysis: AnalysisConfig

    def __post_init__(self):
        if self.analysis.selected_kernels != KernelSelection() and (
            self.analysis.surface != "thick"
            or self.analysis.method != "linear"
            or self.analysis.numerics.matrix_precision != "fp64"
        ):
            if self.analysis.selected_kernels.doublet == "cpu-batched":
                raise ValueError("cpu-batched requires thick TriLinear panels in FP64")
            raise ValueError("Alternate kernels require thick TriLinear panels in FP64")
        if self.geometry.kind == "sphere":
            numerics = self.analysis.numerics
            if numerics.chordwise_panels is not None or (
                numerics.wake_length,
                numerics.wake_growth,
            ) != (Numerics().wake_length, Numerics().wake_growth):
                raise ValueError("Explicit wing mesh and wake settings require a wing")
            if self.analysis.surface == "thin":
                raise ValueError("Thin surfaces are supported only for wings")
            if self.analysis.wake_streamwise_panels is not None:
                raise ValueError("Wake discretization is configurable only for wings")
        if (self.geometry.kind == "wing") != (self.mesh.policy == "structured"):
            raise ValueError("Wing requires the structured mesh policy")
        if (self.geometry.source == "fixture") != (self.mesh.policy == "fixture"):
            raise ValueError(
                "Fixture geometry requires 'fixture' mesh policy; generated geometry requires 'gmsh' or 'icosahedral'"
            )

    def to_legacy_spec_dict(self) -> dict[str, object]:
        """Return the legacy spec mapping for manifest compatibility."""
        return {
            "panels": self.mesh.target_triangles,
            "method": self.analysis.method,
            "speed": self.analysis.speed,
            "alpha": self.analysis.alpha,
            "threads": self.analysis.threads,
        }


@dataclass(frozen=True)
class RunSpec:
    """Compact legacy specification for sphere fixture runs."""

    panels: int
    method: Method
    speed: float = 20
    alpha: float = 0
    threads: int = 1
    potential_backend: PotentialBackend = "reference"

    def __post_init__(self):
        if min(self.panels, self.threads) < 1:
            raise ValueError("Panel count and thread limit must be positive")
        if (
            not math.isfinite(self.speed)
            or self.speed <= 0
            or not math.isfinite(self.alpha)
        ):
            raise ValueError("Expected finite alpha and positive finite speed")

    def to_case_spec(
        self,
        *,
        source: Source = "fixture",
        radius: float = 1.0,
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        mesh_policy: MeshPolicyKind | None = None,
    ) -> CaseSpec:
        policy: MeshPolicyKind = (
            mesh_policy
            if mesh_policy is not None
            else ("fixture" if source == "fixture" else "gmsh")
        )
        return CaseSpec(
            SphereGeometry(source=source, radius=radius, center=center),
            MeshPolicy(
                policy=policy,
                target_triangles=self.panels,
                sizing_mode=default_sizing_mode(policy),
            ),
            AnalysisConfig(
                method=self.method,
                speed=self.speed,
                alpha=self.alpha,
                threads=self.threads,
                potential_backend=self.potential_backend,
            ),
        )


@dataclass(frozen=True)
class Mesh:
    plane: Path | None
    polar: Path | None
    name: str
    family: str
    center: tuple[float, ...]
    project: Path | None


@dataclass(frozen=True)
class Config:
    executable: Path
    library_dirs: tuple[Path, ...]
    runs: Path
    timeout: float
    meshes: dict[int, Mesh]
    sphere_driver: Path | None
    numerics: Numerics = Numerics()
    kernels: KernelSelection = KernelSelection()


def load_config(path: Path) -> Config:
    with path.open("rb") as stream:
        data = tomllib.load(stream)

    def resolve(value: str) -> Path:
        return (path.parent / value).resolve()

    flow = data["flow5"]
    try:
        kernels = KernelSelection(**data.get("kernels", {}))
    except TypeError as error:
        raise ValueError(
            "Expected [kernels] with doublet, source, and quadrature names"
        ) from error
    return Config(
        resolve(flow["executable"]),
        tuple(map(resolve, flow.get("library_dirs", []))),
        resolve(data["paths"]["runs"]),
        float(flow.get("timeout_seconds", 600)),
        {
            int(count): Mesh(
                resolve(mesh["plane"]) if "plane" in mesh else None,
                resolve(mesh["polar"]) if "polar" in mesh else None,
                mesh["name"],
                mesh["family"],
                tuple(mesh.get("center", [0, 0, 0])),
                resolve(mesh["project"]) if "project" in mesh else None,
            )
            for count, mesh in data.get("sphere", {}).get("meshes", {}).items()
        },
        resolve(flow["sphere_driver"]) if "sphere_driver" in flow else None,
        Numerics(**data.get("numerics", {})),
        kernels,
    )
