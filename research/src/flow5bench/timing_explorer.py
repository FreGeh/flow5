"""Interactive terminal view of recorded solver scopes."""

import os
import sys
from pathlib import Path

from prompt_toolkit.application import Application, get_app
from prompt_toolkit.data_structures import Point
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import HSplit, ScrollOffsets, Window
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.mouse_events import MouseButton, MouseEvent, MouseEventType
from prompt_toolkit.styles import Style

from .report_data import Run
from .terminal import duration, timing_label, timing_statistics
from .timings import Timing, TimingHierarchy, parent_share

BAR_COLORS = ("#22d3ee", "#a3e635", "#fbbf24", "#c4b5fd", "#f9a8d4")


def timing_views(run: Run) -> dict[str, tuple[Timing, ...]]:
    hierarchy = TimingHierarchy(run.scopes.values(), timing_label)
    phases = []
    for phase, scopes in run.solver_phase_scopes().items():
        if scopes:
            ids = {scope["id"] for scope in scopes}
            # A phase can contain stages with different recorded parent paths.
            groups = tuple(
                tuple(group) for group in run.paths.values() if group[0]["id"] in ids
            )
            phases.append(Timing(phase, tuple(scopes), hierarchy, groups))
    return {
        "Phases": tuple(sorted(phases, key=lambda phase: phase.seconds, reverse=True)),
        "Full tree": hierarchy.roots(),
    }


class TimingTree(UIControl):
    def __init__(self, run: Run):
        self.views = {view: roots for view, roots in timing_views(run).items() if roots}
        self.view = next(iter(self.views))
        self.expanded: dict[str, dict[Timing, bool]] = {view: {} for view in self.views}
        self.positions = dict.fromkeys(self.views, 0)
        self.solver_seconds = run.manifest.get("solver_seconds") or 0
        self.process_seconds = run.manifest.get("wall_seconds") or 0
        self.rows: list[tuple[Timing, int, float]] = []
        self.refresh()

    def is_focusable(self) -> bool:
        return True

    def refresh(self) -> None:
        self.rows.clear()

        def append(
            nodes: tuple[Timing, ...], depth: int, parent_seconds: float
        ) -> None:
            for node in nodes:
                self.rows.append((node, depth, parent_seconds))
                if node in self.expanded[self.view]:
                    invocations = self.expanded[self.view][node]
                    children = node.invocations if invocations else node.children
                    append(children, depth + 1, node.seconds)

        total = self.solver_seconds if self.view == "Phases" else self.process_seconds
        append(self.views[self.view], 0, total)

    def move(self, offset: int) -> None:
        self.positions[self.view] = max(
            0, min(len(self.rows) - 1, self.positions[self.view] + offset)
        )

    def toggle(self, *, invocations: bool = False) -> None:
        node, _, _ = self.rows[self.positions[self.view]]
        if invocations and not node.repeated:
            return
        if not node.children and not node.repeated:
            return

        expanded = self.expanded[self.view]
        show_invocations = invocations or not node.children
        if expanded.get(node) == show_invocations:
            del expanded[node]
        else:
            expanded[node] = show_invocations
        self.refresh()

    def details(self) -> str:
        node, _, parent = self.rows[self.positions[self.view]]
        share = parent_share(node.seconds, parent)
        return f" {duration(node.seconds)} wall ({share} of parent) · {timing_statistics(node)}"

    def mouse_handler(self, mouse_event: MouseEvent):
        if (
            mouse_event.event_type == MouseEventType.MOUSE_UP
            and mouse_event.button == MouseButton.LEFT
            and 0 <= mouse_event.position.y < len(self.rows)
        ):
            self.positions[self.view] = mouse_event.position.y
            self.toggle()
            get_app().invalidate()
            return None
        return NotImplemented

    def create_content(self, width: int, height: int) -> UIContent:
        cursor = self.positions[self.view]
        expanded = self.expanded[self.view]

        share_width = 8 if width >= 38 else 0
        bar_width = 18 if width >= 65 else 8 if width >= 48 else 0
        elapsed_width = max(len(duration(node.seconds)) for node, _, _ in self.rows)
        title_width = max(
            1, width - elapsed_width - share_width - bar_width - bool(bar_width) * 2 - 4
        )

        def line(index: int):
            node, depth, parent_seconds = self.rows[index]
            expandable = node.repeated or bool(node.children)
            marker = ("▾" if node in expanded else "▸") if expandable else " "
            count = f" ×{len(node.scopes):,}" if node.repeated else ""
            title = f"{'  ' * depth}{marker} {node.title}"
            if len(title) + len(count) > title_width and len(count) < title_width:
                title = title[: title_width - len(count) - 1] + "…"
            title += count
            if len(title) > title_width:
                title = title[: title_width - 1] + "…"

            fraction = node.seconds / parent_seconds if parent_seconds > 0 else None
            percent = parent_share(node.seconds, parent_seconds)
            share = f"{percent:>{share_width}}" if share_width else ""

            bar = " " * bar_width
            if bar_width and fraction is not None:
                eighths = round(min(fraction, 1) * bar_width * 8)
                if fraction > 0:
                    eighths = max(1, eighths)
                full, partial = divmod(eighths, 8)
                filled = "█" * full + (" ▏▎▍▌▋▊▉"[partial] if partial else "")
                bar = filled.ljust(bar_width, "░")
            style = "class:selected" if index == cursor else ""
            bar_style = f"{style} class:bar-{depth % len(BAR_COLORS)}".strip()
            elapsed = duration(node.seconds)
            return [
                (style, f" {title:<{title_width}}  {elapsed:>{elapsed_width}}{share}"),
                (bar_style, f"  {bar}" if bar_width else ""),
            ]

        return UIContent(
            get_line=line, line_count=len(self.rows), cursor_position=Point(0, cursor)
        )


def terminal_available() -> bool:
    return (
        sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    )


def explore_timings(directory: Path) -> None:
    if not terminal_available():
        raise ValueError(
            "The timing explorer requires an interactive terminal. Use bench inspect --details for text output."
        )
    run = Run.load(directory)
    if not run.scopes:
        raise ValueError(
            "This run has no recorded timings. Run a profile with --instrument timing first."
        )

    tree = TimingTree(run)
    keys = KeyBindings()

    @keys.add("up")
    def up(event):
        tree.move(-1)

    @keys.add("down")
    def down(event):
        tree.move(1)

    @keys.add("enter")
    @keys.add(" ")
    def toggle(event):
        tree.toggle()

    @keys.add("i")
    def invocations(event):
        tree.toggle(invocations=True)

    @keys.add("tab")
    def switch_view(event):
        views = list(tree.views)
        tree.view = views[(views.index(tree.view) + 1) % len(views)]
        tree.refresh()

    @keys.add("q")
    @keys.add("escape")
    @keys.add("c-c")
    def quit_explorer(event):
        event.app.exit()

    def select_view(view: str):
        def select(event: MouseEvent):
            if (
                event.event_type == MouseEventType.MOUSE_UP
                and event.button == MouseButton.LEFT
            ):
                tree.view = view
                tree.refresh()
                get_app().invalidate()
                return None
            return NotImplemented

        return select

    def tabs():
        return [
            (
                "class:active-tab" if name == tree.view else "class:tab",
                f" {name} ",
                select_view(name),
            )
            for name in tree.views
        ]

    def subtitle():
        if tree.view == "Phases":
            return f" Solver {duration(tree.solver_seconds or None)} · phases vs solver · wall counts overlaps once, total sums calls"
        return f" Process {duration(tree.process_seconds or None)} · roots vs process · wall counts overlaps once, total sums calls"

    body = Window(
        tree,
        always_hide_cursor=True,
        scroll_offsets=ScrollOffsets(top=1, bottom=1),
    )
    layout = Layout(
        HSplit(
            [
                Window(
                    FormattedTextControl(
                        f" flow5 · Timing explorer   {directory.name}"
                    ),
                    height=1,
                    style="class:title",
                ),
                Window(FormattedTextControl(tabs), height=1),
                Window(
                    FormattedTextControl(subtitle),
                    height=2,
                    style="class:muted",
                    wrap_lines=True,
                ),
                body,
                Window(
                    FormattedTextControl(tree.details),
                    height=2,
                    style="class:muted",
                    wrap_lines=True,
                ),
                Window(
                    FormattedTextControl(
                        " ↑↓ Move   Enter/click Expand   i Invocations   Tab View   q Quit"
                    ),
                    height=1,
                    style="class:footer",
                ),
            ]
        ),
        focused_element=body,
    )
    Application(
        layout=layout,
        key_bindings=keys,
        full_screen=True,
        mouse_support=True,
        style=Style.from_dict(
            {
                "title": "bg:#123245 #e9f8ff bold",
                "active-tab": "bg:#13556a #ffffff bold",
                "tab": "underline",
                "muted": "dim",
                "selected": "bg:#15576b #ffffff bold",
                **{f"bar-{level}": color for level, color in enumerate(BAR_COLORS)},
                "footer": "reverse",
            }
        ),
    ).run()
