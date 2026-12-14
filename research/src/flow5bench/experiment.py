"""Experiment configuration and case resolution independent of CLI wiring."""

from enum import Enum
from itertools import product
from pathlib import Path

from .config import (
    AnalysisConfig,
    CaseSpec,
    Config,
    KernelSelection,
    MeshPolicy,
    MeshPolicyKind,
    Numerics,
    PotentialBackend,
    Source,
    SphereGeometry,
    Surface,
    WingGeometry,
    default_sizing_mode,
    load_config,
)


class Benchmark(str, Enum):
    sphere = "sphere"
    wing = "wing"


class PanelMethod(str, Enum):
    linear = "linear"
    uniform = "uniform"


class Figure(str, Enum):
    convergence = "convergence"
    runtime = "runtime"
    scaling = "scaling"
    workflow = "workflow"


class SphereSource(str, Enum):
    auto = "auto"
    fixture = "fixture"
    generated = "generated"


class MeshPolicyOption(str, Enum):
    fixture = "fixture"
    gmsh = "gmsh"
    icosahedral = "icosahedral"
    structured = "structured"


DEFAULT_PROFILE_CONFIG = Path("bench.toml")
DEFAULT_BASELINE_CONFIG = Path("bench-baseline.toml")


def resolve_config_path(config: Path | None, *, baseline: bool = False) -> Path:
    """Resolve explicit --baseline vs --config selection."""
    if baseline:
        if config is not None and config != DEFAULT_PROFILE_CONFIG:
            raise ValueError("Pass either --baseline or --config, not both")
        return DEFAULT_BASELINE_CONFIG
    return config if config is not None else DEFAULT_PROFILE_CONFIG


def parse_center(value: str) -> tuple[float, float, float]:
    parts = [part.strip() for part in value.split(",")]
    if len(parts) != 3:
        raise ValueError("Expected --center as x,y,z")
    coords = tuple(float(part) for part in parts)
    return (coords[0], coords[1], coords[2])


def resolve_case_spec(
    settings: Config,
    *,
    count: int,
    benchmark: Benchmark = Benchmark.sphere,
    source: SphereSource,
    radius: float,
    center: tuple[float, float, float],
    mesh_policy: MeshPolicyOption | None,
    method: PanelMethod,
    speed: float,
    alpha: float | None,
    threads: int,
    potential_backend: PotentialBackend | None = None,
    kernels: KernelSelection | None = None,
    surface: Surface = "thick",
    span: float | None = None,
    chord: float | None = None,
    wake_streamwise_panels: int | None = None,
    numerics: Numerics | None = None,
    additional_alphas: tuple[float, ...] = (),
) -> CaseSpec:
    default_alpha = 5.0 if benchmark is Benchmark.wing else 0.0
    analysis = AnalysisConfig(
        method="linear" if method is PanelMethod.linear else "uniform",
        speed=speed,
        alpha=default_alpha if alpha is None else alpha,
        threads=threads,
        kernels=kernels or settings.kernels.with_overrides(legacy=potential_backend),
        surface=surface,
        wake_streamwise_panels=wake_streamwise_panels,
        numerics=numerics or settings.numerics,
        additional_alphas=additional_alphas,
    )
    if benchmark is Benchmark.wing:
        if (
            source is SphereSource.fixture
            or mesh_policy not in {None, MeshPolicyOption.structured}
            or (radius != 1.0 or center != (0.0, 0.0, 0.0))
        ):
            raise ValueError(
                "Wing requires generated geometry and structured meshing; radius and center are sphere options"
            )
        return CaseSpec(
            WingGeometry(
                span=6.0 if span is None else span,
                chord=1.0 if chord is None else chord,
            ),
            MeshPolicy("structured", count, "approximate"),
            analysis,
        )

    if span is not None or chord is not None:
        raise ValueError("Span and chord are wing options")
    if mesh_policy is MeshPolicyOption.structured:
        raise ValueError("Structured meshing is supported only for wings")

    policy_name: MeshPolicyKind | None = (
        mesh_policy.value if mesh_policy is not None else None  # type: ignore[assignment]
    )
    if source is SphereSource.auto:
        use_generated = (
            policy_name in {"gmsh", "icosahedral"}
            or radius != 1.0
            or center != (0.0, 0.0, 0.0)
            or count not in settings.meshes
        )
        resolved_source: Source = "generated" if use_generated else "fixture"
    elif source is SphereSource.fixture:
        if radius != 1.0 or center != (0.0, 0.0, 0.0):
            raise ValueError("Custom --radius or --center requires --source generated")
        resolved_source = "fixture"
    else:
        resolved_source = "generated"

    resolved_policy: MeshPolicyKind = (
        policy_name
        if policy_name is not None
        else ("fixture" if resolved_source == "fixture" else "gmsh")
    )
    return CaseSpec(
        SphereGeometry(source=resolved_source, radius=radius, center=center),
        MeshPolicy(
            policy=resolved_policy,
            target_triangles=count,
            sizing_mode=default_sizing_mode(resolved_policy),
        ),
        analysis,
    )


def resolve_sweep_specs(
    settings: Config,
    *,
    counts: list[int],
    benchmark: Benchmark = Benchmark.sphere,
    source: SphereSource,
    radius: float,
    center: tuple[float, float, float],
    mesh_policy: MeshPolicyOption | None,
    methods: list[PanelMethod] | None,
    speeds: list[float] | None,
    alphas: list[float] | None,
    threads: list[int] | None,
    potential_backend: PotentialBackend | None = None,
    kernels: KernelSelection | None = None,
    surface: Surface = "thick",
    span: float | None = None,
    chord: float | None = None,
    wake_streamwise_panels: int | None = None,
    numerics: Numerics | None = None,
    additional_alphas: tuple[float, ...] = (),
) -> list[CaseSpec]:
    specs = [
        resolve_case_spec(
            settings,
            count=count,
            benchmark=benchmark,
            source=source,
            radius=radius,
            center=center,
            mesh_policy=mesh_policy,
            method=model,
            speed=velocity,
            alpha=angle,
            threads=limit,
            potential_backend=potential_backend,
            kernels=kernels,
            surface=surface,
            span=span,
            chord=chord,
            wake_streamwise_panels=wake_streamwise_panels,
            numerics=numerics,
            additional_alphas=additional_alphas,
        )
        for count, model, velocity, angle, limit in product(
            counts,
            methods or [PanelMethod.linear],
            speeds or [20.0],
            alphas or [None],
            threads or [1],
        )
    ]
    for spec in specs:
        if (
            spec.geometry.source == "fixture"
            and spec.mesh.target_triangles not in settings.meshes
        ):
            raise ValueError(
                f"No native plane asset configured for {spec.mesh.target_triangles} panels"
            )
    return specs


def restore_case(manifest: dict) -> CaseSpec:
    """Restore a resolved case without reapplying current experiment defaults."""
    if manifest.get("status") != "succeeded" or "analysis" not in manifest:
        raise ValueError(
            "Rerun requires a successful manifest with resolved analysis settings"
        )
    geometry_data = manifest["geometry"]
    geometry = (
        WingGeometry(**geometry_data)
        if geometry_data["kind"] == "wing"
        else SphereGeometry(
            source=geometry_data["source"],
            radius=geometry_data["radius"],
            center=tuple(geometry_data["center"]),
        )
    )
    analysis = manifest["analysis"].copy()
    numerics = Numerics(**analysis.pop("numerics"))
    alphas = tuple(analysis.pop("additional_alphas"))
    selection = analysis.pop("kernels", None)
    if selection is not None:
        analysis["kernels"] = KernelSelection(**selection)
    return CaseSpec(
        geometry,
        MeshPolicy(**manifest["mesh_policy"]),
        AnalysisConfig(**analysis, numerics=numerics, additional_alphas=alphas),
    )


def resolve_result_roots(config: Path | None) -> list[Path]:
    if config is not None:
        return [load_config(config).runs]
    roots = [load_config(DEFAULT_PROFILE_CONFIG).runs]
    if DEFAULT_BASELINE_CONFIG.is_file():
        roots.append(load_config(DEFAULT_BASELINE_CONFIG).runs)
    return roots
