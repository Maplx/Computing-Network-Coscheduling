"""Specification for a dual-switch, two-ECU TSN scenario.

This file is intentionally separate from the executable scenario builders in
scenarios.py. The current simulator models one logical switch only, while this
spec describes a physical topology with two TSN switches:

    ECU1 -- Switch1 -- Switch2 -- ECU2

The numbers below define a feasible design point where both compute and network
utilization stay at or below 80 percent on every active device.
"""

from __future__ import annotations


MAX_UTILIZATION_PCT = 80.0
LINK_BANDWIDTH_MBPS = 100.0
GATE_CYCLE_MS = 20.0

GATE_WINDOWS = {
    0: [(0.0, 10.0)],
    1: [(10.0, 20.0)],
}


def _utilization_pct(budget_ms: float, period_ms: float) -> float:
    return 100.0 * budget_ms / period_ms


def _link_utilization_pct(size_bytes: int, period_ms: float, bandwidth_mbps: float) -> float:
    bits_per_period = size_bytes * 8.0
    period_s = period_ms / 1000.0
    rate_mbps = bits_per_period / period_s / 1e6
    return 100.0 * rate_mbps / bandwidth_mbps


TASKS = [
    {
        "name": "Camera",
        "ecu": "ECU1",
        "compute_unit": "CPU_ECU1",
        "period_ms": 50.0,
        "wcet_ms": 10.0,
        "offset_ms": 0.0,
    },
    {
        "name": "Radar",
        "ecu": "ECU1",
        "compute_unit": "CPU_ECU1",
        "period_ms": 50.0,
        "wcet_ms": 8.0,
        "offset_ms": 12.0,
    },
    {
        "name": "Perception",
        "ecu": "ECU2",
        "compute_unit": "CPU_ECU2",
        "period_ms": 50.0,
        "wcet_ms": 14.0,
        "offset_ms": 50.0,
    },
    {
        "name": "Localization",
        "ecu": "ECU2",
        "compute_unit": "CPU_ECU2",
        "period_ms": 50.0,
        "wcet_ms": 10.0,
        "offset_ms": 58.0,
    },
    {
        "name": "Planning",
        "ecu": "ECU2",
        "compute_unit": "CPU_ECU2",
        "period_ms": 100.0,
        "wcet_ms": 12.0,
        "offset_ms": 74.0,
    },
]

STREAMS = [
    {
        "name": "camera_to_perception",
        "producer": "Camera",
        "consumer": "Perception",
        "src": "ECU1",
        "dst": "ECU2",
        "transport": "tsn",
        "queue": 0,
        "period_ms": 50.0,
        "size_bytes": 120_000,
        "path": "ECU1 -> Switch1 -> Switch2 -> ECU2",
    },
    {
        "name": "perception_to_planning",
        "producer": "Perception",
        "consumer": "Planning",
        "src": "ECU2",
        "dst": "ECU2",
        "transport": "local",
        "queue": None,
        "period_ms": 50.0,
        "size_bytes": 0,
        "path": "ECU2 local delivery",
    },
    {
        "name": "radar_to_localization",
        "producer": "Radar",
        "consumer": "Localization",
        "src": "ECU1",
        "dst": "ECU2",
        "transport": "tsn",
        "queue": 1,
        "period_ms": 50.0,
        "size_bytes": 80_000,
        "path": "ECU1 -> Switch1 -> Switch2 -> ECU2",
    },
    {
        "name": "localization_to_planning",
        "producer": "Localization",
        "consumer": "Planning",
        "src": "ECU2",
        "dst": "ECU2",
        "transport": "local",
        "queue": None,
        "period_ms": 50.0,
        "size_bytes": 0,
        "path": "ECU2 local delivery",
    },
]

CHAINS = [
    {
        "name": "camera-perception-planning",
        "tasks": ["Camera", "Perception", "Planning"],
        "streams": ["camera_to_perception", "perception_to_planning"],
    },
    {
        "name": "radar-localization-planning",
        "tasks": ["Radar", "Localization", "Planning"],
        "streams": ["radar_to_localization", "localization_to_planning"],
    },
]


def _compute_utilization_by_ecu() -> dict[str, float]:
    utilization: dict[str, float] = {}
    for task in TASKS:
        ecu = task["ecu"]
        utilization[ecu] = utilization.get(ecu, 0.0) + _utilization_pct(
            task["wcet_ms"],
            task["period_ms"],
        )
    return utilization


def _network_utilization_by_device() -> dict[str, float]:
    tsn_load_pct = sum(
        _link_utilization_pct(stream["size_bytes"], stream["period_ms"], LINK_BANDWIDTH_MBPS)
        for stream in STREAMS
        if stream["transport"] == "tsn"
    )
    return {
        "ECU1 TSN port": tsn_load_pct,
        "Switch1 forwarding path": tsn_load_pct,
        "Switch2 forwarding path": tsn_load_pct,
        "ECU2 TSN port": tsn_load_pct,
    }


COMPUTE_UTILIZATION = _compute_utilization_by_ecu()
NETWORK_UTILIZATION = _network_utilization_by_device()


def _assert_utilization_bounds() -> None:
    for device_name, utilization in COMPUTE_UTILIZATION.items():
        if utilization > MAX_UTILIZATION_PCT:
            raise ValueError(f"Compute utilization exceeds bound on {device_name}: {utilization:.1f}%")

    for device_name, utilization in NETWORK_UTILIZATION.items():
        if utilization > MAX_UTILIZATION_PCT:
            raise ValueError(f"Network utilization exceeds bound on {device_name}: {utilization:.1f}%")


_assert_utilization_bounds()


SCENARIO_SPEC = {
    "name": "dual_switch_two_ecu",
    "topology": "ECU1 -- Switch1 -- Switch2 -- ECU2",
    "compute_units": {
        "ECU1": ["CPU_ECU1"],
        "ECU2": ["CPU_ECU2"],
    },
    "gate_cycle_ms": GATE_CYCLE_MS,
    "gate_windows": GATE_WINDOWS,
    "link_bandwidth_mbps": LINK_BANDWIDTH_MBPS,
    "tasks": TASKS,
    "streams": STREAMS,
    "chains": CHAINS,
    "compute_utilization_pct": COMPUTE_UTILIZATION,
    "network_utilization_pct": NETWORK_UTILIZATION,
}


def to_markdown() -> str:
    """Render the scenario as a compact Markdown spec table."""
    lines = [
        "# Dual-Switch Two-ECU Scenario",
        "",
        "Current simulator note: this is a design spec for a physical two-switch topology.",
        "",
        "## Topology",
        "",
        "| Item | Value |",
        "| --- | --- |",
        f"| Topology | {SCENARIO_SPEC['topology']} |",
        f"| Link bandwidth | {LINK_BANDWIDTH_MBPS:.0f} Mbps |",
        f"| Gate cycle | {GATE_CYCLE_MS:.1f} ms |",
        "| Queue 0 window | [0.0, 10.0) ms |",
        "| Queue 1 window | [10.0, 20.0) ms |",
        "",
        "## Tasks",
        "",
        "| Task | ECU | Compute Unit | Period (ms) | WCET (ms) | Offset (ms) | Utilization |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]

    for task in TASKS:
        task_util = _utilization_pct(task["wcet_ms"], task["period_ms"])
        lines.append(
            "| {name} | {ecu} | {compute_unit} | {period_ms:.1f} | {wcet_ms:.1f} | {offset_ms:.1f} | {util:.1f}% |".format(
                name=task["name"],
                ecu=task["ecu"],
                compute_unit=task["compute_unit"],
                period_ms=task["period_ms"],
                wcet_ms=task["wcet_ms"],
                offset_ms=task["offset_ms"],
                util=task_util,
            )
        )

    lines.extend([
        "",
        "## Streams",
        "",
        "| Stream | Producer | Consumer | Transport | Queue | Size (bytes) | Period (ms) | Path | Link Utilization |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |",
    ])

    for stream in STREAMS:
        link_util = 0.0
        if stream["transport"] == "tsn":
            link_util = _link_utilization_pct(
                stream["size_bytes"],
                stream["period_ms"],
                LINK_BANDWIDTH_MBPS,
            )
        queue_text = "-" if stream["queue"] is None else str(stream["queue"])
        lines.append(
            "| {name} | {producer} | {consumer} | {transport} | {queue} | {size_bytes} | {period_ms:.1f} | {path} | {util:.1f}% |".format(
                name=stream["name"],
                producer=stream["producer"],
                consumer=stream["consumer"],
                transport=stream["transport"],
                queue=queue_text,
                size_bytes=stream["size_bytes"],
                period_ms=stream["period_ms"],
                path=stream["path"],
                util=link_util,
            )
        )

    lines.extend([
        "",
        "## Chains",
        "",
        "| Chain | Ordered Tasks | Ordered Streams |",
        "| --- | --- | --- |",
    ])

    for chain in CHAINS:
        lines.append(
            f"| {chain['name']} | {' -> '.join(chain['tasks'])} | {' -> '.join(chain['streams'])} |"
        )

    lines.extend([
        "",
        "## Utilization Summary",
        "",
        "| Device | Type | Utilization | Bound |",
        "| --- | --- | ---: | ---: |",
        f"| ECU1 | Compute | {COMPUTE_UTILIZATION['ECU1']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
        f"| ECU2 | Compute | {COMPUTE_UTILIZATION['ECU2']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
        f"| ECU1 TSN port | Network | {NETWORK_UTILIZATION['ECU1 TSN port']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
        f"| Switch1 forwarding path | Network | {NETWORK_UTILIZATION['Switch1 forwarding path']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
        f"| Switch2 forwarding path | Network | {NETWORK_UTILIZATION['Switch2 forwarding path']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
        f"| ECU2 TSN port | Network | {NETWORK_UTILIZATION['ECU2 TSN port']:.1f}% | {MAX_UTILIZATION_PCT:.1f}% |",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    print(to_markdown())