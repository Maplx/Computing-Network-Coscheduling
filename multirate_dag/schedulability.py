"""Static schedulability check (paper Sec. VI-B, Algorithm 2).

A global, non-preemptive list-scheduling heuristic (HEFT-like) for p
homogeneous processors. Jobs are released at their EST, become ready once all
DAG predecessors have finished, and are dispatched in ascending-LFT order
(deadline = LFT). A job is non-preemptive: once started it runs for WC. If a
ready job cannot finish by its LFT, the DAG is declared not schedulable.

Returns both the verdict and the concrete schedule (job -> [start, end) on a
processor), so callers can visualize it (cf. paper Fig. 7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .dag import SingleRateDAG

_EPS = 1e-9


@dataclass
class ScheduleResult:
    feasible: bool
    num_processors: int
    # job_id -> (start, end, processor_index)
    placement: Dict[str, Tuple[float, float, int]] = field(default_factory=dict)
    reason: str = ""


def schedule_dag(dag: SingleRateDAG, num_processors: int) -> ScheduleResult:
    """Algorithm 2: build a feasible static schedule on ``num_processors``."""
    dag.compute_timing()

    jobs = dag.job_nodes()
    est = {n.node_id: n.est for n in jobs}
    lft = {n.node_id: n.lft for n in jobs}
    wc = {n.node_id: n.wcet for n in jobs}

    # predecessors restricted to schedulable jobs (source/sink carry no time)
    job_preds: Dict[str, List[str]] = {
        n.node_id: [p for p in dag.predecessors(n.node_id) if dag.node(p).is_job]
        for n in jobs
    }

    unscheduled = {n.node_id for n in jobs}
    finish: Dict[str, float] = {}
    proc_free = [0.0] * num_processors
    placement: Dict[str, Tuple[float, float, int]] = {}

    t = 0.0
    guard = 0
    max_iter = (len(jobs) + 1) * (num_processors + 2) + 16
    while unscheduled:
        guard += 1
        if guard > max_iter * 4:
            return ScheduleResult(False, num_processors, placement,
                                  "scheduler did not converge")

        ready = [
            j for j in unscheduled
            if est[j] <= t + _EPS
            and all(p in finish and finish[p] <= t + _EPS for p in job_preds[j])
        ]
        ready.sort(key=lambda j: (lft[j], est[j], j))

        free = [pi for pi in range(num_processors) if proc_free[pi] <= t + _EPS]
        for j in ready:
            if not free:
                break
            pi = free.pop(0)
            start = t
            end = start + wc[j]
            if end > lft[j] + _EPS:
                return ScheduleResult(
                    False, num_processors, placement,
                    f"job {j} cannot meet LFT={lft[j]:.3f} "
                    f"(would finish at {end:.3f})",
                )
            placement[j] = (start, end, pi)
            finish[j] = end
            proc_free[pi] = end
            unscheduled.discard(j)

        # advance to the next event time strictly greater than t
        future: List[float] = []
        future += [pf for pf in proc_free if pf > t + _EPS]
        future += [est[j] for j in unscheduled if est[j] > t + _EPS]
        future += [
            finish[p] for j in unscheduled for p in job_preds[j]
            if p in finish and finish[p] > t + _EPS
        ]
        if not future:
            if unscheduled:
                return ScheduleResult(
                    False, num_processors, placement,
                    "deadlock: remaining jobs never become ready",
                )
            break
        t = min(future)

    return ScheduleResult(True, num_processors, placement)


def is_schedulable(dag: SingleRateDAG, num_processors: int) -> bool:
    return schedule_dag(dag, num_processors).feasible


def format_schedule(result: ScheduleResult) -> str:
    """Human-readable per-processor timeline."""
    if not result.feasible:
        return f"NOT schedulable on {result.num_processors} cores: {result.reason}"
    by_proc: Dict[int, List[Tuple[float, float, str]]] = {}
    for jid, (s, e, pi) in result.placement.items():
        by_proc.setdefault(pi, []).append((s, e, jid))
    lines = [f"Schedulable on {result.num_processors} cores:"]
    for pi in sorted(by_proc):
        segs = sorted(by_proc[pi])
        chunks = "  ".join(f"{jid}[{s:g},{e:g})" for s, e, jid in segs)
        lines.append(f"  P{pi}: {chunks}")
    return "\n".join(lines)


__all__ = ["ScheduleResult", "schedule_dag", "is_schedulable", "format_schedule"]
