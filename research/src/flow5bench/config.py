"""Resolve benchmark inputs relative to the machine configuration."""

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Method = Literal["linear", "uniform"]


@dataclass(frozen=True)
class RunSpec:
    panels: int
    method: Method
    speed: float = 20
    alpha: float = 0
    threads: int = 1

    def __post_init__(self):
        if min(self.panels, self.threads) < 1:
            raise ValueError("Panel count and thread limit must be positive")
        if (
            not math.isfinite(self.speed)
            or self.speed <= 0
            or not math.isfinite(self.alpha)
        ):
            raise ValueError("Expected finite alpha and positive finite speed")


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


def load_config(path: Path) -> Config:
    with path.open("rb") as stream:
        data = tomllib.load(stream)

    def resolve(value: str) -> Path:
        return (path.parent / value).resolve()

    flow = data["flow5"]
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
            for count, mesh in data["sphere"].get("meshes", {}).items()
        },
        resolve(flow["sphere_driver"]) if "sphere_driver" in flow else None,
    )
