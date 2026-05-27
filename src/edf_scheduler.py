"""Data-aware EDF simulator with inline stream scheduling.

A job becomes ready at time t when:
  1) t >= job.release_ms, AND
  2) every selected input dependency's data is available by t:
       - intra-ECU dep: producer job's finish_ms <= t
       - inter-ECU dep: its StreamInstance.arrival_ms <= t

Scheduling is non-preemptive EDF per CU. Each CU runs independently and
this module models cross-CU effects through the dependency graph.

The simulator is event-driven: at each step we pick the (CU, job) pair
with the earliest feasible start time globally, executing that job from
its start_ms to start_ms + wcet_ms. Ties are broken by absolute deadline,
release time, and finally job_id for determinism.

When a producer job finishes, any inter-ECU streams it produces are
scheduled on the per-link calendars *immediately*, using the producer's
actual finish_ms as the earliest first-hop start. This is tighter than
the legacy "producer absolute deadline" bound: streams can enter the
network the moment the data is produced.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Tuple

from .models import (
    DirectedLink,
    Job,
    JobDependency,
    JobExecution,
    StreamInstance,
)
from .tsn_scheduler import LinkCalendar, schedule_frame


_INF = float("inf")


def _group_jobs_by_cu(jobs: Mapping[str, Job]) -> Dict[Tuple[str, str], List[Job]]:
    by_cu: Dict[Tuple[str, str], List[Job]] = {}
    for j in jobs.values():
        by_cu.setdefault((j.ecu, j.cu), []).append(j)
    for v in by_cu.values():
        v.sort(key=lambda j: (j.release_ms, j.deadline_ms, j.job_id))
    return by_cu


def simulate_edf(
    jobs: Mapping[str, Job],
    dependencies: Iterable[JobDependency],
    streams: Iterable[StreamInstance],
    links: Iterable[DirectedLink] = (),
) -> Tuple[
    Dict[str, JobExecution],
    List[str],
    List[str],
    bool,
    Dict[Tuple[str, str], LinkCalendar],
]:
    """Run non-preemptive data-aware EDF on every CU with inline stream scheduling.

    When a producer job finishes, its outgoing inter-ECU streams are placed
    on the per-link calendars right then, using the producer's actual
    finish_ms as the earliest first-hop start.

    Returns:
        executions: job_id -> JobExecution
        deadline_misses: list of job_ids whose finish_ms > deadline_ms
        unfinished: list of job_ids that could not be scheduled (deadlock)
        feasible: True iff every job ran and none missed its deadline
        calendars: per-directed-link reservation lists (empty if no links given)
    """
    deps_by_consumer: Dict[str, List[JobDependency]] = {}
    for d in dependencies:
        deps_by_consumer.setdefault(d.consumer_job_id, []).append(d)

    streams_list = list(streams)
    stream_by_pair: Dict[Tuple[str, str], StreamInstance] = {
        (s.producer_job_id, s.consumer_job_id): s for s in streams_list
    }
    streams_by_producer: Dict[str, List[StreamInstance]] = {}
    for s in streams_list:
        streams_by_producer.setdefault(s.producer_job_id, []).append(s)
    # Deterministic order per producer: earlier-deadline consumer first.
    for plist in streams_by_producer.values():
        plist.sort(
            key=lambda s: (jobs[s.consumer_job_id].deadline_ms, s.stream_id)
        )

    calendars: Dict[Tuple[str, str], LinkCalendar] = {
        (ln.src, ln.dst): LinkCalendar(link=ln) for ln in links
    }

    pending = _group_jobs_by_cu(jobs)
    cu_free_at: Dict[Tuple[str, str], float] = {k: 0.0 for k in pending}
    executions: Dict[str, JobExecution] = {}

    def earliest_data_ready(j: Job) -> float:
        t = 0.0
        for d in deps_by_consumer.get(j.job_id, []):
            if d.is_local:
                pe = executions.get(d.producer_job_id)
                if pe is None:
                    return _INF
                t = max(t, pe.finish_ms)
            else:
                s = stream_by_pair.get((d.producer_job_id, d.consumer_job_id))
                if s is None or s.arrival_ms is None:
                    return _INF
                t = max(t, s.arrival_ms)
        return t

    def schedule_outgoing_streams(producer_job_id: str, finish_ms: float) -> None:
        """Place every outgoing inter-ECU stream of this producer on calendars."""
        for s in streams_by_producer.get(producer_job_id, []):
            if not s.frames:
                continue
            if s.frames[0].segments:
                continue  # already placed
            prev_first_hop_end = finish_ms
            for frame in s.frames:
                schedule_frame(frame, prev_first_hop_end, calendars)
                prev_first_hop_end = frame.segments[0].end_ms

    while any(pending.values()):
        best: Tuple[float, float, float, str, Tuple[str, str], Job] | None = None

        for cu_key, jlist in pending.items():
            if not jlist:
                continue
            cu_now = cu_free_at[cu_key]

            cands: List[Tuple[float, Job]] = []
            for j in jlist:
                ready_t = max(j.release_ms, earliest_data_ready(j))
                if ready_t >= _INF:
                    continue
                start = max(cu_now, ready_t)
                cands.append((start, j))
            if not cands:
                continue

            min_start = min(c[0] for c in cands)
            ready_set = [c for c in cands if c[0] <= min_start + 1e-9]
            ready_set.sort(
                key=lambda c: (c[1].deadline_ms, c[1].release_ms, c[1].job_id)
            )
            start, chosen = ready_set[0]

            entry = (
                start,
                chosen.deadline_ms,
                chosen.release_ms,
                chosen.job_id,
                cu_key,
                chosen,
            )
            if best is None or entry < best:
                best = entry

        if best is None:
            break  # nothing schedulable — deadlock

        start, _, _, _, cu_key, j = best
        finish = start + j.c_ms
        executions[j.job_id] = JobExecution(
            job_id=j.job_id,
            ecu=j.ecu,
            cu=j.cu,
            start_ms=start,
            finish_ms=finish,
            deadline_ms=j.deadline_ms,
            deadline_miss=finish > j.deadline_ms + 1e-9,
        )
        cu_free_at[cu_key] = finish
        pending[cu_key].remove(j)

        # Stream-on-finish: outgoing inter-ECU streams enter the network now.
        schedule_outgoing_streams(j.job_id, finish)

    deadline_misses = [
        jid for jid, e in executions.items() if e.deadline_miss
    ]
    unfinished = [jid for jid in jobs if jid not in executions]
    feasible = not deadline_misses and not unfinished
    return executions, deadline_misses, unfinished, feasible, calendars
