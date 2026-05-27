"""Core dataclasses for the Layer 1 simulator.

This module is intentionally logic-free: only type containers and small
property helpers. All scheduling and analysis live in sibling modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# ============================================================
# Platform: ECUs, computing units, switches, links, routes
# ============================================================

@dataclass(frozen=True)
class ComputingUnit:
    """A compute resource that runs its own data-aware EDF scheduler.

    A ComputingUnit is *identified* by (ecu_name, name); multiple ECUs can
    have CUs with the same local name.
    """
    name: str


@dataclass(frozen=True)
class ECU:
    """A compute node hosting one or more computing units."""
    name: str
    computing_units: Tuple[ComputingUnit, ...]

    def has_cu(self, cu_name: str) -> bool:
        return any(cu.name == cu_name for cu in self.computing_units)


@dataclass(frozen=True)
class Switch:
    """A forwarding-only network node (does not run tasks)."""
    name: str


@dataclass(frozen=True)
class DirectedLink:
    """A directed link between two nodes (ECU or Switch).

    A physical bidirectional connection is represented by two DirectedLinks.
    """
    src: str
    dst: str
    rate_bps: float  # bits per second (e.g. 100e6 for 100 Mbps)


@dataclass(frozen=True)
class Route:
    """An ordered sequence of directed links from one ECU to another."""
    links: Tuple[DirectedLink, ...]

    @property
    def src(self) -> str:
        return self.links[0].src

    @property
    def dst(self) -> str:
        return self.links[-1].dst


@dataclass
class Network:
    """The complete platform: ECUs, switches, directed links."""
    ecus: Dict[str, ECU]
    switches: Dict[str, Switch]
    links: List[DirectedLink]

    def is_ecu(self, node: str) -> bool:
        return node in self.ecus

    def is_switch(self, node: str) -> bool:
        return node in self.switches

    def get_link(self, src: str, dst: str) -> Optional[DirectedLink]:
        for ln in self.links:
            if ln.src == src and ln.dst == dst:
                return ln
        return None


# ============================================================
# Application: tasks, edges, chains
# ============================================================

@dataclass(frozen=True)
class Task:
    """A periodic computation template.

    output_sizes maps each downstream task name to the number of bytes
    this task emits per job on that edge. Used to size streams/frames.
    """
    name: str
    period_ms: float
    bcet_ms: float
    wcet_ms: float
    deadline_ms: float  # relative deadline
    ecu: str
    cu: str
    output_sizes: Dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskEdge:
    """A task-level data dependency producer -> consumer."""
    producer: str
    consumer: str


@dataclass(frozen=True)
class TaskChain:
    """A path in the task DAG (ordered list of task names)."""
    name: str
    tasks: Tuple[str, ...]


# ============================================================
# Jobs
# ============================================================

@dataclass
class Job:
    """One periodic instance of a Task within the hyperperiod.

    Every job carries both BCET and WCET. ``c_ms`` is the *actual* compute
    time the scheduler uses for this instance; it defaults to ``wcet_ms``
    (worst case) and can be overridden externally (e.g. for sensitivity
    studies that draw c from [bcet, wcet]).

    The candidate_* fields hold the set of *possible* producer/consumer
    jobs (per upstream/downstream task). selected_* holds the chosen
    dependency wiring after the dependency-builder runs.
    """
    job_id: str
    task: str
    instance_idx: int
    release_ms: float
    deadline_ms: float  # absolute
    bcet_ms: float
    wcet_ms: float
    ecu: str
    cu: str
    c_ms: Optional[float] = None  # actual compute time; defaults to wcet_ms

    # per producer-task -> list of candidate producer job_ids
    candidate_producers: Dict[str, List[str]] = field(default_factory=dict)
    # per consumer-task -> list of candidate consumer job_ids
    candidate_consumers: Dict[str, List[str]] = field(default_factory=dict)

    # selected wiring (filled by dependency_builder)
    selected_producers: Dict[str, str] = field(default_factory=dict)
    selected_consumers: Dict[str, List[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.c_ms is None:
            self.c_ms = self.wcet_ms


# ============================================================
# Dependencies, streams, frames
# ============================================================

@dataclass
class JobDependency:
    """A selected job-level data dependency producer_job -> consumer_job.

    is_local is True iff producer and consumer share the same ECU.
    stream_id is set after stream construction for inter-ECU deps.
    """
    producer_job_id: str
    consumer_job_id: str
    producer_task: str
    consumer_task: str
    is_local: bool
    stream_id: Optional[str] = None


@dataclass
class TransmissionSegment:
    """One frame's reservation on one directed link."""
    link: DirectedLink
    start_ms: float
    end_ms: float


@dataclass
class Frame:
    """One MTU-sized fragment of a stream instance."""
    frame_id: str
    stream_id: str
    frame_idx: int
    size_bytes: int
    route: Route
    segments: List[TransmissionSegment] = field(default_factory=list)

    @property
    def arrival_ms(self) -> Optional[float]:
        if not self.segments:
            return None
        return self.segments[-1].end_ms


@dataclass
class StreamInstance:
    """A logical inter-ECU transmission tied to one job-level dependency."""
    stream_id: str
    producer_job_id: str
    consumer_job_id: str
    src_ecu: str
    dst_ecu: str
    route: Route
    size_bytes: int
    mtu_bytes: int
    frames: List[Frame] = field(default_factory=list)

    @property
    def arrival_ms(self) -> Optional[float]:
        """When the *last* frame finishes arriving at the destination."""
        if not self.frames:
            return None
        arrivals = [f.arrival_ms for f in self.frames]
        if any(a is None for a in arrivals):
            return None
        return max(arrivals)


# ============================================================
# Simulation result
# ============================================================

@dataclass
class JobExecution:
    """EDF execution record for one job."""
    job_id: str
    ecu: str
    cu: str
    start_ms: float
    finish_ms: float
    deadline_ms: float
    deadline_miss: bool


@dataclass
class SimulationResult:
    """All artifacts produced by one Layer 1 run."""
    hyperperiod_ms: float
    jobs: Dict[str, Job]
    dependencies: List[JobDependency]
    streams: List[StreamInstance]
    executions: Dict[str, JobExecution]
    deadline_misses: List[str]
    unfinished_jobs: List[str]
    feasible: bool


__all__ = [
    "ComputingUnit", "ECU", "Switch", "DirectedLink", "Route", "Network",
    "Task", "TaskEdge", "TaskChain",
    "Job",
    "JobDependency", "TransmissionSegment", "Frame", "StreamInstance",
    "JobExecution", "SimulationResult",
]
