"""End-to-end Layer 1 driver.

Pipeline:
  1) generate jobs over the hyperperiod
  2) build selected job-level dependencies from task edges
  3) create stream instances + frames for inter-ECU dependencies
  4) simulate data-aware EDF per CU under WCET, scheduling each producer's
     outgoing streams on the per-link calendars at its actual finish time
  5) report feasibility

The function returns one SimulationResult holding every artifact, so the
caller can introspect (or visualize) anything it wants.
"""

from __future__ import annotations

from typing import Iterable, List, Mapping, Tuple

from .dependency_builder import build_dependencies
from .edf_scheduler import simulate_edf
from .job_generation import generate_jobs, hyperperiod_ms
from .models import (
    DirectedLink,
    Network,
    Route,
    SimulationResult,
    Task,
    TaskEdge,
)
from .stream_builder import DEFAULT_MTU_BYTES, build_streams


def run_layer1(
    tasks: Iterable[Task],
    edges: Iterable[TaskEdge],
    network: Network,
    routes: Mapping[Tuple[str, str], Route],
    *,
    horizon_ms: float | None = None,
    mtu_bytes: int = DEFAULT_MTU_BYTES,
) -> Tuple[SimulationResult, dict]:
    """Run the full Layer 1 pipeline.

    Returns (SimulationResult, calendars). `calendars` is the dict of
    per-link reservation lists, exposed for visualization.
    """
    tasks = list(tasks)
    edges = list(edges)
    tasks_by_name = {t.name: t for t in tasks}

    hp = hyperperiod_ms(tasks)
    horizon = horizon_ms if horizon_ms is not None else hp
    jobs = generate_jobs(tasks, horizon)

    deps = build_dependencies(jobs, edges)
    streams = build_streams(deps, jobs, tasks_by_name, routes, mtu_bytes)

    executions, misses, unfinished, feasible, calendars = simulate_edf(
        jobs, deps, streams, network.links
    )

    result = SimulationResult(
        hyperperiod_ms=hp,
        jobs=jobs,
        dependencies=deps,
        streams=streams,
        executions=executions,
        deadline_misses=misses,
        unfinished_jobs=unfinished,
        feasible=feasible,
    )
    return result, calendars
