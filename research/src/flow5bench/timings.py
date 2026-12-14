"""Aggregate inclusive scope timings for the terminal views."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cached_property


def interval_union(rows: Iterable[dict]) -> int:
    total = 0
    end = 0
    for start, stop in sorted(
        (r["start_ns"], r["start_ns"] + r["elapsed_ns"]) for r in rows
    ):
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    return total


@dataclass(eq=False)
class Timing:
    title: str
    scopes: tuple[dict, ...]
    hierarchy: "TimingHierarchy"
    phase_groups: tuple[tuple[dict, ...], ...] | None = None

    @cached_property
    def durations(self) -> tuple[int, ...]:
        return tuple(scope["elapsed_ns"] for scope in self.scopes)

    @cached_property
    def seconds(self) -> float:
        """Wall time covered by the invocation intervals, counting overlaps once."""
        return interval_union(self.scopes) / 1e9

    @cached_property
    def total_seconds(self) -> float:
        """Inclusive duration summed across invocations, including overlaps."""
        return sum(self.durations) / 1e9

    @cached_property
    def children(self) -> tuple["Timing", ...]:
        if self.phase_groups is not None:
            return tuple(self.hierarchy.entry(group) for group in self.phase_groups)
        return self.hierarchy.group(
            child
            for scope in self.scopes
            for child in self.hierarchy.by_parent.get(scope["id"], ())
        )

    @property
    def repeated(self) -> bool:
        return self.phase_groups is None and len(self.scopes) > 1

    @cached_property
    def invocations(self) -> tuple["Timing", ...]:
        return tuple(
            Timing(f"Invocation #{scope['id']}", (scope,), self.hierarchy)
            for scope in self.scopes
        )


class TimingHierarchy:
    def __init__(self, scopes: Iterable[dict], label: Callable[[str], str]):
        self.label = label
        self.by_parent: dict[int, list[dict]] = defaultdict(list)
        for scope in scopes:
            self.by_parent[scope["parent"]].append(scope)

    def entry(self, scopes: tuple[dict, ...]) -> Timing:
        return Timing(self.label(stage_id(scopes[0])), scopes, self)

    def group(self, scopes: Iterable[dict]) -> tuple[Timing, ...]:
        groups: dict[str, list[dict]] = defaultdict(list)
        for scope in sorted(scopes, key=lambda row: row["id"]):
            groups[stage_id(scope)].append(scope)
        return tuple(self.entry(tuple(group)) for group in groups.values())

    def roots(self) -> tuple[Timing, ...]:
        return self.group(self.by_parent.get(0, ()))


def stage_id(scope: dict) -> str:
    return scope.get("stage_id", scope["name"])


def parent_share(seconds: float, parent_seconds: float) -> str:
    if parent_seconds <= 0:
        return "—"
    fraction = seconds / parent_seconds
    return "<0.1%" if 0 < fraction < 0.001 else f"{fraction:.1%}"
