"""Build job-level dependencies from task-level edges.

Layer 1 heuristic for each task edge u -> v:
  For each consumer job v_j, select the LATEST producer job u_i with
  release(u_i) <= release(v_j). If none exists, fall back to the
  earliest producer job (u_0).

This is a stable, deterministic rule and is intentionally simple; the
module exposes a single entry point so a later optimizer can swap in a
smarter selector without touching downstream code.
"""

from __future__ import annotations

from typing import Dict, Iterable, List

from .job_generation import jobs_by_task
from .models import Job, JobDependency, TaskEdge


def build_dependencies(
    jobs: Dict[str, Job],
    edges: Iterable[TaskEdge],
) -> List[JobDependency]:
    """Return the list of selected job-level dependencies.

    Side effect: populates each Job's candidate_* / selected_* dicts so
    later stages can introspect the wiring directly off the Job objects.
    """
    by_task = jobs_by_task(jobs)
    deps: List[JobDependency] = []

    for edge in edges:
        prod_jobs = by_task.get(edge.producer, [])
        cons_jobs = by_task.get(edge.consumer, [])
        if not prod_jobs or not cons_jobs:
            continue

        prod_ids = [pj.job_id for pj in prod_jobs]
        cons_ids = [cj.job_id for cj in cons_jobs]

        for pj in prod_jobs:
            pj.candidate_consumers.setdefault(edge.consumer, list(cons_ids))

        for cj in cons_jobs:
            cj.candidate_producers.setdefault(edge.producer, list(prod_ids))

            # Latest producer with release <= consumer release.
            selected = None
            for pj in prod_jobs:
                if pj.release_ms <= cj.release_ms:
                    selected = pj
                else:
                    break
            if selected is None:
                selected = prod_jobs[0]

            cj.selected_producers[edge.producer] = selected.job_id
            selected.selected_consumers.setdefault(
                edge.consumer, []
            ).append(cj.job_id)

            deps.append(
                JobDependency(
                    producer_job_id=selected.job_id,
                    consumer_job_id=cj.job_id,
                    producer_task=edge.producer,
                    consumer_task=edge.consumer,
                    is_local=(selected.ecu == cj.ecu),
                )
            )

    return deps
