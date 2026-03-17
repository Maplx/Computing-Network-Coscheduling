
"""Core data models for the TSN E2E demo.

This module defines the plain data structures used by the scheduler
and analysis code. It purposely contains no logic beyond simple
type containers and documentation so the simulation can import
and operate on plain data objects.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class TaskSpec:
    """Periodic task specification.

    Fields:
      - name: task identifier (string)
      - es: end-system where the task runs (string)
      - compute_unit: compute unit name on that end-system
      - period_ms: task period in milliseconds
      - wcet_ms: worst-case execution time (ms)
      - offset_ms: table-driven offset/release time relative to 0
    """
    name: str
    es: str
    compute_unit: str
    period_ms: float
    wcet_ms: float
    offset_ms: float


@dataclass(frozen=True)
class JobStream:
    """A stream instance produced by a job.

    Fields:
      - stream_name: name of the stream this job produces
      - origin_producer_idx: index of the original upstream producer job (for multi-hop tracing)
      - producer_finish_ms: time when the producing job finished (frame ready time)
      - stream_arrival_ms: time when the stream data arrives at consumer (finish_ms if same ES, tx arrival if cross-ES)
      - tx_start_ms / tx_end_ms: transmission start/end times (None if same-ES local delivery)
    """
    stream_name: str
    origin_producer_idx: int
    producer_finish_ms: float
    stream_arrival_ms: float
    tx_start_ms: Optional[float] = None
    tx_end_ms: Optional[float] = None


@dataclass
class Job:
    """One task job instance with timing fields.

    Semantics:
      - idx: job sequence number (0..)
      - release_ms: time when job is released (offset + k*period)
      - start_ms: time the job starts executing (table-driven here)
      - finish_ms: time the job finishes executing
      - outgoing_stream: stream instance produced by this job (None if not a producer)
    """
    task: str
    es: str
    idx: int
    release_ms: float
    start_ms: float
    finish_ms: float
    outgoing_stream: Optional[JobStream] = None


@dataclass(frozen=True)
class StreamSpec:
    """Logical stream connecting a producer task to a consumer task.

    Fields:
      - name: stream id
      - producer_task / consumer_task: task names
      - src_es / dst_es: end system names (egress port = dst_es)
      - queue: TSN queue id used for this stream
      - size_bytes: frame payload size used to compute tx time
    """
    name: str
    producer_task: str
    consumer_task: str
    src_es: str
    dst_es: str
    queue: int
    size_bytes: int


@dataclass(frozen=True)
class GateSchedule:
    """Gate schedule for one egress port.

    The schedule repeats every `cycle_ms`. `open_intervals` maps queue id ->
    list of (start_ms, end_ms) pairs inside a single cycle where that queue
    is open for transmission. Intervals are half-open [start, end).
    """
    cycle_ms: float
    open_intervals: Dict[int, List[Tuple[float, float]]]


@dataclass(frozen=True)
class ChainSpec:
    """Declaration of a cause→effect chain in the system.

    Fields:
      - name: readable name
      - streams: ordered list of stream ids representing hops (first..last)
      - tasks: ordered task names corresponding to the hops (producer..consumer)

    Example for a 3-task chain: tasks=["T1","T2","T3"],
    streams=["S1","S2"] where S1: T1->T2, S2: T2->T3.
    """
    name: str
    streams: List[str]
    tasks: List[str]


@dataclass
class Frame:
    """A concrete frame instance produced by a job on a stream hop.

    Fields:
      - stream: stream id (hop id)
      - seq: producer job index for this hop (job idx of the hop's producer)
      - origin_seq: index of the original upstream producer job (propagated over hops)
      - src_es / dst_es / queue / size_bytes: copied from StreamSpec
      - ready_ms: time when frame is ready to be queued for transmission (producer finish or mid-task publish)
      - tx_start_ms / tx_end_ms / arrival_ms: filled by the scheduler
      - tx_segments: list of (start, end) tuples for each continuous transmission window
    """
    stream: str
    seq: int
    src_es: str
    dst_es: str
    queue: int
    size_bytes: int
    ready_ms: float
    origin_seq: Optional[int] = None

    tx_start_ms: Optional[float] = None
    tx_end_ms: Optional[float] = None
    arrival_ms: Optional[float] = None
    tx_segments: Optional[List[Tuple[float, float]]] = None
    hop_tx_segments: Optional[Dict[str, List[Tuple[float, float]]]] = None


__all__ = ["TaskSpec", "Job", "JobStream", "StreamSpec", "GateSchedule", "ChainSpec", "Frame"]


@dataclass(frozen=True)
class EndSystem:
    """An end system (node) with compute units.

    Fields:
      - name: end-system identifier
      - compute_units: list of compute unit names available on this ES
    """
    name: str
    compute_units: List[str]


@dataclass(frozen=True)
class Link:
    """Directed network link between nodes (ES or Switch).

    Fields:
      - src: source node name (ES name or switch name)
      - dst: destination node name (ES name or switch name)
      - bandwidth_mbps: link capacity
      - prop_delay_ms: propagation delay

    Examples:
      - ES to switch: Link(src="ES1", dst="Switch1", ...)
      - Switch to switch: Link(src="Switch1", dst="Switch2", ...)
      - Switch to ES: Link(src="Switch2", dst="ES2", ...)
    """
    src: str
    dst: str
    bandwidth_mbps: float
    prop_delay_ms: float = 0.00


@dataclass(frozen=True)
class Switch:
    """TSN switch with per-egress gate schedules.

    Fields:
      - name: switch identifier
      - egress_schedules: map from next hop node to GateSchedule
    """
    egress_schedules: Dict[str, GateSchedule]
    name: str = "Switch"


@dataclass(frozen=True)
class Platform:
    """Complete platform: end systems, switches, and directed network links.

    Fields:
      - end_systems: dict ES name -> EndSystem
      - switch: optional legacy single-switch view for backward compatibility
      - links: list of directed network links
      - switches: map switch name -> Switch
    """
    end_systems: Dict[str, EndSystem]
    links: List[Link]
    switch: Optional[Switch] = None
    switches: Optional[Dict[str, Switch]] = None

    def __post_init__(self) -> None:
        switches = self.switches
        legacy_switch = self.switch

        if switches is None:
            switches = {}
            if legacy_switch is not None:
                switches[legacy_switch.name] = legacy_switch
        elif legacy_switch is None:
            if len(switches) == 1:
                legacy_switch = next(iter(switches.values()))
            elif "Switch" in switches:
                legacy_switch = switches["Switch"]

        object.__setattr__(self, "switches", switches)
        object.__setattr__(self, "switch", legacy_switch)

    def is_switch(self, node_name: str) -> bool:
        return node_name in (self.switches or {})

    def get_link(self, src: str, dst: str) -> Optional[Link]:
        """Get a directed link between two nodes."""
        for link in self.links:
            if link.src == src and link.dst == dst:
                return link
        return None

    def get_path(self, src: str, dst: str) -> Optional[List[str]]:
        """Find a directed path between two nodes using BFS."""
        if src == dst:
            return [src]

        adjacency: Dict[str, List[str]] = {}
        for link in self.links:
            adjacency.setdefault(link.src, []).append(link.dst)

        queue = deque([[src]])
        visited = {src}
        while queue:
            path = queue.popleft()
            current = path[-1]
            for next_hop in adjacency.get(current, []):
                if next_hop in visited:
                    continue
                next_path = path + [next_hop]
                if next_hop == dst:
                    return next_path
                visited.add(next_hop)
                queue.append(next_path)
        return None

    def get_route_switch_hops(self, src: str, dst: str) -> List[Tuple[str, str, GateSchedule]]:
        """Get switch egress hops along the route from src to dst."""
        route = self.get_path(src, dst)
        if route is None:
            return []

        hops: List[Tuple[str, str, GateSchedule]] = []
        for current, next_hop in zip(route, route[1:]):
            if not self.is_switch(current):
                continue
            switch = self.switches[current]
            schedule = switch.egress_schedules.get(next_hop)
            if schedule is not None:
                hops.append((current, next_hop, schedule))
        return hops

    def get_ingress_link(self, src_es: str) -> Optional[Link]:
        """Get the first directed link from an end system into the network."""
        for link in self.links:
            if link.src == src_es and self.is_switch(link.dst):
                return link
        return None

    def get_egress_link(self, dst_es: str) -> Optional[Link]:
        """Get the final directed link from the network into an end system."""
        for link in self.links:
            if self.is_switch(link.src) and link.dst == dst_es:
                return link
        return None


__all__ = ["TaskSpec", "Job", "StreamSpec", "GateSchedule", "ChainSpec", "Frame",
           "EndSystem", "Link", "Switch", "Platform"]
