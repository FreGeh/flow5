"""Export recorded flow5 scopes to Chrome Trace Event JSON for Perfetto."""

import json
from pathlib import Path

from .profile import read_profile


def trace_events(rows: list[dict], process_name: str) -> list[dict]:
    pid = 1
    scopes = {r["id"]: r for r in rows if r["kind"] == "scope"}
    events: list[dict] = [
        {
            "ph": "M",
            "name": "process_name",
            "pid": pid,
            "tid": 0,
            "args": {"name": process_name},
        }
    ]
    root_lanes = {r["lane"] for r in scopes.values() if not r["parent"]}
    for lane in sorted({r["lane"] for r in scopes.values()}):
        name = "Driver / solver" if lane in root_lanes else f"Worker lane {lane}"
        events.append(
            {
                "ph": "M",
                "name": "thread_name",
                "pid": pid,
                "tid": lane,
                "args": {"name": name},
            }
        )

    timed: list[dict] = []
    for row in scopes.values():
        timestamp = row["start_ns"] / 1000
        args = {
            "event_id": row["id"],
            "parent_event_id": row["parent"],
            "stage_id": row.get("stage_id", row["name"]),
            "same_lane_self_us": row["self_lane_ns"] / 1000,
        }
        args.update({key: row[key] for key in ("file", "line") if key in row})
        timed.append(
            {
                "ph": "X",
                "cat": "flow5",
                "name": row["name"],
                "pid": pid,
                "tid": row["lane"],
                "ts": timestamp,
                "dur": row["elapsed_ns"] / 1000,
                "args": args,
            }
        )
        parent = scopes.get(row["parent"])
        if parent is not None and parent["lane"] != row["lane"]:
            link = {
                "cat": "flow5.worker",
                "name": "Dispatch worker",
                "pid": pid,
                "ts": timestamp,
                "id": row["id"],
            }
            timed.extend(
                [
                    {**link, "ph": "s", "tid": parent["lane"]},
                    {**link, "ph": "f", "tid": row["lane"], "bp": "e"},
                ]
            )

    # Diagnostic observations have parent linkage but no independent timestamp.
    # Attach compact metadata to the owning slice rather than inventing events.
    slices = {event["args"]["event_id"]: event for event in timed if event["ph"] == "X"}
    for row in rows:
        kind = row["kind"]
        if kind in {"counts", "array", "routine"} and row["parent"] in slices:
            event = slices[row["parent"]]
            index = len([key for key in event["args"] if key.startswith("diagnostic_")])
            event["args"][f"diagnostic_{index}"] = json.dumps(
                {key: value for key, value in row.items() if key != "parent"},
                separators=(",", ":"),
            )
    events.extend(
        sorted(timed, key=lambda e: (e["ts"], e["ph"] != "X", -e.get("dur", 0)))
    )
    return events


def export_trace(run: Path, destination: Path) -> Path:
    raw = run / "raw/profile.jsonl"
    if not raw.is_file():
        raise ValueError("This run has no structured profile for Perfetto")
    if destination.resolve() == raw.resolve():
        raise ValueError("Choose a destination outside the original profile file")
    events = trace_events(read_profile(raw), f"flow5 {run.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            {"traceEvents": events, "displayTimeUnit": "ms"},
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    return destination.resolve()
